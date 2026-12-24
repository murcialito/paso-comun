# ADR 0122 — Despliegue automático del backoffice desde el repo privado: sondeo de main, preparación sin credenciales y despliegue con vuelta atrás

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-06
- Historias: #649 (hijas A #651, B #652 y C #653). Este ADR es «el ADR de #649».
- Enmienda: ADR 0078 §6 y §8; ADR 0055 §4 y §5 (solo para el sincronizador en el workflow del propio repo privado)
- Relacionados: ADR 0021 (coste casi cero), 0059 (sincronización), 0080 (paquete de evidencia), 0107 (paquetes de indicios), 0109 (bloqueos de IPs de Cloudflare)

## Contexto

Desplegar el backoffice con datos (runbook §11) son hoy cuatro órdenes locales del fundador: `paquete-evidencia`, `paquete-indicios`, `armar-backoffice` y `npx wrangler@4.169.1 deploy`. Cada cambio de lo publicado cambia la huella de los indicios y obliga a redesplegar. El 2026-12-06 el fundador decidió automatizarlo: «yo no estoy aquí para hacer acciones manuales que se puedan automatizar». Hay tres restricciones:

- los logs y las PR del repo público son públicos, y sus agentes no pueden tocar ni el repo privado ni credenciales de Cloudflare (ADR 0055 §5, ADR 0078 §8);
- Catastro rechaza las IP de Actions;
- el coste debe ser cero.

## Opciones

| Opción | Pro | Contra |
|---|---|---|
| 1. Comando local que genera, arma y despliega | Pieza simple | Sigue habiendo que lanzarlo |
| 2. Tarea programada en el portátil | Credenciales locales | Depende de que el portátil esté encendido |
| **3. Workflow del repo privado** (elegida) | Sin pasos manuales salvo la cadena de Catastro; logs privados; encaja con ADR 0055 §5 («procesado interno … en workflows del propio repo privado») | Un token de Cloudflare en los secretos del privado; minutos de Actions de un repo privado |

La opción 1 no se adopta tal cual: la pieza reutilizable es `preparar-despliegue-backoffice`, que **no despliega**. El despliegue va en shell, en un job aparte, para que el token de Cloudflare nunca conviva con código del repo público que fusionan los agentes. La opción 2 se descarta porque depende de que el portátil esté encendido.

## Decisión

### 1. Disparo sin que el público llame al privado

El workflow `desplegar-backoffice.yml` vive en `murcialito/paso-comun-datos`. Su plantilla, sin secretos, estará en `docs/plantillas/paso-comun-datos/` del público (hija C). Se dispara:

- cada hora (`17 * * * *`), sondeando con `git ls-remote` la rama `main` del público, que es de lectura pública;
- con cada `push` del catálogo `catalogo/backoffice_paquetes.json`;
- a mano (`workflow_dispatch`, con `forzar`).

El repo público no conoce ninguna credencial del privado ni lo llama.

### 2. Reparto local / CI

