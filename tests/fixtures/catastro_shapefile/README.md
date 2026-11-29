# FIXTURE SINTÉTICA — descarga Shapefile de Catastro (historia #299)

Ningún fichero de esta carpeta viene de una descarga real (ADR 0033). No se versiona ningún
binario: `generar.py` (solo stdlib) escribe en `tmp_path`, durante los tests, los `.shp`, `.shx`,
`.dbf`, `.prj`, `.cpg` y ZIP con fecha fija (2026-08-01 12:00 UTC).

Contenido:

- `99_RA_01082026_SHP/99001` (provincia 99, municipio 001, rústica; `.prj` ETRS89 / UTM 30N en
  WKT de ESRI): `PARCELA` con 3 parcelas normales, 4 de serie 9000 (una con hueco, una multiparte de
  dos exteriores, una de baja y una de expediente abierto) y una `09000` `TIPO X`; todas rectángulos
  de lados enteros. Además de los campos del modelo v2.0, `PARCELA` trae los campos señuelo `TITULAR`
  y `NIF` con valores centinela, que el lector nunca debe leer ni imprimir. `MAPA` (`TIPO R`),
  `ELEMLIN`, `ELEMTEX` (con `.cpg` `1252`) y, solo de cabecera, `MASA`, `SUBPARCE` y `EJES`.
- `99_UA_01082026_SHP/99001` (urbana, `MAPA.TIPO U`): `PARCELA` con 2 parcelas `TIPO U`.
- `28_RA_01082026_SHP/28043`: `PARCELA` construida desde la tabla sintética de
  `tests/fixtures/generate_caminos.py` (polígonos 991 y 992, reservados por el ADR 0033) para
  comparar con la caché sintética de #37.

Tres disposiciones: `plana` (capas sueltas en la carpeta del municipio), `por_capa` (una
subcarpeta por capa) y `zip` (todo en un ZIP de petición con los ZIP de tipo y de municipio
anidados).
