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
| `src/api.js` | API de decisiones (#463, ADR 0089): `POST /api/decisiones`, `GET /api/mis-decisiones` y `GET /api/exportar`. Solo toca `ASSETS` y `DECISIONES`, con tope de 20 operaciones por petición. |
| `src/decisiones.js` | Reglas puras: validación del cuerpo y de la nota, claves de R2 y resolución de la doble revisión. Sus constantes se comparan por test con las de Python. |

Secretos (nunca en `wrangler.toml`): `ACCESS_EQUIPO`, `ACCESS_AUD` y `REVISORAS`. Sin cualquiera
de ellos, o con uno mal formado, el Worker responde 403 a todo.

## Ficha del candidato (historia #394, ADR 0086)

Páginas estáticas en `public/`, servidas por el mismo Worker (que no cambia) detrás de Access:

| Ruta | Fichero | Qué |
|---|---|---|
| `/` | `index.html` + `js/inicio.js` | La cola de revisión (#464): candidatos por municipio en el orden de `indice.json`, con tu estado en cada uno, resumen por estado y filtro «solo pendientes». |
| `/ficha?municipio=<ine>&candidato=<candidate_id>` | `ficha.html` + `js/ficha.js` | La ficha: mapa, serie de ortofotos, parcelario de Catastro por fecha, señales, discrepancias, medición, convergencia, parcelas en la franja, prioridad, intervalo, conexiones, hojas y procedencias. |
| `/paquetes/<ine>/indice.json`, `/paquetes/<ine>/<candidate_id>.json` | **no están en el repo** | `paquete@2` de `paquete-evidencia` (ADR 0080); los junta el armado del despliegue (#436). |

| Módulo de `public/js/` | Qué hace |
|---|---|
| `config.js` | Solo datos: `MUNICIPIOS`, fondos (copia de `site/config.js`), textos, `ROTULOS_SENAL`, `CORTES_CONFIANZA`. |
| `paquete.js` | Puro: valida parámetros, paquete e índice; `HOSTS_IMAGEN` (= `img-src` de la CSP); `SECCIONES`; modelo de la ficha. |
| `cola.js`, `decision.js` | Puros (#464): estado de cada candidato para quien mira (`mis_decisiones@1` + índice) y validación de la decisión antes de enviar. |
| `vista-ficha.js`, `vista-cola.js`, `vista-decision.js` | Pintan el modelo con `createElement` y `textContent` (documento inyectado). |
| `mapa-ficha.js` | Mapa con Leaflet inyectado; tooltips como nodos y atribuciones escapadas. |
| `pagina-ficha.js`, `pagina-cola.js`, `pagina-decision.js` | Flujo de cada página y de «Tu decisión», con `pedir(ruta, init)` inyectado. |
| `ficha.js`, `inicio.js` | Composition roots: los únicos con `fetch`, `location`, `window` y `document` reales. |
| `estilos-capas.js` | Copia fiel de `site/estilos-capas.js`. |

`vendor/leaflet/`, `fonts/` y `css/tokens.css` son copias byte a byte de `site/` (un test las
compara). En `public/` no hay ningún `.json` ni datos.

Las capturas de la ficha (CA6) se sacan en local con Playwright, con los WMS desviados a una
imagen neutra «imagen de prueba» (ver `docs/diseno/ficha-backoffice.md`):

```bash
PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-ficha.mjs
PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-cola.mjs   # cola y decisión (#464), con la API simulada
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

## Despliegue (solo el fundador, a mano)

Ningún workflow despliega, ningún agente tiene acceso y en los secretos de GitHub no hay token de
Cloudflare. La versión de Wrangler está fijada: **`wrangler@4.169.1`**, la misma que
`infra/avisos-worker/` (#368). El paso a paso, con la prueba de `run_worker_first` sin secretos
antes de crear la aplicación de Access, las altas y las bajas, está en
[`docs/runbook-backoffice.md`](../../docs/runbook-backoffice.md).

```bash
npx wrangler@4.169.1 deploy
```

**Prohibido `wrangler tail`**: muestra las cabeceras en vivo, incluido el JWT con el correo.
