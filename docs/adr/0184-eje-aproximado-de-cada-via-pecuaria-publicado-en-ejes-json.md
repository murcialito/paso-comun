# ADR 0184 — Eje aproximado de cada vía pecuaria publicado en `ejes.json`

- Estado: aceptado
- Fecha: 2026-12-31
- Historia: #1148 (épica #1136; la consumen #1150 y #1151). Enmienda los ADR 0083 (`vias.json`), 0091 (§1 y §10: el eje deja de ser solo interno), 0159 (§7: de dónde sale `longitud_eje_m`) y 0160 (§12: `ejes_secundarios` y huecos de las partes).
- Número: 0184. El 0183 lo tomó #1134 (PR #1152), como avisa la issue (lección de #458).

## Contexto

El eje de cada vía (`eje_franja_voronoi@2`, ADR 0091 y 0160) solo se calculaba en `tramos-indicio`, para vías con indicios, y solo salía del ordenador la longitud (`longitud_eje_m` en 62 de 104 vías). Recorre necesita decir en qué km estás, dónde empieza y acaba la vía y con qué vías se cruza, y para eso necesita la geometría del eje de todas las vías, tengan o no indicios. El fundador decidió publicarla (2026-12-31). La fuente es la IDEM (CC BY 4.0), cuyas franjas ya se publican enteras; no hay fuente ni red nuevas. El eje es una construcción del proyecto: no es un deslinde, ni el trazado legal, ni hay hitos, y su principio y final son los del elemento cartográfico.

## Decisión

