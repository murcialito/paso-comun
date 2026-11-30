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
| `src/worker.js` | Composition root: único sitio con la red real, `crypto.subtle`, el reloj y `env`. Orden fijo: configuración → JWT → `REVISORAS` → `/avisos` y `/dossier` (404) → `/api` (404 hasta #396) → solo `GET`/`HEAD` (405) → activos. Cualquier excepción, 403. |
| `src/acceso.js` | `verificarJwt`: `alg` exactamente `RS256`, `kid`, `iss`, `aud`, `exp`, `nbf` (60 s de holgura), `email` y la firma. |
| `src/claves.js` | Claves de `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs` (solo `keys`, por `kid`), en caché por isolate 1 h; un `kid` desconocido refresca como mucho una vez por minuto; plazo de 3 s. |
| `src/revisoras.js` | Lectura estricta del secreto `REVISORAS` y búsqueda por la huella del correo. |
| `src/respuestas.js` | Cabeceras comunes (`Cache-Control: private, no-store`, `X-Robots-Tag: noindex`, CSP…) y respuestas vacías. |
| `src/rutas.js` | Rutas reservadas y `/api`. |

Secretos (nunca en `wrangler.toml`): `ACCESS_EQUIPO`, `ACCESS_AUD` y `REVISORAS`. Sin cualquiera
de ellos, o con uno mal formado, el Worker responde 403 a todo.

## Tests

Corren sin red con `node --test` (claves RSA y JWT sintéticos generados en el propio test),
lanzados desde pytest; sin `node` fallan, no se saltan:

```bash
uv run pytest tests/infra/test_revision_worker.py
uv run pytest tests/acceptance/test_historia_417.py -m acceptance
```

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
