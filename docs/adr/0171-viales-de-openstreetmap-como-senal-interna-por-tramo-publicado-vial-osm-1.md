# ADR 0171 — Viales de OpenStreetMap como señal interna por tramo publicado (`vial_osm@1`): descarga local por clase sin etiquetas, fichero interno con la huella de cada tramo, transporte por el repo privado y documento `viales.json` en el backoffice

- Estado: propuesta (la acepta el fundador al aprobar la PR de H1)
- Fecha: 2026-12-25
- Historia: #1019 (madre). Hijas: #1028 (descarga), #1029 (señal y fichero interno), #1030 (documento y armado), #1031 (transporte), #1032 (Worker).
- Amplía el ADR 0121 (canal y licencia de OSM) a los viales. Sigue el ADR 0169 (señal por tramo en el backoffice) y el ADR 0131 §4 (transporte de un fichero interno). Otra excepción del ADR 0055 §4. No cambia los ADR 0025, 0102, 0147, 0151 ni `huella_indicio@1`.

## Contexto

Revisando el lote 1, el fundador encontró en Ciempozuelos un indicio de confianza alta cuyo tramo va por una carretera que se ve en la ortofoto y que ninguna fuente de camino actual del sistema recoge (red del IGN, Catastro, callejero, planeamiento). Dice que es un caso común. OpenStreetMap la tiene, pero es ODbL («compartir igual») y de calidad desigual, y ya está decidida como fuente interna (ADR 0035, 0121). El 2026-12-25 el fundador decidió: señal interna en el backoffice, al estilo de `cruce_cauce`, sin tocar lo publicado; clases motorizables; umbrales y textos tras medir.

Tres hechos condicionan el diseño:

1. El backoffice revisa por `tramo_id` público, sobre la colección revisable (ADR 0169 §1).
2. El despliegue horario del repo privado no tiene la caché de OSM, y la base no puede publicarse para que la lea (a diferencia de la capa de servidumbre del ADR 0169 §2).
3. `republicar-decisiones` (ADR 0146) puede cambiar tramos en el privado sin pasar por el portátil.

## Decisión

