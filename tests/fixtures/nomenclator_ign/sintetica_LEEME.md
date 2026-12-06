# Fixtures sintéticas del NGBE (historia #631)

`sintetica_pagina1.json`, `sintetica_pagina2.json` y `sintetica_pagina3_vacia.json` son
**SINTÉTICAS**: no son una respuesta real del servicio. Reproducen la forma observada en #586
(REGISTRY.md): `rel=next` sin `f=json`, `numberMatched` mayor que lo devuelto, un id (9000001)
repetido entre páginas con el mismo contenido y una última página vacía a la que apunta un
`next`.

- El id `2119007` («Fuente de Arriba») es el real de `namedplace_muestra.geojson` (#586).
- Los ids `9000001` y `9000002` y sus etiquetas («Fuente del Tío Prueba», «Pozo Seco») están
  inventados; el primero lleva un nombre de persona inventado a propósito para comprobar que
  ninguna salida lo repite (CA7).
- `namedplace_muestra.*` (de #586) no se toca.
