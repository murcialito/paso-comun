# ADR 0078 — Backoffice de revisión: Worker de Cloudflare con Access, decisiones en R2 e importación a curated

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-11-29
- Historias: #391 (feature #319). Hijas: #393, #394, #396, #417 y #418 (§10).
- Relacionados: ADR 0021 (coste casi cero), 0041 (información derivada de Catastro), 0047 y 0068 (revisión y doble revisión), 0053 (dominio en OVH), 0055 y 0059 (repo privado), 0056 (asociación y fases), 0058 y 0064 (avisos), y el ADR de proveedor de #368 (receptor de avisos en Cloudflare).
- Numeración: el diseño de #391 decía «el siguiente número libre». Al crearlo, `main` llegaba al 0076 y dos PR abiertas (#375 de #368 y #382 de #290) traían cada una un 0077, así que este es el 0078. Las issues que citen «el ADR de #391» se refieren a este.

## Contexto

Hoy, para aprobar un candidato a corte se edita `curated/candidatos/<ine>/revision.json` (o `revisiones/<usuario>.json`) y se cruzan a mano el fichero interno de candidatos, el manifiesto de imágenes, la medición, la convergencia y la prioridad. Los datos internos solo están en el portátil del fundador. La feature #319 pide un backoffice web de acceso restringido, a coste cero o casi, con:
- una ficha por candidato;
- una cola ordenada por prioridad;
- decisiones con trazabilidad: quién, cuándo y sobre qué huella.

El fundador fijó la política de datos en #319, tras leer la Resolución de la DGC de 23-03-2011 y la licencia INSPIRE de 2016:
1. Lo transformado (capas propias, fichas, mediciones) lo ven todas las personas con acceso, con la cita «Dirección General del Catastro, fecha de acceso».
2. Catastro tal cual, solo por sus servicios oficiales (WMS, también con fecha), y lo mismo las ortofotos del IGN. El backoffice no aloja copias.
3. El original descargado (Shapefile, PDF escaneados) solo lo ven los socios de la Asociación Paso Común, y solo cuando la licencia sea de la asociación, con norma interna aceptada y con acceso por persona y registro.
4. Nunca entran datos de quién posee las fincas (los documentos HC, RP y FP de Catastro), ni nada interno en `site/` ni en el visor público.

Es un proveedor nuevo para esta función y puede tener coste, así que CLAUDE.md exige un ADR con estimación.

## Opciones de alojamiento y login

