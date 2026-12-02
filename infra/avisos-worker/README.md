# Receptor de avisos con foto (Cloudflare Worker)

Historia #368, ADR 0077 (proveedor Cloudflare: Worker, R2 en la UE y Turnstile). Política de
privacidad y moderación: ADR 0058. Decisión de alojamiento: ADR 0064 (opción c1).

Es código JavaScript fuera de `src/parcel_intel/`: no forma parte de la arquitectura hexagonal de
Python. Son módulos ES propios, **sin dependencias npm**. Nada llama a un LLM y el Worker no
publica nada.

| Módulo | Qué hace |
|---|---|
| `src/worker.js` | Composition root: crea el verificador de Turnstile con la red real, el reloj y el azar. |
| `src/manejador.js` | `manejar(request, env, deps)`, con el orden fijo de comprobaciones (ninguna operación de R2 antes de Turnstile). |
| `src/contrato.js` | Contrato `aviso@1` (`CONTRATO`), `validarAviso`, `generarCodigo` y `CODIGO_RE`. Fuente única del contrato. |
| `src/contrato_uso.js` | Contrato `aviso_uso@1` del aviso de uso «aquí se pasaba» (`CONTRATO_USO`, `validarAvisoUso`, `LIMITE_USO_TRAMO_DIA`; historia #498, ADR 0098). Todos los campos cerrados, sin texto libre ni coordenadas. |
| `src/almacen_uso.js` | Escritura del aviso de uso bajo `pendientes/uso/<código>/` y `contacto/uso/<código>.json` (mismas reglas de ciclo de vida); código que no coincide con ningún aviso con foto. |
| `src/jpeg.js` | `inspeccionarJpeg`: lista blanca de segmentos, sin decodificar. |
| `src/turnstile.js` | Verificación en el servidor (`success`, `hostname`, `action`; sin `remoteip`). |
| `src/limite.js` | Límites diarios por IP (HMAC-SHA256 con secreto y fecha) y en total; para el aviso de uso, además uno por origen, tramo y día (`limite/<día>/uso/<huella>`). |
| `src/almacen.js` | Escritura en el bucket de pendientes; `aviso.json` el último; deshace si falla. |
| `src/respuestas.js` | Errores de lista cerrada y CORS. |
| `src/plazos.js` | Plazos del ciclo de vida y constantes de la cuenta del almacenamiento. |

## Tests

Corren sin red con `node --test`, lanzados desde pytest:

```bash
uv run pytest tests/infra/test_avisos_worker.py
uv run pytest tests/acceptance/test_historia_368.py -m acceptance
uv run pytest tests/acceptance/test_historia_498.py -m acceptance
```

Medida de CPU del peor caso (a mano, no es un test): `node infra/avisos-worker/medir-cpu.mjs`.

## Despliegue (solo el fundador, a mano)

Ningún workflow despliega y en los secretos de GitHub no hay token de Cloudflare. La versión de
Wrangler está fijada: **`wrangler@4.169.1`** (la última publicada en npm el 2026-11-29). El paso a
paso completo, con la prueba manual y cómo apagar el Worker, está en
[`docs/runbook-avisos.md`](../../docs/runbook-avisos.md).

Bucket de pendientes con jurisdicción UE (no se puede cambiar después de crearlo):

```bash
npx wrangler@4.169.1 r2 bucket create paso-comun-avisos-pendientes --jurisdiction eu
```

Reglas de ciclo de vida (se lanzan a mano; un test comprueba que los días coinciden con
`PLAZOS_DIAS` de `src/plazos.js`). La sintaxis es la de la referencia de Wrangler,
`lifecycle add <BUCKET> [NAME] [PREFIX]`:

```bash
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes pendientes-88d pendientes/ --expire-days 88 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes contacto-119d contacto/ --expire-days 119 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes limite-1d limite/ --expire-days 1 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle list paso-comun-avisos-pendientes --jurisdiction eu
```

No se usa `lifecycle set --file`: la página de Wrangler no documenta el formato del JSON.

Secretos y despliegue:

```bash
npx wrangler@4.169.1 secret put TURNSTILE_SECRETO
npx wrangler@4.169.1 secret put LIMITE_SECRETO
npx wrangler@4.169.1 deploy
```

**Prohibido `wrangler tail` en producción**: muestra las cabeceras en vivo, incluida la IP.
