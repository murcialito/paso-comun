# ADR 0071 — Señal de ocupación de la franja de la vía pecuaria por recintos SIGPAC agrícolas: fracción exacta tras un port, umbral y relación con el ADR 0039

- Estado: aceptado
- Fecha: 2026-11-29 (diseño e implementación)
- Historia: #241 (hija de #200; fuente en #216, capa en #239 / ADR 0069; publicación en #245)
- Número: el diseño de #241 lo llamaba «ADR 0070», pero ese número lo ocupa la PR abierta de
  #289 (ficha de inventario en el dossier). «ADR 0070» en la issue #241 = este ADR.

## Contexto

SIGPAC no dibuja la franja de una vía pecuaria: su superficie lleva el uso del recinto que la
atraviesa. En el cruce de control de #216, el 26,9 % de los vértices de los tramos de Colmenar
de Oreja cae en recintos TA y el 22,4 % en OV. «Hay algún recinto agrícola en la franja» es,
por tanto, casi siempre cierto y no ordena nada. Hace falta una medida por pieza —qué
fracción de la franja está bajo recintos agrícolas— y un umbral alto. El uso SIGPAC es
orientativo (declaración PAC): la señal es un indicio a verificar, nunca un hecho.

Los recintos tienen huecos, islas y varias partes (ADR 0069), y la franja de una pieza puede
tener varios anillos. El dominio es solo stdlib.

## Decisión

1. **Señal propia, no `CutSignalProvider`.** Las señales del ADR 0039 son por muestra de un
   trazado frente a otro y alimentan `CutCandidate`. Esta es una fracción por pieza de franja,
   sin trazado contrario. Tiene la forma de #243 (una evaluación por pieza, fichero interno
   propio) y no toca `CUT_METHOD`. Método `ocupacion_franja_sigpac@1`.
2. **Fracción exacta con `shapely` tras un port** (`EnclosureCoverPort.cover(strip, enclosures)
   -> StripCover`, `ports/strip_occupation.py`; adapter `ShapelyEnclosureCover`). El contrato
   son áreas por uso, no geometrías, para que los huecos no vuelvan al dominio. Se descarta la
   rejilla de puntos en el dominio: en franjas de 10–75 m un paso de 5 m da errores de borde
   del orden del 10–20 % justo cerca de los umbrales, y la intersección con huecos es lo que
   las lecciones 0001–0002 prohíben reimplementar. Mismo patrón que el ADR 0032 y #243.
   `StripCover.__post_init__` rechaza un contrato roto (área cubierta mayor que la franja más
   la tolerancia, usos repetidos o desordenados, áreas negativas o no finitas): no se acota en
   silencio.
3. **Sin doble cuenta.** Lo solapado entre recintos se asigna al primero por `record_number`.
   Una isla cuenta con su uso; el hueco que la rodea no cuenta para el recinto exterior.
4. **Denominador = área de la pieza** de la capa de #36 en el municipio, incluida la parte sin
   recinto SIGPAC (`fraccion_sin_recinto`). Nunca se renormaliza. Las cuatro fracciones
   (agrícola, no agrícola, sin clasificar, sin recinto) suman 1.
5. **Clasificación de usos** (tabla de #216): agrícolas TA, OV, VI, FY, FS, TH, VO, VF, OF, FV,
   FL, IV; no agrícolas PR, PS, PA, FO, CA, IM, ED, ZU, AG. Vacío o fuera de la tabla (`FF`):
   sin clasificar, nunca agrícola.
6. **Entrada**: `SigpacEnclosurePort` de #239 con la caché cruda (no hay lector del GeoJSON
   derivado, ADR 0069 §1) y `MunicipalLivestockTrailLayerPort` de #243. Un municipio sin
   SIGPAC en caché (`SigpacSourceUnavailableError`) es `sin_datos` y no escribe; cualquier
   otro error es fallo del municipio.
7. **Salida interna** `data/derived/ocupacion/interno/<ine>.geojson` (EPSG:25830, formato común
   de los ADR 0030/0036, marca `solo_uso_interno`): una feature por pieza con indicio, con
   lista blanca cerrada (y esquema pydantic con `extra="forbid"`); la colección lleva umbrales,
   procedencias (SIGPAC con `version` y `sha256` del ZIP), resumen e histograma. Sin
   identificadores de recinto, sin geometría de recintos, sin fecha de generación
   (reproducible byte a byte). Nunca va a `site/`: `ocupacion` no está en `publicar-capas` ni
   en el kit de campo.

### Umbrales de producto (valores iniciales, a revisar con el fundador)

Van aparte de las decisiones de arquitectura (lección de la historia 0010). Están nombrados en
`domain/strip_occupation.py`; cambiarlos sube la versión del método.

| Parámetro | Valor | Por qué |
|---|---|---|
| `OCCUPATION_THRESHOLD` | 0,50 | Más de media franja bajo recintos agrícolas. Por encima de la proporción media observada en #216 (≈ 0,49 de vértices en TA u OV). Con 0,30, propuesto en el refinado, la mayoría de las piezas saldrían como indicio. |
| `HIGH_CONFIDENCE_FRACTION` | 0,80 | Casi toda la franja bajo recintos agrícolas. |
| `MEDIUM_CONFIDENCE_FRACTION` | 0,65 | Punto medio entre umbral y alta. |
| `MIN_PIECE_AREA_M2` | 500 m² | Por debajo, astilla de recorte (≈ 50 m de una vereda de 10 m). |

