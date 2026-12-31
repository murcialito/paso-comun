# ADR 0091 — Tramos de indicio sobre el eje de la vía: eje por esqueleto del elemento completo de la IDEM, km e id de tramo

- Estado: aceptado
- Fecha: 2026-12-01 (diseño del arquitecto); 2026-12-01 (Bloque 0 y desarrollo)
- Historias: #458 (feature #400, épica #335); consumidores #459 y #460

## Contexto

Un indicio de discrepancia sobre una vía pecuaria se publica hoy como las líneas de `image_axis(zona)` (#414, ADR 0084 §2): N trozos sin orden ni km, y en las franjas cada tramo sale dos veces, una por borde, porque el pseudo-eje (ADR 0025) desplaza cada lado de la franja hacia dentro una semianchura media y los dos lados no coinciden. `70c67d8a76453f80` (Vereda de la Mesa, Colmenar) son 27 trozos. Para seguir un indicio sobre el terreno y enlazarlo hace falta un eje de la vía con km y tramos continuos.

La IDEM no publica eje: sus elementos son polígonos (REGISTRY.md, hallazgo 3), a veces de varias partes (`2804303`, dos). `vias.json` (#404, ADR 0083) no tiene geometría. El dominio no puede usar librerías de geometría.

## Decisión

1. **Fuente del eje: el elemento completo de la IDEM.** `ClippedLivestockTrail.source.geometry` de la caché cruda de #36 (el WFS devuelve el elemento entero; ADR 0083). No se unen piezas recortadas. El km es de la vía, no del ámbito: añadir un municipio no lo mueve.
2. **Eje de una parte: camino del esqueleto de Voronoi podado.** El adapter (`ShapelyStripSkeleton`, tras `StripSkeletonPort`) da las aristas de Voronoi del contorno densificado cada 2 m que quedan dentro de la parte, redondeadas a 0,01 m. El dominio (`domain/strip_axis.py`) descarta las componentes conexas más cortas que el umbral de espolón (max(2 × anchura media de la parte, 10 m)); con más de una útil, `ramificado`; con un ciclo, `bucle`. Luego poda por rondas las ramas terminales más cortas que ese umbral. **Precisión del desarrollo**: si en una unión todas sus ramas terminales son cortas, se conserva la más larga (empate: la de hoja de menor clave) solo cuando quitarlas todas dejaría la unión como extremo (le queda como mucho una arista que no es rama terminal); si le quedan dos o más, la unión está en mitad del camino y se quitan todas. Sin esa precisión, un espolón corto en una unión intermedia (entre otras uniones, así que era su única rama terminal) se conservaba siempre, dejaba un nodo de grado 3 y daba `ramificado` en vías sin ramas reales. Si tras podar queda un nodo de grado ≥ 3, `ramificado`. El camino se simplifica con Douglas-Peucker a 0,5 m. Método `eje_franja_voronoi@1`.
3. **Varias partes**: las astillas (anchura media < 1,0 m, ADR 0083) se descartan; el resto se encadena por sus extremos (Kruskal por distancia, cada extremo una vez, sin ciclos); un hueco > 250 m da `partes_no_encadenables`. El hueco es un segmento recto y cuenta en el km.
4. **Sentido**: km 0 en el extremo de menor X de la cadena; si |ΔX| < 1 m, el de menor Y.
5. **Tramos**: cada trozo (`indicio_pieces`) se trocea en piezas de 1 m; una pieza aporta el intervalo de km de la proyección de sus extremos si los dos están a ≤ max(1,0 × anchura media del elemento, 10 m) del eje y el salto es ≤ 5 m. Los intervalos del indicio se unen y se funden con huecos ≤ 25 m. Tramo < 50 m = `muy_corto` (se cuenta y se conserva). Los dos bordes y el anillo del pseudo-eje caen sobre el mismo intervalo y se unifican solos.
6. **Id de tramo**: `ti-` + 16 primeros hexadecimales del sha256 de `tramos_indicio@1|<record_id>|<route_id>|<km_inicio>|<km_fin>`, con los km redondeados a metros enteros con `floor(x + 0,5)`. Estable mientras no cambien la zona (el `record_id`), la geometría del elemento de la IDEM ni las constantes; cualquiera de esos cambios cambia el id. Nunca casa con un `record_id`, un `candidate_id` ni un `vp-…`. Dos tramos del mismo indicio con el mismo id son un `ValueError` (fallo del municipio), nunca un id repetido.
7. **Tabla de trazabilidad**: cada (`record_id`, k) aparece una vez, con el tramo donde más longitud proyecta (empate: menor km) y los demás que toca; o sin tramo con motivo cerrado (`indicio_sin_eje`, `fuera_del_eje`, `salto_de_proyeccion`, `sin_longitud_sobre_eje`).
8. **Sin eje no se fuerza**: motivos cerrados `sin_eje_via_no_pecuaria`, `sin_eje_anejo`, `sin_eje_tipo_desconocido`, `sin_eje_sin_geometria`, `sin_eje_no_ordenable` (detalle `ramificado`, `bucle`, `partes_no_encadenables`, `esqueleto_no_disponible`) y `sin_tramos_sobre_eje`; el indicio conserva sus trozos.
9. **Municipios**: un tramo cae siempre en el municipio de su informe (las zonas están recortadas por municipio); `municipios_via` son los de la vía sin astillas (`build_routes`, ADR 0083). Una vía con indicios en dos municipios da tramos separados, uno por municipio, que pueden ser contiguos en km.
10. **Comando `tramos-indicio`**, siempre sin red (caché cruda con `offline=True`, como `publicar-vias`); salida `data/derived/tramos_indicio/interno/<ine>.json`, JSON determinista sin fecha (como ADR 0084 §7), con la geometría de cada tramo (trozo del eje, de la IDEM). El escritor comprueba una lista blanca de claves y que ningún texto tiene forma de referencia catastral antes de escribir. Uso interno: cuelga del informe interno y lleva `record_id`. No toca `discrepancias` ni `site/`. Un municipio sin indicios sobre vías pecuarias no lee la caché de vías.

### Umbrales de producto, a revisar con el fundador

Valores iniciales NO validados (el fichero los declara en `umbrales`): `AXIS_DENSIFY_STEP_M = 2`, `AXIS_SPUR_FACTOR = 2`, `AXIS_SPUR_MIN_M = 10`, `AXIS_SIMPLIFY_M = 0,5`, `AXIS_PART_MAX_GAP_M = 250`, `STRETCH_MAX_OFFSET_FACTOR = 1`, `STRETCH_MAX_OFFSET_MIN_M = 10`, `STRETCH_MAX_JUMP_M = 5`, `STRETCH_MERGE_GAP_M = 25`, `STRETCH_MIN_LENGTH_M = 50`. Cambiar cualquiera sube la versión del método que corresponda.

## Medición

### Bloque 0 (fixtures reales de la IDEM, código de producción)

Los 67 elementos de las 7 respuestas grabadas (`tests/fixtures/livestock_trails/wfs_getfeature_bbox_municipio_<ine>.xml`) con `ShapelyStripSkeleton` + `strip_axis`; lo fija el test de CA9. `NM_LONG` es el **perímetro** del polígono, así que en una franja alargada la razón `longitud_eje_m / NM_LONG` normal es ≈ 0,5 (el eje mide la mitad del perímetro); los anejos (descansaderos, abrevaderos) son anchos y dan razones menores, sin efecto porque nunca reciben eje (`sin_eje_anejo`).

Recuento: **59 con eje, 8 sin eje** (5 `ramificado`, 3 `partes_no_encadenables`; ningún `bucle` ni `esqueleto_no_disponible`). De los 51 elementos de papel `via`, 43 con eje y 8 sin eje (16 %, por debajo del 25 % que obligaba a parar y consultar). La pasada de los 67 tarda unos 24 s en el runner de Actions.

**Vereda de la Mesa (`2804303`)**: dos partes, las dos útiles (ninguna astilla), **encadenadas con un hueco de 139,5 m**; eje de 9.682,9 m, km 0 al oeste.

| CD_VP | Tipo | Papel | Partes | Eje | Detalle | Eje (m) | NM_LONG (m) | Razón | Usadas / descartadas | Huecos (m) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2801301 | Cordel | via | 1 | sí | — | 7008,5 | 14083,7 | 0,498 | 1 / 0 | — |
| 2801302 | Colada | via | 1 | sí | — | 1184,8 | 2388,0 | 0,496 | 1 / 0 | — |
| 2801303 | Colada | via | 2 | sí | — | 2022,9 | 4015,6 | 0,504 | 2 / 0 | 85,9 |
| 2801304 | Colada | via | 1 | sí | — | 254,4 | 534,5 | 0,476 | 1 / 0 | — |
| 2801305 | Colada | via | 2 | no | ramificado | — | 55322,0 | — | — | — |
| 2801306 | Vereda | via | 2 | sí | — | 5052,3 | 10096,3 | 0,500 | 2 / 0 | 27,7 |
| 2801307 | Vereda | via | 1 | sí | — | 3038,3 | 6101,7 | 0,498 | 1 / 0 | — |
| 2801308 | Vereda | via | 2 | sí | — | 5433,2 | 10732,5 | 0,506 | 2 / 0 | 101,7 |
| 2801309 | Vereda | via | 3 | no | partes_no_encadenables | — | 17066,5 | — | — | — |
| 280130A | Descansadero-Abrevadero | anejo | 1 | sí | — | 183,7 | 436,1 | 0,421 | 1 / 0 | — |
| 280130B | Descansadero | anejo | 1 | sí | — | 44,8 | 115,1 | 0,389 | 1 / 0 | — |
| 280130C | Descansadero-Abrevadero | anejo | 1 | sí | — | 665,6 | 1395,2 | 0,477 | 1 / 0 | — |
| 280130D | Abrevadero | anejo | 1 | sí | — | 37,1 | 180,6 | 0,206 | 1 / 0 | — |
| 280130E | Descansadero | anejo | 1 | sí | — | 477,5 | 1045,0 | 0,457 | 1 / 0 | — |
| 280130F | Abrevadero-Descansadero | anejo | 1 | sí | — | 114,4 | 280,3 | 0,408 | 1 / 0 | — |
| 2801310 | Vereda | via | 1 | sí | — | 3455,3 | 6989,3 | 0,494 | 1 / 0 | — |
| 2801311 | Colada | via | 1 | sí | — | 1789,9 | 3603,7 | 0,497 | 1 / 0 | — |
| 2801312 | Colada | via | 1 | sí | — | 3087,2 | 6215,7 | 0,497 | 1 / 0 | — |
| 2801313 | Colada | via | 1 | sí | — | 2335,6 | 4691,0 | 0,498 | 1 / 0 | — |
| 2804005 | Vereda | via | 1 | sí | — | 1951,7 | 3917,2 | 0,498 | 1 / 0 | — |
| 2804009 | Vereda | via | 1 | sí | — | 1877,7 | 3784,6 | 0,496 | 1 / 0 | — |
| 2804301 | Vereda | via | 1 | no | ramificado | — | 10492,0 | — | — | — |
| 2804302 | Vereda | via | 1 | sí | — | 17207,6 | 34515,2 | 0,499 | 1 / 0 | — |
| 2804303 | Vereda | via | 2 | sí | — | 9682,9 | 19171,7 | 0,505 | 2 / 0 | 139,5 |
| 2804304 | Cañada | via | 1 | sí | — | 4920,6 | 9949,6 | 0,495 | 1 / 0 | — |
| 2804305 | Cañada | via | 1 | sí | — | 1850,5 | 3877,0 | 0,477 | 1 / 0 | — |
| 2804306 | Cañada | via | 1 | sí | — | 2477,7 | 5034,8 | 0,492 | 1 / 0 | — |
| 2804307 | Cañada | via | 1 | sí | — | 2373,5 | 4839,0 | 0,490 | 1 / 0 | — |
| 2804308 | Colada | via | 1 | sí | — | 616,0 | 1302,5 | 0,473 | 1 / 0 | — |
| 2804309 | Colada | via | 1 | sí | — | 2100,8 | 4245,4 | 0,495 | 1 / 0 | — |
| 280430A | Descansadero | anejo | 1 | sí | — | 144,1 | 313,3 | 0,460 | 1 / 0 | — |
| 280430B | Abrevadero | anejo | 1 | sí | — | 257,2 | 558,3 | 0,461 | 1 / 0 | — |
| 280430C | Abrevadero | anejo | 1 | sí | — | 88,9 | 201,6 | 0,441 | 1 / 0 | — |
| 280430D | Descansadero-Abrevadero | anejo | 1 | sí | — | 329,9 | 803,1 | 0,411 | 1 / 0 | — |
| 280430E | Abrevadero | anejo | 1 | sí | — | 73,3 | 184,1 | 0,398 | 1 / 0 | — |
| 2804310 | Cañada | via | 1 | sí | — | 3899,3 | 7883,4 | 0,495 | 1 / 0 | — |
| 2805201,1 | Cañada | via | 1 | sí | — | 3350,9 | 6743,8 | 0,497 | 1 / 0 | — |
| 2805201,2 | Cañada | via | 1 | sí | — | 4093,2 | 8277,4 | 0,495 | 1 / 0 | — |
| 2805202 | Cordel | via | 1 | sí | — | 7186,5 | 14432,8 | 0,498 | 1 / 0 | — |
| 2805203,1 | Vereda | via | 1 | sí | — | 6002,5 | 12016,5 | 0,500 | 1 / 0 | — |
| 2805203,2 | Vereda | via | 1 | sí | — | 2413,2 | 4845,9 | 0,498 | 1 / 0 | — |
| 2805204 | Vereda | via | 2 | no | ramificado | — | 13773,4 | — | — | — |
| 2805205 | Vereda | via | 3 | no | partes_no_encadenables | — | 15979,3 | — | — | — |
| 2805206 | Vereda | via | 2 | sí | — | 4147,1 | 7945,3 | 0,522 | 2 / 0 | 214,2 |
| 2805207 | Vereda | via | 1 | sí | — | 4174,7 | 8389,0 | 0,498 | 1 / 0 | — |
| 2805208 | Vereda | via | 1 | sí | — | 1071,3 | 2167,1 | 0,494 | 1 / 0 | — |
| 2805209 | Colada | via | 1 | sí | — | 1501,8 | 3015,8 | 0,498 | 1 / 0 | — |
| 280520A | Abrevadero-Descansadero | anejo | 1 | sí | — | 439,1 | 945,7 | 0,464 | 1 / 0 | — |
| 280520B | Abrevadero-Descansadero | anejo | 1 | sí | — | 153,6 | 619,8 | 0,248 | 1 / 0 | — |
| 280520C | Abrevadero-Descansadero | anejo | 1 | sí | — | 179,7 | 434,0 | 0,414 | 1 / 0 | — |
| 280520D | Abrevadero-Descansadero | anejo | 1 | sí | — | 325,8 | 723,6 | 0,450 | 1 / 0 | — |
| 2805210 | Colada | via | 1 | sí | — | 926,3 | 1872,5 | 0,495 | 1 / 0 | — |
| 2806002 | Vereda | via | 1 | sí | — | 4550,4 | 9139,7 | 0,498 | 1 / 0 | — |
| 2809109 | Colada | via | 1 | sí | — | 6520,9 | 13072,7 | 0,499 | 1 / 0 | — |
| 2811010 | Vereda | via | 1 | sí | — | 928,4 | 1882,6 | 0,493 | 1 / 0 | — |
| 2813201 | Cordel | via | 1 | sí | — | 3267,5 | 6584,4 | 0,496 | 1 / 0 | — |
| 2813203 | Colada-Abrevadero | (fuera de la tabla) | 1 | sí | — | 436,1 | 896,8 | 0,486 | 1 / 0 | — |
| 2814601 | Vereda | via | 1 | sí | — | 9121,0 | 18290,8 | 0,499 | 1 / 0 | — |
| 2814701 | Cordel | via | 1 | sí | — | 5804,7 | 11661,7 | 0,498 | 1 / 0 | — |
| 281470B | Cordel | via | 2 | no | partes_no_encadenables | — | 4603,4 | — | — | — |
| 2817001 | Vereda | via | 1 | sí | — | 842,7 | 1707,1 | 0,494 | 1 / 0 | — |
| 2817002 | Vereda | via | 1 | sí | — | 152,2 | 323,4 | 0,471 | 1 / 0 | — |
| 2817301 | Cordel | via | 1 | no | ramificado | — | 15221,5 | — | — | — |
| 2818001 | Vereda | via | 1 | sí | — | 4760,8 | 9590,3 | 0,496 | 1 / 0 | — |
| 2818002 | Vereda | via | 1 | sí | — | 4161,2 | 8345,7 | 0,499 | 1 / 0 | — |
| 2818003,1 | Vereda | via | 1 | sí | — | 1835,3 | 3718,6 | 0,494 | 1 / 0 | — |
| 2818003,2 | Vereda | via | 1 | no | ramificado | — | 8154,7 | — | — | — |

Lectura: las vías con eje dan razones entre 0,47 y 0,52, coherentes con un eje que recorre la franja de punta a punta (ni acortado en las tapas ni alargado por zigzag). `2813203` (`Colada-Abrevadero`) no está en `LIVESTOCK_TRAIL_TYPE_ROLE`: tiene eje calculable, pero un indicio sobre ella sale `sin_eje_tipo_desconocido`.

### Pasada real (local, CA6)

Ejecutada en local por Claude Code a petición del fundador el 2026-12-01, con la caché cruda y `discrepancias --ambito` regenerado ese día: `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_458.py -k ca6 -s`.

| Municipio | Indicios | Con eje | Sin eje (motivo) | Tramos | `muy_corto` | Trozos (sin tramo) | <25 | 25-50 | 50-100 | 100-250 | 250-500 | 500-1000 | ≥1000 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 28043 | 32 | 21 | 11 (anejo 5, no ordenable 4, vía no pecuaria 2) | 121 | 44 | 377 (125: sin eje 124, sin longitud 1) | 29 | 15 | 26 | 23 | 9 | 12 | 7 |
| 28013 | 27 | 13 | 14 (anejo 7, no ordenable 3, vía no pecuaria 4) | 49 | 17 | 215 (115: sin eje 112, sin longitud 3) | 10 | 7 | 10 | 9 | 6 | 5 | 2 |
| 28052 | 17 | 10 | 7 (anejo 4, no ordenable 2, tipo desconocido 1) | 56 | 33 | 158 (68: sin eje 67, sin longitud 1) | 26 | 7 | 8 | 7 | 1 | 3 | 4 |
| 28170 | 2 | 1 | 1 (no ordenable 1) | 1 | 0 | 12 (11: sin eje 11) | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| 28180 | 5 | 3 | 2 (no ordenable 1, vía no pecuaria 1) | 8 | 2 | 40 (20: sin eje 20) | 1 | 1 | 0 | 4 | 0 | 2 | 0 |
| 28019 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 28157 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

**`70c67d8a76453f80` (Vereda de la Mesa, `vp-2804303`): 27 trozos → 16 tramos**, ordenados del km 0 al 9,67, con eje y sin motivo. Siete son `muy_corto` (de 0 a 46 m). Entre tramos consecutivos quedan huecos reales de 27 a 2.501 m (mediana de unos 200 m); solo dos están por debajo de 100 m (27 y 56 m).

**Umbrales.** Se mantienen `STRETCH_MERGE_GAP_M = 25` y `STRETCH_MIN_LENGTH_M = 50`. Para bajar la Mesa a unos 9 tramos habría que fundir huecos de cientos de metros, y eso dibujaría como continuo un indicio que no lo es. El fundador decidió el 2026-12-01 aceptar los 16 tramos: el CA6 pasa a exigir menos tramos que trozos (antes, como mucho un tercio, cifra que salía del escenario sintético).

## Alternativas descartadas

- Unir las piezas recortadas de cada municipio y calcular el eje de la unión: el dominio no tiene unión de polígonos y el km dependería del ámbito (un municipio nuevo movería km e ids).
- Eje por pares de puntos opuestos del contorno (involución del anillo): frágil en ensanches y sin una forma limpia de detectar ramas.
- Usar el pseudo-eje de ADR 0025 como eje: no es una línea central; da los dos bordes.
- Medir el km sobre el municipio: el km de una vía dejaría de ser comparable entre municipios.
- Una dependencia nueva de «centerline»: innecesaria con `shapely.voronoi_polygons`; requeriría ADR de dependencia.
- Encadenar trozos por extremos (como ADR 0084 §4): el anillo del pseudo-eje no cierra (lección de #414); unir intervalos de km no tiene ese problema.

## Consecuencias

- #459 publica los tramos tal cual (geometría, km e id) y la tabla da los ids anteriores; #460 los pinta.
- Los km pueden empezar fuera del ámbito y ser grandes; el rótulo de #459 debe decir que son de la vía según la IDEM, no un deslinde.
- Sesgos: el eje del Voronoi se queda a media anchura de las tapas y la poda puede quitar un ramal corto real; la anchura media de una franja irregular hace el umbral de distancia aproximado. Los 8 elementos sin eje (ramificados o con partes a más de 250 m) conservan sus trozos.
- Reproducible byte a byte con la misma versión de shapely/GEOS (`uv.lock`).
- Ninguna dependencia ni fuente nueva.
- Coherencia del consumidor (#459): como ADR 0084 §8, quien cruce este fichero con el informe interno recalcula `indicio_pieces` y exige, por indicio publicable, el mismo `record_id` y el mismo número de trozos; si no, el fichero está caducado y se regenera con `tramos-indicio`.

## Enmienda 2026-12-09 (historia #729)

- §7: la tabla trozo → tramo lleva además, por trozo, `intervalos_km`: los intervalos `[inicio, fin]` de km del eje (0,01 m, ordenados, sin solapes) que resultan de unir los de sus piezas válidas con huecos de hasta 25 m; `[]` si el trozo lleva motivo. Así #416 puede restar de un tramo los km de un trozo retirado sin releer el eje. El método pasa a `tramos_indicio@2`.
- §6: la clave del hash del id sigue siendo `tramos_indicio@1|…` (constante `STRETCH_ID_KEY`), de modo que los ids `ti-` no cambian con el método.

## Enmienda 2026-12-12 (historia #793, hija de #791): tramos fuera del municipio

Contexto. El tramo es un trozo del eje del elemento completo de la IDEM y puede salir del municipio del informe. En el piloto había tramos publicados con el 0 % de su longitud dentro de su municipio.

Decisión.
1. Cada tramo mide `parte_en_municipio` (`IndicioStretch.share_in_municipality`): longitud del tramo dentro del límite del IGN del municipio del informe / longitud del tramo. Es exacta (el eje se corta en sus cruces con el límite y cada subsegmento se clasifica por su punto medio; `line_share_inside`, en el dominio) y se guarda con 3 decimales.
2. Un tramo con parte 0 (a 3 decimales) no se escribe; sus trozos llevan el motivo `tramo_fuera_del_municipio`. Un indicio que se queda sin tramos es `sin_tramos_en_municipio` (distinto de `sin_tramos_sobre_eje`, que sigue publicándose como sin eje) y no se publica: `publicar-discrepancias` lo cuenta (`fuera_del_municipio` en el bloque `tramos` del `.procedencia.json`, sin ids).
3. Un tramo parcialmente dentro se publica entero, con su id y sus km: no se recorta.
4. Método `tramos_indicio@3`; la clave del id sigue siendo `tramos_indicio@1`. Un fichero @2 lo rechaza `publicar-discrepancias` con `STRETCH_FILE_METHOD`.
5. El fundador aceptó (2026-12-12) que esto retire automáticamente también indicios dudosos de piezas legítimas, con su motivo en el informe de diferencias; prevalece sobre «los dudosos no se eliminan automáticamente» del CA5 de #791 para ese caso.

Alternativas descartadas.
- Recortar el tramo al límite: la línea del IGN y la de la IDEM no coinciden, y el eje de una vía que va por la linde la cruza una y otra vez; recortar trocearía tramos legítimos y cambiaría sus ids públicos (llevan los km). Además exigiría un port de geoprocesamiento de líneas.
- Un umbral de parte mínima distinto de 0: sin datos para fijarlo; queda para cuando haya casos.

Consecuencias. Algunos tramos dibujados siguen cruzando un poco el límite. Las revisiones sobre un indicio que deja de publicarse salen huérfanas `indicio_retirado` (mecanismo existente). Un indicio retirado así no cuenta como retirado por #416.

## Enmienda 2026-12-21 (historia #843): ver ADR 0149

## Enmienda (historia #1148, 2026-12-31)

El eje de cada vía se publica en `site/datos/ejes.json` y `publicar-vias` lo calcula desde la caché de la IDEM con el mismo cálculo que `tramos-indicio`, cuyo fichero interno pasa a ser solo una comprobación: ver el [ADR 0184](0184-eje-aproximado-de-cada-via-pecuaria-publicado-en-ejes-json.md).