1. **Canal.** El de ADR 0121 §1-§4: Overpass `overpass-api.de` por GET, solo desde el comando local `osm-viales-municipios` (se niega con `CI` o `GITHUB_ACTIONS`), mismas pausas, reintentos y validación por contenido. Una consulta por municipio y clase: `way` con `highway` de la clase (y su `_link` de `motorway` a `tertiary`) en la caja del límite del IGN ampliada 100 m, `out skel geom`: sin etiquetas, la clase la da la consulta. Caché cruda inmutable propia en `data/raw/osm_viales/`, separada de la de barreras. La consulta de barreras no cambia.
2. **Clases.** `motorway`, `trunk`, `primary`, `secondary`, `tertiary` (con sus `_link`), `unclassified`, `residential`, `service` y `track`. Fuera `path`, `footway`, `bridleway`, `cycleway` y cualquier otro valor: un sendero de OSM sobre una vía pecuaria no desmiente al IGN y puede ser el propio camino que se defiende.
3. **Dominio.** `OsmRoad(road_class, points)` en EPSG:25830, sin id ni etiquetas; `OsmRoadDownload` con procedencia `solo_uso_interno` y ODbL 1.0.
4. **Regla `vial_osm@1`.** Por feature de la colección revisable, metros del eje a ≤ 15 m de la unión de los viales de las 9 clases (`LineProximityCoverPort`). `vial` si la fracción es ≥ 0,5 y los metros ≥ 30 m; si no, `no`. Clase dominante: la de más metros; empate, la primera de la lista del §2. `sin_datos` con motivo cerrado: `sin_cache` (falta alguna de las 9 descargas), `sin_limite`, `sin_linea`, `fuera_de_caja`. Umbrales validados por el fundador el 2026-12-26 (15 m, 0,5 y 30 m; `validados: true`; antes 10 m y 50 m, valores iniciales). Validarlos no cambia el método; cambiar la regla sube la versión.
5. **Fichero interno `viales_osm_interno@1`.** El comando `viales-osm` (sin red, sin LLM) escribe `data/derived/viales_osm/interno/<ine>.json`, todo o nada, con umbrales, procedencia de las descargas, `huella_indicios`, recuento y un registro por tramo con su `huella_indicio@1`. Sin geometría, ids de OSM ni ids `ti-…`. No lo lee nada que publique.
6. **Transporte.** `datos-privados subir-viales` sube el fichero interno al repo privado (catálogo `backoffice_viales`, disposición `fichero`), con la pieza de `subir-cruces` parametrizada. La ejecuta la sesión local dentro de la pasada de publicación cuando el fundador la pide; ningún workflow ni agente del repo público toca el privado. El workflow `desplegar-backoffice` del privado sincroniza el catálogo y pasa `--viales`. Una tanda en revisión no necesita transporte propio: `revision-tanda` calcula el fichero y su `viales.json` va dentro de los paquetes de `subir-paquetes-revision`. Excepción del ADR 0055 §4: derivado interno sin geometría, titularidad ni Catastro en claro, necesario para desplegar. Lo que sale del portátil son números por tramo, no la base de OSM: la consecuencia «nada de OSM sale del portátil» del ADR 0121 se precisa así, solo para esta señal.
7. **Documento `viales_osm_backoffice@1`.** `paquete-indicios`, `preparar-despliegue-backoffice` y `revision-tanda` escriben `viales.json` junto a `indice.json` con los tramos `vial` cuyo par (`tramo_id`, `huella_indicio@1`) casa con la colección de hoy: `tramo_id`, `fraccion`, `metros_cerca` y `clase`, más los umbrales, la base OSM y la atribución. Casación por tramo, no por colección: tras una republicación solo pierden la señal los tramos que cambiaron. Sin fichero, ilegible o sin ningún tramo que case: aviso fijo, nunca fallo, y sin documento. Barrera de lista blanca, tope de 200 000 bytes y `tramos` ⊆ índice en el armado, en el lector del despliegue y en `subir-paquetes-revision`.
8. **Cola y ficha.** Con `CONFIG.viales.activo`, la fila lleva el rótulo y la ficha una sección con el motivo fijo, la clase, los metros y la atribución «© OpenStreetMap contributors, ODbL 1.0». Los tramos con señal de vial van al grupo de las señales internas, junto a los de cruce de cauce (antes de los de calificativo informativo); `confianza` y `posicion` no cambian. Textos en `domain/osm_road_overlap_review_texts.py` y su copia `TEXTOS_VIALES_OSM` en `config.js`, con la marca `OSM_ROAD_OVERLAP_REVIEW_TEXT_VALIDATION`. Sin la marca vigente del fundador, `activo` es `false`, no se pide `viales.json` y cola y ficha quedan como antes byte a byte.
9. **Nada al visor ni a la evaluación.** La señal no entra en `site/`, `curated/`, `confidence`, `huella_indicio@1`, el kit, QField ni una capa publicada. Sin LLM.

## Alternativas descartadas

- **Contraste de `discrepancia_trazados`** (un tramo sobre un vial deja de ser indicio): lo descartó el fundador; lo publicado dependería de ODbL y un `track` puede ser el propio camino.
- **Subir la caché cruda al privado y calcular en el despliegue**: saca la base ODbL del portátil; decisión de datos y licencia que el fundador no ha tomado.
- **Casación por la huella de toda la colección** (como ADR 0131 §2): una republicación del privado borraría la señal del municipio entero hasta la pasada local siguiente.
- **Una consulta con todas las clases y `out tags`**: bajaría nombres y operadores a la caché (lección de #643).
- **Medir solo la distancia mínima o «toca el vial»**: un cruce señalaría.
- **Incluir `path`/`footway`/`bridleway`/`cycleway`**: lo descartó el fundador.

## Consecuencias

- Los municipios sin tramos `vial` despliegan byte a byte lo de antes. Con alguno, la huella del despliegue cambia una vez.
- Sin la caché de viales, todo sale `sin_datos` (`sin_cache`) y nada más cambia.
- La señal envejece con la caché: una edición nueva de OSM exige borrar a mano y volver a descargar.
- Coste 0 €: unos KB por municipio en una release del privado y unos segundos de shapely por municipio en local. Sin dependencias ni proveedor nuevos.
- Riesgo residual: OSM es desigual; un vial mal dibujado o ausente da `no`. La señal solo informa a la revisora.

## Valores iniciales a revisar con el fundador

No bloquean el desarrollo; se fijan tras la medición de H2.

- Distancia 10 m, fracción 0,5 y 50 m.
- Las 9 clases (en especial `service` y `track`).
- El lugar en la cola (junto a los cruces de cauce) y los textos de `TEXTOS_VIALES_OSM`.