La confianza es una banda de fracción, no una probabilidad validada: no se ha medido contra el
conjunto de validación. Recalibrar con el histograma de la salida real de los 7 municipios
(`ocupacion-franja --ambito` en local, con el SIGPAC de #239 en `data/raw`) y anotar el
resultado aquí. Es tarea aparte de #241: el CA9 se cumple en CI con la caché sembrada desde la
fixture, y la PR no lleva ningún test `fuera_de_ci`.

### Oráculo de CA8

Piezas de 28043 de las fixtures de #36 (`tests/municipal_layer_fixtures.prepare_cache`,
filtradas por `livestock_trail_role(...) == "via"`) y rejilla sintética de
`tests/fixtures/ocupacion/sigpac_sintetico.py`. Valores de
`tests/fixtures/ocupacion/oraculo_shapely.py` (`uv run python -m tests.fixtures.ocupacion.oraculo_shapely`),
independiente del código evaluado (no importa el dominio ni el adapter nuevos; su asignación
«primero por registro» es propia).

Desviaciones del diseño, comprobadas ejecutando el oráculo:

- **14 piezas, no 15.** La fixture de #36 da 14 piezas `via` en 28043: diez del propio término
  (`28043xx`), tres de tramos de 28013 que entran en él y una astilla de 0,73 m² de un tramo de
  28170 (`2817001`), que sirve de caso real de CA10.
- **Lado `S` = 700 m, no 400.** Con 400 m la rejilla no daba ninguna pieza de confianza `alta`
  ni `baja` (cuatro `media` y nueve `sin_indicio`); con 450 m y 500 m tampoco salían las tres
  bandas. Con 700 m salen las tres, cinco `sin_indicio` y la astilla, y ningún valor cae a
  menos de 0,005 de un umbral (el más cercano, 0,821574 frente a 0,80) ni ningún área a menos
  de 5 m² de 500 m².

| pieza | área (m²) | agrícola | no agrícola | sin clasificar | sin recinto | resultado | confianza |
|---|---|---|---|---|---|---|---|
| 2801301 | 2568,7612 | 1,000000 | 0,000000 | 0,000000 | 0,000000 | indicio | alta |
| 2801308 | 8020,9604 | 0,727221 | 0,272779 | 0,000000 | 0,000000 | indicio | media |
| 2801309 | 2712,4259 | 0,587274 | 0,412726 | 0,000000 | 0,000000 | indicio | baja |
| 2804301 | 122147,9747 | 0,609103 | 0,149451 | 0,184086 | 0,057360 | indicio | baja |
| 2804302 | 387976,7260 | 0,594088 | 0,262758 | 0,057855 | 0,085299 | indicio | baja |
| 2804303 | 212401,1188 | 0,412867 | 0,398546 | 0,080521 | 0,108065 | sin_indicio | — |
| 2804304 | 365059,2146 | 0,349178 | 0,398049 | 0,000000 | 0,252772 | sin_indicio | — |
| 2804305 | 136292,1299 | 0,533553 | 0,452441 | 0,014006 | 0,000000 | indicio | baja |
| 2804306 | 178746,8531 | 0,720761 | 0,000000 | 0,000000 | 0,279239 | indicio | media |
| 2804307 | 171197,6820 | 0,432970 | 0,511480 | 0,000000 | 0,055550 | sin_indicio | — |
| 2804308 | 21817,3348 | 0,000000 | 0,000000 | 0,927878 | 0,072122 | sin_indicio | — |
| 2804309 | 58969,9060 | 0,821574 | 0,178426 | 0,000000 | 0,000000 | indicio | alta |
| 2804310 | 294094,5262 | 0,341320 | 0,464334 | 0,194345 | 0,000000 | sin_indicio | — |
| 2817001 | 0,7282 | — | — | — | — | no_evaluable | — |

Total: 14 piezas, 8 con indicio (alta 2, media 2, baja 4), 5 sin indicio, 1 no evaluable.
CA8 compara con estos literales a 1e-6; CA5 (por la CLI, con el ZIP reproyectado a EPSG:4258 y
vuelta) da los mismos resultados y fracciones a menos de 1e-4.

## Consecuencias

- Primera señal sobre SIGPAC; interna. #245 decidirá qué se publica tras revisión humana y si
  la licencia lo permite; para la caducidad de su revisión podrá basarse en `metodo`,
  `procedencia_sigpac.sha256` y la geometría de la pieza.
- Un port de geometría más (`EnclosureCoverPort`) junto a `PolygonClippingPort`; el dominio
  no gana tipos con huecos en el resultado.
- La fracción es media por pieza: una ocupación local dentro de una pieza larga queda diluida
  (igual que en #243). Medir por ventanas a lo largo del eje es mejora posterior.
- Los umbrales no están validados; cualquier cambio es una versión nueva del método.

## Alternativas descartadas

- Rejilla de puntos y punto-en-polígono en el dominio: error de borde grande en franjas
  estrechas y oráculo solo aproximado.
- Integrarla como `CutSignalProvider`: no hay muestras ni trazado contrario; subir
  `CUT_METHOD` rompe en cadena (lección de #218).
- Leer el GeoJSON derivado de SIGPAC: el ADR 0069 lo dejó como artefacto inspeccionable, no
  como entrada.
- Renormalizar a la parte de la franja con recinto: infla la fracción en bordes y huecos de
  la capa.
- Umbral 0,30: la mayoría de las piezas serían indicio.