1. **Cálculo en la publicación.** `publicar-vias` calcula el eje de cada vía no anejo desde el elemento completo de la IDEM de la caché, con `element_axis` (`application/route_axes.py`), la misma función que usa `tramos-indicio`. `longitud_eje_m` y `ejes_secundarios` de `vias.json` salen de ese cálculo; el fichero interno de `tramos-indicio`, si existe, solo se compara (a 0,01 m) y una diferencia es error (`RouteAxisMismatchError`: sale con 1 y no escribe nada). Sin eje: `anejo`, `tipo_desconocido`, `bucle`, `sin_geometria`, `esqueleto_no_disponible`, contados en el resumen y en la procedencia.
2. **Huecos con posición.** `StripAxis` y `SecondaryAxis` ganan `gap_intervals_m`: los huecos de encadenado como intervalos de km sobre la línea final (los dos extremos del hueco proyectados, a 0,01 m). La línea, la longitud, la numeración y `AXIS_METHOD` no cambian; tampoco los ficheros internos ni los ids de tramo (oráculo de `tests/fixtures/tramos_indicio/con_ejes_secundarios_main.json`). Los huecos de una parte separada encadenada, que antes se perdían, se conservan.
3. **Fichero.** `site/datos/ejes.json` (`ejes@1`, `eje_publicado@1`), un solo fichero para el ámbito, fuera de `indice.json`, con su `.procedencia.json`. Una feature `LineString` por eje (principal `n = 0`, ramales y partes con el `n` de `vias.json`) con `via`, `n`, `tipo`, `sale_de`, `km_empalme_m`, `longitud_eje_m`, `km` (por vértice) y `huecos`. Lista blanca de claves en todos los niveles, sin fecha de generación, determinista.
4. **Simplificado y km.** Douglas-Peucker a 5 m (`PUBLISHED_AXIS_SIMPLIFY_M`) en EPSG:25830 sobre el eje de 0,5 m; los km de cada vértice conservado se miden sobre el eje de 0,5 m (1 decimal), así que el último km es la longitud y el km interpolado casa con el de los tramos. Publicado en EPSG:4326 con 6 decimales. km 0 al oeste (ADR 0091 §4); en un ramal, en el empalme (ADR 0160).
5. **Aviso y procedencia.** El fichero y su procedencia llevan un aviso fijo (`PUBLISHED_AXIS_NOTICE`) con marca de validación (`PUBLISHED_AXIS_TEXT_VALIDATION`, huella SHA-256 del texto): eje aproximado del proyecto sobre cartografía informativa, sin valor de deslinde ni de trazado legal, sin hitos, y principio y final del elemento cartográfico. La procedencia da fuente, URL, capa, fechas de descarga por municipio, licencia, método y transformación.
6. **No se dibuja.** El eje no se pinta en el mapa (evitar que se lea como deslinde); el visor lo pedirá solo al elegir una vía en Recorre (#1150). Esta historia no toca `site/*.js`.
7. **Peso.** Tope de 300 KB sin comprimir (`AXES_MAX_BYTES`) en el sink y en un test. Medido con la caché real del ámbito (2026-12-31): 106 686 bytes, 33 497 con gzip, 110 líneas en 80 vías. Al ampliar el ámbito (#961), si se acerca al tope, se reparte por municipio o por vía en un ADR nuevo.
8. **Coherencia.** `tests/site/ejes.py` exige que `longitud_eje_m` no nula equivalga a tener eje principal en `ejes.json`, que longitudes y ejes secundarios coincidan, que los km crezcan y acaben en la longitud y que los huecos caigan dentro de su línea.

## Consecuencias

- Recorre puede dar km, extremos y, más adelante, cruces sin cálculos geométricos pesados en el navegador ni fuentes nuevas.
- `publicar-vias` tarda más (Voronoi de unas 80 vías: unos 220 s de CPU en el portátil, 7 min con `nice -n 19`) y depende de GEOS: sus bytes pueden variar entre sistemas, así que se ejecuta en el mismo equipo que `tramos-indicio` y la comprobación de §1 lo vigila. Nada regenera `ejes.json` en CI. Los tests usan un esqueleto doble (`tests/route_axis_support.py`, puesto por `tests/conftest.py` en `route_axis_skeleton`).
- Un cambio de los umbrales del eje cambia a la vez el eje publicado, las longitudes de `vias.json` y los ids de tramo: sigue siendo un cambio de método con su ADR.
- `pasada-publicacion`, la republicación tras decisiones y la huella de las entradas no cambian: el eje no depende de la revisión.
- `/vias/` se regenera en la misma PR cuando cambia `vias.json` (ADR 0182).

## Alternativas descartadas

- **Un fichero por vía o por municipio**: más peticiones y 80 procedencias para unos 100 KB; queda para cuando el ámbito crezca.
- **Geometría dentro de `vias.json`**: lo carga el visor al arrancar; rompería el «bajo demanda».
- **Seguir leyendo la longitud del fichero interno**: deja sin eje a las vías sin indicios, que es justo lo que Recorre necesita.
- **Publicar la línea de 0,5 m**: unos 205 KB sin aportar nada a un km orientativo redondeado a 0,1 km.
- **km medido en el navegador sobre la línea simplificada**: descuadra la longitud y el km de los tramos.
- **Huecos como `MultiLineString`**: rompe la continuidad del km, que cuenta los huecos (ADR 0091).

## Enmienda (2026-12-31, historia #1156)

- `publicar-vias` ya no escribe `ejes.json` antes que `vias.json`: los dos sinks exponen `prepare` (port `StagedPublication`) y el caso de uso prepara los cuatro ficheros antes de colocar ninguno.
- El visor no dice «sin marcas» de una vía con menos de una cuarta parte de su eje dentro del ámbito analizado (medido sobre el eje con `fuera_ambito_km_m`, lo mismo que pinta la cinta; no `parte_en_ambito`, que es por superficie): Recorre y la ficha llevan un aviso con el porcentaje (`RECORRE_POCO_ANALIZADA`, marca renovada por la sesión de desarrollo por encargo del fundador).
- `vias.json` gana `fuera_ambito_km_m` en cada vía (eje principal) y en cada eje secundario: los km (en m, 1 decimal) del eje publicado fuera de la unión de los términos del ámbito (`domain/axis_scope.py`; cruces de cada segmento con los bordes y punto medio de cada trozo; se absorben trozos de menos de 50 m). La cinta de Recorre pinta esos km vacíos, con la clave «Fuera de la zona analizada», y el gris solo dice «sin marcas» de lo mirado. Con tramos por comprobar en la vía (y en la ficha), el aviso termina en «Lo que no hemos mirado no dice cómo está el camino».

## Enmienda (2027-01-01, historia #1151)

- §3: `ejes.json` lleva también `contactos`, los contactos entre vías pecuarias con eje ([ADR 0185](0185-contactos-entre-vias-pecuarias-en-ejes-json.md) §4); la lista blanca de claves se amplía con `contactos` en la raíz y en la procedencia. Las `features` no cambian.
- §6: el visor usa el eje para el km, los extremos y situar los contactos (con su km sobre el eje de la vía elegida); sigue sin dibujarlo.
