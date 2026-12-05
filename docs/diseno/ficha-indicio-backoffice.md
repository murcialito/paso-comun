# Cola y ficha de los indicios en el backoffice (historia #567, ADR 0107)

Tercera pantalla del backoffice (#319, ADR 0078), hermana de la cola y la ficha de los candidatos
(ADR 0086 y 0089). Todo en `infra/revision-worker/public/`; nada va a `site/`. El paquete es el
`paquete_indicio@1` de #563 y la API la de #564; aquí solo se consumen.

## Para quién y para qué

Para una revisora que decide por su cuenta si un indicio publicado en el visor queda aprobado o
rechazado. Ve **lo mismo que el público** (ficha, rótulo de tramo, convergencia, estado jurídico y
«antes y ahora», con sus textos ya aprobados) y los mismos avisos, sin ver lo que han decidido las
demás.

## La cola (`/indicios`)

- Una sección por municipio de `MUNICIPIOS_INDICIOS` (los 7 del ámbito) con los tramos del índice en
  **el orden del índice** (el del fichero publicado; nunca se reordena): posición, rótulo del tramo
  (o «Sin eje sobre una vía…»), tipo, confianza, longitud (con «muy corto») y estado.
- Estados para quien mira, con texto: `pendiente`, `aprobado`, `rechazado`, `caducada`, `completo` y,
  solo a quien desempata, `en_disputa`. **No hay «dudoso»**. Precedencia como en los candidatos.
- Un municipio sin índice desplegado sale «Sin paquetes desplegados» sin romper los demás, y no se
  piden sus decisiones.
- `/` y `/indicios` se enlazan desde la barra; la cola de candidatos no cambia.

## La ficha (`/ficha-indicio?municipio=<ine>&tramo=<tramo_id>`)

Orden: aviso del paquete (literalmente el `WARNING` del visor) → cabecera → **Tu decisión** → ficha
publicada → tramo sobre la vía → mapa (tramo y entorno publicado, con «Sin datos: <motivo>» para una
capa no publicada) → convergencia → estado jurídico → «antes y ahora» (solo hosts de la CSP) →
fuentes de la evidencia.

- Los parámetros se validan antes de pedir nada; el paquete y el índice, al cargar (esquema, ids,
  lista blanca y la huella del paquete contra la del índice). Un fallo da un mensaje fijo, sin
  repetir valores.
- Solo pide `GET /api/indicios/mis-decisiones` (ciega); solo pinta decisiones ajenas la disputa a
  quien desempata.
- «Tu decisión» reutiliza `vista-decision.js`, `decision.js` y `pagina-decision.js` parametrizados
  por colección: dos botones (Aprobar, Rechazar), nota obligatoria al rechazar y al desempatar, con
  tope de 500, y los textos de error existentes. Envía `tramo_sha256` del paquete abierto.

## Textos

Los textos nuevos están en `domain/indicio_review_texts.py` (`INDICIO_REVIEW_TEXTS`) y copiados en
`TEXTOS_INDICIOS` de `config.js`; un test los compara. Sin la marca `INDICIO_REVIEW_TEXT_VALIDATION`
del fundador, `armar-backoffice --municipio-indicios` sale con 1 sin escribir nada. Los textos
exactos se presentan al fundador en un comentario de #567 antes de poner la marca.

## Capturas

Las saca el fundador en local con `infra/revision-worker/test/capturar-indicio.mjs` (Playwright; ver
la cabecera del script), con datos sintéticos, la API simulada y los servicios oficiales desviados a
una imagen neutra. Se versionan en `capturas/ficha-indicio-backoffice/`:

| Escena | Captura |
|---|---|
| Cola con todos los estados, escritorio | ![](capturas/ficha-indicio-backoffice/ficha-indicio-backoffice-cola-escritorio-claro.png) |
| Cola con todos los estados, móvil | ![](capturas/ficha-indicio-backoffice/ficha-indicio-backoffice-cola-movil-claro.png) |
| Ficha tras rechazar con la huella caducada, escritorio | ![](capturas/ficha-indicio-backoffice/ficha-indicio-backoffice-huella-caducada-escritorio-claro.png) |
| Ficha tras rechazar con la huella caducada, móvil | ![](capturas/ficha-indicio-backoffice/ficha-indicio-backoffice-huella-caducada-movil-claro.png) |
