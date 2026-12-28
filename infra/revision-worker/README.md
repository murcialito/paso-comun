# Backoffice de revisión (Cloudflare Worker con Access)

Historia #417, ADR 0078 (backoffice de revisión: Worker con Access, decisiones en R2 e
importación a `curated/`). Es el **esqueleto**: un Worker `paso-comun-revision` con activos
estáticos en `workers.dev`, detrás de Cloudflare Access, que vuelve a verificar el JWT de Access
en **cada** petición, también en las de activos (`run_worker_first = true`). La ficha y la cola
llegan con #394 y #396.

Es código JavaScript fuera de `src/parcel_intel/`: no forma parte de la arquitectura hexagonal de
Python. Son módulos ES propios, **sin dependencias npm** (`package.json` solo da `type: module`).
Nada llama a un LLM, no hay ningún `console.` y la observabilidad está apagada. Nada de aquí va a
`site/`.

| Módulo | Qué hace |
|---|---|
| `src/worker.js` | Composition root: único sitio con la red real, `crypto.subtle`, el reloj y `env`. Orden fijo: configuración → JWT → `REVISORAS` → `/avisos` y `/dossier` (404) → `/api` (`src/api.js`, #463) → solo `GET`/`HEAD` (405) → activos. Cualquier excepción, 403. |
| `src/acceso.js` | `verificarJwt`: `alg` exactamente `RS256`, `kid`, `iss`, `aud`, `exp`, `nbf` (60 s de holgura), `email` y la firma. |
| `src/claves.js` | Claves de `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs` (solo `keys`, por `kid`), en caché por isolate 1 h; un `kid` desconocido refresca como mucho una vez por minuto; plazo de 3 s. |
| `src/revisoras.js` | Lectura estricta del secreto `REVISORAS` y búsqueda por la huella del correo. |
| `src/respuestas.js` | Cabeceras comunes (`Cache-Control: private, no-store`, `X-Robots-Tag: noindex`, CSP…) y respuestas vacías. |
| `src/rutas.js` | Rutas reservadas y `/api`. |
| `src/api.js` | API de decisiones (#463, ADR 0089): `POST /api/decisiones`, `GET /api/mis-decisiones` y `GET /api/exportar`. Solo toca `ASSETS` y `DECISIONES`, con tope de 20 operaciones por petición. Desde #839 (ADR 0156) las decisiones nuevas de tramos son `decision@2`: `decision@1` más `calificativos` opcional (`desplazado_transitable`, `acceso_dificil_sin_ocupacion`, `desdibujado_sin_ocupacion`, en ese orden y sin repetir), solo con `rechazado`, en el cuerpo y en `customMetadata.calificativos` («a,b»); con otra decisión, fuera de la lista, repetidos o lista vacía, 400 sin guardar. `mi-nota` lee `decision@1` y `decision@2`; `mis_decisiones@1`, `mi_nota@1` y `exportacion@1` ganan la clave opcional sin cambiar de esquema. Cada colección declara `decisionCalificable` (indicios `aprobado`, tramos `rechazado`, franjas ninguna). |
| `src/decisiones.js` | Reglas puras: validación del cuerpo y de la nota, claves de R2 y resolución de la doble revisión, parametrizadas por colección. Sus constantes se comparan por test con las de Python. |
| `src/colecciones.js` | Las dos colecciones revisables (#564): `CANDIDATOS` e `INDICIOS` (prefijo de R2, regex del id, índice desplegado, nombres de campos, decisiones admitidas y esquemas). |

### API de indicios (historia #564)

Misma API y mismas reglas que las de candidatos (ADR 0089 §2: mismo orden de comprobaciones,
mismos códigos, doble revisión, `REVISION_DOBLE`, `DESEMPATADORES` y tope de 20 operaciones), con
su propio prefijo de R2 y su propio índice. No hay variable, secreto, binding ni bucket nuevos.

| Ruta | Qué |
|---|---|
| `POST /api/indicios/decisiones` | Cuerpo cerrado `{municipio, tramo_id, tramo_sha256, decision, nota?}`; `decision` solo `aprobado` o `rechazado` (sin `dudoso`). Desde #760 admite `calificativos` (lista cerrada: `estrechamiento_requiere_deslinde`, `desplazado_transitable`, `acceso_dificil_sin_ocupacion`, `desdibujado_sin_ocupacion`; desde #820 los tres últimos son informativos y en la cola de indicios sus tramos van al final), solo con `aprobado`; si no, 400 sin guardar nada. Desde #1047 admite `motivo` (lista cerrada de 8 valores de `MOTIVOS_RECHAZO_INDICIOS`), solo con `rechazado`; fuera de la lista o con otra decisión, 400; con `EXIGIR_MOTIVO_RECHAZO_INDICIOS` encendido (apagado hasta la marca del fundador), un rechazo sin motivo da 422 `motivo_obligatorio`. Va en el cuerpo (`decision_indicio@1`, sin versión nueva), en `customMetadata.motivo`, en `mis-decisiones`, `mi-nota` y `exportacion_indicios@1`. La huella se compara con `/paquetes-indicios/<ine>/indice.json` (`indice_paquetes_indicios@1`). Guarda `decision_indicio@1` en `decisiones-indicios/<ine>/<tramo_id>/<alias>/<AAAAMMDDTHHMMSSZ>-<decision_id>.json`. El `tramo_id` admite el sufijo `-N`. |
| `GET /api/indicios/mis-decisiones?municipio=<ine>` | `mis_decisiones_indicios@1`: solo lo de quien llama, los `cerrados` y, a la desempatadora que no está en la disputa, las `disputas` sin nota. |
| `GET /api/indicios/mi-nota?municipio=<ine>&tramo=<id>` | #760 (desde #1047, con `motivo` si el rechazo lo lleva) (ADR 0134 §3): solo la última decisión de quien llama (`decision: null` si no tiene), con su nota y sus `calificativos`. Permiso de decidir; la identidad de servicio recibe 403. Errores con código fijo, sin nota ni alias. `GET /api/mi-nota?municipio=<ine>&candidato=<id>` es la de candidatos. |
| `GET /api/indicios/exportar?municipio=<ine>` | Rol `exportar`. `exportacion_indicios@1` con `tramos_con_decisiones`, `tramos_exportados`, `decisiones_exportadas` y `no_exportados` (`una_sola_decision`, `disputa_sin_desempate`, `huella_caducada`, `fuera_del_indice`, `inconsistente`), sin notas. Desde #1078, con `raices_tanda=1` (exacto; otro valor se ignora) y un mapa de tanda válido, emite además la raíz de cada copia de tanda efectiva (id y huella de origen, su `decision_id` real, `modalidad` del destino) y las raíces emitidas no suman a `fuera_del_indice`; sin el parámetro, la respuesta es idéntica a la de antes. `/api/campo/exportar` lo admite igual (registro raíz con `registro_id` de origen y sin `indicio`: no se copia del destino, ADR 0179 §4). El `decision_id` de la raíz es interno y no sale por ninguna ruta al navegador. |

`decisiones/` (candidatos) y `decisiones-indicios/` son prefijos disjuntos: ninguna ruta de una
colección lista el de la otra. Las rutas de candidatos responden como antes.
`test/escenarios-exportacion-indicios.mjs` da un escenario por fila de la tabla de exportación.

Secretos (nunca en `wrangler.toml`): `ACCESS_EQUIPO`, `ACCESS_AUD` y `REVISORAS`. Sin cualquiera
de ellos, o con uno mal formado, el Worker responde 403 a todo.

## Ficha del candidato (historia #394, ADR 0086)

Páginas estáticas en `public/`, servidas por el mismo Worker (que no cambia) detrás de Access:

| Ruta | Fichero | Qué |
|---|---|---|
| `/` | `index.html` + `js/inicio.js` | Portada (#760, ADR 0134 §1): buscador por comunidad, provincia, municipio o INE (sin tildes ni mayúsculas) sobre los municipios de `/ambito.json` (#987). |
| `/municipio?municipio=<ine>&pestana=indicios\|candidatos&vista=lista\|mapa&zona=<lat>,<lon>,<z>&caso=<id>` | `municipio.html` + `js/inicio-municipio.js` | Pestañas «Indicios» y «Tramos a verificar» (las colas de #464 y #567, con recuento y filtros) y vista de mapa con un marcador por caso (`centro` del índice) y tarjeta al lado; el estado va en la URL. |
| `/indicios?muestra=<n>&semilla=<texto>` | `indicios.html` + `js/inicio-indicios.js` | Cola única de indicios del ámbito (#969): todos los municipios de las tandas de `/ambito.json` (#987) en una lista por confianza (baja, media, alta; los de calificativo informativo al final), con filtros de tanda, municipio y estado (por defecto «Solo pendientes»; se recuerdan en el navegador), contador `{pendientes} de {total}` por tanda, recuento propio de aprobados y rechazados por tanda y muestra al azar repetible con `?muestra=<n>&semilla=<texto>`. Peticiones por carga: 2 por municipio del ámbito (índice y decisiones propias), en paralelo; con los 7 de hoy, 14. Un municipio sin índice no pide sus decisiones. Si el ámbito pasa de ~40 peticiones por carga (20 municipios), un endpoint único sería otra historia. |
| `/indicios` | `indicios.html` | Redirige a la portada (#760). |
| `/ficha?municipio=<ine>&candidato=<candidate_id>` | `ficha.html` + `js/ficha.js` | La ficha: mapa, serie de ortofotos, parcelario de Catastro por fecha, señales, discrepancias, medición, convergencia, parcelas en la franja, prioridad, intervalo, conexiones, hojas y procedencias. |
| `/paquetes/<ine>/indice.json`, `/paquetes/<ine>/<candidate_id>.json` | **no están en el repo** | `paquete@2` de `paquete-evidencia` (ADR 0080); los junta el armado del despliegue (#436). |

| Módulo de `public/js/` | Qué hace |
|---|---|
| `ambito.js` | El ámbito del despliegue (#987, ADR 0168): valida `/ambito.json` (`ambito@1`, lista blanca exacta, 64 KiB) con las mismas reglas que Python, deriva las listas de las páginas y lo carga una vez; sin él, cada página muestra un mensaje fijo y no pide paquetes. |
| `config.js` | Solo datos (los municipios no están: llegan en `ambito.json`): `RUTA_AMBITO`, fondos (copia de `site/config.js`), textos, `ROTULOS_SENAL`, `CORTES_CONFIANZA`. |
| `paquete.js` | Puro: valida parámetros, paquete e índice; `HOSTS_IMAGEN` (= `img-src` de la CSP); `SECCIONES`; modelo de la ficha. |
| `cola.js`, `decision.js` | Puros (#464): estado de cada candidato para quien mira (`mis_decisiones@1` + índice) y validación de la decisión antes de enviar. |
| `rechazos-provisionales.js` | Puro (#839, ADR 0156 §7): el botón «Buscar mis rechazos provisionales» de la cola de tramos pide `GET /api/mi-nota` por cada rechazo propio sin calificativo (3 a la vez como mucho; 2 operaciones de R2 cada una), marca los de nota con «desplazado» y «transitable» y activa el filtro «Solo rechazos provisionales». No pinta ni guarda la nota. |
| `cola-ambito-indicios.js` | Puro (#969): une las colas por municipio en la lista única (orden por confianza, filtros, contador por tanda, muestra con semilla y recuento propio de decisiones). Lo pinta `vista-cola-indicios.js` y lo carga `pagina-cola-indicios.js`. |
| `vista-ficha.js`, `vista-cola.js`, `vista-decision.js` | Pintan el modelo con `createElement` y `textContent` (documento inyectado). |
| `mapa-ficha.js` | Mapa con Leaflet inyectado; tooltips como nodos y atribuciones escapadas. |
| `pagina-ficha.js`, `pagina-cola.js`, `pagina-decision.js` | Flujo de cada página y de «Tu decisión», con `pedir(ruta, init)` inyectado. |
| `campo.js`, `vista-campo.js`, `pagina-campo.js` | «Comprobación de campo» (#657, ADR 0123 §5): validación y cuerpo puros, vista DOM y flujo con `pedir` inyectado. Apagada (`CONFIG.campo.activo = false`) hasta la marca del fundador; ver `docs/diseno/comprobacion-campo-backoffice.md`. |
| `portada.js`, `municipio.js`, `guia.js` | Puros (#760): búsqueda de municipios, estado de la URL del municipio y enlaces de vuelta, glosario y su interruptor. |
| `vista-portada.js`, `vista-municipio.js`, `vista-guia.js`, `mapa-municipio.js` | DOM (#760): portada, pestañas y mapa del municipio (marcadores `divIcon` con forma y texto, sin popups), «?» del glosario y plegables. |
| `ficha.js`, `inicio-municipio.js`, `ficha-indicio.js` | Composition roots con `fetch`. `inicio.js` es raíz sin red (portada). |
| `estilos-capas.js` | Copia fiel de `site/estilos-capas.js`. |

`vendor/leaflet/`, `fonts/` y `css/tokens.css` son copias byte a byte de `site/` (un test las
compara). En `public/` no hay ningún `.json` ni datos.

Las capturas de la ficha (CA6) se sacan en local con Playwright, con los WMS desviados a una
imagen neutra «imagen de prueba» (ver `docs/diseno/ficha-backoffice.md`):

```bash
PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-ficha.mjs
PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-cola.mjs   # cola y decisión (#464), con la API simulada
PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-campo.mjs   # comprobación de campo (#657), encendida solo en el guion
GUIA=1 PW_DIR=<dir> node infra/revision-worker/test/capturar-municipio.mjs . <salida>   # portada, municipio, fichas (#760); GUIA=1 enciende el glosario solo en el guion
```

## Tests

Corren sin red con `node --test` (claves RSA y JWT sintéticos generados en el propio test),
lanzados desde pytest; sin `node` fallan, no se saltan:

```bash
uv run pytest tests/infra/test_revision_worker.py
uv run pytest tests/acceptance/test_historia_417.py -m acceptance
uv run pytest tests/acceptance/test_historia_394.py -m "acceptance and not fuera_de_ci"
```

Las fixtures de la ficha (`tests/fixtures/backoffice_ficha/`) las produce el código real de
`paquete-evidencia`: `uv run python -m tests.fixtures.backoffice_ficha.generar`.

## Despliegue (workflow del repo privado o el fundador en emergencia)

Lo despliega el workflow `desplegar-backoffice` del repo privado (ADR 0122); el fundador solo despliega a
mano desde su equipo en una emergencia. Ningún workflow del repo público despliega, ningún agente tiene
acceso y en los secretos de GitHub del repo público no hay token de Cloudflare. La versión de Wrangler está fijada: **`wrangler@4.169.1`**, la misma que
`infra/avisos-worker/` (#368). El paso a paso, con la prueba de `run_worker_first` sin secretos
antes de crear la aplicación de Access, las altas y las bajas, está en
[`docs/runbook-backoffice.md`](../../docs/runbook-backoffice.md).

```bash
npx wrangler@4.169.1 deploy
```

**Prohibido `wrangler tail`**: muestra las cabeceras en vivo, incluido el JWT con el correo.
