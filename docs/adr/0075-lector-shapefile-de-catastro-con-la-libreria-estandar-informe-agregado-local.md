# ADR 0075 — Lector del Shapefile de Catastro con la librería estándar e informe agregado local

- Estado: aceptada
- Fecha: 2026-11-29
- Historia: #299 (feature #298)

Número del ADR: el diseño de #299 pedía «el siguiente número libre al abrir la PR». Se propuso como
0072 y se renumeró a 0073, pero los dos chocaban. Segunda renumeración, a 0075, comprobada el
2026-11-29 con `git ls-tree origin/main docs/adr/` y `gh pr list --state open --json number,files`:
en `main` están el 0071 (historia #241, PR #360 ya fusionada) y el 0072 (historia #354); de las PR
abiertas, #365 (historia #283) propone el 0073 y #375 (historia #368) también el 0073, que tendrá
que moverse y previsiblemente cogerá el 0074; #376 y #377 no traen ADR. El 0075 queda libre sin
pisar a ninguna (lecciones de #212 y `LESSONS.md` sobre numeración).

## Contexto

La Sede del Catastro distribuye la cartografía vectorial por provincia en Shapefile («sin historia»,
rústica y urbana, una carpeta por municipio, actualizada en febrero y agosto). Trae el término entero
de una vez y capas que INSPIRE no da (`ELEMLIN`, `ELEMTEX`, `EJES`, `FECHAALTA`/`FECHABAJA`). La #37
obtiene las parcelas de camino por teselas de 900 m del WFS INSPIRE, que rechaza a los runners.

La descarga exige Cl@ve, está bajo la licencia de descarga de la DGC (2011), lleva referencias
catastrales y no puede ir a git ni leerla un agente. Antes de diseñar un adaptador de producción hay
que saber qué trae de verdad. El modelo de datos v2.0 (2014) dice que `SUBPARCE` ya no trae la clase de
cultivo y que las parcelas `09000` son un artificio que debe ignorarse.

No hay lector de Shapefile en las dependencias. `pyshp` 3.x cambió de política de tipos tres veces
(tipado en 3.0.0, `py.typed` borrado en 3.0.2, stubs en 3.0.3 y vacíos en 3.0.4).

## Decisión

1. **Comando local de informe, no adaptador de producción.** `catastro-shapefile-informe` lee la
   descarga y escribe por stdout un informe agregado. No escribe ficheros ni entra en ninguna capa.
2. **Lector con la librería estándar** (`struct`, `zipfile`) en `adapters/catastro/shapefile/`: tipos
   de forma nulo, línea y polígono (Z/M ignorados), dBase III, `.prj` por texto y `pyproj` para el
   EPSG. Sin `pyshp` ni GDAL. Ningún adapter importa de otro; si el lector de SIGPAC (#239) y este
   convergen, se extraen con su propio ADR.
3. **Lista blanca por tabla.** Del `.dbf` solo se decodifican los campos de la lista de cada tabla
   (`REFCAT` solo para casar con INSPIRE, nunca sale). Los campos fuera del modelo se cuentan y no se
   nombran. Los mensajes de error no llevan valores de registros.
4. **El informe no puede contener identificadores por construcción**: sus entidades solo tienen
   recuentos, superficies, longitudes, códigos `TTGGSS` y hasta 20 rótulos que empiezan por un
   prefijo de camino o paraje y no llevan dígitos.
5. **No se supone la estructura**: la entrada es una carpeta o un ZIP (anidados incluidos); el
   municipio sale de `DELEGACIO`+`MUNICIPIO` o, si no, de la ruta; la codificación, del `.cpg`, del
   byte de idioma o se declara asumida. Todo se informa.
6. **Comparación con #37 de la serie 9000, no de caminos**: vigentes, `TIPO R`, número > 9000, casadas
   por referencia de 14, diferencia simétrica > 1 m². Solo sin red, con la caché y la rejilla de #37,
   solo si `PARCELA` está en EPSG:25830 y la caché está completa; si no, «no comparable» con motivo.
   Las parcelas 9000 de INSPIRE se cuentan aparte.
7. **Port nuevo `PolygonDifferencePort`** (shapely), como `PolygonClippingPort`.

## Notas de la implementación

- El CRS de `PARCELA` y de `ELEMLIN` viaja como `LayerCrs(name, epsg, metric)` en los registros y en
  el informe del municipio (el diseño solo nombraba `parcels_epsg`, que queda como propiedad). Hace
  falta para el §4 del diseño: con un CRS que no es proyectado en metros, las superficies y
  longitudes salen «no calculada: CRS …» en vez de un número.
- `ShapefileLayerSummary.records` es `int | None`: una capa sin `.dbf` se lista con «sin .dbf» y es un
  problema del inventario, en vez de inventar un recuento.
- Un rótulo con bytes que no se pudieron decodificar (carácter de reemplazo) tampoco se imprime.
- La sección de `REGISTRY.md` va al final del fichero, no antes de «Resumen de fuentes no
  verificadas»: las guardas de otras historias leen por rango hasta ese resumen (lecciones de #216 y
  #287).
- El manual de descarga v1.2 no habla de volúmenes partidos; el comando los trata como problema por
  si aparecen.

## Consecuencias

- El fundador puede verificar la fuente en local y pegar el resultado sin publicar nada protegido.
  Con él se decide si hace falta la historia 2 (adaptador de producción, con su ADR).
- Sin dependencia nueva ni coste. El lector cubre solo lo que el informe necesita; un adaptador de
  producción tendrá que ampliar tipos de forma y campos con sus propios tests.
- El Shapefile no puede sustituir por sí solo el filtro `VT` de #37: la clase de subparcela está en el
  formato CAT, que no se descarga.
- Dos lectores de Shapefile en el repo (SIGPAC y Catastro) hasta que se unifiquen.
- Los rótulos de ejemplo son texto real de Catastro; el comando avisa de revisarlos antes de pegarlos
  en una issue pública.
