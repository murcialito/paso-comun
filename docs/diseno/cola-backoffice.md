# Cola de revisión y decisión en el backoffice (historia #464, ADR 0086 y 0089)

Segunda pantalla del backoffice (#319, ADR 0078). Sustituye la lista provisional de `/` por la cola
y añade a la ficha la sección «Tu decisión». Todo en `infra/revision-worker/public/`; nada va a
`site/`. La API es la de #463 (ADR 0089); aquí solo se consume.

## Para quién y para qué

Para una revisora que decide por su cuenta, sin editar ficheros. La cola le dice por dónde empezar
(el orden de `review_queue_key`, ya calculado en `indice.json`) y en qué estado está cada tramo **para
ella**. La ficha le deja decidir con tres botones y una nota.

## La cola (`/`)

- Una sección por municipio de `MUNICIPIOS`, en el orden del índice: posición, `candidate_id`
  (enlace a la ficha), prioridad o «sin prioridad: <motivo>», confianza, longitud, condiciones y
  estado.
- El estado se dice con **texto** («Pendiente: …», «Rechazado»…); el color y el estilo del borde
  solo lo refuerzan. Siete estados: `pendiente`, `dudoso`, `aprobado`, `rechazado`, `caducada`,
  `completo` y, solo para quien puede desempatar, `en_disputa`.
- Orden de precedencia (`cola.js`, `estadoDe`): su última decisión vigente > caducada > en disputa >
  completo > pendiente.
- Arriba, un recuento por estado y la casilla «Solo pendientes», marcada por defecto (pendiente y caducada; historia #841) y recordada por navegador y tipo de lista (`pc-solo-pendientes-<tramos|indicios|franjas>`, solo el booleano), con un recuento «N pendientes de M» y un texto cuando no queda nada pendiente.
- Si la API no responde, la cola sigue saliendo (el índice es estático) con «estado no disponible»
  y un aviso: no se inventan estados.

## «Tu decisión» (ficha)

- Justo tras la cabecera, visible sin desplegar en móvil.
- Tres botones —«Aprobar como tramo a verificar», «Rechazar» y «Dudoso (lo miro después)»— y una
  nota con contador (500). Rechazar exige nota; al desempatar, también aprobar. «Dudoso» no.
- Envía `candidate_sha256` **del paquete abierto**, no el del índice de ahora: si la evidencia
  cambió, la API responde `409 huella_caducada` y la ficha dice que no se registró nada.
- Tras `201` se ve la decisión propia con su hora (UTC). Una decisión sobre una huella anterior se
  muestra como caducada y se puede volver a decidir.
- Con la revisión completa para ella, no hay formulario: solo el texto de que ya está completa.

## Revisión ciega

La interfaz solo pide `GET /api/mis-decisiones?municipio=…` y nunca `candidato=`. Solo pinta decisiones
ajenas si la API da el bloque `disputas` (a quien desempata): alias, decisión y hora de las dos
decisiones en disputa. La API de #463 no devuelve notas, así que la ficha no las muestra.

## Mensajes de error

Todos fijos, en `TEXTOS.errores`; ninguno repite la nota ni nada recibido: `huella_caducada`,
`revision_completa`, `nota_no_valida`, `conflicto`, `sin_permiso` (403), `red` y `general` (400, 404,
413, 415, 503…). El contenido de la nota (referencias de parcela, palabras vetadas) solo lo comprueba
el Worker: `decision.js` no copia esa lista para que `public/` no la contenga.

## Capturas

Las saca el fundador en local con `infra/revision-worker/test/capturar-cola.mjs` (Playwright; ver
la cabecera del script), con la API simulada y los servicios oficiales desviados a una imagen neutra
con el texto «imagen de prueba» (lección de #185). Se versionan en `capturas/cola-backoffice/`:

| Escena | Captura |
|---|---|
| Cola con los siete estados, escritorio | ![](capturas/cola-backoffice/cola-backoffice-cola-escritorio-claro.png) |
| Cola con los siete estados, móvil | ![](capturas/cola-backoffice/cola-backoffice-cola-movil-claro.png) |
| Decisión rechazada por huella caducada, escritorio | ![](capturas/cola-backoffice/cola-backoffice-huella-caducada-escritorio-claro.png) |
| Decisión rechazada por huella caducada, móvil | ![](capturas/cola-backoffice/cola-backoffice-huella-caducada-movil-claro.png) |

`errores.txt` debe quedar vacío (el `409` esperado no cuenta).
