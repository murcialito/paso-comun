# «Su historia» y la historia de la red (historia #1112, ADR 0180)

## Problema
El mapa enseñaba trazados y su estado, pero no contaba nada de ellos. Los relatos ya publicados
(`relatos.json`) no se veían.

## Principios
- Es lectura: texto grande, fuentes a mano sin tapar el relato.
- Lo documentado y la tradición no se mezclan: la tradición va aparte, rotulada y con filete lateral.
- El aviso («no deslinde») va siempre visible, sin plegar.

## Pantalla
- Ficha de la vía: un botón «Su historia» arriba lleva a la sección, que va al final (en móvil amplía
  la hoja). Así la historia no empuja el estado jurídico ni el GPX.
- Panel de la red: el mismo contenedor de la ficha (panel lateral en escritorio, hoja alta en móvil).
- Fuentes plegadas por fragmento («Fuentes (n)»); cada una con enlace, licencia en llano y fecha.
- Lo no localizado, al final y en tono secundario, con «Dónde se ha buscado (n)».

## Estados
Cargando: nada (la sección se añade al llegar el fichero). Sin relato, sin fichero o sin marca: nada,
sin mensajes.

## Capturas
`capturas/relatos-1112/` (con un `relatos.json` sintético).