Cifras leídas en la página primaria el 2026-11-29 (el desarrollador de #391 volvió a leer ese día las de Supabase, los límites de Workers Free y los planes de Zero Trust, y coinciden). La historia que lo implemente las vuelve a leer y actualiza la tabla.

| Id | Opción | Coste mensual estimado | Límites del plan gratuito | Riesgo de pausa o cierre | Otros contras |
|---|---|---|---|---|---|
| A | **Worker de Cloudflare con activos estáticos + Cloudflare Access (Zero Trust Free) en `workers.dev` + R2 en la UE** | **0 €** | Zero Trust Free: «50 users», registros «Up to 24 hours» ([planes](https://www.cloudflare.com/plans/sase-zero-trust.md)). Workers Free: 100.000 peticiones al día, 10 ms de CPU por petición, 20.000 ficheros por versión y 25 MiB por fichero ([límites](https://developers.cloudflare.com/workers/platform/limits/)); «Requests to static assets are free and unlimited» ([activos](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/)). R2: 10 GB-mes, compartidos con los avisos (ADR 0064) | No se pausa por inactividad. Pasar de 100.000 peticiones al día da el error 1027; no se cobra. Riesgo de que el proveedor cambie las condiciones | El alta en Zero Trust pide datos de pago aunque no cobre ([setup](https://developers.cloudflare.com/cloudflare-one/setup/): «this step is still needed but you will not be charged»). Cloudflare presenta `workers.dev` como pensado para proyectos «personal or hobby» ([workers.dev](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/)) |
| A′ | Cloudflare Pages + Access + Pages Functions | 0 € | Pages Free: 500 compilaciones al mes, 20.000 ficheros y 25 MiB por fichero; las Functions cuentan contra la cuota de Workers ([límites de Pages](https://developers.cloudflare.com/pages/platform/limits/)) | Como A | «Enable access policy» solo protege las vistas previas ([preview deployments](https://developers.cloudflare.com/pages/configuration/preview-deployments/)); para proteger `*.pages.dev` hay que editar a mano la aplicación de Access ([known issues](https://developers.cloudflare.com/pages/platform/known-issues/)) |
| B | Supabase Free (Auth + Postgres + Storage) | 0 €; Pro «from $25/month» | 50.000 usuarios activos al mes, base de 500 MB, 1 GB de ficheros, «Limit of 2 active projects» ([precios](https://supabase.com/pricing)) | **«Free projects are paused after 1 week of inactivity»**: con revisiones esporádicas, se pausaría | Proveedor y SDK nuevos. Hay que cerrar a mano el registro abierto. Los permisos dependen de escribir bien las políticas RLS |
| C | Solo GitHub: repo privado con las revisoras como colaboradoras, revisión por PR | 0 € | Pages privado solo con Enterprise Cloud: «To publish a GitHub Pages site privately, your organization must use GitHub Enterprise Cloud» ([visibilidad de Pages](https://docs.github.com/en/enterprise-cloud@latest/pages/getting-started-with-github-pages/changing-the-visibility-of-your-github-pages-site)) | Bajo | Exige cuenta de GitHub. No hay ficha web salvo pagando Enterprise. Dar acceso al repo privado es pasar el original a terceros (ADR 0055 §8) |
| D | VPS (Hetzner) con proxy OAuth y base propia | Desde 5,49 €/mes sin IVA (≈ 6,64 € con IVA), leído en el ADR 0064 el 2026-11-29 | Sin capa gratuita | Bajo, pero depende de que alguien lo mantenga | Coste fijo sin asociación que lo pague (ADR 0056: no se recauda hasta que exista). Mantenimiento y seguridad propios |

**Recomendación: A.** Es la única opción de 0 € que no se pausa, no exige cuenta de GitHub a quien revisa y deja el login (OTP por correo) fuera de nuestro código. Usa la misma cuenta y el mismo patrón que el receptor de avisos (#368), y Access protege `workers.dev` sin sacar de OVH el DNS de `pasocomun.org` (ADR 0053).

Se descartan:
- A′: mismo coste, pero obliga al apaño de Access en `pages.dev`;
- B: se pausa y añade un segundo proveedor;
- C: no hay ficha web privada sin pagar, y rompe la licencia;
- D: coste fijo sin asociación que lo pague.

## Decisión

### 1. Alojamiento
- Un Worker `paso-comun-revision` con activos estáticos en `https://paso-comun-revision.<subdominio>.workers.dev`, con `preview_urls = false`.
- El código va en el repo público, en `infra/revision-worker/`:
  - `src/`: el Worker;
  - `public/`: la ficha y la cola, que diseña `rol:disenador`;
  - `test/`: tests con `node --test`, lanzados desde pytest;
  - sin dependencias npm.
- Nada del backoffice va a `site/`.
- Como en #368: observabilidad, registros de invocación, `logpush` y `tail_consumers` apagados, y ningún `console.`.
- Toda respuesta lleva estas cabeceras:
  - `Cache-Control: private, no-store`;
  - `X-Robots-Tag: noindex`;
  - una CSP que solo admite scripts propios e imágenes de los WMS oficiales listados en `REGISTRY.md` (IGN, IDEM, Catastro).
- Ninguna petición llama a un LLM.

### 2. Login y sesión
- Una aplicación de Cloudflare Access protege la URL `workers.dev` del Worker.
- Se entra con un **código de un solo uso por correo** (OTP). Entrar con GitHub o Google se añade solo si una persona lo pide.
- La política de Access es una lista de correos concretos: ni dominios enteros, ni «cualquier cuenta de GitHub», ni grupos externos. La sesión dura 24 h.
- **El Worker vuelve a verificar el JWT** de `Cf-Access-Jwt-Assertion` en cada petición, también en las de activos (`run_worker_first`). Comprueba:
  - la firma RS256, con las claves de `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs`;
  - `iss`, `aud` (el AUD de la aplicación) y `exp`.
- Sin un JWT válido responde 403 sin contenido ([validar el JWT](https://developers.cloudflare.com/cloudflare-one/identity/authorization-cookie/validating-json/)).
- Si cambian las condiciones de `workers.dev`, se pasa a un dominio propio. Eso exige mover la zona a Cloudflare: lo decide el fundador, con una enmienda del ADR 0053.

### 3. Datos personales de quien revisa
- **Qué se guarda**: el correo con el que entra (lo usa Access) y un **alias** que asigna el fundador. Nada más: ni nombre, ni teléfono, ni IP en nuestros datos.
- **Dónde**:
  - el correo, en la política de Access;
  - su sha256 (correo en minúsculas), en el secreto del Worker `REVISORAS` (`[{"correo_sha256": "<64 hex>", "alias": "<alias>", "roles": ["revisora"|"desempate"|"exportar"]}]`);
  - el alias, en las decisiones (R2) y, al importarlas, en `curated/`, que es público, como hoy los usuarios de GitHub;
  - los registros de acceso (correo e IP) los guarda Cloudflare, como encargado del tratamiento, hasta 24 h en el plan Free.
- **Alias**:
  - Cumple el patrón de usuario de GitHub de `domain/human_review.py`, que no cambia.
  - Si la persona quiere, es su usuario de GitHub. Si no, un seudónimo `pc-<n>` (`pc-1`, `pc-2`…) que no revela su nombre.
  - El del fundador es `murcialito`, para que case con `CANDIDATE_TIEBREAKERS` (ADR 0068).
  - Un alias nunca se reasigna a otra persona.
  - **Enmienda** el sentido de `reviewed_by` en los ADR 0047 y 0068: pasa a ser el identificador público de quien revisa, no necesariamente una cuenta de GitHub.
- **Cuánto tiempo**:
  - el correo y su huella, mientras la persona está dada de alta;
  - los registros de Cloudflare, hasta 24 h;
  - el alias en las decisiones, indefinidamente, por la misma razón de auditoría que los ficheros de `curated/` (ADR 0047).
- **Alta, una a una** (solo el fundador, desde el panel y con `wrangler secret put`):
  1. añadir el correo a la política de Access;
  2. añadir su entrada a `REVISORAS`;
  3. desplegar;
  4. si cambia el régimen, editar `curated/candidatos/revisoras.json` en una PR (ADR 0068 §6).
- **Baja**, el mismo día en que se pide o en que la persona deja de colaborar:
  1. quitar el correo de la política y su entrada de `REVISORAS`;
  2. revocar sus sesiones en Zero Trust;
  3. desplegar.
  Sus decisiones ya tomadas se conservan con el alias.
- No hay registro abierto ni formulario de alta.

### 4. Dónde se guardan las decisiones
- En un **bucket R2 privado `paso-comun-revision`, con jurisdicción `eu`**, separado de los de avisos. Solo se añade: un objeto por decisión, y nunca se sobrescribe (`put` condicionado a que el objeto no exista).
- Clave: `decisiones/<ine>/<candidate_id>/<alias>/<AAAAMMDDTHHMMSSZ>-<decision_id>.json`.
- Contenido, en formato cerrado `decision@1`:
  `{"esquema": "decision@1", "decision_id": "<16 hex aleatorios>", "municipio", "candidate_id", "candidate_sha256", "decision": "aprobado"|"rechazado"|"dudoso", "revisora": "<alias>", "decidido_en": "<ISO UTC al segundo, reloj del Worker>", "nota": "<≤ 500 caracteres, opcional salvo en rechazado y desempate>"}`.
- Nunca lleva correo, IP ni agente de usuario.
- **Antes de guardar, el Worker comprueba**:
  - que hay sesión y que la persona está en `REVISORAS` con el rol `revisora` o `desempate`;
  - que el `candidate_sha256` enviado es el del paquete desplegado; si no, responde `409 huella_caducada`;
  - que la nota no pasa del tope y no lleva nada con forma de referencia catastral ni de localizador de parcela. La importación repite la comprobación con `note_problem`.
- **Revisión ciega**: el Worker devuelve a cada persona solo sus propias decisiones. En la cola, cada una ve «pendiente», «dudoso» o su decisión, nunca la de otra.
- **«Dudoso»**: es privado de quien lo marca, no se exporta y cuenta como sin decidir.
- **Cambio de opinión**: una decisión nueva de la misma persona sobre el mismo candidato sustituye a la anterior, que se conserva en R2. Cuenta la última por `decidido_en`.
- **Coste**: unos bytes por decisión. Cientos de decisiones al año son kilobytes y unas pocas operaciones de clase A, muy lejos del millón al mes.

### 5. Cómo llegan las decisiones a `curated/` y a la publicación
- **Exportación**: la ruta `GET /api/exportar`, solo para el rol `exportar` (el fundador), devuelve un JSON `exportacion@1` con la fecha y, por candidato, la última decisión decisiva (`aprobado` o `rechazado`) de cada alias.
  - **Un candidato solo entra cuando el régimen lo permite.** Con `REVISION_DOBLE = "1"`, una variable del Worker que el fundador pone de acuerdo con `revisoras.json`: cuando tiene dos decisiones decisivas de dos personas, o una tercera de un desempatador. En transición, desde la primera decisión.
  - Así, exportar no enseña a nadie una decisión ajena antes de tiempo.
- **Importación**, con el comando local `importar-decisiones` (#418):
  1. lee el fichero descargado (`data/raw/backoffice/…`);
  2. lo valida entero en el dominio y comprueba cada huella contra el fichero interno de candidatos actual;
  3. escribe o actualiza `curated/candidatos/<ine>/revisiones/<alias>.json` de forma determinista, con el formato del ADR 0068 sin cambios.
  Después el fundador abre la PR, que pasa por la guardia de `curated/**`. Ningún agente ejecuta la importación ni marca aprobado o rechazado.
- **Notas**: **no salen a `curated/`**, que es público.
  - En `rechazado` y en un desempate, donde los ADR 0047 y 0068 exigen `review_note`, la importación escribe el texto fijo `Motivo en el registro privado del backoffice (decisión <decision_id>).`
  - La nota real se queda en R2, en la UE, y solo la ve el fundador.
  - La trazabilidad quién/cuándo/sobre qué huella sigue en git: `reviewed_by` es el alias, `reviewed_at` es `decidido_en`, y `candidate_sha256` es la huella.
- `publicar-candidatos`, `revision-candidatos` y la concordancia (#242) no cambian: leen `curated/` como hoy. `revision.json` y la edición a mano siguen valiendo.

### 6. De dónde lee el backoffice y quién lo construye (repo privado)
- **El backoffice solo lee dos cosas**: los activos de su propio despliegue (el código y los paquetes de #393) y su bucket R2. **No lee el repo privado** `paso-comun-datos`, ni `data/`, ni ningún servicio interno.
- **Lo construye y lo despliega el fundador en su portátil**:
  1. si hace falta, `datos-privados sincronizar` (ADR 0059);
  2. `paquete-evidencia` (#393);
  3. armar `data/derived/backoffice/despliegue/`;
  4. `npx wrangler@<versión exacta> deploy`.
- Ningún workflow lo despliega, y en los secretos del repo público no hay ningún token de Cloudflare.
- Más adelante podría añadirse un workflow del repo privado (de logs privados) que despliegue. Necesitaría un token de Cloudflare en ese repo y una enmienda de este ADR. No entra en la fase 1.
- Ningún agente ni workflow del repo público accede al repo privado (ADR 0055 §5), al panel de Cloudflare ni al backoffice: ningún agente tiene correo en la política de Access.
- Los agentes sí pueden escribir el código de `infra/revision-worker/`, que es público. Se prueba con fixtures sintéticas, nunca con paquetes reales.
- **Enmienda de #649 (2026-12-07, ADR 0122).** El texto de arriba se conserva como se escribió. Desde #649 el despliegue con datos lo hace el workflow `desplegar-backoffice` del repo privado `paso-comun-datos` (sondea `main` del público cada hora, tras las pruebas del Worker y con comprobación de cierre y vuelta atrás), con un token de Cloudflare solo en los secretos de ese repo; el fundador sigue pudiendo desplegar desde su equipo en una emergencia. Siguen sin existir credenciales de Cloudflare en el repo público ni un workflow del repo público que despliegue. Ver el ADR 0122 y `docs/runbook-backoffice.md`.

### 7. Política de datos aplicada
| Qué | Cómo entra en el backoffice | Quién lo ve |
|---|---|---|
| Capas propias: candidatos, señales, discrepancias, parcelas de camino dadas de baja sin sustituta, trazados históricos redibujados como vectores, fichas, mediciones, convergencia, prioridad | Paquete de #393: obra transformada, con lista blanca de claves. Lo que deriva de Catastro lleva la cita «Dirección General del Catastro, <fecha de acceso>» y no se llama «cartografía catastral» | Toda persona dada de alta |
| Catastro tal cual (actual y con fecha, #236) | Solo el WMS oficial, que el navegador de quien revisa carga desde la Sede (cláusulas 9 y 10 de la Resolución de 2011) | Toda persona dada de alta |
| Ortofotos (IGN, IDEM) | Solo los WMS oficiales, con año y atribución (ADR 0049 y 0052) | Toda persona dada de alta |
| Original descargado (Shapefile, PDF escaneados) | **Fase 2**; nunca en la fase 1 | Solo socios de la asociación, con las condiciones del §9 |
| Datos de quién posee las fincas (HC, RP, FP) y referencias catastrales | **Nunca**: ni en el paquete, ni en R2, ni en el repo privado | Nadie |

El backoffice **no sirve datos al visor público**: no tiene ninguna ruta sin Access, `site/` no lo enlaza ni le hace peticiones, y lo publicable sigue saliendo a `site/` con los comandos `publicar-*`, como hasta ahora.

### 8. Reglas de acceso (se copian a `docs/proceso.md` y `CLAUDE.md`)
- Ninguna credencial de Cloudflare en los secretos de GitHub del repo público.
- Ningún workflow despliega el backoffice ni el Worker de avisos.
- Solo el fundador despliega, da de alta y de baja, y descarga la exportación.
- Ningún agente figura en la política de Access ni tiene alias en `REVISORAS`.
- Una sesión local de Claude Code solo puede desplegar o exportar si el fundador se lo pide en esa sesión, igual que con el repo privado (enmienda del ADR 0055 §5).
- **Enmienda de #649 (2026-12-07, ADR 0122).** Las reglas de arriba se conservan como se escribieron. Con #649 las dos de despliegue se leen así: ningún workflow **del repo público** despliega el backoffice ni el Worker de avisos, y lo despliega el workflow `desplegar-backoffice` del repo privado o el fundador desde su equipo en emergencia (y una sesión local de Claude Code si él se lo pide en esa sesión). Altas, bajas, secretos del Worker y exportación de decisiones siguen siendo solo del fundador. Ningún agente figura en la política de Access ni en `REVISORAS`.

### 9. Fases
| Fase | Qué | ¿Necesita la asociación? | Acciones externas del fundador |
|---|---|---|---|
| 1 | Ficha y cola de Colmenar de Oreja (28043) con paquetes transformados y WMS oficiales; decisiones en R2; importación a `curated/` | No | En la cuenta de Cloudflare de #368: activar Zero Trust Free (elegir el nombre de equipo; pide datos de pago, pero no cobra); crear el bucket `paso-comun-revision` con jurisdicción `eu`; crear la aplicación de Access sobre el `workers.dev` del Worker, con OTP por correo; poner los secretos (`REVISORAS`, el AUD y el equipo de Access); desplegar; dar de alta a las personas una a una. Sin dominio nuevo |
| 2 | Original de Catastro para socios: bucket aparte, grupo de Access «socios», registro por persona de cada descarga (alias, fichero, fecha) | **Sí**: constituida, con la licencia descargada de nuevo con el certificado de representante de la asociación (las descargas de 2026-11-27/28 son de uso del fundador) y con la norma interna aceptada por cada socio (cláusula de #389) | Cuenta de Cloudflare a nombre de la asociación, o traspaso de la actual; nueva descarga; ADR propio con su estimación de coste |
| 3 | Moderación de avisos (#7; hoy, la herramienta local #370) y preparación del dossier (#8) dentro del backoffice | Para los avisos, sí (ADR 0058) | Las de su propio ADR |

Las rutas `/avisos/` y `/dossier/` quedan reservadas en el Worker y no se sirven en la fase 1.

**Recomendación, no hecho**: antes de dar acceso al original a la primera persona que no sea el fundador, enviar a la DGC una consulta escrita para que confirme que el acceso por persona de los socios, con norma interna, no es difundir a terceros. Es un seguro que propone #319: ni las licencias leídas lo exigen ni la DGC lo ha confirmado.

### 10. Reparto en historias (feature #319)
- **#417**, esqueleto del backoffice: el Worker con activos estáticos, la verificación del JWT de Access, las cabeceras, el `wrangler.toml` del §1, una página vacía, el runbook `docs/runbook-backoffice.md` (alta, baja, despliegue, revocar sesiones) y tests sin red.
- **#393**, paquete de evidencia: formato `paquete@1` y un `indice.json` por municipio en `data/derived/backoffice/paquetes/<ine>/`. El índice lleva el orden de la cola de #215: `score` desc, `confidence` desc, `candidate_id` asc.
- **#394**, ficha (`rol:disenador`): en `infra/revision-worker/public/`, **no en `site/`**.
- **#396**, cola y decisiones: la API del Worker (`POST /api/decisiones`, `GET /api/mis-decisiones`, `GET /api/exportar`) según el §4 y el §5, y la interfaz de la cola.
- **#418**: `importar-decisiones`, con el dominio, los ports y los adapters del §5.
- Las fases 2 y 3 no se abren hasta que exista la asociación.

## Decisiones a revisar con el fundador

No bloquean; cambiarlas solo exige tocar este ADR y las hijas.
- Las notas no se publican. La alternativa sería añadir a la nota privada una nota pública aparte, filtrada.
- Seudónimos `pc-<n>` por defecto para quien no quiera su usuario de GitHub en `curated/`.
- Al principio, el único método de entrada es el OTP por correo.
- Sesión de 24 h.
- La exportación solo incluye un candidato cuando se cumple el régimen, también si el fundador es una de las revisoras.

## No verificado

- ~~Si el plan Zero Trust Free admite OTP~~. **Comprobado el 2026-12-02** (runbook §10): sí, aunque en las organizaciones nuevas hay que añadirlo a mano.
- La retención exacta de los registros de Access en Free: la página de planes da «Up to 24 hours» para los registros en general.
- Si Cloudflare ofrece en autoservicio el acuerdo de encargado del tratamiento (DPA), como en #368.
- ~~Si, con la versión de Wrangler fijada, `run_worker_first` aplica la verificación a todos los activos~~: comprobado en el código por #417, y **comprobado en real el 2026-12-02** con Wrangler 4.169.1 (runbook §3 y §10): `/`, `/index.html` y `/robots.txt` dan `403` sin secretos.
- **Enmienda del 2026-12-02 al §2 (alojamiento y login).** Un dominio `workers.dev` no se puede elegir como dominio de una aplicación *self-hosted* del panel, porque el desplegable solo lista las zonas de la cuenta. La aplicación de Access se crea desde el Worker (*Access → Protect this Worker behind Access*, con *All traffic*) y se ajusta después en Zero Trust: correos concretos, OTP y 24 h. La verificación del JWT del Worker no cambia: la cabecera `Cf-Access-Jwt-Assertion` llega igual, y su `aud` es el de esa aplicación (runbook §4).

## Notas de implementación de #417 (esqueleto)

- **Versión de Wrangler**: `4.169.1` (la `latest` de npm el 2026-11-29), fijada en `infra/revision-worker/README.md` y en `docs/runbook-backoffice.md`; es la misma que la de `infra/avisos-worker/` (#368 ya estaba en `main` al implementar #417, y su `compatibility_date` `2026-11-01` también se reutiliza). Su lanzador `tests/infra/nodo_worker.py` tiene el directorio fijo, así que #417 trae `tests/infra/nodo_revision.py`; unificarlos es una limpieza posterior.
- **`run_worker_first`**: forma booleana `true` (todas las rutas). La forma de lista exige Wrangler ≥ 4.20.0; la booleana es anterior y `4.169.1` admite las dos. En el código, un test comprueba que sin JWT ninguna ruta llega a `ASSETS`. La prueba real (desplegar sin secretos y ver 403 en `/`, `/index.html` y `/robots.txt` antes de crear la aplicación de Access) es del fundador y consta en el runbook con fecha.
- **JWT**: solo la cabecera `Cf-Access-Jwt-Assertion` (no la cookie). `alg` exactamente `RS256`; `iss` = `https://<equipo>.cloudflareaccess.com`; `aud` cadena o lista que contiene el AUD; `exp` estricto; `nbf` con 60 s de holgura; `email` obligatorio, salvo un *service token* de solo exportar (enmienda de #710, ADR 0127: sin `email`, `type` `app`, `sub` vacío y `common_name` = Client ID, que debe ser igual a `SERVICIO_EXPORTAR`); hasta 8192 caracteres.
- **Claves**: de `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs`, solo `keys` y por `kid` (nunca `public_cert`). Caché en memoria por isolate de 1 h; un `kid` desconocido refresca como mucho una vez por minuto; plazo de 3 s. Sin claves y sin caché vigente, 403. `ACCESS_EQUIPO` debe casar `^[a-z0-9-]{1,63}$`.
- **`REVISORAS`**: lista JSON no vacía de objetos con exactamente `correo_sha256` (64 hex minúsculas del sha256 de `correo.toLowerCase()` en UTF-8), `alias` (el patrón de `GITHUB_USER_RE`) y `roles` (no vacía, sin repetidos, de `revisora`, `desempate`, `exportar`); sin huellas ni alias repetidos. Cualquier desviación, o el secreto ausente, cierra el acceso a todo el mundo.
- **CSP**: `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' https://www.ign.es https://idem.comunidad.madrid https://ovc.catastro.meh.es; connect-src 'self'; font-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`. Además `X-Content-Type-Options: nosniff` y `Referrer-Policy: no-referrer`. Un host nuevo lo añade la historia que lo necesite, con su entrada en `REGISTRY.md`.
- **Orden de cada petición**: configuración → JWT → `REVISORAS` → rutas reservadas `/avisos` y `/dossier` (404) → `/api` (404 hasta #396) → solo `GET`/`HEAD` (405) → activos (un 4xx de los activos sale como 404 vacío). Cualquier excepción, 403.

## Notas de implementación de #436 (armar el despliegue con datos)

- **Comando**: `armar-backoffice --municipio <INE>` (repetible, obligatorio) copia byte a byte `wrangler.toml`, `package.json`, `src/` y `public/` de `infra/revision-worker/` (no `test/` ni `README.md`) y añade `public/paquetes/<ine>/` (índice y paquetes de `paquete-evidencia`) en `data/derived/backoffice/despliegue/`. Se arma en `.despliegue-preparacion/` junto a la salida y se sustituye el directorio entero; un fallo deja el anterior intacto.
- **Validación previa**: `package_document_problems` a cada paquete (`paquete@2`) y al índice, el tope de `PACKAGE_MAX_BYTES` y la función pura `index_package_problems` (cada `fichero` existe, no sobra ninguno, `candidate_id`, `municipio` y `candidate_sha256` casan). Los mensajes nombran fichero y ruta de clave, nunca el valor.
- **Negativas**: `--salida` bajo `site/` o dentro de `infra/`, o `public/paquetes` ya presente en los activos de origen, salen con 1 sin leer paquetes. Límites de Workers Free (20.000 ficheros, 25 MiB por fichero) comprobados sobre el árbol preparado antes de sustituir.
- **Ruta de la ficha**: `/paquetes/<ine>/indice.json` y `/paquetes/<ine>/<candidate_id>.json`, la que lee #394.

- **Enmienda del 2026-12-08 al §10 (service token, #710).** Se admite un service token de Access, solo para `GET` de las tres rutas `…/exportar`, con un rol `exportar` sintético y sin `REVISORAS`. Detalle en el ADR 0127 y en el runbook §4, §5 y §9.

## Consecuencias

- El fundador sigue siendo la única persona que despliega y da altas. Si deja de poder hacerlo, el backoffice se queda congelado, pero lo publicado no cambia.
- Coste: 0 €, dentro de las capas gratuitas que comparte con los avisos. La herramienta de avisos (#370) suma los buckets y avisa al llegar al 80 % de R2.
- Los ficheros de `curated/candidatos/*/revisiones/` pueden llevar seudónimos, además de usuarios de GitHub.
- Si Cloudflare cambia sus condiciones, los paquetes y las decisiones se pueden llevar a otro proveedor: son JSON y objetos de una API compatible con S3. Lo que habría que rehacer es el login.
