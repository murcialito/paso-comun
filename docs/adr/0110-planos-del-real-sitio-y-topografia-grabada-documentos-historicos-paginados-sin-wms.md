# ADR 0110 — Planos del Real Sitio (Loup, 1810) y topografía grabada (Aguirre, 1775): documentos históricos paginados, sin WMS

- Estado: aceptada
- Fecha: 2026-12-05
- Historias: #536 (este ADR), #537 (imagen de una página de PDF), feature #532, épica #4
- Amplía los ADR 0043 (unidad, `unit_id`, umbrales), 0066 (vocabulario de tipos), 0025 (tolerancias), 0030 (política), 0039 y 0062 (señales), 0054 §8 (filas de convergencia) y 0105 (competencia por fuente), sin subir sus versiones.
- Número: el diseño lo dejaba en «el siguiente libre». El 0108 lo usa la PR de #602 y el 0109 lo reserva #541; este es el 0110.

## Contexto

Aranjuez fue Real Sitio y tiene cartografía anterior a las planimetrías de 1870: los «Planos del
Real Sitio de Aranjuez» de Santiago Loup (1810; Cartoteca del IGN, G-10-1; 11 planos manuscritos
de fincas de la Corona; escala indeterminada según el catálogo) y la «Topografía del Real Sitio de
Aranjuez» de Domingo de Aguirre (1775; Biblioteca Regional de Madrid, Mp.VI/31; grabado en 16 hojas,
ca. 1:4.100; dominio público). El fundador los tiene en PDF en la caché interna.

El modelo solo conocía documentos que se sirven por hojas en un WMS del IGN (planimetría, MTN50 y
minuta, ADR 0066), con una escala de la que salen los umbrales de georreferenciación (6 y 14 mm de
papel, ADR 0043). Estos dos no tienen WMS (la imagen es una página de un PDF), uno no tiene escala y
el otro la tiene tan grande (1:4.100) que esos umbrales exigirían 2,5 m de LOO a un grabado de 1775.
Además, ninguno cubre todo un término: Loup dibuja las fincas de la Corona y Aguirre el núcleo del
Real Sitio. Y la toponimia de Aguirre incluye nombres de personas de 1775.

## Decisión

1. **Dos tipos paginados.** `HistoricDocumentKind` gana `plano_real_sitio` y `topografia_grabada`
   (`PagedDocumentKind`; los tres de antes son `SheetDocumentKind`) y `SourceKind`,
   `plano_real_sitio_historico` y `topografia_grabada_historica` (en `HISTORIC_SOURCE_KIND`). Sus
   datos fijos viven en una tabla cerrada, `PAGED_DOCUMENTS` (`domain/historic_trail.py`): slug, año,
   páginas del PDF, URL de la ficha, plantilla de procedencia, licencia, atribución por capa y escala
   nominal (`None` = indeterminada).
2. **La unidad es documento + página.** `document_id = <slug>-p<NN>` (página del PDF, 01..páginas) y
   `unit_id = <document_id>-h<n>` (`loup1810-p03-h1`, `aguirre1775-p07-h1`). Empiezan por letras, así
   que no chocan con `^c?[0-9]`. Patrón único `UNIT_ID_PATTERN` (lo usan el dominio, el lector de
   `curated/historico/` y la cobertura); la base lo repite en un CHECK, con la coherencia tipo ↔
   prefijo.
