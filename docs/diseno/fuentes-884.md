# Atribuciones plegables en móvil (historia #884)

**Problema.** Tras #856, en el modo Caminos la atribución de Leaflet junta los textos de todas las capas encendidas y en móvil ocupa cinco líneas sobre el mapa.

**Decisión.** Bajo 899 px (el corte móvil de ADR 0154; la issue decía 768) la caja de atribución sale plegada tras un botón «ⓘ Fuentes» de 44 px abajo a la derecha, sobre el dock. Un toque la despliega encima del botón (`aria-expanded`, `aria-controls`); se pliega al tocar o mover el mapa, o con Escape. En escritorio el botón no se ve y la atribución queda como antes. Los literales no cambian y el texto sigue en el DOM; la hoja abierta sigue repitiéndolos en su pie. Solo `mapa.js` usa `L` (ADR 0037).

Capturas: `docs/diseno/capturas/fuentes-884/`.
