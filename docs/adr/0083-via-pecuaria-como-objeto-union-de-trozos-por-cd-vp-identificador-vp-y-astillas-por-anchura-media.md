# ADR 0083 — Vía pecuaria como objeto: unión de trozos por CD_VP, identificador `vp-` y astillas por anchura media

- Estado: aceptado
- Fecha: 2026-11-29 (diseño del arquitecto); 2026-11-30 (Bloque 0 y desarrollo)
- Historias: #404 (feature #392, épica #335)

El diseño lo proponía como «siguiente libre». En `main` el último es el 0078 y las PR abiertas
traen hasta el 0082 (#431); por eso es el 0083 («el ADR de #404»).

## Contexto

El visor está organizado por municipio y las vías pecuarias se publican recortadas por término
(#36, #83, #84): `site/datos/vias_pecuarias/<ine>.geojson`, con el `CD_VP` como `id` de cada
feature. La épica #335 pide que la vía sea el objeto principal: una ficha con los municipios que
recorre y su longitud (#392, #405). Hacía falta decidir si los trozos se unen por nombre o por
código, y con qué identificador.

## Medición (2026-11-29; Bloque 0, 2026-11-30)

El arquitecto midió con `jq` sobre los 6 ficheros publicados con datos (EPSG:4326, a metros con
`cos(40,1°)`, aproximado). En el **Bloque 0** se recalculó pasando las fixtures reales de #36
(`tests/municipal_layer_fixtures.py::prepare_cache`) por el código de producción (adapter de la
IDEM, recorte de `ShapelyPolygonClipper`, `mean_width_m` de este ADR, en EPSG:25830). Todos los
recuentos y la lista de astillas coinciden; las áreas varían algo (el arquitecto midió en
EPSG:4326). Lo mismo dio la caché real descargada el 2026-11-30 con `vias-pecuarias-municipios`.

- 79 piezas, 67 códigos. 11 `CD_VP` tienen piezas en más de un municipio. Cada uno es un único
  elemento de la capa regional de la IDEM recortado por la linde del IGN; nombre, tipo, `NM_LONG`
  y `NM_AREA` coinciden en todas sus piezas.
- 14 piezas son astillas de la diferencia entre la linde del IGN y la de la IDEM (anchura media
  2·A/P ≤ 0,22 m). La pieza real más estrecha mide 3,15 m (`281470B` en 28013). Por eso solo 6
  de los 11 códigos recorren de verdad más de un municipio: 2801301, 2801308, 2801309,
  2805203,1, 2805203,2 y 2805204. En 2804302, 280430C, 281470B, 2817001 y 2817002 la pieza de más
  es una astilla.
- 8 vías solo tienen astillas: 2804005, 2806002, 2809109, 2811010 (la única pieza de
  Valdelaguna), 2813201, 2814601, 2814701 y 2817301.

### Códigos con piezas en más de un municipio (Bloque 0)

| CD_VP | Nombre | Piezas (municipio: m² · anchura media m) | Recorre (sin astillas) |
| --- | --- | --- | --- |
| 2801301 | Cordel de Titulcia o de la Senda Galiana | 28013: 271 210 · 38,73 — 28043: 2 569 · 22,75 | 28013, 28043 |
| 2801308 | Vereda de Colmenar | 28013: 98 746 · 18,76 (3 partes) — 28043: 8 021 · 14,89 | 28013, 28043 |
| 2801309 | Vereda del Vadillo de los Pastores… | 28013: 158 442 · 18,57 — 28043: 2 712 · 5,06 | 28013, 28043 |
| 2805203,1 | Vereda de la Blanca. Tramo 1º | 28013: 182 · 5,40 — 28052: 39 952 · 6,68 | 28013, 28052 |
| 2805203,2 | Vereda de la Blanca. Tramo 2º | 28013: 251 · 6,68 — 28052: 49 788 · 20,71 — 28170: **0,34 · 0,02** | 28013, 28052 |
| 2805204 | Vereda de la Carcabilla y Mojón Alto | 28052: 120 183 · 19,52 (4 partes) — 28170: 22 741 · 15,52 (4 partes) | 28052, 28170 |
| 2804302 | Vereda de la Camera | 28013: **259 · 0,22 (6 partes)** — 28043: 387 977 · 22,49 | 28043 |
| 280430C | Abrevadero del Soto del Parral | 28013: **0,3 · 0,01** — 28043: 1 541 · 15,29 | 28043 |
| 281470B | Cordel de los Manchegos | 28013: 1 051 · 3,15 — 28052: **0,6 · 0,09** | 28013 |
| 2817001 | Vereda del Raso | 28043: **0,7 · 0,02** — 28170: 16 761 · 19,64 | 28170 |
| 2817002 | Vereda del Rosario | 28052: **0,2 · 0,01** — 28170: 2 711 · 16,77 | 28170 |

Con un umbral de **área** no se separan: `2804302`@28013 (259 m²) es astilla y `2805203,1`@28013
(182 m²) no.

### Comparación de criterios

| Criterio | Une (entre municipios) | Falsos positivos | Se pierde |
| --- | --- | --- | --- |
| `CD_VP` exacto | 11 grupos, los 11 de la tabla | 0. Cada grupo es un único elemento de la IDEM y sus piezas se tocan en la linde | Continuaciones con código distinto (abajo) |
| Nombre normalizado exacto | Los mismos 11, porque mismo código implica mismo nombre | 1: «Cordel de la Galiana» (2813201 y 2814701, en 28052), dos elementos distintos de dos clasificaciones de fuera del ámbito (Bloque 0: es el único grupo de `same_name_groups`) | Lo mismo |
| Ambos (código y nombre) | Los mismos 11 | 0 | Lo mismo; el nombre no añade nada |
| Nombre aproximado (sin tramo o por topónimo) | Además: tramos 1.º y 2.º de Blanca, Senda Galiana y Asperillas; «Vereda del Rosario» ⊂ «Vereda del Rosario, Rostro de Valquegigoso y Valladares»; «Senda Galiana» en 2801301 y 2805201 | 2801301 y 2805201 no se tocan (más de 5 m). Los tramos 1.º y 2.º son vías con anchura distinta (unos 6,7 m frente a unos 20,7 m) | — |

### Contactos en la linde con código distinto (medición del arquitecto; no se funden)

Pares de piezas sin astillas a ≤ 5 m. No se recalcularon en el Bloque 0: el dominio no tiene
distancia entre polígonos y no la necesita para la decisión.

| Par | Distancia mínima | Lectura |
| --- | --- | --- |
| 2805206 «Vereda del Rosario, Rostro de Valquegigoso y Valladares» (28052) – 2817002 «Vereda del Rosario» (28170) | 0 m | Probable continuación con otra clasificación municipal |
| 2804310 «Cañada de Raso Carrera Bayona» (28043) – 2817001 «Vereda del Raso» (28170) | 0,11 m | Probable continuación |
| 2805203,2 Blanca T2 (28052) – 2817001 Raso (28170) | 0 m | Cruce o continuación, sin determinar |
| 2801308 Vereda de Colmenar (28013) – 2804302 Camera (28043) | 0 m (1 vértice) | Cruce junto a la linde |
| 281470B Manchegos (28013) – 2805203,1 Blanca T1 (28052) | 0 m (1 vértice) | Cruce |
| 2805203,1 – 2805203,2 (28013 y 28052) | 4,5 m | Tramos de la misma vía |

## Decisión

1. Una vía es un elemento de la IDEM: se une por `CD_VP` exacto, con su sufijo de tramo. El
   nombre nunca une; se usa solo para informar de los grupos con el mismo nombre y distinto
   código (`normalize_trail_name` de #283), que no se funden.
2. Identificador: `vp-<CD_VP>`, con la coma del tramo cambiada por guion. Casa con
   `^vp-[0-9]{5}[0-9A-Z]{2}(-[1-9][0-9]*)?$` y nunca con un id de tramo (16 hexadecimales) ni de
   feature. Método `via_por_cd_vp@1`.
3. Un trozo es astilla si su anchura media (2 × área / perímetro, EPSG:25830, sumando todas sus
   partes) es menor que 1,0 m (estricto). Las astillas siguen en `trozos` con `astilla: true`,
   pero no cuentan en `municipios`. Una vía solo con astillas tiene `municipios: []`.
4. La longitud es `NM_LONG` de la IDEM para el elemento completo (`longitud_idem_m`), y
   `parte_en_ambito` = min(1, Σ `parte_del_tramo`). No se calcula una longitud propia del recorte.
5. Entrada: la caché cruda de #36, siempre sin red (`offline=True`, fijo; el comando no tiene
   `--sin-red`) y siempre los 7 municipios (no hay `--municipio`: una unión parcial daría vías a
   medias). Antes de escribir se comprueba que cada (municipio, id, nombre, tipo) coincide con lo
   publicado en `site/datos/vias_pecuarias/`. Salida: `site/datos/vias.json` con su
   `.procedencia.json`, fuera del índice (como `cobertura.geojson`). Todo o nada, byte a byte
   reproducible, sin fecha de generación.
6. No se usa la tabla de papeles (`via`/`anejo`): `Colada-Abrevadero` (2813203, en 28052) no estaba
   en ella y haría fallar Chinchón (desde #477 entra como `via`, enmienda del ADR 0029; la decisión no cambia). La unión lleva `tipo`.
7. La función de ids de pieza (`livestock_trail_piece_ids`) pasa del escritor de #83 al dominio
   (`municipal_livestock_trails.py`) y la usan el escritor y la unión: el id de un trozo es, por
   construcción, el de la feature publicada.

Código: `domain/livestock_trail_route.py`, `ports/livestock_trail_route_sink.py`,
`application/publish_livestock_trail_routes.py`, `adapters/published_layers/route_sink.py` y el
comando `publicar-vias` en `cli/main.py`. Orden: `vias-pecuarias-municipios` →
`publicar-capas --ambito` → `publicar-vias`.

### Umbrales de producto, a revisar con el fundador

- `SLIVER_MAX_MEAN_WIDTH_M = 1.0`: decide qué municipios figuran como recorridos. Valor inicial
  elegido en el hueco medido (0,22–3,15 m); el fichero lo declara en `criterio_astilla`. No
  filtra nada de lo publicado: todos los trozos siguen en la salida con su `astilla`.

## Alternativas descartadas

- Unir por nombre (exacto o aproximado): no añade ninguna unión correcta y sí falsos positivos.
- Fundir continuaciones con código distinto (Rosario, Raso): son vías de actos de clasificación
  distintos; unirlas es una interpretación, no un cálculo. Queda para una historia aparte
  («continúa como…» en la ficha).
- Agrupar por el código base, sin tramo: los tramos tienen anchuras distintas (#283 los casa por
  separado).
- Filtrar astillas por área: no separa (una astilla de 259 m² frente a un cruce real de 182 m²).
- Leer solo lo publicado (EPSG:4326): no trae `NM_LONG` ni la parte del tramo, y obligaría a
  reproyectar para medir.
- Escribir antes en `data/derived/`: no hay nada interno que separar.

## Consecuencias

- El «11 vías cruzan» de la épica #335 pasa a ser «11 códigos con piezas en varios municipios,
  6 que los recorren». Ejemplos de la épica corregidos: Vereda del Raso, Cordel de los Manchegos
  y Vereda de la Blanca, tramo 2.º (ver Medición).
- La ficha (#405) lee `vias.json` y la geometría de `vias_pecuarias/`. Debe explicar que la
  longitud es la del elemento completo de la IDEM y usar `parte_en_ambito` para el aviso
  «continúa fuera de la zona con datos».
- La anchura legal (#283, #290) y el estado jurídico (#390) se asocian por municipio y nombre de
  la orden, no por `CD_VP`. Se enganchan a la vía por sus trozos (municipio e id).
- `vias.json` puede llevar una `fecha_descarga` posterior a la de `vias_pecuarias/` si la caché
  se renovó y la IDEM no cambió: la comprobación es de ids, nombres y tipos, no de fechas. Así
  ocurrió al publicarlo (caché del 2026-11-30, capas del 2026-11-26).
- Si la IDEM recodifica, el id de la vía cambia y no hay tabla de equivalencias.
- Cambiar el criterio (por ejemplo, fundir continuaciones) exige un método nuevo
  (`via_por_cd_vp@2`) y este ADR enmendado.

## Enmienda 2026-12-12 (historia #792): las astillas del límite no son sujeto de discrepancia

Contexto. Medición local del 2026-12-12 sobre los 237 indicios publicados del piloto: 31 salían
de piezas que solo entran en el municipio como astilla de la diferencia entre la linde del IGN y
la de la IDEM (22 con el tramo publicado entero fuera del municipio). 27 de ellas tienen anchura
media < 1,0 m (ya `astilla` por §3); 4 miden 3,15 y 5,1 m, pero su elemento completo mide 19,5 y
18,9 m (cociente 0,16 y 0,27). La «pieza real más estrecha (3,15 m)» del apartado de umbrales es
en realidad una de estas astillas relativas. Las piezas legítimas recortadas por un límite dan
cociente 0,58–1,0, y la vía estrecha real del piloto mide 5,6 m en toda su extensión (cociente 1,0).

Decisión.
1. Una pieza es **astilla del límite** si es astilla absoluta (§3: < 1,0 m) o relativa: anchura
   media < 8,0 m y < 0,35 × la anchura media del elemento completo de la IDEM antes del recorte
   (2·área/perímetro, EPSG:25830). Desigualdades estrictas. `sliver_kind` en
   `domain/livestock_trail_route.py`.
2. Una pieza de vía pecuaria astilla del límite nunca es sujeto de una discrepancia. Sigue siendo
   contraparte como antes, para no cambiar ningún otro indicio.
3. No cambia el criterio de comparación ni su versión: va en el id público (ADR 0044 §3) y
   cambiaría todos los ids. Los indicios que quedan conservan id e `ids_anteriores`.
4. La anchura del elemento se mide en `vias-pecuarias-municipios` y se escribe en cada pieza de la
   capa derivada (`anchura_media_via_m`); llega a la detección en `Trail.source_mean_width_m`. Con
   una capa anterior solo se aplica la astilla absoluta y el comando lo avisa.
5. El informe de discrepancias declara las piezas excluidas (`ids_astilla_limite`) y las que no
   tenían anchura del elemento (`sin_anchura_via`).
6. `municipios` de `vias.json` sigue con el criterio absoluto (§3): lo publicado de vías no cambia.

Umbrales elegidos sobre datos del piloto, NO validados: `BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M = 8.0`
(por encima de la astilla relativa más ancha medida, 5,1 m) y
`BOUNDARY_SLIVER_MAX_WIDTH_RATIO = 0.35` (en el hueco 0,27–0,58).

Alternativas descartadas.
- Subir solo el umbral absoluto: habría que pasar de 5,1 m y caerían vías estrechas reales.
- Evaluar sobre el polígono sin recortar: cambia la unidad de atribución, los ids, `ids_anteriores`
  y los ficheros por municipio.
- Marcar la astilla como solo contraparte (`counterpart_only`): la detección la trataría como
  carretera asfaltada (ADR 0050) y cambiarían otros indicios.
- Leer la caché cruda desde `discrepancias`: el comando dejaría de depender solo de capas
  derivadas, y los tests de CLI que lo llaman necesitarían la caché.

Consecuencias. Desaparecen unos 31 indicios publicados (26 de confianza alta). Una revisión del
backoffice sobre un indicio retirado sale huérfana `indicio_retirado`. Orden de regeneración:
`vias-pecuarias-municipios --sin-red` → `discrepancias` → `tramos-indicio` →
`imagenes-comparacion-indicios` → `publicar-discrepancias`. Unificar el criterio de `municipios`
con la astilla relativa es una decisión aparte.

## Enmienda (historia #1148, 2026-12-31)

El eje de cada vía se publica en `site/datos/ejes.json` y `publicar-vias` lo calcula desde la caché de la IDEM con el mismo cálculo que `tramos-indicio`, cuyo fichero interno pasa a ser solo una comprobación: ver el [ADR 0184](0184-eje-aproximado-de-cada-via-pecuaria-publicado-en-ejes-json.md).