3. **Imagen `pagina_pdf`.** Tipo de imagen nuevo, solo para estos tipos y obligatorio en ellos (en
   `UnitSpec`, en `GeoreferenceUnit` y en la base): la página del PDF extraída sin recodificar (#537),
   en `data/raw/ign_planimetrias/<unit_id>.jpg` con su `.provenance.json` de claves exactas `fuente`
   (= `provenance_source` de la unidad), `url` (= la ficha), `fecha_descarga` (la del PDF),
   `licencia`, `atribucion`, `sha256`, `formato` (`image/jpeg`), `ancho_px`, `alto_px`, `pdf_sha256` y
   `pagina`, sin `crs`. Nunca se descarga ni se publica: es imagen de trabajo. Sin imagen en la caché,
   `IgnHistoricImageAdapter` lanza `WorkingImageUnavailableError` con el motivo fijo «imagen de una
   página de PDF: se extrae en local, no se descarga», sin llamar a la red. Leer la imagen ya colocada
   es de #537.
4. **Invariantes.** Año del documento (1810 o 1775) con precisión `year`; escala la del catálogo
   (`None` en Loup, 4100 en Aguirre); `image_url` = la ficha; procedencia exacta
   («Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, signatura G-10-1, página <n>»;
   «Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional de Madrid,
   signatura Mp.VI/31, página <n>»). Los mensajes nuevos nombran campo y regla, no el valor; los de
   los tipos anteriores no cambian.
5. **Umbral absoluto.** Los tipos de hoja siguen con 6 y 14 mm de papel × escala (mismas líneas de
   `historico ajuste`, rótulo `1:<escala>`). Los paginados usan `DRAWN_DOCUMENT_THRESHOLDS`: RMSE LOO
   ≤ 20 m y residuo máximo ≤ 45 m, con escala o sin ella (`THRESHOLD_POLICY`, `unit_thresholds`;
   rótulo «documento dibujado, umbral absoluto»). El reparto (≥ 6 retenidos en ≥ 3 cuadrantes, ≤ 25 %
   de descartes), la LOO como error publicado y la banda de ± 2 × LOO no cambian. `thresholds_m` no
   cambia (lo usan también las hojas de renovación del Catastro). Puntos de control: calles arboladas
   y trama urbana estables; nunca ríos (los meandros del Tajo y el Jarama han cambiado) ni Catastro.
   Con escala nula, `historico ajuste` imprime `escala: indeterminada`.
6. **Tolerancia del criterio (ADR 0025): 45 m** para las dos fuentes (2 × 20 m de LOO más unos 5 m de
   dibujo), entre la planimetría (40 m) y el MTN50 (50 m). Rótulos internos: «plano del Real Sitio de
   Aranjuez (Loup)» y «topografía del Real Sitio de Aranjuez (Aguirre)».
7. **Política (ADR 0030) y señales.**
   - Son pares de ausencia frente a `catastro_vt` e `ign_red_transporte`: un camino de 1775 o 1810 que
     hoy no está es un indicio a verificar.
   - **No** se espera que las vías pecuarias aparezcan en ellas (`PARTIAL_COVERAGE_HISTORICAL`, frente a
     `VP_EXPECTED_HISTORICAL`): fuera de lo que dibujan, no aparecer no significa nada. Toda fuente
     histórica está en exactamente una de las dos tuplas.
   - Son redistribuibles (CC BY 4.0 del IGN, `asumido`; Public Domain Mark) y les aplican
     `parcela_no_camino` y `limite_poligono_catastral`.
   - Competencia (enmienda del ADR 0105): `caminos_municipales`, como el resto de lo histórico.
   - `CRITERION.version` y `CUT_METHOD.version` no suben (ADR 0066 §5): ningún par existente cambia.
8. **Convergencia: sin fila por ahora.** Los dos tipos quedan en `HISTORIC_KINDS_WITHOUT_ROW`, con
   motivo. Su fila (tras la de la minuta, ADR 0054 §8) y su rótulo los añade la historia que acepte la
   primera unidad, con el visto bueno del fundador al rótulo. Hasta entonces ninguna tabla publicada
   cambia. El test que exigía una fila por tipo pasa a exigir «fila o motivo» para cada tipo, sin
   intersección.
9. **Atribución.** Por capa: «Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY 4.0
   ign.es» (Loup) y «Domingo de Aguirre, Topografía del Real Sitio de Aranjuez (1775), Biblioteca Regional
   de Madrid, Public Domain Mark 1.0» (Aguirre), en `SOURCE_POLICY`, la evidencia y `NOTICE`. Por
   trazado, `derived_work_attribution` con la licencia de la tabla («Obra derivada de Santiago Loup,
   Planos del Real Sitio de Aranjuez, Cartoteca del IGN, signatura G-10-1, página 3 1810 CC-BY 4.0
   ign.es»).
10. **Sin nombres de personas.** Un trazado de `topografia_grabada` no admite `label`
    (`LABEL_FORBIDDEN_KINDS`, `check_trail_labels`): la unidad entera se rechaza nombrando los
    `trail_id` y la regla, sin repetir el rótulo, en `historico ajuste|evidencia|cargar` y en la
    cobertura de la tabla de convergencia (#313). La descripción de los puntos de control no transcribe
    la toponimia de Aguirre (garantía humana en la revisión de `curated/**`). Las imágenes no se
    publican.
11. **Migración `0008_historic_document_kind_aranjuez`.** Amplía los CHECK de `document_kind`,
    `unit_id` e `image_kind`, añade las coherencias tipo ↔ prefijo (`*_paged_prefix_check`) e imagen
    ↔ tipo (`historic_georeference_paged_image_check`) y permite `scale_denominator` nulo solo en
    `plano_real_sitio` (`historic_georeference_scale_null_check`). La reversión falla, sin tocar nada,
    si hay filas de los tipos nuevos o con escala nula; si no, deja las restricciones de la 0007.

### Umbrales y textos de producto (a revisar con el fundador)

- Umbral absoluto (20 m / 45 m) y tolerancia de 45 m: razonados, no calibrados. Se revisan con la
  primera hoja georreferenciada y con el conjunto de validación (#16).
- Rótulos de `SOURCE_LABEL` y atribuciones por capa: propuestos. No salen en nada publicado mientras
  no exista una capa derivada de estos tipos ni su fila de convergencia; la historia que lo publique
  pide antes el visto bueno.
- Licencia de Loup: `asumido` (literal del `.procedencia.json` del fundador; fórmula confirmada en las
  condiciones de licencia del IGN).

## Consecuencias

- #537 extrae la imagen al contrato de la decisión 3; la georreferenciación de la primera hoja de Loup
  sigue `historico ajuste|evidencia|cargar` sin decisiones nuevas, salvo la evidencia sobre JPEG (Pillow,
  ya admitida por el ADR 0043 en `adapters/evidence/`).
- Cualquier tipo histórico futuro: `HistoricDocumentKind`, `HISTORIC_SOURCE_KIND`, `UNIT_ID_PREFIX`,
  `THRESHOLD_POLICY`, patrón de procedencia, `_LAYER_ATTRIBUTIONS`, `SOURCE_PRECISION`, `SOURCE_LABEL`,
  `SOURCE_POLICY`, `SOURCE_COMPETENCE`, una de las dos particiones de `discrepancy_policy` y fila o
  motivo en convergencia. Los tests recorren los `Literal` y fallan si falta algo.
- Los informes internos de discrepancias listan dos capas ausentes más. Lo publicado no cambia.
- Si el fundador decide publicar imágenes de los planos (#532), hará falta otra decisión: este ADR no lo
  impide (licencias compatibles), pero Aguirre exigiría tapar la toponimia.
