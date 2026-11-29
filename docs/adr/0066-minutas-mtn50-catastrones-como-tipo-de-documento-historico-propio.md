# ADR 0066 — Minutas MTN50 (catastrones) como tipo de documento histórico propio

- Estado: aceptada
- Fecha: 2026-11-29
- Historias: #221 (este ADR), #211 (datos de la fuente), #225 (primera unidad real), #195 (épica)
- Número: el diseño lo dejaba al siguiente libre; el 0064 lo ocupa la PR abierta de #104 y el 0065 es de #212, así que este es el 0066.
- Modifica la regla de `unit_id` del ADR 0043 (prefijo `c`). Amplía los ADR 0025 (tolerancias), 0030 (política) y 0039 (señal `parcela_no_camino`) sin subir sus versiones.

## Contexto

Las minutas del MTN50 («catastrones») del IGN son levantamientos a 1:25.000 de 1910-1970 que
sirvieron de base al MTN50. En el ámbito hay cinco hojas: 0582 (1964), 0583 (1956), 0605 (1943),
0606 (1963) y 0630 (1945) (REGISTRY.md, historia #211). Se sirven en la capa `catastrones` del WMS
`primera-edicion-mtn`, el mismo servicio que la 1.ª edición del MTN50, bajo CC BY 4.0.

El modelo solo conocía dos documentos históricos: `planimetria` (1870-1880, 1:25.000) y `mtn50`
(1881, 1:50.000). Cargar una minuta como `mtn50` mentiría en tres cosas que el sistema usa: la fecha
(1963 frente a 1881), la escala (umbrales de georreferenciación del ADR 0043 y tolerancia del ADR 0025)
y la atribución. Además, la minuta y el MTN50 comparten número de hoja: con la regla
`unit_id = <documento>-w<n>` del ADR 0043, la minuta 0606 y el MTN50 0606 serían las dos `0606-w1`.

## Decisión

1. **Tipo propio en las dos capas del vocabulario.** `HistoricDocumentKind` gana `minuta_mtn50` y
   `SourceKind` gana `minuta_mtn50_historica`. La correspondencia entre los dos vive en una sola tabla
   de dominio (`HISTORIC_SOURCE_KIND`, en `domain/historic_trail.py`). `domain/historic_coverage.py`
   (#313), que tenía su propia copia de dos filas, la reexporta con alias explícito.
2. **Identificador de unidad con prefijo.** El `unit_id` de una minuta es `c<hoja>-<w|h><n>`
   (`c0606-w1`). `document_id` sigue siendo el número de hoja (`0606`), como en el MTN50. El prefijo
   depende del tipo (`UNIT_ID_PREFIX`): vacío para `planimetria` y `mtn50`, `c` para `minuta_mtn50`.
   Esto modifica la regla del ADR 0043: el patrón pasa a `^c?[0-9]{4,6}-[wh][0-9]+$`, y la base exige
   prefijo `c` si y solo si el tipo es `minuta_mtn50`. Alternativas descartadas:
   - Hojas como `document_id` de 5 dígitos o con letras: rompe «`document_id` = número IGN».
   - Distinguir solo por `document_kind`, con la clave `(document_kind, unit_id)`: obliga a cambiar
     la clave primaria, el directorio de `curated/`, la caché y el identificador de trazado.
3. **Invariantes de la unidad.** Escala 1:25.000 (la de la ficha del CNIG de las cinco hojas).
   Hoja de 4 dígitos. Procedencia `Minuta MTN50, IGN, hoja <n>`. Si la imagen es un render del WMS,
   debe venir de `https://www.ign.es/wms/primera-edicion-mtn` con `LAYERS=catastrones` (la clave sin
   distinguir mayúsculas, el valor exacto), porque en ese servicio el mismo número de hoja sirve
   también el MTN50 de 1881. Con `original_cnig` no se comprueba la URL (descarga humana, ADR 0043
   rama B). Los umbrales de georreferenciación son los del ADR 0043 a 1:25.000: RMSE LOO ≤ 15 m y
   residuo máximo ≤ 35 m. El patrón de procedencia por tipo es una tabla, no un `if/else`.
4. **Tolerancia del criterio de discrepancia (ADR 0025): 30 m.** Sale de sumar tres cosas: el error
   gráfico a 1:25.000 (5 m), un levantamiento topográfico del siglo XX, más fiable que la planimetría
   manuscrita de 1870 (40 m), y el máximo aceptado de 2 × RMSE LOO (30 m). Rótulo interno y público:
   «minuta del MTN50 del IGN».
5. **`CRITERION.version` (ADR 0025) y `CUT_METHOD.version` (ADR 0039) no suben.** Añadir la fila de
   una fuente nueva no cambia el resultado de ningún par que ya existía. Cambiar una fila existente,
   una constante o el algoritmo sí obliga a subirlas, como hasta ahora.
6. **Política (ADR 0030).** La minuta es una fuente histórica más:
   - Es par de ausencia frente a `catastro_vt` y a `ign_red_transporte`.
   - Las vías pecuarias esperan aparecer en ella.
   - Es redistribuible (CC BY 4.0, IGN).
   - Le aplica la señal `parcela_no_camino` (ADR 0039) y, como `ZONING_SIGNAL_SOURCES` es la misma
     constante, también `limite_poligono_catastral` (ADR 0062).
   - No se compara como ausencia con las otras históricas (igual que planimetría frente a MTN50):
     solo `DESPLAZAMIENTO` en la dirección canónica.
7. **Atribución.**
   - Por capa, en la ficha (`SOURCE_POLICY`), en la evidencia y en `NOTICE`: el literal de #211,
     «Obra derivada de Minutas MTN50 (catastrones) 1910-1970 CC-BY 4.0 © Instituto Geográfico Nacional
     de España» (`MINUTA_MTN50_ATTRIBUTION`, una sola copia en `domain/public_card.py`).
   - Por trazado: `derived_work_attribution`, por ejemplo «Obra derivada de Minuta MTN50, IGN, hoja
     0606 1963 CC-BY 4.0 © Instituto Geográfico Nacional de España».
   - La ficha muestra el año de la hoja, que llega por la fecha del dato.
8. **Migración `0007`.** Sustituye los CHECK de `document_kind` y `unit_id` y añade el de coherencia
   entre prefijo y tipo en las dos tablas. La reversión nunca borra datos: si hay minutas cargadas,
   falla con `hay trazados o unidades minuta_mtn50: retíralos antes de revertir 0007` y no revierte nada.

### Umbrales de producto (a revisar con el fundador)

- Tolerancia de 30 m para `minuta_mtn50_historica`. Está razonada, no calibrada, como las demás del
  ADR 0025. Se calibra con el conjunto de validación (#16).
- Rótulo público «minuta del MTN50 del IGN». No entra en la marca de validación de textos de #16 ni de
  #103.
- Rótulo de fila de la tabla de convergencia «Minuta del MTN50 (IGN)», en el estilo de los aprobados
  en #240 («MTN50, primera edición (IGN)»). No entra en la huella de `CONVERGENCE_TEXT_VALIDATION`;
  es propuesta del desarrollador, no aprobada aún.

## Consecuencias

- #225 y las demás hojas (0605, 0583, 0630) se cargan con `historico ajuste|evidencia|cargar` sin
  código nuevo, con `unit_id` `c<hoja>-w<n>`.
- Cualquier tipo histórico futuro necesita una entrada en `UNIT_ID_PREFIX`, `HISTORIC_SOURCE_KIND`,
  el patrón de procedencia, `_LAYER_ATTRIBUTIONS`, `SOURCE_PRECISION`, `SOURCE_LABEL` y
  `SOURCE_POLICY`. Los tests de #221 recorren los `Literal` y fallan si falta alguna.
- Los informes de discrepancias listan una capa más (ausente mientras nadie la produzca). Los
  registros y los textos publicados no cambian.
- `HistoricUnitCoverage` (#313) acepta el prefijo `c`, para que una unidad de minuta en
  `curated/historico/` no rompa la lectura de la cobertura.
- **Tabla de convergencia (ADR 0054/0057)**: gana la fila `HistoricRowSource("minuta_mtn50")` tras la
  del MTN50, como manda el ADR 0054 §8, con rótulo «Minuta del MTN50 (IGN)». El diseño no la nombraba,
  pero el test CA8 de #240 exige que todo tipo histórico tenga su fila. Mientras no haya unidades de
  minuta aceptadas en `curated/historico/`, la fila sale «Sin cobertura» en cada tabla publicada:
  los ficheros de tramos e indicios llevan una fila más (13 en vez de 12 con imágenes) al regenerarlos.
  El método de convergencia (`convergencia_fuentes v2`) no sube: añadir una fuente nueva no cambia
  las filas existentes (CA8 de #240).
- El ADR 0043 sigue vigente, con el prefijo de este ADR en su regla de `unit_id`.

## Límites

- El año de la minuta es el de su edición, no el del camino.
- El render del WMS es un mosaico ya reproyectado. La afín por unidad mide su error, pero no corrige
  los desajustes internos (ADR 0043).
- El identificador del producto en el SCNE quedó `asumido` en #211. Si el IGN publica otro, se
  corrige el literal y este ADR.