- **Local**, porque pide Catastro: la cadena de candidatos hasta `paquete-evidencia`, y `datos-privados subir-paquetes` (hija B), que sube los paquetes como `.tar.gz` reproducible a una release del privado y añade su entrada al catálogo `backoffice_paquetes`. Esto enmienda el ADR 0055 §4: es la segunda excepción a «de lo derivado interno no se copia nada».
- **CI del privado, job `preparar`, sin secretos de Cloudflare**: tests del Worker; `datos-privados sincronizar --fuente backoffice_paquetes`; y `preparar-despliegue-backoffice` (historia #651), que genera los paquetes de indicios desde `site/datos/` del commit sondeado, arma con la misma pieza que `armar-backoffice` sin cambiar sus validaciones y calcula la huella `huella_despliegue@1`. Si la huella es la del último despliegue, no se despliega.
  - La guarda de `datos-privados sincronizar` se niega con `CI` o `GITHUB_ACTIONS` definidas, **salvo** si `GITHUB_REPOSITORY` es exactamente `murcialito/paso-comun-datos`. Es defensa en profundidad: en las Actions del público no hay ninguna credencial que llegue al privado (ADR 0055 §5), así que aunque alguien fijara esa variable, `gh` daría «sin acceso». `importar-decisiones` e `importar-decisiones-indicios` no cambian y siguen cerradas con `CI`.
  - `preparar-despliegue-backoffice` no despliega, no llama a Wrangler ni a Cloudflare y solo imprime recuentos (nunca `candidate_id`, nombres de fichero ni valores): sale con 0, 1 (uso), 3 (generación), 4 (armado) o 5 (estado). No lleva guarda de entorno.
- **CI del privado, job `desplegar`, el único con `CLOUDFLARE_API_TOKEN`**: no ejecuta código Python del público. Baja el directorio armado como artefacto, rechaza un `wrangler.toml` con `[build]` o `command`, anota la versión activa, despliega con `npx --yes wrangler@4.169.1` con la salida a un fichero que no se imprime, y comprueba que la URL sin sesión da el login de Access (302/303 a `*.cloudflareaccess.com`) o 401/403. Si no, vuelve a la versión anterior con `wrangler rollback`.
- **Registro**: el estado (`estado_backoffice@1`: commit, huella, versión y municipios) y la clave del último intento se guardan en `estado/` del privado. El comando solo lo lee.

- **Enmienda de #832 (2026-12-17, ADR 0146).** Segundo workflow del privado que ejecuta código de `main` del público: `republicar-decisiones` (plantilla en `docs/plantillas/paso-comun-datos/`). La parte de publicación (`publicar-candidatos` y `publicar-discrepancias`) que era local pasa a CI del privado, con las entradas de publicación subidas desde local; Catastro sigue siendo solo local.
- **Enmienda de #942 (2026-12-24, ADR 0164).** El armado (`preparar-despliegue-backoffice`, `armar-backoffice`) lee también `curated/` (solo lectura, `--curated`, por defecto `curated`; la plantilla no cambia porque corre desde la raíz del público) y escribe `public/traslados/<colección>/<ine>.json` en el directorio armado. Un traslado mal formado o incoherente con el índice desplegado es un fallo de la fase `armado` (salida 4, `FALLO armado: <N> problemas en traslados de <ine>`). La huella del despliegue cubre el fichero.

### 3. Fallos y avisos

Todo fallo antes del despliegue deja intacta la versión activa (Cloudflare no cambia nada si `deploy` falla). Un fallo después del despliegue vuelve a la anterior. El aviso es una issue del repo privado con texto fijo por fase (`pruebas`, `sincronizacion`, `generacion`, `armado`, `estado`, `comprobacion_previa`, `despliegue`, `cierre`, `cierre_sin_vuelta_atras`), sin salida de ningún comando ni datos internos. Se cierra sola en el siguiente despliegue correcto. La misma clave no se reintenta en el sondeo.

### 4. Credenciales y rotación

- Un token de API de Cloudflare con el permiso «Edit Cloudflare Workers», limitado a la cuenta ([guía de Cloudflare](https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/), leída el 2026-12-06), y el id de cuenta, como **secretos del repo privado** (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`). La URL del Worker, como variable `BACKOFFICE_URL`.
- El token caduca al año (fecha de caducidad al crearlo) y se rota creando uno nuevo, sustituyendo el secreto y revocando el viejo. Se rota al momento ante cualquier sospecha.
- Los secretos del Worker (`ACCESS_*`, `REVISORAS`) no cambian: siguen subiéndose a mano con `wrangler secret put`, y `deploy` los conserva.
- En el repo público no hay ninguna credencial de Cloudflare ni del privado, y un test lo comprueba sobre `.github/` (hija C).

### 5. Reglas (sustituyen a las del ADR 0078 §8 sobre despliegue)

- Ninguna credencial de Cloudflare en los secretos de GitHub del repo público; ningún workflow del repo público despliega el backoffice ni el Worker de avisos.
- El backoffice lo despliega el workflow `desplegar-backoffice` del repo privado, o el fundador desde su equipo en emergencia (y una sesión local de Claude Code si él se lo pide en esa sesión).
- Altas, bajas, secretos del Worker, exportación e importación de decisiones siguen siendo solo del fundador (ADR 0078 §3, §5).
- Ningún agente figura en la política de Access ni tiene alias en `REVISORAS`.
- Ningún agente del repo público tiene acceso al repo privado (ADR 0055 §5, sin cambios).

Esta historia (#651) no cambia ninguna de las reglas escritas en `CLAUDE.md`, `docs/proceso.md`, el runbook ni el ADR 0078: lo hace la hija C. El ADR 0078 conserva su texto y gana, con la hija C, una nota de enmienda.

### 6. Coste

0 €. GitHub Free incluye 12 USD de cómputo al mes en repos privados ([facturación de Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions), leído el 2026-12-06), unos 2.000 min de Linux. Estimación: sondeo ≤ 720 min al mes, más unas 60 preparaciones y despliegues de unos 6 min (≈ 360 min). Total ≈ 6,5 USD, dentro de lo incluido. El presupuesto de Actions se deja a 0 USD para que se pare en vez de cobrar. Cloudflare Workers Free no cobra por desplegar.

## Consecuencias

- El fundador solo ejecuta en local la cadena de Catastro y `datos-privados subir-paquetes`. Lo publicado llega al backoffice en una hora como mucho.
- Los cambios de código del Worker fusionados en `main` también se despliegan solos, tras sus tests y con la comprobación de cierre. Antes era igual, pero con el fundador como único disparador.
- Los paquetes de candidatos reflejan lo publicado en el momento en que se generaron. Para actualizarlos, hay que regenerar y subir. La huella de cada candidato sigue siendo la de su paquete, así que una decisión sobre un paquete viejo no se cuela (`409 huella_caducada`, ADR 0078 §4).
- Las decisiones tomadas sobre una huella anterior caducan al redesplegar, como en un despliegue manual.
- Si se pierde el token o el privado, el backoffice se queda en la última versión y lo publicado no cambia.

## Decisiones a revisar con el fundador (no bloquean)

Decididas por el fundador el 2026-12-07, en chat en la sesión local:

- Que los cambios de código del Worker también se desplieguen solos: **sí**, tras sus tests y con la comprobación de cierre y la vuelta atrás. Se descarta redesplegar en automático solo cuando cambian los paquetes.
- La cadencia del sondeo: **cada hora** (`17 * * * *`), como se propuso.

## No verificado

- Si GitHub redondea al minuto cada job en repos privados (la página de facturación no lo dice).
- ~~La forma del JSON de `wrangler deployments status --json`~~: comprobada el 2026-12-08 con 4.169.1 (`versions[].version_id`, solo en stdout; el aviso de `npx` va por stderr y no debe mezclarse). La línea con el id de versión de `wrangler deploy` en 4.169.1 también quedó comprobada en la pasada real del 2026-12-08: la plantilla la lee y la registra en el privado. Si no se puede leer la versión activa, el job no despliega.
- ~~Si `wrangler rollback` en 4.169.1 pide confirmación con `--message`~~: comprobado el 2026-12-08, no la pide; la vuelta atrás automática dejó activa la versión anterior. Además, la comprobación previa exige `BACKOFFICE_URL` antes de desplegar: esa pasada desplegó sin la variable y volvió atrás porque la comprobación de cierre no tenía URL.
