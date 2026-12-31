# Registro de fuentes

Verificado el 2026-10-15 contra servicios reales (no documentación de terceros). Cada ejemplo de petición/respuesta real está guardado en `tests/fixtures/<fuente>/`. Ver [ADR 0001](../../../docs/adr/0001-sources-es-documentacion-no-capa-de-codigo.md): este archivo es el único contenido permitido en `sources/` — ningún cliente se implementa aquí, solo en `adapters/<proveedor>/`.

Municipios de referencia usados para verificar: Colmenar de Oreja (código Catastro/IDEM: `28043` / `043`) y Villaconejos (código IDEM: `170`), ambos en la Comunidad de Madrid.

---

## Catastro (INSPIRE)

**Fixtures sintéticas (historia #45, ADR 0033).** Desde la historia #45, `tests/fixtures/catastro/` **no contiene ninguna respuesta de Catastro**: todas sus fixtures son **sintéticas**, con el mismo esquema que las respuestas reales (namespaces, elementos, `srsName` EPSG:25830, codificación declarada) y datos inventados (referencias de la provincia `99` y, en urbanas, hoja `ZZ`, que no existen; geometrías dibujadas a mano). Las genera `tests/fixtures/generate_catastro.py` y se regeneran con `uv run python -m tests.fixtures.generate_catastro`; `uv run python -m tests.fixtures.generate_catastro --check` comprueba, sin escribir, que coinciden byte a byte con el generador. De lo real **solo se conservan las envolventes** (4 números cada una) de las tres parcelas que otros tests cruzan con respuestas reales de otras fuentes: `(467550.15, 4442011.35, 467614.92, 4442037.40)` (rústica de Colmenar), `(454555.78, 4441394.86, 454825.45, 4441582.42)` (rústica de Villaconejos) y `(457153.87, 4436018.27, 457183.48, 4436055.23)` (urbana con edificio); dentro de cada una la parcela sintética es un rombo. La **verificación real contra el servicio** se hizo el **2026-10-15** (historias 0001–0002, hallazgos de abajo) y la de la **licencia** el **2026-11-25** (historia 0021). Las respuestas originales se retiraron del árbol; solo quedan sus huellas SHA-256 en `tests/fixtures/catastro_huellas_reales.json`, para comprobar que ninguna referencia ni anillo sintético coincide con uno real. Los hallazgos de abajo se conservan tal como se escribieron; las fixtures que citan son las respuestas originales, ya retiradas.

- **Protocolo:** WFS 2.0.0 (geometría) + servicio REST propio de Catastro (consulta no espacial por polígono/parcela).
- **Autenticación:** ninguna.
- **Formato de respuesta:** GML 3.2 / XML (WFS); XML propio (REST).
- **CRS nativo:** parcelas (`cp:CadastralParcel`) — DefaultCRS `EPSG:4326`, pero acepta y devuelve correctamente `EPSG:25830` si se pide explícito vía `srsname` + bbox en esa proyección. Edificios (`bu:Building`, `bu:BuildingPart`, `bu:OtherConstruction`) — DefaultCRS ya es `EPSG:25830` nativo.
- **Licencia:** licencia propia de Catastro INSPIRE v1.0 (julio 2016), `https://www.catastro.hacienda.gob.es/webinspire/documentos/Licencia.pdf` — **no** es "No conditions apply" (eso es el campo `Fees` del `GetCapabilities`). Prohíbe difundir la información original sin transformarla. Detalle en la sección "Fuentes del primer hito de caminos públicos" (historia 0021).
- **Estado:** `confirmado` (parcial — ver hallazgo pendiente abajo).

**Endpoints verificados:**

| Endpoint | URL base | Verificación |
| --- | --- | --- |
| WFS Cadastral Parcels | `https://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx` | `confirmado`. `GetCapabilities` → fixture `wfsCP_getcapabilities.xml` (respuesta original retirada en la historia #45). `GetFeature` con bbox real en EPSG:25830 sobre Colmenar de Oreja → fixture `wfsCP_getfeature_colmenar_bbox.xml` (respuesta original retirada en la historia #45), devuelve parcela real (`nationalCadastralReference=9900203ZZ0000S`) con geometría GML en EPSG:25830. |
| WFS Buildings | `https://ovc.catastro.meh.es/INSPIRE/wfsBU.aspx` | `confirmado` (cerrado en la historia 0002). `GetFeature` real con `typenames=bu:Building` y bbox pequeño (±100-200 m) centrado en un centroide de `Consulta_CPMRC`: funciona igual que `CadastralParcel` (fixture `wfsBU_colmenar_dense_bbox.xml`, respuesta original retirada en la historia #45; edificios reales con geometría, superficie `officialArea` y rango de fecha de construcción). **Detalle no documentado en `GetCapabilities`:** aunque se pide `typenames=bu:Building`, el elemento devuelto en la respuesta real usa el prefijo `bu-ext2d:Building` (espacio de nombres `bu-ext2d`, no `bu`) — el parsing debe buscar por nombre local del elemento (`Building`), no asumir el prefijo de la petición. |
| REST `Consulta_DNPPP` (datos no protegidos por polígono/parcela rústica) | `http://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC/OVCCallejero.asmx/Consulta_DNPPP` | `confirmado`. Petición real `Provincia=MADRID&Municipio=COLMENAR DE OREJA&Poligono=1&Parcela=1` → fixture `dnppp_colmenar_pol1_parc1.xml` (respuesta original retirada en la historia #45). Devuelve referencia catastral completa (`99043A901000010000AQ`), paraje (`CANTERAS`), uso (`Agrario`) y clase (`LABOR O LABRADÍO SECANO`). Confirma además el código de municipio Catastro para Colmenar de Oreja: `28043`. |
| REST `Consulta_CPMRC` (coordenadas por municipio + referencia catastral) | `http://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC/OVCCoordenadas.asmx/Consulta_CPMRC` | **Bloqueado** (`asumido`, no `confirmado`). Probado con la referencia rústica de 20 caracteres obtenida arriba → error `"LA REFERENCIA CATASTRAL DEBE SER DE 14 POSICIONES"` (fixture `cpmrc_colmenar.xml`, respuesta original retirada en la historia #45). Este servicio solo acepta el formato compacto urbano de 14 caracteres, no el formato rústico completo polígono/parcela de 20. |

**Hallazgo pendiente — RESUELTO en la historia 0002 (2026-10-15):** ninguno de los mecanismos de filtrado por atributo que expone este WFS funciona. Se probaron los tres candidatos anotados tras la historia 0001:

- **(a) `resourceId=ES.SDGC.CP.<localId>` con el `localId` INSPIRE de 14 caracteres** (confirmado por deducción: `pc1(7)+pc2(7)` sin `car`+checksum — p. ej. para `99043A901000010000AQ` → `99043A90100001`). **No funciona**: sin bbox, el servicio ignora `resourceId` y devuelve un conjunto por defecto de 83 features ajeno a la petición (fixture `wfsCP_getfeature_by_resourceid.xml`, respuesta original retirada en la historia #45; idéntico byte a byte al intento fallido de `CQL_FILTER` sin bbox de la historia 0001).
- **(b) `Filter` OGC estándar vía POST** en vez de `CQL_FILTER` por GET. **No funciona**: el servicio anuncia soporte POST en `GetCapabilities`, pero ignora por completo el cuerpo XML de la petición — con `REQUEST` solo en el cuerpo devuelve `"The parameter REQUEST can't be null"`; añadiéndolo también en la query string, devuelve `"At least one of the parameters TYPENAMES and RESOURCEID must be present in KVP-encoded Ad hoc queries"`, es decir, procesa la petición como KVP (GET) e ignora el body POST entero (fixture `wfsCP_getfeature_post_filter2.xml`, respuesta original retirada en la historia #45).
- **(c, variante real) Combinar el servicio REST de coordenadas con una búsqueda espacial de radio pequeño** — **confirmado como el método correcto, mejor que lo anticipado por la historia 0001.** Cadena verificada con evidencia real, para dos parcelas rústicas de los dos municipios del MVP más una tercera parcela adicional:
  1. **Normalizar** cualquier referencia catastral a su forma compacta de 14 caracteres: `pc1(7) + pc2(7)`, descartando `car` (4) y el checksum (2) del formato completo de 20. Para `99043A901000010000AQ` → `99043A90100001`.
  2. **`Consulta_CPMRC`** (`http://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC/OVCCoordenadas.asmx/Consulta_CPMRC?Provincia=<provincia>&Municipio=<municipio>&RC=<refcat-14-caracteres>&SRS=EPSG:25830`) con la referencia de 14 caracteres (no la de 20 — con 20 caracteres este mismo servicio falla con `"LA REFERENCIA CATASTRAL DEBE SER DE 14 POSICIONES"`, fixture `cpmrc_colmenar.xml`, respuesta original retirada en la historia #45) **sí devuelve un centroide real** en el `SRS` pedido. Confirmado para:
     - Colmenar de Oreja, Polígono 1 Parcela 1 (`99043A90100001`) → `xcen=467588.74, ycen=4442023.74` (fixture `cpmrc_colmenar_14char.xml`, respuesta original retirada en la historia #45).
     - Villaconejos, Polígono 1 Parcela 1 (`99170A90100001`) → `xcen=454720.29, ycen=4441476.87` (fixture `cpmrc_villaconejos_14char.xml`, respuesta original retirada en la historia #45).
     - Colmenar de Oreja, parcela adicional del núcleo urbano (`99043A93700001`) → `xcen=456886.92, ycen=4436932.98` (fixture `cpmrc_colmenar_urbano_14char.xml`, respuesta original retirada en la historia #45).
  3. **`GetFeature` del WFS con un bbox pequeño** (±100-200 m) centrado en ese centroide, en `EPSG:25830`, devuelve un puñado de parcelas (no las 600+ de un bbox mayor); la parcela buscada está entre ellas y se identifica del lado del cliente comparando `nationalCadastralReference` con la referencia de 14 caracteres. Confirmado exacto para las dos rústicas: `99043A90100001` aparece como primer resultado (área 901 m², fixture `wfsCP_colmenar_rustica_por_centroide.xml`, respuesta original retirada en la historia #45) y `99170A90100001` aparece en el resultado de Villaconejos (fixture `wfsCP_villaconejos_rustica_por_centroide.xml`, respuesta original retirada en la historia #45).
  4. **Nota de rendimiento:** el servicio limita cada `GetFeature` a un área máxima de, aproximadamente, 1 km² por petición (bboxes de 1200m×1200m devuelven `"Area of extension out of limits"`; 1000m×1000m funciona) — irrelevante para este método porque el bbox final es pequeño por diseño (centrado en un centroide ya conocido), pero documentado porque descarta cualquier estrategia que dependa de bboxes grandes.
  5. **Conclusión operativa para el adapter (historia 0002, Bloque 3):** el cliente de Catastro debe implementarse como dos llamadas encadenadas — `Consulta_CPMRC` (centroide) seguido de `GetFeature` con bbox pequeño (match por referencia) — nunca como un único `GetFeature` filtrado, porque el filtrado por atributo no existe en este servicio.

## Datos internos: copia en el repo privado (ADR 0055)

Las fuentes que no se pueden publicar se copian, solo para copia de seguridad y reutilización interna, al repo privado del proyecto, como adjuntos de release con un catálogo por fuente (sha256, licencia, `publicable: false` y restricciones de uso). Las reglas de acceso, el formato del catálogo y qué parte de `data/derived/*/interno/` se copia están en el [ADR 0055](../../../docs/adr/0055-repositorio-privado-de-datos-internos-adjuntos-de-release-catalogo-y-reglas-de-acceso.md). Fuentes que se copian:

- **Catastro INSPIRE**: la caché cruda de `data/raw/catastro/`, por municipio y fecha (no se puede volver a descargar igual).
- **Catastro histórico** de rústica (historias #268 y #287): los originales descargados de la Sede Electrónica.
- **Fondo Documental de Vías Pecuarias**: los proyectos de clasificación, cuando lleguen (#280, #284).

Estado a 2026-11-28: **todavía no se ha subido nada**. La guía para crear el repo privado y subir la copia está en [`docs/guias/repo-privado-datos.md`](../../../docs/guias/repo-privado-datos.md) (historia #296); la sincronización la implementa #295. Cuando el fundador confirme la subida, esta línea pasa a «copia hecha el <fecha>». Ningún dato de titularidad se copia.

---

## IDEM — Comunidad de Madrid (planeamiento urbanístico)

Re-verificado el 2026-10-16 **en detalle** para la historia 0011 (cliente de clasificación de suelo) — la pasada original de la historia 0001 (dejada arriba hasta ahora) solo confirmó que el servicio responde y que `CQL_FILTER` por municipio filtra correctamente; no probó el filtro espacial `BBOX` (el único que el cliente real puede usar, porque conoce una geometría de parcela, no un nombre de municipio completo), no inspeccionó el esquema completo de campos, no probó ningún caso de solape entre clasificaciones y no probó ningún caso de bbox sin cobertura. Mismo patrón de re-verificación ya aplicado a Sentinel-2 (0007), BOE (0008) y BOCM (0009): **esta pasada encontró que la verificación anterior, además de incompleta, dejó grabada una fixture que no coincidía con lo que el propio texto de `REGISTRY.md` afirmaba** (ver hallazgo 0 abajo) — tercera vez en este proyecto que una re-verificación detecta una discrepancia real entre lo escrito y lo grabado, no solo una laguna.

- **Protocolo:** WMS 1.3.0 y WFS 2.0.0 sobre el mismo servicio.
- **Autenticación:** ninguna.
- **Formato de respuesta:** `GetFeatureInfo` → texto plano clave=valor; WFS `GetFeature` → GML 3.2; `DescribeFeatureType` → XML Schema (XSD).
- **CRS nativo:** `EPSG:25830` (coincide exactamente con el CRS de almacenamiento del proyecto, sin reproyección). También acepta `EPSG:4326`, pero en WMS 1.3.0 el orden de ejes del bbox es `lat,lon` (no `lon,lat`) — fuente de errores si no se tiene en cuenta. **Confirmado en esta pasada:** el filtro espacial `BBOX` del WFS 2.0.0 se codifica como KVP plano `bbox=minx,miny,maxx,maxy,EPSG:25830` (GET, sin necesidad de `srsName` aparte) y el servicio responde con la geometría ya en ese mismo CRS — ninguna reproyección necesaria en el cliente.
- **Licencia:** `confirmado` por el `GetCapabilities` el 2026-12-01 (historia #388): `CC BY 4.0 Comunidad de Madrid`; ver la sección «Verificación de `UsoDelSuelo`» más abajo.
- **Estado:** `confirmado`, con el nivel de detalle de BOE/BOCM.
- **Cobertura de Colmenar de Oreja y Villaconejos:** confirmada explícitamente, con dato real.

**Hallazgo 0 — la fixture grabada en la pasada de la historia 0001 (`wfs_getfeature_colmenar_clasificacion.xml`, ya reemplazada) no coincidía con lo que el texto de `REGISTRY.md` afirmaba sobre ella.** El texto decía "52 polígonos reales devueltos"; el archivo grabado tenía `numberMatched="52" numberReturned="1"` y un único `<wfs:member>` — es decir, la prosa describía correctamente la respuesta real del servicio (confirmado repitiendo la misma petición en esta pasada: `CQL_FILTER=DS_MUNICIPIO='COLMENAR DE OREJA'` sin parámetro de paginación devuelve, en efecto, `numberMatched="52" numberReturned="52"`, 52 `<wfs:member>` reales), pero el archivo guardado como evidencia solo conservó 1 de esos 52 — probablemente truncado al grabar la fixture, no un comportamiento real del servicio (se ha comprobado que el servicio no pagina por defecto: no hay límite de `count`/`maxFeatures` implícito). Fixture corregida y sustituida por `wfs_getfeature_cql_colmenar_municipio_completo.xml` (52/52 reales). Esta historia ya no usa `CQL_FILTER` por municipio como método de consulta del cliente (ver hallazgo 3), pero la fixture queda corregida para que `REGISTRY.md` no vuelva a afirmar algo que su propia evidencia grabada contradecía.

**Hallazgo 1 — `GetFeature` con filtro espacial `BBOX` (KVP, sin `CQL_FILTER`) funciona exactamente igual que con Catastro/PNOA: `bbox=minx,miny,maxx,maxy,EPSG:25830`.** Verificado real sobre el bbox de la parcela rústica `99043A90100001` de Colmenar de Oreja (geometría real tomada de la fixture ya existente `tests/fixtures/catastro/wfsCP_colmenar_rustica_por_centroide.xml`, respuesta original retirada en la historia #45; bbox envolvente `(467550.15, 4442011.35, 467614.92, 4442037.4)` + margen de 2 m aplicado a mano con la misma fórmula que `domain.geometry.bbox_with_margin`) → `GET https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?service=WFS&version=2.0.0&request=GetFeature&typenames=VPLA_V_CLASIFICACION_REF_25&bbox=467548.15,4442009.35,467616.92,4442039.4,EPSG:25830` → `200 OK`, `numberMatched="1" numberReturned="1"` → fixture `wfs_getfeature_bbox_colmenar_rustica_margin2m.xml`. Esa parcela cae dentro de un único polígono de clasificación: `DS_CLASIF_GEN=Suelo No Urbanizable Común`.

**Hallazgo 2 — esquema completo de campos del elemento GML, confirmado con `DescribeFeatureType` real (fixture `wfs_describefeaturetype_clasificacion_ref25.xml`) y cruzado contra los campos realmente poblados en 56 features reales distintas (1 de Colmenar + 3 de Villaconejos/Chinchón + 52 del municipio completo de Colmenar).** El elemento `UsoDelSuelo:VPLA_V_CLASIFICACION_REF_25` trae, además de `DS_CLASIF_GEN`/`DS_MUNICIPIO`/`CD_MUNICIPIO` ya conocidos:

| Campo | Tipo (XSD) | Poblado en los 56 features reales observados | Significado confirmado |
| --- | --- | --- | --- |
| `CDID` | `decimal` | Sí, siempre, valor numérico distinto por feature (p. ej. `116387`) | Identificador interno de fila en el sistema IDEM. Sin significado de negocio confirmado más allá de ser un ID. |
| `CD_UNI` | `string` | Sí, siempre (p. ej. `RF_043_58_CLA_0000036`) | Identificador compuesto interno (`RF_<municipio>_<CD_REUR>_CLA_<secuencial>`). **No es un identificador de norma/ordenanza** — es la clave interna de la unidad de clasificación en el sistema IDEM, no una referencia a un instrumento de planeamiento (PGOU, Normas Subsidiarias) con nombre o fecha de aprobación. |
| `CD_MUNICIPIO` / `DS_MUNICIPIO` | `string` | Sí | Ya conocidos. |
| **`FC_REF`** | **`date`** | Sí, siempre, idéntico en todos los features observados del mismo día de consulta (`2025-06-29`) | **Es la fecha de vigencia/referencia del dato de clasificación** — la pregunta explícita del Bloque 1 sobre "fecha de vigencia" tiene aquí su respuesta: sí existe, es un campo de fecha real (no un string libre), y corresponde a cuándo se fijó la versión `REF_25` de la capa (coincide con la fecha de corte 31/12/2025 ya documentada, aunque el valor real observado, `2025-06-29`, es la fecha de la última actualización de ese polígono concreto dentro de esa versión, no la fecha de corte genérica de la capa completa — matiz real, no asumido). |
| `DS_CLASIF_DET` | `string` | Sí, siempre | Clasificación **más granular** que `DS_CLASIF_GEN` (p. ej. `DS_CLASIF_GEN="Suelo No Urbanizable Común"` con `DS_CLASIF_DET="Suelo no urbanizable común"` casi idéntico en unos casos, pero en otros claramente más específico: `DS_CLASIF_GEN="Suelo No Urbanizable Protegido"` con `DS_CLASIF_DET="Suelo No Urbanizable Especialmente Protegido por su valor naturalístico y en defensa del equilibrio ecológico"`). No mencionado en la verificación de la historia 0001; confirmado real en esta pasada. |
| **`CD_SIGLAS`** | `string` | Sí, siempre (p. ej. `SUBNS`, `SNUP`) | **Es el código corto de clasificación** que pedía el Bloque 1 — confirmado real y distinto por tipo de clasificación (`SUBNS` para "Suelo No Urbanizable Común", `SNUP` para "Suelo No Urbanizable Protegido"). |
| `NM_LONGITUD` | `double` | Sí, siempre | Perímetro real del polígono completo de clasificación, en metros (no de la intersección con ninguna parcela). |
| **`NM_AREA`** | **`double`** | Sí, siempre | **Es la superficie real del polígono completo de clasificación**, en m² — la pregunta del Bloque 1 sobre "superficie del polígono" tiene aquí su respuesta. Es la superficie del polígono de clasificación entero (p. ej. `7.37783026716129E7` m² ≈ 73.8 km² para la mancha de "Suelo No Urbanizable Común" que cubre buena parte del término de Colmenar de Oreja), **no** la superficie de la intersección entre ese polígono y una parcela concreta — ese cálculo de intersección es tarea de la capa de reglas futura, no de este campo. |
| `CD_REUR` | `string` | Sí, siempre (p. ej. `58`, `365`, `65`) | Código numérico corto, consistente con el segmento central de `CD_UNI` (p. ej. `CD_UNI="RF_043_58_..."` con `CD_REUR="58"`). Significado exacto no confirmado más allá de esa composición — ningún campo de texto lo explica y no hay autodescripción fiable que consultar (ver lección sobre no confiar en autodescripción). |
| `GEOMETRY1` | `gml:GeometryPropertyType` | Sí, siempre | Geometría real del polígono (`gml:MultiSurface` de uno o más `gml:Polygon`/`gml:LinearRing`/`gml:posList`, mismo patrón GML 3.2 que Catastro). **A diferencia de Catastro, SÍ tiene anillos interiores (huecos) reales** — ver hallazgo 2.1 más abajo, encontrado durante la implementación del cliente, no durante esta verificación. |
| `DS_NOTAS`, `DS_ADJUNTO`, `DS_NOTAS_REF` | `string` (los tres `nillable`) | **No** — ausentes (vacíos) en los 56 features reales observados, sin una sola excepción | Declarados en el esquema (`DescribeFeatureType`) pero nunca poblados en la práctica real verificada. **No existe ningún campo de identificador de norma/ordenanza con nombre o fecha de aprobación de instrumento de planeamiento** (PGOU, Normas Subsidiarias) en esta capa — se buscó explícitamente y la ausencia se documenta aquí, no se asume. Si ese dato existe en IDEM, estaría en otra capa (fuera de alcance de esta historia, ver "Fuera de alcance" de la historia 0011). |

**Hallazgo 2.1 — los polígonos de IDEM SÍ tienen anillos interiores (huecos) reales, a diferencia de Catastro, descubierto durante la implementación del cliente (no durante la verificación del Bloque 1, que no llegó a inspeccionar `gml:interior`).** La feature `VILLACONEJOS`/`Suelo No Urbanizable Común` de `wfs_getfeature_bbox_villaconejos_rustica_margin2m_solape.xml` tiene 1 `gml:exterior` y **14 `gml:interior`** dentro de un único `gml:Polygon`; la feature de Colmenar (`wfs_getfeature_bbox_colmenar_rustica_margin2m.xml`) tiene 1 exterior y 4 interiores. `domain.geometry.Geometry` declara explícitamente, en su propio docstring, que no modela anillos interiores ("ninguna fuente usada hasta ahora los tiene") — deja de ser cierto con esta fuente. El cliente (`adapters/idem/parsing.py`) resuelve esto tomando solo los anillos `gml:exterior` y descartando los `gml:interior`, documentado en el propio parser; `area_m2` no se ve afectado porque viene directo del campo `NM_AREA` del servidor, no se calcula a partir de los anillos. **Riesgo residual explícito:** cualquier render futuro de estos polígonos (p. ej. un mapa en el informe HTML) dibujará el polígono como macizo, sin sus huecos reales — aceptable para esta historia (cliente aislado, sin conectar a ningún render todavía), pero a revisar si una historia futura conecta `LandClassification.geometry` a cualquier visualización.

**Hallazgo 3 — caso real de solape/colindancia entre clasificaciones distintas, encontrado con el bbox de la parcela rústica `99170A90100001` de Villaconejos (geometría real de `tests/fixtures/catastro/wfsCP_villaconejos_rustica_por_centroide.xml`, respuesta original retirada en la historia #45; margen de 2 m).** `GET .../wfs?...&bbox=454553.78,4441392.86,454827.45,4441584.42,EPSG:25830` → `200 OK`, `numberMatched="3" numberReturned="3"` → fixture `wfs_getfeature_bbox_villaconejos_rustica_margin2m_solape.xml`. Los 3 features reales:

1. `DS_MUNICIPIO=VILLACONEJOS`, `DS_CLASIF_GEN=Suelo No Urbanizable Común` (`CD_SIGLAS=SUBNS`).
2. `DS_MUNICIPIO=VILLACONEJOS`, `DS_CLASIF_GEN=Suelo No Urbanizable Protegido` (`CD_SIGLAS=SNUP`, `DS_CLASIF_DET` menciona valor naturalístico/equilibrio ecológico).
3. `DS_MUNICIPIO=CHINCHÓN` (`CD_MUNICIPIO=052`, municipio distinto, también de la Comunidad de Madrid, colindante con Villaconejos), `DS_CLASIF_GEN=Suelo No Urbanizable Común`.

Es decir, el mismo bbox pequeño (parcela real + 2 m) intersecta **tres polígonos de dos clasificaciones generales distintas y dos municipios distintos**. **Confirmado que esto no es un artefacto del margen**: repitiendo la misma petición con margen `0` (bbox exacto de la parcela, sin ningún margen) se obtiene idéntico resultado (`numberMatched="3"`, mismos tres features) — el solape es real y existe en el dato de origen, no es un efecto de haber ensanchado el bbox de consulta. Responde de forma positiva y con evidencia real la pregunta 1 del Bloque 1 de la historia 0011 (no hizo falta forzar ningún caso sintético).

**Hallazgo 4 — bbox sin cobertura: `200 OK` con `FeatureCollection` vacía, idéntico tanto fuera de la Comunidad de Madrid como fuera de España continental.** Dos peticiones reales:

- Bbox en pleno casco de Toledo (fuera de la Comunidad de Madrid, `EPSG:25830`, `bbox=407900,4413900,408100,4414100,EPSG:25830`) → `200 OK`, `numberMatched="0" numberReturned="0"`, cuerpo `<wfs:FeatureCollection .../>` autocerrado, sin ningún `<wfs:member>` → fixture `wfs_getfeature_bbox_fuera_cobertura_toledo.xml`.
- Bbox en el Atlántico, muy al sur de la península (`bbox=200000,3800000,200100,3800100,EPSG:25830`) → idéntico resultado (`200 OK`, 0 features, mismo cuerpo autocerrado).

**No existe ninguna distinción observable entre "fuera de cobertura del servicio" y "hueco real dentro de la cobertura de la Comunidad de Madrid"**: ambos casos reales probados devuelven exactamente la misma forma de respuesta (`200 OK`, `FeatureCollection` vacía, sin código de error ni campo que lo señale). Documentado explícitamente como respuesta negativa a la pregunta 4 del Bloque 1 — no se puede distinguir porque el servicio no lo distingue, igual que ya se confirmó para BOE (`404` idéntico para "fin de semana" y "fecha futura sin publicar", ADR 0008) y BOCM (mismo criterio, ADR 0009): un único tipo de error basta también aquí.

**Endpoints verificados:**

| Endpoint | URL base | Verificación |
| --- | --- | --- |
| WMS | `https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wms` | `confirmado` (sin cambios frente a la pasada de la historia 0001). `GetFeatureInfo` real sobre Colmenar de Oreja y Villaconejos → fixtures ya existentes `getfeatureinfo_colmenar_real.txt`/`getfeatureinfo_villaconejos_real.txt`. **No se usa como método de consulta del cliente** (ver "Fuera de alcance" de la historia 0011: no devuelve geometría de polígono). |
| WFS — `DescribeFeatureType` | `https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?...&request=DescribeFeatureType&typeName=UsoDelSuelo:VPLA_V_CLASIFICACION_REF_25` | `confirmado`, nuevo en esta pasada. → fixture `wfs_describefeaturetype_clasificacion_ref25.xml`. Esquema completo (14 campos + geometría) cruzado contra features reales — ver hallazgo 2. |
| WFS — `GetFeature` con `BBOX` (método de consulta elegido para el cliente) | `https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?service=WFS&version=2.0.0&request=GetFeature&typenames=VPLA_V_CLASIFICACION_REF_25&bbox=minx,miny,maxx,maxy,EPSG:25830` | `confirmado`, nuevo en esta pasada. Caso de una sola clasificación → fixture `wfs_getfeature_bbox_colmenar_rustica_margin2m.xml` (1 feature). Caso de solape real (2 clasificaciones, 2 municipios) → fixture `wfs_getfeature_bbox_villaconejos_rustica_margin2m_solape.xml` (3 features, ver hallazgo 3). Caso sin cobertura → fixture `wfs_getfeature_bbox_fuera_cobertura_toledo.xml` (0 features, ver hallazgo 4). |
| WFS — `GetFeature` con `CQL_FILTER` por municipio (método **descartado** para el cliente, ver hallazgo 0 y "Fuera de alcance" de la historia 0011) | mismo WFS | `confirmado` que sigue funcionando (52/52 reales, re-verificado) → fixture corregida `wfs_getfeature_cql_colmenar_municipio_completo.xml`, sustituye a la fixture truncada de la historia 0001. No se usa en el cliente porque es impreciso frente a una geometría de parcela concreta (no aísla qué polígono(s) cubren exactamente esa parcela) — el bbox de la parcela sí lo hace. |

**Nota para el cliente de planeamiento (historia 0011):** existen múltiples capas de clasificación versionadas (`VPLA_V_CLASIFICACION`, `..._MODIF`, `..._REF_19`, `..._REF_23`, `..._REF_25`); `VPLA_V_CLASIFICACION_REF_25` es la más reciente (datos a 31/12/2025) y la única verificada en esta pasada — las demás quedan fuera de alcance explícito.

#### Verificación de `UsoDelSuelo`: licencia, capa elegida, vigencia y campos (historia #388)

Consultado el 2026-12-01 contra la red real. Fixtures en `tests/fixtures/idem_planeamiento/` (`wfs_getcapabilities_recortado.xml`, `wfs_clasificacion_colmenar_sin_geometria.xml`, `recuentos_por_municipio.json`).

**Licencia (CA1).** `GET https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?service=WFS&request=GetCapabilities` → `200 OK`, legible. `ServiceIdentification` dice literalmente `<ows:Fees>NONE</ows:Fees>` y `<ows:AccessConstraints>CC BY 4.0 Comunidad de Madrid</ows:AccessConstraints>`. Licencia: **CC BY 4.0** (`confirmado` en el servicio, antes `asumido`); atribución literal: «Comunidad de Madrid». El servicio no trae un texto de licencia más largo ni una cláusula de atribución adicional: no se ha leído el texto legal de la CC BY 4.0 de la Comunidad ni el catálogo (`https://idem.comunidad.madrid/catalogocartografia/…`, ficha por capa; es una aplicación de página única que no se pudo leer sin navegador). Una capa derivada se publicaría con esa atribución, pero la decisión de publicar es de #328/#398.

**Qué devuelve cada capa por municipio (CA2).** `GetFeature` WFS 2.0.0 con `CQL_FILTER=CD_MUNICIPIO='<3 dígitos>'`, número de polígonos:

| Municipio | INE | `VPLA_V_CLASIFICACION` | `VPLA_V_CLASIFICACION_REF_25` |
| --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | 23 | **0** |
| Chinchón | 28052 | 60 | 82 |
| Aranjuez | 28013 | 171 | 174 |
| Belmonte de Tajo | 28019 | 37 | 41 |
| Villaconejos | 28170 | 25 | 27 |
| Villarejo de Salvanés | 28180 | 39 | 51 |
| Valdelaguna | 28157 | 49 | 49 |

(Nombres según `DS_MUNICIPIO` de la propia capa; los códigos son los de `HITO_MUNICIPALITY_CODES`.) `REF_25` **no devuelve Colmenar de Oreja**: ni por `CD_MUNICIPIO='043'` ni por `DS_MUNICIPIO='COLMENAR DE OREJA'` (0 y 0), ni por bbox del término (`449341,4431623,470702,4442906,EPSG:25830`: 103 polígonos, todos de municipios vecinos; ninguno de Colmenar). La capa base `VPLA_V_CLASIFICACION` sí lo devuelve (por bbox del término, 128 polígonos de 9 municipios, entre ellos `COLMENAR DE OREJA`). El 2026-10-16 `REF_25` sí tenía Colmenar (52 polígonos, hallazgo 0 de la historia 0011): el servicio ha cambiado.

**Elección justificada.** Para Colmenar de Oreja, la única capa utilizable hoy es `VPLA_V_CLASIFICACION` (base). Además, `REF_25` no trae los campos de instrumento y fechas (`DS_DOCU`, `FC_AC`, `FC_BOCM`, `FC_BOE`, `DS_PLANEAM_GRAL`, `DS_LEY`: cero valores en los 6 municipios donde responde), que la base sí trae en los 7. Se elige la **base** para los 7 municipios, con un solo esquema y con vigencia declarada; `REF_25` (datos a 31/12/2025) solo sería más reciente en seis municipios y sin instrumento ni fecha, así que no permite decir qué documento se está leyendo. Cada polígono publicado debería llevar su instrumento y fecha; la elección se revisa si `REF_25` vuelve a incluir Colmenar y esos campos.

**Colmenar de Oreja: instrumento y campos de fecha (CA3).** La capa base da en los 23 polígonos: `DS_DOCU=NORMAS SUBSIDIARIAS`, `DS_PLANEAM_GRAL=MATRIZ`, `DS_LEY=CM Ley 4/1984, E RDL 1/1992`, `FC_AC=1985-01-30Z` (aprobación definitiva, acuerdo), `FC_BOCM=1985-02-21Z`, `FC_BOE=1985-06-13Z`. Los otros seis municipios tienen un solo instrumento cada uno (Aranjuez Plan General 1996-09-04; Chinchón NNSS 1985-05-22; Belmonte NNSS 1999-02-03; Villaconejos NNSS 1984-11-14; Villarejo de Salvanés NNSS 2003-03-19; Valdelaguna NNSS 1999-02-03). **Esos campos dan la fecha del instrumento de la capa, no su vigencia actual**: la capa no dice si hay modificaciones o un plan posterior. Campos de la capa base (verificados con las 23 features): `CDID`, `CD_MUNICIPIO`, `DS_MUNICIPIO`, `CD_REUR`, `DS_CLASIF_DET`, `DS_CLASIF_GEN`, `CD_SIGLAS`, `NM_LONGITUD`, `NM_AREA`, `GEOMETRY1` (`MultiSurface`, EPSG:25830, con anillos interiores), `FC_AC`, `FC_BOCM`, `FC_BOE`, `DS_DOCU`, `DS_PLANEAM_GRAL`, `DS_LEY`, `DS_NOTAS`. Las fechas llevan sufijo `Z`.

Instrumento de Colmenar según el documento primario: **no leído**. Canales: (a) el BOCM del 1985-02-21 no se pudo localizar (la URL con el patrón actual `…/CM_Orden_BOCM/1985/02/21/…` da `404`, y `https://www.bocm.es/boletines.php?fecha=1985-02-21` también); queda pendiente de buscar en la hemeroteca del BOCM; (b) una búsqueda web del 2026-12-01 (`Colmenar de Oreja plan especial regularización parcelaciones ilegales Normas Subsidiarias BOCM`) no devolvió ningún documento primario sobre un plan especial de regularización: solo un plan especial de infraestructuras de abastecimiento (BOCM 2024-07-10) y proyectos energéticos, ajenos a la regularización. **No localizado no significa que no exista**: la existencia de un plan especial de regularización posterior a 1985 queda abierta, sin dato en las fuentes consultadas. Los datos de la capa se citan como «Normas Subsidiarias, aprobación 1985-01-30, BOCM 1985-02-21, según la capa IDEM».

**Lectura por municipio completo (historia #398).** Consultado el 2026-12-02: `GetFeature` con `typenames=UsoDelSuelo:VPLA_V_CLASIFICACION` y `CQL_FILTER=CD_MUNICIPIO='043'` (código de 3 dígitos = INE sin el prefijo 28) devuelve `numberMatched` = `numberReturned` con geometría en EPSG:25830 (23 polígonos en Colmenar), fixtures reales `wfs_clasificacion_municipio_28043.xml`, `_28052.xml` y `_28157.xml` (las de los otros cuatro municipios no se graban: pesan y el recuento está en `recuentos_por_municipio.json`). Valores de `DS_CLASIF_GEN` vistos en los siete municipios: «Suelo Urbano», «Suelo Urbano (APLAZADO)», «Suelo Urbano Consolidado», «Suelo Urbano No Consolidado» (con «(INCORPORADO)»), «Suelo Urbanizable» (también «Programado» y «No Programado»), «Suelo Apto Para Urbanizar», «Suelo No Urbanizable Común» (con «(APLAZADO)») y «Suelo No Urbanizable Protegido». La categoría cerrada sale de ahí (`classify_planning`); un valor nuevo hace fallar el comando. La capa trae anillos interiores (huecos) que se conservan desde #494 (ADR 0116; `formato: "planeamiento@2"`): cada `gml:Polygon` del `MultiSurface` es una parte con su exterior y sus huecos. En la fixture de Colmenar (23 polígonos) el punto interior de cada polígono `urbano` y `parcelacion_catalogada` cae solo en el suyo (sin solapes reales).

**Parcelaciones catalogadas y fixture (CA4).** El campo `DS_CLASIF_DET` trae el valor `No urbanizable incluido en Catalogo de parcelaciones ilegales` (sin tilde en «Catalogo»; en `DS_CLASIF_GEN` esos polígonos son `Suelo No Urbanizable Común`, siglas `SUBNS`). Recuento de polígonos con ese valor (fixture `recuentos_por_municipio.json`): Colmenar de Oreja 3 (de 23); los otros seis municipios, 0, en la capa base y en `REF_25`. Los 23 polígonos de Colmenar están en `wfs_clasificacion_colmenar_sin_geometria.xml` (sin geometría, para no pesar). Que un polígono figure en el catálogo es un dato de planeamiento de 1985; no es un dato de parcelas ni de personas.

**Publicación (#401, ADR 0119).** El 2026-12-06 se regeneraron los derivados de los 7 municipios con red (`planeamiento-municipios --ambito`, IDEM y límites del IGN respondieron desde Actions) y se publicaron con `publicar-capas --capa planeamiento --ambito` en `site/datos/planeamiento/<ine>.geojson` (EPSG:4326, 6 decimales, con huecos). Por feature solo `categoria`, `texto_oficial` (literal de IDEM: `DS_CLASIF_DET` o, si está vacío, `DS_CLASIF_GEN`), `instrumento` (`DS_DOCU`), `fecha_instrumento` (`FC_AC`) y `fecha_consulta`. Ninguno pasó del umbral de 3 000 000 bytes (sin simplificar). Dos polígonos dejaron de ser válidos al reproyectar y redondear y se repararon de forma determinista: `103134` (Colmenar) y `93738` (Chinchón); en el segundo, `make_valid` cortaba una astilla de unos 0,00004 m² que el redondeo deja sin área y se descarta.

| Municipio | INE | Features | Categorías | Huecos | Bytes |
| --- | --- | --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | 23 | urbano 13, urbanizable 2, no_urbanizable 5, parcelacion_catalogada 3 | 15 | 175 879 |
| Aranjuez | 28013 | 171 | urbano 8, urbanizable 10, no_urbanizable 153 | 9 | 1 922 992 |
| Chinchón | 28052 | 60 | urbano 5, no_urbanizable 55 | 5 | 164 050 |
| Belmonte de Tajo | 28019 | 37 | urbano 1, urbanizable 3, no_urbanizable 33 | 1 | 117 937 |
| Villaconejos | 28170 | 25 | urbano 1, no_urbanizable 24 | 14 | 68 033 |
| Villarejo de Salvanés | 28180 | 39 | urbano 2, urbanizable 6, no_urbanizable 31 | 8 | 240 711 |
| Valdelaguna | 28157 | 49 | urbano 4, urbanizable 5, no_urbanizable 40 | 0 | 130 833 |

Colmenar tiene exactamente 3 features `parcelacion_catalogada` (`103128`, `103129`, `103131`) con `texto_oficial` = `No urbanizable incluido en Catalogo de parcelaciones ilegales`, `instrumento` = `NORMAS SUBSIDIARIAS` y `fecha_instrumento` = `1985-01-30`; ningún otro municipio tiene esa categoría.

---

## PNOA — ortofoto actual e histórica (IGN/CNIG)

- **Protocolo:** WMS 1.3.0 (dos servicios separados: actual e histórico).
- **Autenticación:** ninguna.
- **Formato de respuesta:** `image/jpeg` (GetMap); XML (GetCapabilities).
- **CRS nativo:** `EPSG:25830` entre los CRS soportados (ambos servicios).
- **Licencia:** CC BY 4.0 (`confirmado`, historia 0021): Orden FOM/2807/2015, `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`; `GetCapabilities` declara `CC BY 4.0 scne.es`.
- **Estado:** `confirmado`.

**Endpoints verificados:**

| Endpoint | URL base | Verificación |
| --- | --- | --- |
| WMS actual | `https://www.ign.es/wms-inspire/pnoa-ma` | `confirmado`. `GetCapabilities` → fixture `wms_pnoa_actual_getcapabilities.xml`. Capa: `OI.OrthoimageCoverage`. `GetMap` real sobre Colmenar de Oreja (bbox EPSG:25830) → fixture `getmap_colmenar_actual.jpg`, imagen JPEG 512×512 real recibida. |
| WMS histórico | `https://www.ign.es/wms/pnoa-historico` | `confirmado`. `GetCapabilities` → fixture `wms_pnoa_historico_getcapabilities.xml`. Capas anuales `PNOA2004` a `PNOA2024`, más vuelos anteriores (`AMS_1956-1957`, `Interministerial_1973-1986`, `Nacional_1981-1986`). `GetMap` real con capa `PNOA2004` sobre el mismo bbox de Colmenar de Oreja → fixture `getmap_colmenar_2004.jpg`, imagen JPEG real recibida. **Cabecera `Accept-Encoding` (2026-12-02, historia #519)**: con `Accept-Encoding: gzip, deflate` (lo que envía `requests` por defecto) el servidor puede dar **500** en ventanas concretas: `GetMap` de `PNOA2009` sobre Aranjuez (`440167,4427767,440679,4428279`, 1024×1024, `image/jpeg`) falló así en la pasada local de #459 y dio 200 con `identity`. Por eso los clientes de imágenes del IGN (`pnoa.client`, `ign_historic.adapter`, `evidence.pnoa_png`) piden `Accept-Encoding: identity`; un JPEG o un PNG ya va comprimido, así que no cuesta nada. |

**Implicación para el módulo de datación:** la serie histórica real empieza en 1956 y tiene cobertura anual completa desde 2004 — mejor granularidad de la que asumía `docs/vision.md` ("~cada pocos años").

### WMTS (visor, historia #85) — `confirmado`

Mapa base del visor estático (`site/config.js`, ADR 0037). Verificado por el arquitecto y de nuevo por el desarrollador el 2026-11-26, con peticiones reales (`User-Agent: parcel-intel-verificacion/0.1`).

- **Servicio:** WMTS 1.0.0 `https://www.ign.es/wmts/pnoa-ma`, capa `OI.OrthoimageCoverage`, estilo `default`, `tilematrixset=GoogleMapsCompatible` (EPSG:3857, el de Leaflet por defecto), `image/jpeg`, niveles 0-19.
- **Solo KVP:** el `GetCapabilities` declara `<ows:Value>KVP</ows:Value>` y no trae `ResourceURL` REST. Plantilla usada: `https://www.ign.es/wmts/pnoa-ma?service=WMTS&request=GetTile&version=1.0.0&layer=OI.OrthoimageCoverage&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}`.
- **Petición real:** `GetCapabilities` → 200 (116.001 bytes en la pasada del arquitecto; 112.782 bytes en la del desarrollador, fixture `tests/fixtures/pnoa/wmts_pnoa_ma_getcapabilities.xml`). `GetTile` z=15 x=16075 y=12392 → `200 image/jpeg`, 22.052 bytes, `geowebcache-tile-bounds` −377904,67 / 4880962,88 − −376681,68 / 4882185,87 (EPSG:3857), casco urbano de Colmenar de Oreja → fixture `tests/fixtures/pnoa/wmts_pnoa_ma_colmenar_z15.jpg` (no se publica en `site/`). z=19 también responde (`200 image/jpeg`).
- **Cabeceras útiles:** `access-control-allow-origin: *`, `cache-control: max-age=31536000`, servido por CloudFront. Sin clave ni `Referer`.
- **Licencia:** `ows:AccessConstraints` = `CC BY 4.0 scne.es`; `ows:Fees` = `No se aplican condiciones` (no es la licencia, lección 0021). La licencia es la del documento del IGN (`https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`), CC BY 4.0, con atribución visible junto a los datos. No se encontró ninguna condición que limite su uso en un visor web público.
- **Atribución exacta** (tabla de productos del SCNE, `https://www.scne.es/tablaProductos.php`, leída en bruto el 2026-11-26). El servicio combina el PNOA de máxima actualidad a escalas grandes y el mosaico Sentinel-2 a escalas pequeñas:
  - fila «Ortofotos PNOA anuales», producto `PNOA`, fecha `2023` → `PNOA 2023 CC-BY 4.0 scne.es` (vuelo de julio de 2023 en el ámbito: `GetFeatureInfo` de `OI.MosaicElement` en Colmenar `467400,4441800,467800,4442200` EPSG:25830 → «Fecha 2023-07», repetido el 2026-11-26);
  - fila «MosaicoSentinel2», fecha `2018-2026` → `MosaicoSentinel2 2018-2026 CC-BY 4.0 ign.es`.
  Las teselas se muestran sin transformar, así que va la forma sin «Obra derivada de». El visor muestra las dos siempre.
- **IGN-Base** (`https://www.ign.es/wmts/ign-base`): desde la historia #185 se usa su capa `IGNBase-gris` como fondo cartográfico del visor (ver la sección siguiente). La ortofoto sigue siendo el otro fondo.
- **Caducidad del año:** la tabla del SCNE ya lista un vuelo PNOA 2024 con la Comunidad de Madrid entre los organismos, pero el servicio sigue sirviendo 2023-07 en Colmenar. Cuando cambie, el criterio `[integración]` CA10 de `tests/acceptance/test_historia_85.py` falla y hay que actualizar `NOTICE`, este registro y `site/config.js` juntos.

### WMTS IGN-Base gris (visor, historia #185, ADR 0051) — `confirmado`

Fondo cartográfico del visor para la vista de España y alternativa a la ortofoto. Verificado el 2026-11-27 con peticiones reales (`User-Agent: paso-comun-verificacion/0.1`).

- **Servicio:** WMTS 1.0.0 `https://www.ign.es/wmts/ign-base`, capa `IGNBase-gris` (título «Callejero gris»), estilo `default`, `GoogleMapsCompatible`, solo `image/jpeg`, niveles 0-20. Solo KVP. Plantilla: `https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBase-gris&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}`.
- **Peticiones reales:** `GetCapabilities` → 200, 150.325 bytes (fixture `tests/fixtures/ign_base/wmts_ign_base_getcapabilities.xml`; capas `IGNBase-gris`, `IGNBaseTodo`, `IGNBaseTodo-nofondo`, `IGNBaseOrto`, `IGNBaseSimplificado`). `GetTile` z=6 fila 24 col 31 (centro y sureste peninsular) → `200 image/jpeg`, 9.460 bytes (fixture `tests/fixtures/ign_base/wmts_ignbase_gris_z6.jpg`, no se publica en `site/`). z=15 sobre Colmenar → `200 image/jpeg`, 11.273 bytes; z=17 → 200. Un nombre que no existe (`IGNBaseTodo-gris`) da **400** `text/xml`, no una imagen.
- **Cabeceras:** `access-control-allow-origin: *`, `cache-control: max-age=31536000`. Sin clave ni `Referer`.
- **Licencia:** `ows:AccessConstraints` = `CC BY 4.0 scne.es` (`ows:Fees` = `No se aplican condiciones`, que no es la licencia, lección 0021). La licencia es la del documento del IGN (`https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`), CC BY 4.0, con atribución visible junto a los datos.
- **Atribución:** la tabla de productos del SCNE (`https://www.scne.es/tablaProductos.php`, leída en bruto el 2026-11-27) **no lista IGN-Base** como producto; IGN-Base combina varios productos del SCNE. El visor muestra el identificador de la capa y la atribución declarada por el servicio, sin completar el formato del SCNE: `IGNBase-gris CC BY 4.0 scne.es`. Formato «<producto> <fecha> CC-BY 4.0 scne.es»: pendiente de verificar.
- **Conclusión:** **Publicar** (las teselas se muestran sin transformar), con esa atribución siempre visible mientras el fondo esté activo.
- **Rótulos sobre la ortofoto (`IGNBaseOrto`, «Callejero para imagen»)**: mismo servicio y licencia; PNG RGBA transparente con nombres de población, carreteras y su numeración. Peticiones reales del 2026-11-27: z=11 fila 774 col 1004 → `200 image/png`, 15.824 bytes; z=13 fila 3098 col 4018 (Colmenar de Oreja y la M-318) → 6.410 bytes (fixture `tests/fixtures/ign_base/wmts_ignbaseorto_z13.png`); z=15 sobre el casco → 7.311 bytes. Niveles 0-20 en `GoogleMapsCompatible`. El visor la pone encima de la ortofoto, en escala de grises (sus carreteras en naranja claro se confundirían con las vías pecuarias) y por debajo de los trazados. Atribución, con el mismo criterio que `IGNBase-gris`: `IGNBaseOrto CC BY 4.0 scne.es`.
- **Nombres duplicados en `IGNBaseOrto` a zoom 14 (historia #1135, 2026-12-31)**: las teselas del nivel 14 traen dibujados dos veces algunos nombres («Colmenar de Oreja» sale doble); a 13 y 15 salen una vez. Es del propio servicio, no de una segunda capa (la ortofoto PNOA no lleva rótulos). El visor no pide `tilematrix=14`: escala las de 13 (`NIVELES_ROTULOS_DUPLICADOS` de `site/mapa.js`). Si aparece en otro nivel, se añade ahí y se anota aquí.

### Imágenes de comparación (historia #120, ADR 0042) — `confirmado`

Verificación para el ADR 0042 (ventanas de un tramo y franjas de vuelo). Peticiones reales del 2026-11-26 con `User-Agent: parcel-intel-verificacion/0.1`, hechas por el arquitecto y repetidas por el desarrollador (`PNOA2023` y `PNOA2010`, 20:26 UTC) con el mismo resultado. Las respuestas **no se versionan**: las fixtures del adapter de ventanas las grabará su propia historia (ADR 0042 §8).

- **Ventana**: rural de Colmenar de Oreja, `bbox=467344,4441744,467856,4442256` (EPSG:25830, 512 m de lado), `width=height=1024` (0,5 m por píxel), `format=image/jpeg`, WMS 1.3.0.
- **URL canónica** (la que construye `CachedRawFetcher`, parámetros ordenados y codificados), probada tal cual: `https://www.ign.es/wms/pnoa-historico?bbox=467344%2C4441744%2C467856%2C4442256&crs=EPSG%3A25830&format=image%2Fjpeg&height=1024&layers=PNOA2023&request=GetMap&service=WMS&styles=&version=1.3.0&width=1024`. Las demás filas cambian solo `layers` (y la del servicio actual, la URL base `https://www.ign.es/wms-inspire/pnoa-ma`).

| Servicio y capa | Respuesta | Bytes | sha256 |
| --- | --- | --- | --- |
| `pnoa-historico` `PNOA2023` | 200 `image/jpeg`, empieza por `ff d8` | 243.158 | `a68b31370c9c6ab19329be1a712136698930262b824a823a29bbf54c88ea621b` (idéntico en las dos peticiones del arquitecto, con la URL canónica y en la repetición del desarrollador) |
| `pnoa-ma` `OI.OrthoimageCoverage` | 200 `image/jpeg` | 228.719 | no anotado |
| `pnoa-historico` `PNOA2017` | 200 `image/jpeg` | 167.525 | no anotado |
| `pnoa-historico` `PNOA2009` | 200 `image/jpeg` | 238.891 | no anotado |
| `pnoa-historico` `SIGPAC` | 200 `image/jpeg` | 155.801 | no anotado |
| `pnoa-historico` `OLISTAT` | 200 `image/jpeg` | 140.609 | no anotado |
| `pnoa-historico` `AMS_1956-1957` | 200 `image/jpeg`, caminos de 1956 visibles | 158.660 | no anotado |
| `pnoa-historico` `PNOA2010` (sin vuelo sobre Madrid) | 200 `image/jpeg`, imagen **blanca**, sin error | 6.427 | no anotado |
| `pnoa-historico` `PNOA2023`, ventana de 200 m `467500,4441900,467700,4442100` a 400 px | 200 `image/jpeg` | 41.968 | no anotado |

- **Respuestas sin cobertura**: el WMS no da error cuando el vuelo no cubre la ventana; devuelve una imagen blanca. `PNOA2010` a 1024 px pesa 6.427 bytes; la fixture ya existente `tests/fixtures/pnoa/getmap_colmenar_2004.jpg` (`PNOA2004`, 512 px) es también blanca, de 1.819 bytes. Bytes por píxel: imágenes blancas 0,0061–0,0069; imágenes reales 0,061–0,262 (la más baja, el AMS a 512 px de la fixture de parcela, 16.099 bytes). De ahí el umbral `< 0,02` bytes por píxel del ADR 0042 §3. Los vuelos `Interministerial_1973-1986` y `Nacional_1981-1986` dan un `GetMap` transparente de 334 bytes (sección «PNOA — vuelos reales sobre el ámbito»).
- **Cabeceras** de `pnoa-historico` (`GetMap` de `PNOA2023`): `content-type: image/jpeg`, `access-control-allow-origin: *`, `cache-control: max-age=31536000`, `expires` a un año, servido por CloudFront (`x-cache`, `via`). Sin clave ni `Referer`. Un `<img>` no necesita CORS; si se dibujase en un `canvas`, también valdría.
- **Capas**: el `GetCapabilities` histórico (fixture `wms_pnoa_historico_getcapabilities.xml`) trae, además de `PNOA2004`…`PNOA2024`, `AMS_1956-1957`, `Interministerial_1973-1986` y `Nacional_1981-1986`, las capas `SIGPAC` y `OLISTAT`, que se usan en la franja 1997-2003.
- **Atribuciones literales del SCNE** de cada vuelo usado (tabla de productos, `https://www.scne.es/tablaProductos.php`, leída en bruto el 2026-11-26). Con la imagen remuestreada y el trazado encima, el visor y el dossier las muestran precedidas de «Obra derivada de» (ADR 0042 §5):
  - `Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es` — **el AMS no es del IGN**: su atribución nombra al Centro Geográfico del Ejército de Tierra;
  - `Orto-SIGPAC 1997-2003 CC-BY 4.0 scne.es`;
  - `Orto-OLISTAT 1997-1999 CC-BY 4.0 scne.es`;
  - `PNOA 2006 CC-BY 4.0 scne.es`, `PNOA 2009 CC-BY 4.0 scne.es`, `PNOA 2011 CC-BY 4.0 scne.es`, `PNOA 2014 CC-BY 4.0 scne.es`, `PNOA 2017 CC-BY 4.0 scne.es`, `PNOA 2020 CC-BY 4.0 scne.es` y `PNOA 2023 CC-BY 4.0 scne.es`.
- **Fixtures del adapter de ventanas (historia #124)**, grabadas el 2026-11-26 con `User-Agent: parcel-intel-verificacion/0.1` en `tests/fixtures/pnoa/`. Ventana de 224 m de Colmenar de Oreja, `bbox=469928,4439888,470152,4440112` (EPSG:25830), `width=height=448`, mismos parámetros que la URL canónica de arriba (cambia `layers`):

  | Fixture | Capa | Respuesta | Bytes | Bytes/píxel |
  | --- | --- | --- | --- | --- |
  | `window_224_pnoa2023.jpg` | `PNOA2023` | 200 `image/jpeg` | 44.674 | 0,223 |
  | `window_224_ams.jpg` | `AMS_1956-1957` | 200 `image/jpeg` | 27.053 | 0,135 |
  | `window_224_sigpac.jpg` | `SIGPAC` | 200 `image/jpeg` | 32.908 | 0,164 |
  | `window_224_pnoa2010_blanca.jpg` | `PNOA2010` (sin vuelo) | 200 `image/jpeg`, **blanca** | 1.459 | 0,0073 |
  | `window_capa_inexistente_serviceexception.xml` | `NOEXISTE` | 200 `text/xml`, `ServiceException code="LayerNotDefined"` | 554 | — |

  Un `ServiceException` llega con **200**, no con un error HTTP: solo la cabecera JPEG lo distingue. `OLISTAT` no tiene fixture propia (la ventana no se pidió); el test de #124 lo sirve con la de `SIGPAC` y solo comprueba que el vuelo se acepta. CA8 de #124 (`PNOA2023` real, `PNOA2010` sin cobertura) pasó contra la red real el 2026-11-26.
- **PNOA en PNG para la evidencia de trazados históricos (historia #140, ADR 0043)**, `confirmado` el 2026-11-26 con `User-Agent: parcel-intel-verificacion/0.1`. Sin Pillow no se lee JPEG, así que el panel de PNOA se pide a `pnoa-ma` en PNG (el `pnoa-historico` da 502 en PNG).
  - **URL canónica** (la que construye `CachedRawFetcher`, parámetros ordenados y codificados; es la ventana de `T003` de la unidad sintética `280075-w1`): `https://www.ign.es/wms-inspire/pnoa-ma?bbox=466400%2C4439749%2C467201%2C4440453&crs=EPSG%3A25830&format=image%2Fpng&height=352&layers=OI.OrthoimageCoverage&request=GetMap&service=WMS&styles=&version=1.3.0&width=400`.
  - **Respuesta**: `200 image/png`, **369.049 bytes**, sha256 `5134e3f3a768c2f471566ad5a4bcab9f963b24ee8aa66ff63128ca5fc995c063`, 400 × 352 px. **Tipo de color 2 (RGB), 8 bits por canal, no entrelazado**, todas las filas con filtro 0 y 47 bloques `IDAT`; el decodificador propio (`adapters/evidence/png.py`) la lee. Es la fixture `tests/fixtures/caminos/planimetrias/historico/pnoa_ma_280075-w1_T003.png`. La primera prueba (200 × 200 px, `466200,4439450,466400,4439650`) dio 104.085 B.
  - CA10 de #140 (`pytest -m integration tests/acceptance/test_historia_140.py`) vuelve a pedirla a la red real y la decodifica.
  - Atribución de la evidencia: `Obra derivada de PNOA 2023 CC-BY 4.0 scne.es` (ADR 0043), con licencia `CC BY 4.0`.
- **Estabilidad de bytes por servidor (historia #385)** — medición del 2026-11-29, 22:14–22:30 UTC, desde GitHub Actions con `User-Agent: paso-comun-verificacion/0.1` y 6,5 s entre peticiones a un mismo servidor. Ventana de CA7 de #122: `bbox=469928,4439888,470152,4440112` (EPSG:25830), 448 × 448 px, URL canónica del manifiesto que dio `imagenes-comparacion` con red en ese momento. Cada franja se pidió 12 veces con la URL canónica y, en el IGN, otras 12 con un parámetro extra distinto por petición (`m385=<marca>`) para saltar CloudFront y llegar al origen. Sin errores: las 168 respuestas fueron 200. Las respuestas se guardaron en una carpeta temporal fuera de git y se borraron; no se versionan.

  | Servidor y capa (franja) | Peticiones | sha256 distintos | Igual al del manifiesto | Cabeceras que cambian |
  | --- | --- | --- | --- | --- |
  | IGN `pnoa-historico` `AMS_1956-1957` (1956-1957) | 12 + 12 al origen | 1 (`768956d2260b…`, 27.053 B) | 24 de 24 | `age`, `via` (CloudFront); al origen, `via` y `date` |
  | IGN `SIGPAC` (1997-2003) | 12 + 12 al origen | 1 (`3520202c03d9…`, 32.908 B) | 24 de 24 | ídem |
  | IGN `PNOA2009` (2006-2011) | 12 + 12 al origen | 1 (`ec50e5db51c7…`, 43.930 B) | 24 de 24 | ídem |
  | IGN `PNOA2017` (2014-2020) | 12 + 12 al origen | 1 (`48b0dedf37c4…`, 29.646 B) | 24 de 24 | ídem |
  | IGN `PNOA2023` (reciente) | 12 + 12 al origen | 1 (`cf351511caae…`, 44.674 B) | 24 de 24 | ídem |
  | IDEM `fotosAereasHistoricas_1970-1979_orto-1975-ed50` (1975) | 12 | **2**: `d62afda79b91…` 257.201 B ×10, `89ce55180c85…` 236.522 B ×2 | 10 de 12 | `last-modified`, `content-length`, `date` |
  | IDEM `fotosAereasHistoricas_1990-1999_orto-1991-ed50` (1991) | 12 | **3**: `59225586162b…` 206.010 B ×7, `2708766e6fcc…` 211.808 B ×4, `16bb92d77b95…` 216.616 B ×1 | 7 de 12 | `last-modified`, `content-length`, `date` |

  - **IGN**: `server: Apache/2.4.6 (CentOS) mod_fcgid/2.3.9`, `cache-control: max-age=31536000`, sin `etag` ni `last-modified`; con la URL canónica, `x-cache: Hit from cloudfront` (con `age` de unos 255.000 s); con el parámetro extra, `Miss from cloudfront` (respuesta del origen). Los sha256 de `AMS_1956-1957`, `SIGPAC` y `PNOA2023` son los de las fixtures `window_224_ams.jpg`, `window_224_sigpac.jpg` y `window_224_pnoa2023.jpg`, grabadas el 2026-11-26. **Conclusión: `bytes_identicos`** (observado, no garantizado por el IGN).
  - **IDEM**: siempre `200 image/png`, `cache-control: max-age=86400`, sin `server`, `etag`, `age`, `via` ni `x-cache` (sin CDN). `last-modified` alterna entre dos fechas (24 y 25 de marzo de 2026, al menos dos servidores detrás), pero la variante de bytes **no** depende de él: en 1975 y en 1991 cada variante sale con las dos fechas. Decodificadas con `adapters/evidence/png.py::decode_png` (las variantes y el cuerpo de la caché cruda del manifiesto): todas 448 × 448, RGB de 8 bits, sin entrelazar, solo `IHDR`, `IDAT` (26 a 32 bloques) e `IEND`, y no blancas según `is_blank`. Entre cada par de variantes (y frente a la caché): **0 píxeles distintos de 200.704**, diferencia absoluta máxima 0 y media 0 en los tres canales. Lo que cambia es solo la compresión de `IDAT`. **Conclusión: `solo_codificacion`** (píxeles idénticos). El sha256 de la IDEM no se compara nunca con la red; el test CA7 de #122 compara los píxeles decodificados (ADR 0042, enmienda del 2026-11-29).
  - Medición previa del arquitecto, 20:15–20:35 UTC del mismo día (10 peticiones por capa de la IDEM, 12 + 10 al origen en el IGN), con el mismo resultado: un sha256 por capa en el IGN, dos variantes en 1975 y en 1991 en la IDEM. Los dos sha256 de 1991 que vio la PR #380 (`59225586162b…` y `2708766e6fcc…`) son dos de estas variantes: aquel fallo de CA7 era de la IDEM, no del IGN.
- **Teselas en EPSG:3857 para la cortina del visor (historia #864, ADR 0161; medido el 2026-12-22)**. `GetMap` de 256 px en `EPSG:3857` sobre el casco de Colmenar de Oreja (`bbox=-376816,4881358,-376205,4881969`, ~zoom 16):
  - **IGN `pnoa-historico`**: `AMS_1956-1957` → 200 `image/jpeg`, 12.923 B, `access-control-allow-origin: *`; `PNOA2023` también 200. El `GetCapabilities` declara `EPSG:3857`. Es el único servidor que usa la cortina (lista blanca `SERVIDOR_CORTINA` de `site/cortina.js`).
  - **IDEM `visorcartografia2`** (capas `1975` y `1991`): el `GetMap` en 3857 **responde** 200 `image/png` de unos 121 KB por tesela (76 KB en `image/jpeg`), con CORS abierto y `cache-control: max-age=86400`, y la imagen queda algo desplazada respecto a la del IGN; pero su `GetCapabilities` (939.545 B) **no declara `EPSG:3857`** (solo 25830, 4326, 23030 y 32630). Sin CRS declarado y con teselas diez veces más pesadas, los vuelos de la IDEM **no entran en la cortina**; siguen en el reproductor de #862, que pide imágenes en 25830.
  - **Rótulos `IGNBaseOrto`** (WMTS `ign-base`): a zoom 5 y 6, las teselas del borde de la vista de España (mar, Francia, África) dan 400 `text/xml` y el navegador las bloquea (`ERR_BLOCKED_BY_ORB`); desde el zoom 7 no se vio ningún fallo. El visor pide los rótulos desde el 7 (`ROTULOS_ZOOM_MINIMO` de `mapa.js`).
- **Sin fuentes nuevas ni licencias nuevas**: todo es PNOA (actual e histórico), CC BY 4.0, ya en la tabla resumen de licencias, que no cambia (`NOTICE`, historia #43). `NOTICE` recogerá estas atribuciones cuando se publique la primera imagen (#103).

---

## BOE

Re-verificado el 2026-10-15 **en detalle** para la historia 0008 (ingesta diaria con filtro por texto) — la pasada original de la historia 0001 solo confirmó que el endpoint responde; esta pasada inspecciona el esquema exacto del JSON (necesario antes de fijar cualquier `TypedDict` de parsing, siguiendo la lección registrada tras la historia 0001) y hace peticiones reales nuevas para los casos de error.

- **Protocolo:** REST/JSON (API de datos abiertos, sumario diario).
- **Autenticación:** ninguna.
- **Cabecera obligatoria:** `Accept: application/json`. **Hallazgo nuevo:** sin esta cabecera (p. ej. con el `Accept: */*` por defecto de `curl`), el servicio responde `400 Bad Request` con cuerpo XML (`"No soportado ningún mime type de la cabecera Accept."`) **incluso para un día con sumario real** — no es un detalle opcional de negociación de contenido, es un requisito duro para obtener JSON en absoluto. No documentado en ningún `GetCapabilities` ni autodescripción; solo se descubrió con la petición real.
- **Formato de respuesta:** JSON en el caso de éxito (`200`, con la cabecera anterior). **XML en todos los casos de error** (`400`, `404`), igual con `Accept: application/json` puesto — el servicio ignora el `Accept` pedido al fallar y siempre devuelve XML de error. Un cliente que solo intente `json.loads` en cualquier respuesta sin mirar antes el código de estado HTTP fallaría al parsear el cuerpo de un día sin sumario.
- **CRS:** no aplica (fuente no geoespacial).
- **Licencia:** `confirmado` (historia #187, ADR 0060). Ver «Licencia de reutilización» al final de esta sección.
- **Estado:** `confirmado` para la obtención del sumario diario (esquema exacto incluido) y para los códigos de error de "sin sumario"/"fecha inválida"; `asumido` para el filtrado por municipio (sigue sin existir ningún parámetro server-side).

**Endpoint y casos de estado, todos verificados con petición real (2026-10-15):**

| Caso | Petición | Resultado real |
| --- | --- | --- |
| Día con sumario | `GET /datosabiertos/api/boe/sumario/20261015` con `Accept: application/json` | `200 OK`, `Content-Type: application/json`, cuerpo JSON completo → fixture ya existente `sumario_hoy.json` (247 KB). |
| Día sin sumario (fin de semana: domingo 2026-10-11) | igual, con `Accept: application/json` | `404 Not Found`, `Content-Type: application/xml`, cuerpo `<response><status><code>404</code><text>La información solicitada no existe</text></status><data/></response>`. |
| Día futuro sin sumario publicado todavía (2027-12-31) | igual | `404 Not Found`, mismo cuerpo XML que el caso anterior — el servicio no distingue "fin de semana/festivo" de "fecha futura": ambos son el mismo código y el mismo mensaje. Un solo tipo de error basta para los dos. |
| Fecha con formato de calendario inválido (`20261332`, día/mes fuera de rango) enviada tal cual al servidor | igual | `400 Bad Request`, `Content-Type: application/xml`, cuerpo `<response><status><code>400</code><text>El parámetro fecha no cumple el formato.</text></status><data/></response>` — confirma que el servidor también valida, pero el AC de la historia exige que el cliente nunca llegue a mandar esta petición (validación de formato antes de red). |

**Esquema exacto del sumario (confirmado inspeccionando `sumario_hoy.json` campo a campo, no solo "se abre y tiene secciones"):**

```
data.sumario.metadatos.publicacion        = "BOE"
data.sumario.metadatos.fecha_publicacion  = "20261015"
data.sumario.diario[0].numero             = "256"
data.sumario.diario[0].sumario_diario.identificador     = "BOE-S-2026-256"
data.sumario.diario[0].sumario_diario.url_pdf.texto     = URL del PDF del sumario completo
data.sumario.diario[0].seccion            = lista de 7 secciones el 2026-10-15 (p. ej. "1"/"I. Disposiciones generales", "3"/"III. Otras disposiciones", "5A"/"V. Anuncios. - A. Contratación del Sector Público"...)
  seccion[i].codigo, seccion[i].nombre
  seccion[i].departamento                 = lista de departamentos... o UN SOLO DICCIONARIO si solo hay un departamento esa sección ese día (confirmado real: la sección "5C" del 2026-10-15 trae `departamento` como dict, no como lista de 1 elemento)
    departamento[j].codigo, departamento[j].nombre
    departamento[j].epigrafe              = lista de epígrafes, O un solo dict si hay uno solo, O AUSENTE del todo
    departamento[j].item                  = disposiciones directamente bajo el departamento, SIN epígrafe intermedio — confirmado real en la mayoría de ministerios el 2026-10-15 (18 de los casos reales de la fixture no tienen "epigrafe", solo "item" directo bajo "departamento")
    departamento[j].texto.item            = **CUARTA variante, no detectada en la pasada anterior de este registro**: en la sección "5C" (Anuncios particulares) del `20261015`, el departamento "ANUNCIOS PARTICULARES" no trae `item` ni `epigrafe` directamente, sino un objeto `texto` que a su vez contiene `item` (lista). Encontrado al implementar la historia 0008 comparando el recuento real de disposiciones (166) contra el recuento que daban solo las tres variantes documentadas aquí hasta ahora (menos de 166) — el recorrido de parsing debe comprobar también `departamento.texto.item`, no solo `departamento.item` y `departamento.epigrafe[].item`.
      epigrafe[k].nombre
      epigrafe[k].item                    = lista de disposiciones, O un solo dict si hay una sola (confirmado real: epígrafe "Autos" trae varias; otros epígrafes de un solo ítem traen dict)
        item.identificador   = p. ej. "BOE-A-2026-21445" (disposiciones) o "BOE-B-..." (anuncios, confirmado en secciones de Anuncios)
        item.titulo          = título completo de la disposición
        item.control          = presente en algunos ítems, ausente en otros (confirmado: 80 con, sin sobre el resto de los 166 ítems reales del día, cifra corregida tras encontrar la cuarta variante de anidamiento — ver nota abajo) — campo opcional, no fiable como requerido
        item.url_pdf.texto   = URL del PDF de la disposición individual
        item.url_html        = URL de la versión HTML
        item.url_xml         = URL de la versión XML
```

**Hallazgo crítico para el parsing (no un detalle menor):** el JSON de BOE viene de una conversión XML→JSON que colapsa cualquier elemento repetible a un `dict` suelto (no a una lista de un elemento) cuando solo aparece una vez ese día, en al menos tres niveles distintos de anidamiento (`departamento`, `epigrafe`, `item`) — y además `epigrafe` puede estar completamente ausente cuando las disposiciones cuelgan directamente de `departamento`, o sustituido por un `texto.item` intermedio (cuarta variante, ver arriba). Cualquier parsing que asuma siempre `list` en estos campos fallará con `AttributeError`/`TypeError` en un día real cualquiera, no solo en un caso de borde teórico: el propio día de verificación (`20261015`) ya ejercita las **cuatro** variantes a la vez. Un recuento que solo cubra tres de las cuatro variantes (como ocurrió en la primera pasada de esta historia, antes de encontrar `departamento.texto.item`) pierde disposiciones reales completas — en ese caso, toda la sección de Anuncios particulares — sin ningún error visible — la lista resultante simplemente queda incompleta en silencio. Recuento final verificado tras cubrir las cuatro variantes: **166** disposiciones reales ese día (no 164, cifra provisional de una pasada anterior de este mismo registro antes de encontrar la cuarta variante).

**Verificación real del filtro por texto sobre el sumario del `20261015` (166 disposiciones reales en total, tras recorrer las cuatro variantes de anidamiento anteriores):** búsqueda insensible a mayúsculas/tildes de `"colmenar"` → **0 coincidencias**; `"villaconejos"` → **0 coincidencias** (ninguna disposición de ese día menciona ninguno de los dos municipios del MVP en el título, resultado real, no forzado); `"madrid"` → **14 coincidencias** (término genérico real que sí aparece, útil como caso de prueba "sí hay coincidencias" sin depender de que los municipios del MVP aparezcan por casualidad).

**Filtrado por municipio:** sigue sin existir ningún parámetro server-side de búsqueda por municipio o texto libre (confirmado, no solo asumido: no hay ningún parámetro de query documentado ni descubierto en esta pasada) — hace falta descargar el sumario diario completo y filtrar client-side sobre el título de cada disposición. Mirar el PDF del cuerpo cuando el título no basta queda fuera de alcance de la historia 0008 (ver ADR 0008): es una decisión a tomar solo si aparece evidencia real de falso negativo, no por adelantado.

### Licencia de reutilización — texto consolidado de la legislación citada (historia #187, ADR 0060) — `confirmado`

Documento primario: el aviso legal del BOE, apartado «Condiciones de reutilización», https://www.boe.es/informacion/aviso_legal/index.php. Leído por el arquitecto el 2026-11-27 y releído en bruto (HTML, `200 text/html; charset=UTF-8`) por el desarrollador el 2026-11-28, sin cambios. Las condiciones son las de la «licencia tipo aprobada por Resolución de la Agencia de fecha 27 de junio de 2024». Citas literales:

- Tercera: las condiciones «permiten la reutilización de los documentos sometidos a ellas para fines comerciales y no comerciales, siempre que dicho uso no constituya una actividad administrativa pública y que se realice una utilización diligente de los contenidos». La autorización incluye «La copia, reproducción, distribución y difusión pública de la información» y «La modificación, adaptación, extracción, reordenación y combinación de la información en orden a crear obras derivadas o productos o servicios de valor añadido».
- Cuarta: «Está prohibido desnaturalizar el sentido de la información.» «Debe citarse la fuente de los documentos objeto de la reutilización, incluyendo en todo caso un enlace a la sede electrónica de la Agencia Estatal Boletín Oficial del Estado https://www.boe.es». Al copiar o difundir, la cita es «Fuente de los datos: Agencia Estatal Boletín Oficial del Estado»; en una obra derivada, «Basado en datos de la Agencia Estatal Boletín Oficial del Estado».
- Cuarta: «No se podrá reutilizar la información de un modo que sugiera que tiene carácter oficial. En particular, en el caso de la legislación consolidada, en cada texto que sea objeto de reutilización deberá indicarse expresamente que se trata de un texto consolidado de carácter meramente informativo.» «No se podrá indicar, insinuar o sugerir que la Agencia Estatal Boletín Oficial del Estado participa, patrocina o apoya la reutilización desarrollada.»
- Cuarta: «Debe mencionarse la fecha de la última actualización de los documentos objeto de la reutilización, siempre y cuando estuviera incluida en el documento original.» «Deben conservarse, no alterarse ni suprimirse los metadatos sobre la fecha de actualización y las condiciones de reutilización aplicables». Con datos personales, la reutilización respeta el Reglamento (UE) 2016/679 y la Ley Orgánica 3/2018.
- Quinta: «Únicamente tienen la consideración de oficiales y auténticos los textos publicados en la edición electrónica de los diarios oficiales "Boletín Oficial del Estado" y "Boletín Oficial del Registro Mercantil"».

**Conclusión: Publicar** el texto literal de artículos del texto consolidado (`https://www.boe.es/buscar/act.php?id=<BOE-A-…>`), copiado tal cual en `curated/normativa/catalogo.json`, con la atribución del ADR 0060: «Fuente de los datos: Agencia Estatal Boletín Oficial del Estado», el enlace a la cita, la fecha de consulta, la fecha de última actualización y el aviso de texto consolidado meramente informativo y no oficial. El texto consolidado de la Ley 3/1995 (`BOE-A-1995-7241`, leído por el arquitecto el 2026-11-27) muestra «Texto consolidado: Última actualización, publicada el 23/12/2009» y anclas por artículo (`#a2`).

**Canal leído sin condiciones de reutilización — BOCM:** el aviso legal del BOCM (https://www.bocm.es/aviso-legal, leído por el arquitecto el 2026-11-27) no tiene condiciones de reutilización; solo dice que la reproducción, distribución o transformación no autorizadas, salvo para uso personal y privado, infringen la propiedad intelectual. Por eso el catálogo admite solo URLs del BOE; la Ley 8/1998 de Madrid también está en el BOE (`BOE-A-1998-20648`). Enmendado por el ADR 0137 (historia #767): el catálogo admite también el texto **publicado** en el BOCM de disposiciones de carácter general (lista cerrada de rangos y apartado «A) Disposiciones Generales»), con base en el art. 13 de la Ley de Propiedad Intelectual; ver «Texto de disposiciones generales del BOCM — historia #767» en la sección BOCM.

### Contenido del catálogo — historia #188

Lectura del 2026-11-28, `curated/normativa/catalogo.json` versión 2, cuatro citas literales asociadas solo a `via_pecuaria_oficial`. Documento primario: XML del BOE (`https://www.boe.es/diario_boe/xml.php?id=<id>`); la «Última actualización» sale de la página consolidada (`https://www.boe.es/buscar/act.php?id=<id>`), no del atributo `fecha_actualizacion` del XML (que es de la ficha).

- **Ley 3/1995** (`BOE-A-1995-7241`, de 23-03-1995, BOE núm. 71 de 24-03-1995; última actualización 23-12-2009): arts. 2, 7 y 8. El XML trae «inalineables» en el art. 2; se copia tal cual.
- **Ley 8/1998** (`BOE-A-1998-20648`, de 15-06-1998, BOE núm. 206 de 28-08-1998; última actualización 15-06-2026): art. 3. La cabecera consolidada remite al «BOCM» núm. 147, de 23-06-1998 (más correcciones de errores en BOCM núm. 162 y 182); queda resuelta la discrepancia con el núm. 128.
- **Decisión: no se cita la Ley 33/2003 ni la Ley 7/1985.** Los arts. 5, 6 y 30 de la Ley 33/2003 fijan la demanialidad de bienes que ya son de titularidad pública y están afectados; una parcela de camino de Catastro, la red del IGN o una planimetría histórica no acreditan esa titularidad ni afectación, y citarlos sugeriría una conclusión que el sistema no puede sostener. Lectura del artículo 79 de la Ley 7/1985 (`BOE-A-1985-5392`): define los bienes de dominio público como «los destinados a un uso o servicio público»; depende de que el destino público esté probado, que ninguna de esas fuentes acredita, así que tampoco se cita. Por tanto `catastro_vt`, `ign_red_transporte`, `planimetria_historica` y `mtn50_historico` quedan sin citas.
- **Canales leídos:** XML del BOE de las tres leyes y página consolidada de las leyes 3/1995 y 8/1998. **Canales no legibles / no usados:** BOCM (sin condiciones de reutilización, ADR 0060; solo se anota su número de boletín).
- **Cotejo con el XML del BOE (CA3, `fuera_de_ci`)**: en verde en local el 2026-11-29 sobre el commit `ce32efb` (`test_ca3_texto_coincide_con_el_xml_del_boe`, `1 passed`). El texto de las cuatro citas coincide carácter a carácter con el del XML del BOE, incluidos los apartados 4 a 7 del art. 8 de la Ley 3/1995 y el art. 3 de la Ley 8/1998.
- **Art. 5 de la Ley 8/1998 es la versión consolidada (historia #780, ADR 0060)**: `ley-8-1998-art-05` lleva el texto consolidado vigente (BOE-A-2024-10766, vigente desde 30-12-2023, Ley 16/2023, art. 2.1): apartados 2 y 3 dicen «órgano competente consultivo en materia de medio ambiente» y el apartado 1 «al resto de las Consejerías». El XML original (`xml.php`, 1998) dice «Patronato de la Red de Vías Pecuarias» y «títulos I y II», por lo que difiere; la licencia del BOE solo cubre el texto consolidado, que es lo que declara la cita (`url` `act.php`, `ultima_actualizacion`). La prueba de cotejo lee, para esta cita, la última `<version>` de `texto/bloque/a5` de la API consolidada (`Accept: application/xml`); las demás citas, `xml.php`. La API devuelve 404 para el bloque `a10` (art. 10), por lo que no sirve de fuente única. `ley-8-1998-art-50` tiene «Levantar actas» (consolidada, `act.php`) frente a «acta» de `xml.php` (corrección de errores posterior); la API da el art. 50 como bloque `a5-2` y omite el apartado 3.a, así que se coteja con `xml.php` aplicando esa sola corrección. El catálogo no cambia.
- **Art. 4 de la Ley 3/1995 (historia #290, ADR 0085)**: cita nueva `ley-3-1995-art-04` («Artículo 4. Tipos de vías pecuarias»), leída el 2026-11-29; el catálogo pasa a la versión 3 con cinco citas, todas de `via_pecuaria_oficial`. Seis párrafos unidos con `\n` (1, a, b, c, 2, 3), sin el título. Canales leídos: API de legislación consolidada (`https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/BOE-A-1995-7241/texto/bloque/a4`: una sola versión, publicada el 24-03-1995 y vigente desde el 25-03-1995), `xml.php?id=BOE-A-1995-7241` (mismo texto carácter a carácter; tras el artículo vienen `titulo_num` «TÍTULO I» y `capitulo_num`, no otro artículo) y `act.php?id=BOE-A-1995-7241` («Última actualización, publicada el 23/12/2009», igual que las otras citas de la ley). El cotejo de integración de #188 (`test_ca3_texto_coincide_con_el_xml_del_boe`) pasó en verde en la sesión de #290 con las cinco citas. La ficha de inventario cita solo la línea del tipo (a, b o c); las coladas y los anejos (apartado 3) salen «sin dato» si no hay orden.
- **Citas de «Cómo se protegen» (historia #528)**: el catálogo pasa a la versión 5 con 18 citas nuevas leídas el 2026-12-06 en el XML consolidado del BOE (API de legislación consolidada, `https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/<id>/texto`; última versión de cada artículo, párrafos unidos con `\n`, sin título ni notas de pie). Ley 3/1995: arts. 5, 9, 10, 11, 12 y 13. Ley 8/1998 (ya registrada como fuente en este bloque, `BOE-A-1998-20648`): arts. 5, 10, 13, 14, 15, 16, 20, 23, 24, 46, 50 y 56 (el art. 5 tiene dos versiones: la vigente es la de 30-12-2023). No se cita el art. 12 de la Ley 8/1998 ni el art. 15.4 completo porque llevan la palabra vetada «titularidad» en su texto; la página usa solo fragmentos sin ella. Canales no leídos: BOCM (ADR 0060).
- **Publicación en `vias.json` (historia #522, ADR 0100)**: la cita `ley-3-1995-art-04` se publica también en `site/datos/vias.json`: en cada vía, solo `norma`, `articulo` y `url` dentro de `divulgacion_tipo`; en `vias.json.procedencia.json`, la cita completa (`citation_payload`, con el texto literal, `texto_sha256`, fecha de consulta, última actualización y licencia). Misma licencia y atribución que arriba; no hay decisión de licencia nueva. Los textos por tipo (aprobados por el fundador el 2026-12-02 en #522) dicen la cifra del art. 4 (75, 37,5 y 20 m) y que es el máximo del tipo, no la anchura de la vía. **Varas castellanas: no se publican** (opción A del fundador). Canales consultados por el arquitecto (2026-12-02) que no se pudieron leer, por ser PDF escaneados sin capa de texto: Reglamento de Vías Pecuarias, Decreto de 23-12-1944, BOE núm. 11, de 11-01-1945, págs. 360-366 (BOE-A-1945-503; https://www.boe.es/buscar/doc.php?id=BOE-A-1945-503; el BOE de 11-02-1945 que se daba aquí como posible publicación no lo trae; derogado por el Decreto 2135/1975, BOE-A-1975-18987; PDF de capa de texto con errores de OCR: las citas literales de la página de historia (#527) son transcripción del fundador sobre la imagen), orden de Chinchón de 1974 (https://www.boe.es/boe/dias/1974/07/25/pdfs/A15414-15415.pdf) y resolución de 1976 (https://www.boe.es/boe/dias/1976/05/17/pdfs/A09484-09484.pdf). Un buscador atribuye a esta última «25 varas, equivalente a 20,89 metros», pero no se ha leído en el documento: no se usa (lección 0021). No haberlos podido leer no significa que no lo digan. Las varas irán a la página de divulgación (#520) cuando haya una cita primaria transcrita.
- **Arts. 1, 16 y 17 de la Ley 3/1995 (historia #526, ADR 0060 y 0106)**: tres citas nuevas (`ley-3-1995-art-01`, el artículo entero; `ley-3-1995-art-16`, apartado 1 párrafo primero y apartado 2; `ley-3-1995-art-17`, apartado 1), leídas el 2026-12-05 en `act.php?id=BOE-A-1995-7241` (anclas `#a1`, `#a16`, `#a17`; «Última actualización, publicada el 23/12/2009») y cotejadas con `xml.php?id=BOE-A-1995-7241`. El catálogo pasa a la versión 4 con ocho citas, todas de `via_pecuaria_oficial`. Las dos citas parciales llevan «(apartado …)» en `articulo` y omiten los párrafos añadidos en 2009 (que el XML no trae), por lo que el cotejo de integración de #188 comprueba que sus líneas están literales en el artículo del XML. El texto se usa en la página `site/divulgacion/que-es-una-via-pecuaria.html` (aprobado por el fundador en la issue #526). Las varas no se publican (opción A). No cambia la licencia ni la atribución.

### Gazeta de Madrid (colección histórica del BOE) — historia #587 — `asumido`

Consulta del 2026-12-05. Propósito: decidir si la colección 1661-1959 entra en el piloto y como qué. **Decisión propuesta: solo cita documental** (ninguna señal interna, ningún adapter ni capa por ahora). Al cerrar #587 ninguno de los documentos listados se había leído; los tres se leyeron después (historia #620, ver «Documentos leídos» al final de la sección y `curated/normativa/documentos_historicos.json`).

**Canales consultados**

| Canal | Resultado |
| --- | --- |
| Buscador `gazeta.php`, texto completo (`DOC`), frase exacta | leído; devuelve recuento (`Resultados 1 a 50 de N`) y listado con título, número de Gaceta, fecha, departamento y referencia PDF |
| Buscador, título (`TITULOS`) | leído; control: «Colmenar de Oreja» por título, 74 documentos |
| Ayuda del buscador y página «Sobre la colección» | leídas; no mencionan licencia, condiciones de reutilización, cita obligatoria ni captcha |
| PDF de los documentos (`/datos/pdfs/BOE/…`) | **canal no legible**: los tres PDF que se intentaron son escaneos JBIG2 sin capa de texto; ni WebFetch ni el runner (sin `tesseract` ni `pdftoppm`) extraen texto. No equivale a «no hay» |
| Captcha, sesión o persona delante | ningún paso lo exigió. Nada que pasar a #531 por esta vía; el bloqueo es técnico (OCR), no de acceso |

**Patrones observados**

- Buscador: `https://www.boe.es/buscar/gazeta.php?lang=es&campo[n]=<CAMPO>&dato[n]=<valor>&operador[n]=and&accion=Buscar&page_hits=50` (GET, mismo esquema `campo[]`/`dato[]` que el BOE moderno). Campos con clave: `TITULOS`, `DOC` (texto completo), `REF`, `RNG.DESCRIPCION` (rango), `DEM.DESCRIPCION` (departamento), `FPU`/`FAP` (fechas de publicación y de disposición), `NBO` (número `n/aaaa`), `GAZ.ID` (cabecera). Para combinar dos términos en texto completo se usan dos campos `DOC` (`campo[4]` y `campo[5]`). La frase exacta va entre `%22`.
- Documento: solo PDF observado, `https://www.boe.es/datos/pdfs/BOE//<año>/<número>/<A|B><páginas>.pdf`, con identificador `BOE-A-<año>-<n>` o `BOE-B-<año>-<n>`. No se observó una página HTML por documento.
- Límite: la ayuda y el buscador indican que se muestran como máximo 10.000 resultados; nuestras consultas quedan por debajo.

**Texto completo: aproximado.** La ayuda dice que los textos se extraen automáticamente y que los resultados son aproximados; por eso un recuento o un cero no prueban presencia ni ausencia (cero en el buscador es «sin resultados en el buscador», no «no hay»).

**Cobertura temporal.** La colección va de 1661 a 1959 (texto completo solo de 1836 a 1959). Las órdenes de clasificación de Villaconejos (1972), Chinchón (1974) y Villarejo de Salvanés (1969 y 1974), halladas en #282 en el BOE moderno, quedan fuera de su rango. Sí incluye la sección BOE de 1936 a 1959 (p. ej. BOE núm. 113, 12-05-1958).

**Condiciones de reutilización (CA1).** Ni la página de ayuda ni la de «Sobre la colección» citan una licencia propia. Se aplica el aviso legal general del BOE leído en #187 (licencia tipo de la Agencia de 27-06-2024; cita «Fuente de los datos: Agencia Estatal Boletín Oficial del Estado»). No se ha encontrado en lo leído ninguna condición adicional de la colección, pero tampoco un texto de licencia específico: por eso el estado es `asumido`.

**Tabla de recuentos (CA2): 7 municipios × 4 términos, consulta del 2026-12-05.** Cada celda es el número de documentos que contienen la frase del municipio (entre comillas) y el término en texto completo. «camino», «cañada», «vereda» y «deslinde» van como palabra sola.

| INE | Municipio | camino | cañada | vereda | deslinde |
| --- | --- | ---: | ---: | ---: | ---: |
| 28043 | Colmenar de Oreja | 307 | 159 | 39 | 10 |
| 28013 | Aranjuez | 1.551 | 404 | 99 | 69 |
| 28019 | Belmonte de Tajo | 45 | 35 | 2 | 0 (sin resultados) |
| 28052 | Chinchón | 1.154 | 447 | 159 | 48 |
| 28157 | Valdelaguna | 119 | 90 | 20 | 4 |
| 28170 | Villaconejos | 16 | 16 | 3 | 0 (sin resultados) |
| 28180 | Villarejo de Salvanés | 138 | 83 | 22 | 4 |

**Resultados relevantes (CA2).** Se examinaron los títulos del listado (primera página, 50 resultados por celda) buscando los que traten de un camino, cañada, vereda o deslinde del municipio. Ningún documento de la lista se ha leído; por tanto ninguno cuenta como relevante verificado. Los candidatos, con su identificador y fecha según el listado, figuran como `sin leer`:

- **28043 Colmenar de Oreja, camino:** BOE-A-1850-365, Gaceta núm. 5658, 26/01/1850, p. 1 («Camino vecinal de primer orden del puente colgado de Arganda á Colmenar de Oreja», estado de obras de 1849). Sin leer.
- **28157 Valdelaguna, camino:** BOE-A-1912-7453, Gaceta núm. 286, 12/10/1912, p. 89 («Real orden… continúen… las obras de reparación del camino vecinal de Villarejo de Salvanés á Valdelaguna»). Sin leer.
- **28157 Valdelaguna, cañada, vereda y deslinde:** BOE-B-1958-7571, BOE núm. 113, 12/05/1958, pp. 4291–4303 («Vías pecuarias.- Órdenes de 25 de febrero… 1958 por las que se aprueban las clasificaciones de las de los términos municipales que se indican»). Sin leer: no se sabe si cita Valdelaguna.
- **28180 Villarejo de Salvanés, camino:** BOE-A-1912-7453 (el mismo que Valdelaguna). Sin leer.
- **28052 Chinchón, camino:** aparece BOE-A-1850-365 en el listado, pero su título no nombra Chinchón. Sin leer ni verificado para el municipio.

No cuentan como relevantes por el título: el «camino de hierro de Madrid á Aranjuez» (28013; ferrocarril, no vía pública), «Cañada del Hoyo» (28013, otra provincia), la orden de Borox (28013, otro término), la de Fuencemillán (28157, otro término) ni los «planes de caminos vecinales» genéricos de Villaconejos y Villarejo (el título no nombra el municipio).

**Documentos leídos al cerrar #587.** Ninguno (los tres se leyeron después, en #620). CA3 pide la cabecera de un documento leído: no hay ninguna disponible. Las fixtures grabadas son el extracto de la búsqueda con resultados (`busqueda_colmenar_camino_extracto.txt`), la respuesta sin resultados (`busqueda_belmonte_deslinde_sin_resultados.txt`) y la lista de documentos sin leer con las huellas de sus PDF (`documentos_no_leidos.txt`), cada una con su `.procedencia.json`, en `tests/fixtures/gazeta_madrid/`.

**Documentos leídos (historia #620, 2026-12-05).** Lectura humana sobre la imagen de cada PDF, hecha por el fundador con Claude Code en su portátil y pegada en la issue #620 (sin OCR en el repo). Las citas viven en `curated/normativa/documentos_historicos.json` (`documentos_historicos@1`; licencia `asumido`, aviso legal del BOE; huella sha256 de cada PDF, que no se guarda). El estado jurídico queda fuera: estas citas no afirman la titularidad ni la existencia actual de ningún camino.

| Identificador | Leído | Qué documenta | Municipios del ámbito que menciona |
| --- | --- | --- | --- |
| BOE-A-1850-365 (Gaceta núm. 5658, 26/01/1850, p. 1) | sí | Estado de obras de 1849 del camino vecinal de primer orden del puente colgado de Arganda a Colmenar de Oreja; existencia histórica de obra pública (no vía pecuaria); sin trazado ni anchura | 28043 |
| BOE-A-1912-7453 (Gaceta núm. 286, 12/10/1912, p. 89) | sí | Real orden de 8-10-1912: reparación por Administración del camino vecinal de Villarejo de Salvanés a Valdelaguna; existencia histórica; sin trazado ni anchura | 28157, 28180 |
| BOE-B-1958-7571 (BOE núm. 113, 12/05/1958, pp. 4291–4303) | sí | Órdenes de 1958 que aprueban clasificaciones de vías pecuarias de otros términos | ninguno |

**Leído: BOE-B-1958-7571 no se refiere a Valdelaguna (Madrid).** Su única «Valdelaguna» es la «Colada del camino de Valdelaguna» del término de Osorno (Palencia), pág. 4298; ningún término del piloto aparece. No cambia el dato de #585 (Valdelaguna, 28157, con 0 vías en el inventario de la Comunidad), que sigue siendo un dato a verificar; que nadie vuelva a buscar este documento por Valdelaguna.

**Pendiente.** Nada de estos documentos sostiene ya una afirmación sobre el estado jurídico de un camino del piloto; conectarlos con la ficha, el dossier o la divulgación es otra historia (#527, #530).

**Conclusión.** La colección sirve como cita documental de un documento concreto una vez leído (a mano o con OCR). No es automatizable con lo verificado: el texto completo es aproximado y el PDF no se puede leer sin OCR. Una historia futura decidiría si el OCR local justifica una señal interna (con ADR si entra un proveedor nuevo).

---

## BOCM

Re-verificado en profundidad el 2026-10-15 para la historia 0009 (la pasada original de la historia 0001 solo confirmaba que los dos endpoints RSS respondían, sin esquema exacto) — ver [ADR 0009](../../../docs/adr/0009-cliente-bocm-reutiliza-bulletinnotice-xml-por-disposicion-sin-pdf.md). **Dos afirmaciones de la pasada anterior resultaron incorrectas, no solo incompletas**, corregidas aquí con petición real: (1) `sumarios.rss` no es "el boletín del día sin fecha", es una ventana rodante de los últimos 20 boletines con fecha real por entrada; (2) el texto completo y el título real de cada disposición **no** están solo en el PDF — existe un XML estructurado hermano del PDF, público y sin autenticación.

- **Protocolo:** RSS 2.0 para el índice (`sumarios.rss`, `boletines.rss`) + XML propio (`<documento>`) por disposición individual, descubierto como hermano del PDF, no enlazado desde el RSS.
- **Autenticación:** ninguna, en ningún endpoint.
- **Formato de respuesta:** RSS/XML para los índices; XML (`Content-Type: text/xml;charset=UTF-8`) para cada disposición.
- **CRS:** no aplica.
- **Licencia:** no verificada explícitamente (`asumido`).
- **Estado:** `confirmado`.

**Endpoints verificados:**

| Endpoint | URL | Verificación |
| --- | --- | --- |
| RSS de sumarios | `https://www.bocm.es/sumarios.rss` | `confirmado`. Petición real → fixture `sumarios.rss`. **20 `<item>`**, uno por boletín (no por disposición): `<title>` ("Boletín Nº 246 del 15 Octubre 2026"), `<link>` (a `boletin-completo/BOCM-{AAAAMMDD}/{numero}`), `<pubDate>` **ISO 8601 sin huso horario** (`2026-10-15T00:00:00` — no RFC 822 pese a que el RSS 2.0 lo exige; usar `datetime.fromisoformat`, no `email.utils.parsedate`), `<guid>`, `dc:creator`. El `<pubDate>` coincide exactamente con la fecha nominal del boletín y tiene huecos reales en los días sin publicación (fines de semana: 11 y 4 de octubre, 27 de septiembre de 2026, todos domingos, ausentes de los 20 `<item>`). El `<description>` de cada `<item>` es HTML escapado con el listado de disposiciones de ese boletín: solo trae identificador (`BOCM-20261015-1`, ...) + enlace a PDF/EPUB — **nunca un título descriptivo**. |
| RSS de boletines | `https://www.bocm.es/boletines.rss` | `confirmado`. Petición real → fixture `boletines.rss`. También 20 `<item>`, pero estructura distinta: `<title>` = "BOCM - Nº 246" (sin fecha), `<pubDate>` **RFC 822 real** pero es la fecha de creación del nodo en el CMS, no la fecha nominal del boletín (verificado real: el boletín "Nº 246", nominalmente del 15 de octubre, tiene aquí `pubDate` del **14** de octubre a las 11:54 — desajuste de un día real, no teórico), `<guid>` con formato `"965320 at https://www.bocm.es"` (ID de nodo Drupal, no URL). **No se usa para resolver "día → boletín" por este desajuste de fecha** — `sumarios.rss` es la fuente elegida para eso. |
| XML de una disposición individual | `https://www.bocm.es/boletin/CM_Orden_BOCM/{AAAA}/{MM}/{DD}/BOCM-{AAAAMMDD}-{n}.xml` (misma ruta que el PDF, solo cambia la extensión — confirmado mediante el `encoding` JSON-LD de la página HTML de la disposición, que lista HTML/XML/PDF/EPUB como representaciones del mismo recurso) | `confirmado`. Petición real a `BOCM-20261015-1.xml` → `200 OK`. Esquema: `<documento><metadatos>` con `identificador`, `origen_legislativo`, `departamento`, `rango` (p. ej. "ORDEN"), `fecha_publicacion`, `fecha_disposicion`, `titulo` (**texto completo real**, no truncado), `diario`, `diario_numero`, `seccion` (código romano + nombre en una sola cadena, p. ej. `"I.  COMUNIDAD DE MADRID"`, `"III. ADMINISTRACIÓN LOCAL AYUNTAMIENTOS"`), `url_html`/`url_xml`/`url_json_ld`/`url_pdf`/`url_epub`; `<analisis>` con `seccion`/`apartado`/`organismo`/`tipo_disposicion`; `<texto>` con el cuerpo íntegro. **Verificado real sobre las 80 disposiciones reales del boletín Nº 246 (15 de octubre de 2026), descubiertas vía el `<description>` de `sumarios.rss`: 80/80 peticiones exitosas, 0 errores de red o de parsing.** |

**Recuento real de disposiciones del día de verificación:** **80** (boletín Nº 246, 15 de octubre de 2026), extraídas del `<description>` de `sumarios.rss` por regex sobre el patrón `<a href="/{slug}">BOCM-{día}-{n}</a>` + enlace a PDF, confirmado 80/80 sin pérdidas.

**Verificación real del filtro por texto sobre el `<titulo>` real (no el identificador) de las 80 disposiciones del `20261015`:** búsqueda insensible a mayúsculas/tildes de `"colmenar"` → **1 coincidencia real** (`BOCM-20261015-32`: "Convenio de colaboración... entre la Agencia de Ciberseguridad de la Comunidad de Madrid y el Ayuntamiento de Colmenar de Oreja..." — es el municipio del MVP, no un falso positivo de otro "Colmenar"); `"villaconejos"` → **0 coincidencias**; `"madrid"` → **38 coincidencias** (término genérico real, confirma el camino "sí hay resultados"). A diferencia de BOE (0/0 el mismo día), BOCM sí produjo una coincidencia real para uno de los dos municipios del MVP.

**Filtrado por municipio:** igual que BOE, no hay ningún parámetro server-side de búsqueda — hace falta descargar el índice del día y, por cada disposición, su XML, y filtrar client-side sobre `<titulo>`. **El parsing de PDF no hace falta en ningún caso**: queda descartado, no diferido — confirmado real que el XML hermano del PDF (mismo path, solo cambia la extensión) ya trae título completo y texto íntegro sin tocar el PDF. Esto corrige explícitamente la nota de la pasada anterior de este mismo registro ("el texto completo de cada disposición solo está en PDF"), que era incorrecta.


### Texto de disposiciones generales del BOCM — historia #767

Lectura del 2026-12-12 para el ADR 0137 (enmienda la decisión 2 del ADR 0060). Decisión del fundador del 2026-12-12 en la issue #767: se publica el texto literal de los arts. 26 y 27 del Decreto 7/2021 con atribución al BOCM; del BOCM solo entran disposiciones de carácter general.

- **Documento primario:** XML de la disposición `https://www.bocm.es/boletin/CM_Orden_BOCM/2021/02/01/BOCM-20210201-1.xml` (`200`, 107.892 bytes, sha256 `a88cbae50416756b363f6f0c09b10129186fd6723248bf2de743960e6ba816d4`), descargado a `data/raw/bocm_normativa/BOCM-20210201-1.xml` (fuera de git, inmutable). Metadatos: `rango` `DECRETO`, `fecha_disposicion` `2021/01/27`, `fecha_publicacion` `2021/02/01`, `diario_numero` 26, `<analisis><apartado>` `A) Disposiciones Generales`, `<analisis><tipo_disposicion>` `DECRETO`, `consolidada_por` `https://gestiona.comunidad.madrid/wleg_pub/servlet/Servidor?opcion=VerHtml&nmnorma=11809`.
- **Regla de extracción** (ADR 0137 §7, la misma del test de integración CA6): `ElementTree`, texto de `<documento><texto>` partido por `\n`; se localiza la línea exacta `Artículo N`; la línea siguiente es el título (va a `articulo`); el cuerpo son las líneas siguientes hasta la primera que empiece por `Artículo <n>`, `TÍTULO `, `Capítulo `, `CAPÍTULO `, `Sección `, `SECCIÓN ` o `Disposición `, unidas con `\n`, byte a byte. El XML trae dobles espacios tras «1.» y un tabulador en «a)\tEn zona urbana» (art. 26.2); se conservan.
- **Huellas** (`texto_sha256`): art. 26 `b4b4890775bb07a1643aae0912fd2227f0646d50188cdf854393708112886e3b` (2.377 caracteres); art. 27 `d17b0a0efba3d6a532a64b10757919cac3645ca359c604737f33bc5aa9efa06c` (2.134 caracteres). Coinciden con la lectura del arquitecto del mismo día.
- **Licencia:** el aviso legal del BOCM (`https://www.bocm.es/aviso-legal`, releído por el arquitecto el 2026-12-12) sigue sin condiciones de reutilización. El art. 13 del texto refundido de la Ley de Propiedad Intelectual (`BOE-A-1996-8930`, leído en el BOE por el arquitecto el 2026-12-12) excluye de la propiedad intelectual las disposiciones legales o reglamentarias. Licencia de la cita: `BOCM_NORMATIVE_LICENSE` (ADR 0137 §4), distinta de `BOCM_LICENSE`, que sigue rigiendo el estado jurídico y todo otro texto del BOCM.
- **Rangos.** El buscador avanzado del BOCM lista como «Rango/Tipo de disposición» (leído el 2026-12-12) `DECRETO`, `DECRETO LEGISLATIVO`, `LEY` y `ORDEN`, entre otros; **no** lista `DECRETO-LEY`. La lista cerrada del ADR 0137 lo mantiene (no admite nada de más); si una cita futura de ese rango no valida, se corrige con su XML a la vista.

**Modificaciones posteriores de los arts. 26 y 27 (CA11). Resultado: Sin modificaciones localizadas** en los canales leídos; el texto citado es el publicado el 01-02-2021.

| Canal | Consulta | Resultado |
| --- | --- | --- |
| Portal de legislación de la Comunidad de Madrid, texto consolidado (`consolidada_por` del XML, `nmnorma=11809`) | Leído con un navegador (la página carga el texto con JavaScript; con `curl` solo llega la plantilla). El texto está en un fichero temporal incrustado en la página. | La única nota del consolidado es «[1] BOCM de 1 de febrero de 2021»: ninguna nota de modificación ni de redacción nueva. Los arts. 26 y 27 del consolidado, comparados con el XML del BOCM tras plegar espacios, comillas y mayúsculas, dan el mismo texto (huellas normalizadas iguales en los dos lados). |
| Mismo portal, «ver Análisis» (normas que afectan a la disposición) | Enlace de la página del consolidado | **No legible**: el enlace descarga un fichero en el navegador en vez de mostrarlo; no se leyó. |
| BOCM, búsqueda avanzada `https://www.bocm.es/advanced-search?search_api_views_fulltext_1=` con frase entre `%22` | `"Decreto 7/2021"` | Primera página: solo edictos judiciales con «7/2021» en el número de procedimiento; el buscador no aplica la frase exacta y el propio decreto no sale. **No legible** como negativo. |
| Ídem | `"Decreto 7/2021, de 27 de enero"` | Control positivo: el decreto (`BOCM-20210201-1`) sale el primero; en la primera página ninguna disposición que lo modifique (los demás resultados son otras normas número 7 de 2021). |
| Ídem | `"modifica el Decreto 7/2021"` y `"modifica el Reglamento de Vías Pecuarias"` | Primera página: ninguna disposición que modifique el Decreto 7/2021 (edictos judiciales, el propio decreto y órdenes de clasificación y deslinde). |

Como en #282, el buscador del BOCM ordena por relevancia y no garantiza la frase exacta: su primera página no basta como negativo. El canal que lo resuelve es el consolidado del portal de legislación, que no lleva ninguna nota de modificación. Si el decreto se modifica más adelante, el catálogo no se entera: hay que volver a leer el texto (ADR 0137, consecuencias).

### BOCM histórico 1983–2008 — boletines completos — historia #807 — `confirmado`

Canal interno nuevo (ADR 0141): el PDF del boletín completo de 1983 a 2008, que `adapters/bocm/` (RSS + XML por disposición, ADR 0009) no cubre porque solo llega desde 2009. Recorrido de sesión del 2026-12-11 al 2026-12-14; desde esta historia lo reanuda el comando `bocm-historico` (`docs/comandos.md`).

- **Índice por año:** `https://www.bocm.es/search-number-year?field_bocm_number=&field_date_y_hidden%5Byear%5D=<año>&page=<n>`, desde la página 0 hasta la primera que no trae slugs nuevos de `/boletin/bocm-AAAAMMDD-[supl-K-]N` (el BOCM también usa `supl-0`).
- **Enlaces de la página de cada boletín** (`https://www.bocm.es/boletin/<slug>`): método principal. Los enlaces a `https://www.bocm.es/boletin/CM_Boletin_BOCM/….pdf` (sin distinguir mayúsculas, sin sumario ni `/i.pdf`) dan la URL de cada PDF y el número de partes; la parte J es el enlace J y se guarda como `<slug>-pJ`.
- **Variantes de nombre del PDF** que se han visto: `.pdf` y `.PDF` (mayúsculas sobre todo desde mediados de 2000), número con y sin ceros (`00100.pdf`, `9900.pdf`), suplementos (`…01.pdf`), nombres por fecha desde finales de 2008, sufijos como `%2C0` y boletines en varias partes. Si la página no trae enlaces, se prueban solo los adivinados: número a 3 cifras y sin ceros, suplemento a 2 cifras, `.pdf` y `.PDF`.
- **`robots.txt`** de `www.bocm.es`, leído el 2026-12-14 (200, 2.013 líneas, sha256 `c56f161d4a30b056c518e637c73c239c5d4651ec57830f2f5e47d27ddf58948e`): un único grupo `User-agent: *` con `Crawl-delay: 10` y, en la línea 89, `Disallow: /boletin/CM_Boletin_BOCM/`, el directorio de estos PDF (además de `/*,0.PDF$`, `/*%2C0.PDF$` y cientos de PDF concretos). No prohíbe `search-number-year` ni las páginas `/boletin/bocm-…`. **Decisión del fundador del 2026-12-14 (opción C, issue #807; ADR 0141 §2):** se sigue descargando de ese directorio pese al `Disallow`, con `Crawl-delay: 10`, una sola petición a la vez y un User-Agent identificable. Si el BOCM pide que se pare, se para y se enmienda el ADR. El script de sesión respetó el `Crawl-delay`, no el `Disallow`.
- **User-Agent:** `paso-comun/0.1 (+https://pasocomun.org/)` (constante `USER_AGENT` de `adapters/bocm_historico/site.py`). El script de sesión usó otro, genérico.
- **Limitador:** uno por proceso, 10 s entre el fin de una petición y el inicio de la siguiente, 3 intentos con 60 s de pausa salvo 404, sin hilos ni procesos (ADR 0141 §3). Un año entero cuesta horas.
- **Cobertura real** (`bocm-historico-estado` sobre la caché, 2026-12-14, sin red): **10.712 boletines hechos**, **10.801 ficheros de texto** (partes), **1.044.973 páginas**, **3 fallos vigentes**: 2 `pdf_ilegible` (un suplemento de 1990, `PdfReadError` por un objeto no válido en `/Pages`; un suplemento de 2002, `LimitReachedError` por el límite de tokens por flujo de `pypdf`, que no se cambia) y 1 `no_encontrado` (una parte adicional de un boletín de 1994: su enlace con `%2C0` da 404). Ningún problema de procedencia. Los demás fallos de `recorrido/fallos*.txt` están resueltos (boletín hecho o parte con procedencia).
- **Límite conocido:** en el recorrido de 2026-12 las partes adicionales de un boletín solo se buscaron en los boletines reintentados. El primer pase adivinaba el nombre de una sola parte; los boletines que entraron en `hechos.txt` sin reintento pueden tener partes que no se leyeron. Buscarlas pediría ~10.700 páginas de boletín (fuera de alcance de #807).
- **Caché:** `data/raw/bocm_historico/` (fuera de git, inmutable): `texto/<año>/<parte>.txt` (páginas unidas con `\n\f\n`) y `<parte>.procedencia.json` (fuente, URL, fecha de descarga, sha256 del PDF, páginas, licencia, `redistribucion: interna`; `extractor` en lo nuevo), `pdf/<año>/` (lo nuevo; los PDF del recorrido de sesión están en el archivo local del fundador), `recorrido/hechos.txt` y `recorrido/fallos*.txt`, `indice/` y `paginas/` (HTML crudo con su procedencia). `recorrido/coincidencias.jsonl` lleva texto y no lo usa ningún comando.
- **Licencia literal:** `BOCM_LICENSE` — «Sin condiciones de reutilización publicadas en el aviso legal del BOCM (consultado el 2026-11-29); solo datos de cita, uso interno». Texto y PDF son `Redistribution.INTERNAL_ONLY`: **no se redistribuye** nada (ni en git, ni en `site/`, ni en el repo privado). El ADR 0137 no aplica: estos boletines no son disposiciones generales citadas.
- **Hallazgos:** solo metadatos (parte, página, URL, INE, acto y organismo de listas cerradas, nombre de la vía) en `curated/bocm_historico/hallazgos.json` (`bocm_hallazgos@1`), validados con `bocm-historico-validar`. Lo que no se halla se dice «no localizado en el BOCM 1983–2008 (N boletines leídos, M no legibles)», nunca «no existe».
- **Revisión y fichas (#810):** solo los hallazgos que el fundador marca en `curated/bocm_historico/revisados.json` (id y huella) y de acto `amojonamiento` o `referencia_clasificacion` pueden citarse desde `estado_juridico.json`; la ficha publica la cita (boletín, fecha, página, URL) y dice que el boletín solo anuncia el acto. Ocupaciones, planeamiento e informes «sin vías clasificadas» no se publican.

**Canales leídos:** índice `search-number-year` de cada año de 1983 a 2008; páginas de boletín de los reintentados; PDF del boletín completo (capa de OCR) de los 10.712 boletines hechos; `robots.txt` (2026-12-14); aviso legal del BOCM (ADR 0060).

**Canales no leídos:** los 3 fallos vigentes de arriba (2 PDF ilegibles con `pypdf`, 1 parte con 404); las partes adicionales de los boletines hechos sin reintento (límite conocido); el BOPM anterior a 1983 y el BOCM desde 2009 (otros canales: Biblioteca Digital de Madrid y `adapters/bocm/`). Un canal no leído no es un negativo.

---

## Sentinel-2 L2A

Verificado el 2026-10-15, **fuera de la pasada original de la historia 0001** (no estaba en su alcance) — añadido justo antes de la historia 0007 (cliente de Sentinel-2), siguiendo la lección registrada de nunca construir un cliente sobre un endpoint sin petición real.

- **Protocolo:** STAC API (búsqueda `POST /search`) + descarga directa de bandas como GeoTIFF en la nube optimizado (COG) vía HTTPS.
- **Autenticación:** ninguna.
- **Formato de respuesta:** JSON (STAC Item/FeatureCollection) para la búsqueda; `image/tiff; application=geotiff; profile=cloud-optimized` para las bandas.
- **CRS:** cada escena viene en su propio huso UTM (p. ej. `EPSG:32630` para el huso 30N que cubre Madrid) — **no** en EPSG:25830 nativo; el adapter tendrá que reproyectar o al menos registrar el CRS real devuelto, no asumir 25830.
- **Licencia:** `confirmado` el 2026-12-24 (historia #953, ADR 0165); ver «Licencia y campañas (historia #949/#953)» más abajo.
- **Estado:** `confirmado`.

| Endpoint | URL | Verificación |
| --- | --- | --- |
| Catálogo STAC (Earth Search, Element84, AWS) | `https://earth-search.aws.element84.com/v1` | `confirmado`. Raíz del catálogo → fixture `stac_root.json`. Colección `sentinel-2-l2a` confirmada en `/collections` entre varias otras (`sentinel-2-l1c`, `landsat-c2-l2`, etc.). |
| Búsqueda STAC | `https://earth-search.aws.element84.com/v1/search` (POST, body JSON con `collections`, `bbox`, `datetime`, `limit`) | `confirmado`. Búsqueda real sobre bbox de Colmenar de Oreja (`[-3.40, 40.09, -3.37, 40.12]`), rango `2026-09-01/2026-10-15` → fixture `stac_search_colmenar.json`. Devuelve 3 escenas reales, la más reciente `S2B_30TVK_20261014_0_L2A` (14 de octubre de 2026, **un día antes de esta verificación** — confirma que el catálogo está al día), con `eo:cloud_cover` ≈ 0.17%. |
| Banda roja (B04) y NIR (B08), como asset COG | `https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/<path-por-escena>/B04.tif` / `.../B08.tif` (URL exacta viene en `assets.red.href` / `assets.nir.href` de cada item STAC) | `confirmado`. `HEAD` real contra el `B04.tif` de la escena anterior → `200 OK`, bucket S3 público (`sentinel-cogs`), sin credenciales. `Accept-Ranges: bytes` confirmado — permite lectura por ventana (recortar solo el entorno de la parcela) sin descargar el GeoTIFF completo, relevante para el adapter de NDVI que construirá la historia 0007. |

**Nota para la historia 0007 (cliente de Sentinel-2):** el NDVI se calcula como `(NIR - RED) / (NIR + RED)` a partir de las bandas `nir` (B08, 10 m) y `red` (B04, 10 m) del mismo item STAC — ambas confirmadas disponibles aquí. La búsqueda por fecha/bbox funciona vía POST con cuerpo JSON (no vía querystring GET), a diferencia de los demás servicios REST ya verificados en este registro.


### Licencia y campañas (historias #949/#953, verificado el 2026-12-24)

- **Licencia: de `asumido` a `confirmado`.** Registry of Open Data on AWS (`https://registry.opendata.aws/sentinel-2-l2a-cogs/`, leída el 2026-12-24): «Access to Sentinel data is free, full and open for the broad Regional, National, European and International user community.» Aviso legal de la Comisión Europea (`https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice`, PDF leído el 2026-12-24): el acceso y uso se rigen por el Derecho de la UE, acceso «free, full and open» y uso lícito para reproducción, distribución, comunicación al público y adaptación o combinación con otros datos. Atribución sugerida por el registro: «Sentinel-2 Cloud-Optimized GeoTIFFs was accessed on `DATE` from https://registry.opendata.aws/sentinel-2-l2a-cogs.»; por el aviso, «Contains modified Copernicus Sentinel data» (en `NOTICE`). La licencia permite redistribuir; la señal de #949 sigue siendo `solo_uso_interno` por decisión del proyecto. Copernicus Data Space queda descartado (exige cuenta y token).
- **Assets de `scl` (verificado con el item grabado `stac_search_una_escena.json`):** clasificación de escena SCL a **20 m**, `uint8`, `nodata 0`, `proj:transform [20, 0, 399960, 0, -20, 4500000]`, mismo origen que `red`/`nir` (10 m). Clases usadas: 4 (vegetación) y 5 (suelo desnudo); 0-3 y 6-11 se descartan por píxel.
- **Paginación por cuerpo:** la búsqueda devuelve `links[rel=next]` con `method: POST` y `body` completo (con el token `next`); se sigue enviando ese cuerpo hasta que no haya `next`. `limit` máximo usado: 100 (una campaña sobre un término da ~100 items).
- **Tesela:** los 6 municipios con capa de vías (28013, 28043, 28052, 28157, 28170, 28180) caen enteros en la tesela `MGRS-30TVK` (x 399 960–509 760, y 4 390 200–4 500 000). Items con `s2:product_type S2MSI2A`, `s2:processing_baseline` 05.12-05.13, `proj:epsg 32630`, `earthsearch:boa_offset_applied: true`.
- **Desplazamiento radiométrico (CA13, verificado el 2026-12-24 con tres escenas reales de la tesela 30TVK):** las fuentes se contradecían (`Element84/earth-search#23`: «check and apply scale/offset»; `sertit/eoreader#120`: el `-1000` ya está en los DN). Datos reales, píxeles SCL 4/5, ventana de 2 km sobre Colmenar de Oreja: p1 del DN de `red` = 425 (`S2A_30TVK_20260404_0_L2A`), 433 (`S2B_30TVK_20260427_0_L2A`) y 736 (`S2B_30TVK_20260527_0_L2A`), con el 25 %, 25 % y 7 % de los píxeles por debajo de 1 000 y un histograma continuo sin suelo en 1 000. **Los DN no conservan el +1000: la reflectancia es DN/10 000 y el `offset: -0.1` de `raster:bands` NO se aplica** en los items con `boa_offset_applied: true`. Aplicarlo recorta hasta el 25 % de `red` a 0 y satura el NDVI en 1,0 en el p95; sin offset, NDVI p50 0,27-0,34 y p95 0,54-0,71 (abril-mayo, secano). Decisión del fundador (2026-12-24, #953). El adapter rechaza los items sin `boa_offset_applied: true` (CA12). Fixture recortada de la escena `S2B_30TVK_20260427_0_L2A`: `tests/fixtures/sentinel2/radiometria_real.npz` (800 m x 800 m, `scl` 40x40, `red`/`nir` 80x80; p1 de `red` 384, 32 % por debajo de 1 000, NDVI p95 0,756). La comprobación (`adapters/sentinel2/radiometry.py`) se pasa sobre la caché local con el test `integration` de #953 (CA13); el resultado de la caché completa del ámbito se anota aquí al hacer la descarga real.
- **Cliente antiguo (ADR 0007):** `Sentinel2Adapter._reflectance` aplica hoy el offset de `raster:bands` y recorta a [0, 1]: para estos items sobrestima el NDVI. No se toca en #953; la corrección va en la historia #956.
- **Descarga local por campaña (#953):** `sentinel-ndvi-municipios` escribe en `data/raw/sentinel2/` (búsquedas por fecha de consulta y escenas por municipio en `.npz` con sidecar y sha256; ver ADR 0165). Canales leídos: la API STAC y los COG del bucket `sentinel-cogs`; la documentación de `cirrus-earth-search` citada en la discusión de `sertit/eoreader` no se ha leído, y no hace falta: lo decide el dato.

---

## SNCZI / Dominio Público Hidráulico — MITECO

Verificado por primera vez el 2026-10-16, para la historia 0012 — a diferencia de las demás fuentes de este registro, **no existía ninguna pasada previa** (ni siquiera superficial): la historia 0001 dejó esta fuente explícitamente fuera de alcance (ver "Resumen de fuentes no verificadas" al final de este archivo, ahora corregido). El punto de partida de `docs/vision.md` ("WMS/WFS del Ministerio") no se da por cierto en ningún momento: todo lo que sigue viene de peticiones HTTP reales, nunca de la cita de `docs/vision.md` ni de ningún `GetCapabilities` tomado como autoridad por sí solo.

**Resultado, resumido:** la búsqueda encontró **dos servicios reales y funcionales** (uno para cursos de agua/cauces, otro para peligrosidad por inundación) y **un servicio roto en producción** (el gateway legacy del propio MITECO para dominio público hidráulico deslindado/cartográfico, confirmado roto con evidencia reproducible, no asumido). Los dos servicios reales no viven bajo `sig.mapama.gob.es`/`wms.mapama.gob.es` como anticipaba `docs/vision.md`, sino bajo `api-features.idee.es` y `servicios.idee.es` — infraestructura de IDEE/IGN (la misma familia de servicios ya verificada para PNOA en la historia 0006), no de MITECO directamente, aunque el dato en sí es responsabilidad de MITECO/Confederaciones Hidrográficas.

### A) Cursos de agua (cauces) — IDEE, OGC API Features — `confirmado`

- **Cómo se encontró:** ni adivinando URLs ni confiando en `docs/vision.md`. La ruta real fue: (1) confirmar que `sig.mapama.gob.es`/`wms.mapama.gob.es` responden (sí, ambos dan `200` en la raíz) pero no exponen ningún WMS/WFS funcional bajo ningún nombre de capa probado (ver sección C); (2) rastrear la web pública de MITECO (`miteco.gob.es/es/cartografia-y-sig/visores.html`) hasta el catálogo de datos abiertos real, `https://catalogo.datosabiertos.miteco.gob.es/catalogo/` (CKAN), y buscar ahí (`package_search`, API real, no HTML) los datasets "zonas inundables", "cauces", "dominio publico hidraulico" → fixture `ckan_package_show_cauces_dph_deslindado.json`; (3) ese catálogo señala URLs de servicio reales, algunas rotas (sección C) y otras en dominios de IDEE que sí funcionan.
- **Protocolo:** OGC API — Features (REST/JSON, estándar OGC moderno, no WFS clásico). Sin autenticación.
- **Formato de respuesta:** GeoJSON (`application/geo+json` vía `f=json`).
- **CRS:** no tiene un único CRS de almacenamiento expuesto (`storageCrs` ausente en la respuesta de la colección), pero declara soporte explícito de `EPSG:25830` entre sus CRS alternativos (lista completa: `4258, 4326, 3857, 3035, 25828, 25829, 25830, 25831, 32628-32631, CRS84`...) — confirmado real que pedir `crs=http://www.opengis.net/def/crs/EPSG/0/25830` (y el mismo valor en `bbox-crs`) devuelve coordenadas ya en esa proyección, sin reproyección del lado del cliente, mismo patrón que Catastro/PNOA/IDEM.
- **Licencia:** citada explícitamente (a diferencia del resto de fuentes de este registro, donde queda `asumido` sin ningún enlace) — `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`, enlazada desde los metadatos de la propia colección (`rel: license`). El PDF se descargó y leyó entero el 2026-11-27 (historia #247): contenido `confirmado`, ver el apartado «Licencia de la capa de cauces y zona de servidumbre» más abajo (CC BY 4.0, con «Obra derivada de …» para derivados).
- **Paginación y caché (historia #257, verificado el 2026-11-27 contra la red):** la colección se pagina con `limit` y un enlace `rel=next` (`href` con `offset=<n>`); una consulta municipal puede traer más de una página y solo la primera es la respuesta completa de un bbox pequeño. `HydrographyAdapter.get_watercourses_in_bbox` pide `limit=1000`, sigue `rel=next` (solo si apunta a esta colección) hasta el final, deduplica por `id` y falla si pasa de 50 páginas. Con `CachedRawFetcher` cada página queda en la caché cruda inmutable (sha256 y fecha); con `--sin-red` una página ausente es un error, nunca un resultado parcial. La licencia `CC BY 4.0` («Obra derivada de» al derivar) va en la procedencia de cada cauce. Fixture: `features_watercourse_aranjuez_con_datos_reales.json` (página 1 real, con `next`) y `features_watercourse_aranjuez_pagina2_sintetica.json` (página 2 **sintética**, con un `id` repetido para el test de duplicados). El bbox de Aranjuez (`430000,4428000,445000,4440000`, `numberMatched` 179 con `limit=10`) cabe en una página con `limit=1000`.
- **Estado:** `confirmado`.

#### Licencia de la capa de cauces y zona de servidumbre (historia #247, consultado el 2026-11-27) — `confirmado`

Los **tres** documentos se descargaron con `curl` (HTTP 200) y se leyeron enteros; el PDF, de 3 páginas, con extracción de texto (`pypdf`), porque `WebFetch` no lo decodifica (PDF comprimido). Ningún canal quedó sin leer: nada se da por «no hay».

**1. Licencia del IGN — `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf` (consultada el 2026-11-27). Licencia de la capa `watercourse`: de `asumido` a `confirmado`.**

- Base: «conlleva la aceptación por el usuario de una licencia CC-BY 4.0» (Orden FOM/2807/2015, de 18 de diciembre, BOE 26-12-2015). Art. 4 de la Orden, citado en el PDF: «El uso de los productos de datos geográficos digitales mencionados en el Artículo 2 tendrá carácter libre y gratuito, siempre que se mencione el origen y propiedad de los datos, con el alcance y forma que autorice la licencia de uso correspondiente».
- **Obras derivadas (punto 4 del PDF), literal:** «Cuando el usuario licenciado genere una obra derivada de uno o varios de los productos y servicios de datos del IGN, se añadirá «Obra derivada de» delante de la expresión general, con lo que quedará «Obra derivada de <identificador del producto> <fecha> CC- BY 4.0 <atribución de productores>» y seguirán siendo de aplicación los considerandos indicados en los puntos anteriores.» Ejemplo del PDF: «Obra derivada de PNOA 2010-2013 CC-BY scne.es».
- **Nuevo conjunto de datos por modificación (punto 5):** el licenciado debe incluir la atribución «también en los metadatos si los hubiera, concretamente en los siguientes elementos de metadatos o en sus equivalentes: resumen (abstract), linaje (lineage) y en las restricciones de acceso (AccessConstraints)». Nuevo servicio web (punto 6): también en la autodescripción (`GetCapabilities` o similar) y en `otherConstraints`/resumen.
- **Visibilidad (punto 1):** «Esta mención de atribución obligatoria se mostrará visible junto con los datos, de forma legible y a pie de mapa, imagen, presentación o ventana de visualización»; si hay imposibilidad justificable, en listados de capas, leyendas o créditos. Forma abreviada permitida (considerando cuarto): «CC-BY 4.0 <atribución productores> <fecha>».
- **Veredicto (CA1): SÍ permite publicar una capa derivada** (por ejemplo, una franja calculada a partir del eje del cauce): el PDF regula expresamente las obras derivadas y solo exige la atribución, sin prohibir la redistribución ni exigir autorización. Condiciones para las historias de derivar y publicar: (a) atribución visible a pie de mapa con la fórmula «Obra derivada de <identificador del producto> <fecha> CC-BY 4.0 <atribución de productores>»; (b) esa misma frase en el abstract, el lineage y las restricciones de acceso del `.procedencia.json` y de los metadatos; (c) los valores de `<identificador del producto>`, `<fecha>` y `<atribución de productores>` salen de la tabla `http://www.scne.es/productos.html`, **que esta historia no ha leído** y que hay que consultar al fijar la atribución (hoy queda `pendiente`, no `asumido`).
- No dice nada sobre excluir de la licencia a las capas de otros productores (MITECO/Confederaciones): el dato lo atribuye el propio servicio como `fuented="Instituto Geográfico Nacional"` (ver hallazgo 3), que es lo que cubre esta licencia.

**2. Texto Refundido de la Ley de Aguas (RDLeg 1/2001) — `https://www.boe.es/buscar/act.php?id=BOE-A-2001-14276` (texto consolidado; `fecha_actualizacion` 2026-09-03 del XML del BOE; consultado el 2026-11-27). Art. 6, «Definición de riberas», literal:**

- «1. Se entiende por riberas las fajas laterales de los cauces públicos situadas por encima del nivel de aguas bajas, y por márgenes los terrenos que lindan con los cauces. Las márgenes están sujetas, en toda su extensión longitudinal: a) A una zona de servidumbre de cinco metros de anchura, para uso público que se regulará reglamentariamente. b) A una zona de policía de 100 metros de anchura en la que se condicionará el uso del suelo y las actividades que se desarrollen.»
- «2. En las zonas próximas a la desembocadura en el mar, en el entorno inmediato de los embalses o cuando las condiciones topográficas o hidrográficas de los cauces y márgenes lo hagan necesario para la seguridad de personas y bienes, podrá modificarse la anchura de ambas zonas en la forma que reglamentariamente se determine.»

**3. Reglamento del Dominio Público Hidráulico (Real Decreto 849/1986, de 11 de abril) — `https://www.boe.es/buscar/act.php?id=BOE-A-1986-10638` (texto consolidado; `fecha_actualizacion` 2026-07-20 del XML del BOE; consultado el 2026-11-27):**

- **Anchura y desde dónde (art. 6):** repite el art. 6 del TRLA: «Las márgenes están sujetas, en toda su extensión longitudinal: a) A una zona de servidumbre de cinco metros de anchura para uso público que se regula en este Reglamento.» Las márgenes son «los terrenos que lindan con los cauces». El art. 6 no dice «medidos horizontalmente»; esa expresión aparece solo para la zona de policía (art. 9.1: «100 metros de anchura medidos horizontalmente a partir del cauce»). Ninguno de los dos textos dice en este punto desde qué línea exacta (eje, orilla, nivel de aguas bajas) se mide la servidumbre: la franja es contigua al cauce, no al eje. Esto es lo que **no** puede darse por leído: medirla desde el eje del IGN es una aproximación.
- **Art. 6.2 a) (numeración vigente):** las márgenes «están sujetas en toda su extensión longitudinal: a) A una zona de servidumbre de cinco metros de anchura para uso público, que se regula en este reglamento.»
- **Usos (art. 7.1), redacción consolidada vigente, literal:** «La zona de servidumbre para uso público definida en el artículo anterior tendrá los fines siguientes: a) Protección del ecosistema fluvial y del dominio público hidráulico. b) Paso público peatonal y para el desarrollo de los servicios de vigilancia, conservación y salvamento, salvo que por razones ambientales o de seguridad el organismo de cuenca considere conveniente su limitación. c) Varado y amarre de embarcaciones de forma ocasional y en caso de necesidad.» (La redacción anterior a la reforma de 2016 enumeraba otros fines —vigilancia, pesca fluvial, salvamento, varado—; ya no está vigente y no debe citarse.)
- **Art. 7.2, literal:** «Los propietarios de estas zonas de servidumbre podrán libremente sembrar y plantar especies no arbóreas, siempre que no deterioren el ecosistema fluvial o impidan el paso señalado en el apartado anterior. Las talas o plantaciones de especies arbóreas requerirán autorización del organismo de cuenca.»
- **Art. 7.3 (construcción), literal en lo esencial:** «Con carácter general no se podrá realizar ningún tipo de construcción en esta zona salvo que resulte conveniente o necesaria para el uso del dominio público hidráulico o para su conservación y restauración. Solo podrán autorizarse edificaciones en zona de servidumbre en casos muy justificados.» Añade que debe garantizarse «la efectividad de la servidumbre, procurando su continuidad o su ubicación alternativa».
- **Art. 8, literal:** «Por razones topográficas, hidrográficas, o si lo exigieran las características de la concesión de un aprovechamiento hidráulico, podrá modificarse la zona de servidumbre. La modificación se hará por causas justificadas de exigencia del uso público, previa la tramitación de un expediente en el que se oirá al propietario del terreno y, en su caso, al titular de la concesión, determinándose la correspondiente indemnización de acuerdo con la legislación de expropiación forzosa, si procediera.» Es decir, 5 m es la regla general, no un valor fijo.
- El art. 7.1 b) incluye «paso público peatonal», limitable por el organismo de cuenca por razones ambientales o de seguridad. No se interpreta más (lección 0021). Texto leído el 2026-11-27 en el consolidado del BOE (carácter informativo).

**4. Coherencia del texto de la ficha (CA5).** Texto aprobado por el fundador, sin modificarlo: «Zona de servidumbre aproximada de la margen de un cauce (art. 6 TRLA), calculada a partir del eje del cauce de la capa del IGN. Es una aproximación, no un deslinde.» Es **coherente** con lo leído: el art. 6 TRLA es la fuente de la servidumbre; «margen» y «cauce» son los términos del artículo; «aproximada» y «a partir del eje» cubren que la ley no fija el punto de medida y que la anchura puede modificarse (TRLA art. 6.2, RDPH art. 8); «no un deslinde» es exacto. Observación, no cambio: la ficha no menciona la anchura de 5 m ni los usos del art. 7 RDPH; las historias de publicar decidirán si los citan. Sobre la atribución, la ficha no la contiene: va aparte, según el punto 1.

**5. Estado de desbloqueo (CA4).** La licencia sí permite publicar derivados con atribución, así que no hace falta comentario en #196 ni bloquear las historias de derivar y publicar. Queda como condición previa de ellas leer la tabla `scne.es/productos.html` para fijar la cadena de atribución exacta.

**6. Lectura de la tabla de productos del SCNE y publicación (historia #251, ADR 0072, leída el 2026-11-29).** `http://www.scne.es/tablaProductos.php` (con `WebFetch`; los primeros 100.000 de 113.949 caracteres, la fila está en esa parte): producto «Hidrografía» («Elementos de hidrografía, tanto naturales como artificiales, y red hidrográfica, con cobertura nacional escala 1:5000»), identificador `IGR_HIDROGRAFIA v1`, fecha `2023`, atribución variante 1 `IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es`. La variante 2 (lista de productores, empieza por «Instituto Geográfico Nacional, Comunidad Autónoma de Andalucía, Comunidad Autónoma de Aragón, Dirección General del Agua…») no se devuelve entera: **no se usa**. Que `watercourse` es este producto: `https://api-features.idee.es/collections/watercourse?f=json` enlaza el registro `spaignHIDROGRAFIA_IGR` del CSW de IDEE («Hidrografia de España»). **Discrepancia anotada**: el metadato declara la licencia «IGR-HY CC BY 4.0 SCNE» y la tabla `IGR_HIDROGRAFIA v1`; el PDF de la licencia remite a la tabla para los valores, así que se usa la tabla (mismo criterio que `IGR-RT` en #24). Atribución fijada: `Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es`, literal de `NOTICE` y de `WATERCOURSE_EASEMENT_ATTRIBUTION`. Si el fundador prefiere la variante 2 con solo los productores de Madrid, se cambian la constante, `NOTICE` y `site/config.js`.

`publicar-capas --capa servidumbre_cauces --ambito` publica `site/datos/servidumbre_cauces/<ine>.geojson` en EPSG:4326 con su `.procedencia.json`. Propiedades por feature: solo `nombre`, `anchura_usada`, `ancho_m` y `ficha`; la colección lleva `capa`, `municipio`, `nombre_municipio`, `atribucion`, `aviso`, `metodo` y `procedencia`. El sidecar lleva `metadatos_licencia` (resumen, linaje y restricciones de acceso con la atribución, condición (b) de #247). Un municipio sin cauces es una colección vacía en el derivado (ADR 0072) y no se publica.

**Datos reales publicados el 2026-11-29 (#354, CA11).** Descarga real de IDEE (`servidumbre-cauces-municipios --ambito`, caché en `data/raw`) y `publicar-capas --capa servidumbre_cauces --ambito`. Ningún fichero pasa de 3.000.000 bytes y ninguno se simplificó. Volver a publicar no cambia `git status`.

| Municipio | Franjas | Bytes | Simplificado | Ids reparados |
| --- | --- | --- | --- | --- |
| 28043 Colmenar de Oreja | 280 | 1.022.538 | no | `28043-25`, `28043-277` |
| 28013 Aranjuez | 298 | 988.690 | no | `28013-128` |
| 28052 Chinchón | 445 | 2.743.929 | no | — |
| 28019 Belmonte de Tajo | 18 | 77.103 | no | — |
| 28170 Villaconejos | 19 | 97.943 | no | — |
| 28180 Villarejo de Salvanés | 145 | 683.157 | no | — |
| 28157 Valdelaguna | 142 | 1.068.353 | no | — |

Los siete municipios del ámbito tienen cauces: ninguno sale «capa vacía» con los datos reales. Los ids `<ine>-<k>` no son estables entre descargas.

**Endpoint real:**

| Endpoint | URL | Verificación |
| --- | --- | --- |
| Catálogo de colecciones | `https://api-features.idee.es/collections` | `confirmado`. Lista 38 colecciones reales del tema INSPIRE Hidrografía (`HY-*`) y otros. La colección relevante para "cauce" es `watercourse` (`HY-P Curso de agua`). |
| Esquema de la colección | `https://api-features.idee.es/collections/watercourse/schema?f=json` | `confirmado` → fixture `features_watercourse_schema.json`. Esquema completo con ~30 campos (ver tabla abajo). |
| `items` con filtro espacial `bbox` | `https://api-features.idee.es/collections/watercourse/items?bbox=minx,miny,maxx,maxy&bbox-crs=...EPSG/0/25830&crs=...EPSG/0/25830&f=json` | `confirmado`, probado en tres bbox reales (ver hallazgos 1-3 abajo). |

**Hallazgo 1 — bbox de la parcela rústica real de Colmenar de Oreja (`99043A90100001`, margen 2 m, mismo bbox ya usado por IDEM en la historia 0011): resultado "sin afección", legítimo.** `GET .../items?bbox=467548.15,4442009.35,467616.92,4442039.4&bbox-crs=EPSG:25830&crs=EPSG:25830` → `200 OK`, `numberMatched=0, numberReturned=0` → fixture `features_watercourse_colmenar_rustica_margin2m_sin_afeccion.json`. Ningún curso de agua a menos de 2 m de esta parcela — resultado real, no forzado, coherente con que es una parcela de secano alejada de cualquier río/arroyo cartografiado.

**Hallazgo 2 — bbox de la parcela rústica real de Villaconejos (`99170A90100001`, margen 2 m, mismo bbox que IDEM): resultado POSITIVO real, no un caso de laboratorio.** `GET .../items?bbox=454553.78,4441392.86,454827.45,4441584.42&bbox-crs=EPSG:25830&crs=EPSG:25830` → `200 OK`, `numberMatched=1, numberReturned=1` → fixture `features_watercourse_villaconejos_rustica_margin2m_barranco_montero.json`. El curso de agua encontrado: **`nombre="Barranco del Montero"`**, `id_demarc="ES030"` / `id_demarcd="Tajo"` (**la misma demarcación hidrográfica del Tajo citada textualmente en `docs/vision.md`** como ejemplo de la regla `within_distance` → `requires_authorization`), `ancho_min="1"` (metro), geometría `LineString` real. Esta es la misma parcela que la historia 0011 (IDEM) ya había encontrado en el borde de dos clasificaciones de suelo y dos municipios (Villaconejos/Chinchón) — ahora confirma, además, estar a menos de 2 m de un cauce real con nombre, sentando la base empírica exacta que `docs/vision.md` pedía para la regla de ejemplo.

**Hallazgo 3 — bbox amplio sobre la comarca de Aranjuez (entre Colmenar de Oreja y Villaconejos, por donde pasan el Tajo y el Jarama) para confirmar que el servicio tiene datos reales en profundidad, no solo el caso aislado del hallazgo 2.** `GET .../items?bbox=430000,4428000,445000,4440000&bbox-crs=EPSG:25830&crs=EPSG:25830&limit=10` → `200 OK`, `numberMatched=179` (179 cursos de agua reales en esa comarca) → fixture `features_watercourse_aranjuez_con_datos_reales.json`. Primer feature real: `nombre="Arroyo de Borox"`, `id_demarcd="Tajo"`, `tipo_cursod="Curso natural"`, `persistd="Permanente"`, `ancho_min="5"`/`ancho_max="20"` (metros), `longitud=5700.4` (metros), geometría `LineString` 3D real (con cota Z) de cientos de puntos, `fuented="Instituto Geográfico Nacional"`.

**Esquema de campos confirmado (`features_watercourse_schema.json`, cruzado contra los features reales de los tres hallazgos anteriores):**

| Campo | Tipo | Significado confirmado |
| --- | --- | --- |
| `nombre` | `string` | Nombre propio del curso de agua (p. ej. "Barranco del Montero", "Arroyo de Borox"). Puede venir nulo (`nil_nombre`/`nilreason_nombre` presentes en el esquema para ese caso, no observado en los features reales de esta pasada). |
| `id_demarc` / `id_demarcd` | `string` | Código (`ES030`) y nombre (`Tajo`) de la demarcación hidrográfica — **coincide exactamente con la "Confederación Hidrográfica del Tajo" citada en `docs/vision.md`**. |
| `ancho_min` / `ancho_max` | `string` (numérico) | Anchura mínima/máxima del cauce, en metros. |
| `persist` / `persistd` | `string` (código INSPIRE `WaterPersistenceValue`) / `string` (legible) | Permanente/intermitente (`persistd="Permanente"` en los dos features reales con valor, p. ej.). |
| `orden` / `orden_esq` / `orden_esqd` | `string` | Orden del curso en la jerarquía de la red (p. ej. escala de Pfaffstetter, `orden_esqd="Pfaffstetter"`). |
| `tipo_curso` / `tipo_cursod` | `string` | Natural/artificial (`tipo_cursod="Curso natural"` real). |
| `longitud` | `number` | Longitud total del curso, en metros. |
| `fecha_alta` | `string` (formato `date`) | Fecha de alta del dato en el sistema. |
| `canaliza`, `marea`, `nativeness`, `drainsbasin`, `condicion`/`condiciond`, `fuente`/`fuented`, `situacion`/`situaciond`, `jerarquia`/`jerarquiad`, `origen`/`origend`, `origen_z`/`origen_zd` | varios | Presentes en el esquema y poblados en al menos un feature real de los 179 del hallazgo 3; sin consumidor identificado todavía (ver ADR 0012 para la decisión de qué campos modelar). |
| `hydroid_localid` / `inspireid_localid` | `string` | Identificadores INSPIRE del feature. `inspireid_localid` tiene `x-ogc-role: id` (es el identificador primario de la colección). |
| geometría | `LineString` (2D o 3D, con cota Z real) | **Línea, no polígono** — representa el eje/centro del cauce, no un área. Relevante para el diseño del Bloque 2 (ver ADR 0012): el cálculo de "a menos de 100 m de un cauce" se hace de forma natural como distancia punto-a-línea, no como intersección de polígonos. |

### B) Peligrosidad por inundación (zonas inundables, por periodo de retorno) — IDEE, WMS 1.3.0 raster — `confirmado`, con limitación real de forma (sin geometría de polígono)

- **Protocolo:** WMS 1.3.0 (GeoServer real — el propio servicio revela `http://localhost:8080/geoserver/...` en el `schemaLocation` de sus respuestas `GetFeatureInfo`, confirmando el backend). Sin autenticación.
- **Formato de respuesta:** `image/png` (`GetMap`); `application/vnd.ogc.gml` o `text/html` (`GetFeatureInfo`); XML (`GetCapabilities`).
- **CRS:** soporta explícitamente `EPSG:25830` entre una lista amplia (`CRS:84, EPSG:25828-25831, EPSG:32630, EPSG:3857, EPSG:4230, EPSG:4258, EPSG:4326...`) → fixture `wms_inundaciones_getcapabilities.xml`.
- **Licencia:** no verificada explícitamente con cita textual en esta pasada (`asumido`).
- **Estado:** `confirmado` como servicio real y funcional; **con una limitación real importante** (ver abajo) frente a lo que el Bloque 2 de la historia 0012 esperaba (lista de elementos con geometría poligonal).

**Endpoint real:**

| Endpoint | URL | Verificación |
| --- | --- | --- |
| WMS Peligrosidad por Inundación | `https://servicios.idee.es/wms-inspire/riesgos-naturales/inundaciones` | `confirmado`. `GetCapabilities` real → fixture `wms_inundaciones_getcapabilities.xml`. Capas reales: `NZ.Flood.FluvialT10`, `NZ.Flood.FluvialT100`, `NZ.Flood.FluvialT500` (fluvial, periodos de retorno 10/100/500 años), `NZ.Flood.MarinaT100`, `NZ.Flood.MarinaT500` (costera), `EL.GridCoverage`. |

**Hallazgo 4 — el valor que devuelve `GetFeatureInfo` es una profundidad de agua en metros, en un píxel/punto del raster, NO una entidad poligonal con atributos (nombre de zona, tipo, periodo de retorno como campo).** Confirmado con `INFO_FORMAT=text/html` (más legible que el GML crudo, que solo expone un `GRAY_INDEX` numérico sin etiqueta): la tabla de respuesta real dice literalmente `"Profundidad del agua (metros)"` como cabecera de columna. Sobre la parcela rústica real de Colmenar de Oreja (mismo bbox del hallazgo 1, capa `NZ.Flood.FluvialT100`) → `"NO DATA"` → fixture `wms_getfeatureinfo_colmenar_rustica_t100_margin2m.html` (y su equivalente GML crudo, `wms_getfeatureinfo_colmenar_rustica_t100_margin2m.xml`, con `GRAY_INDEX=999.0` — **`999.0` es el código de "NO DATA" de esta capa, confirmado por la etiqueta legible del `text/html`, no el sentinel genérico de "fuera de cobertura del raster"**, que es un número totalmente distinto, ver hallazgo 5). Sobre Villaconejos (mismo bbox del hallazgo 2, capas `FluvialT10` y `FluvialT100`) → también `"NO DATA"` en ambas → fixtures `wms_getfeatureinfo_villaconejos_rustica_fluvialt10_margin2m.html` / `..._fluvialt100_margin2m.html`. **Sin afección por inundación fluvial en ninguno de los dos municipios de referencia del MVP, para los periodos de retorno probados** — resultado real y legítimo, igual que ya ocurrió con IDEM/BOE en historias anteriores.

**Hallazgo 5 — prueba positiva real de que el servicio SÍ tiene datos cuando existe riesgo real, para no confundir "sin afección en las dos parcelas del MVP" con "el servicio siempre devuelve vacío".** `GetMap` real sobre un bbox amplio que cubre el curso del río Manzanares en Madrid capital (`EPSG:4326`, `bbox=40.38,-3.75,40.48,-3.65`, capa `NZ.Flood.FluvialT100`) → `200 OK`, imagen PNG real de 800×800 con **175 colores distintos** (gradiente de azules clasificando profundidad de inundación) sobre fondo transparente → fixture `wms_getmap_manzanares_t100_real_con_riesgo.png`. Confirma que el servicio renderiza zonas de riesgo reales con clasificación por color donde existen, y que el "NO DATA" de las parcelas del MVP es un resultado genuino de esa ubicación, no un servicio roto o vacío por defecto. (Un intento de localizar con `GetFeatureInfo` el valor exacto de profundidad en un píxel concreto de esa zona azul no acertó la coordenada exacta del píxel dentro del tiempo de esta verificación — no se considera necesario repetirlo: la prueba visual de 175 colores reales ya es evidencia suficiente de que el servicio tiene datos reales en esa zona, y el objetivo de esta prueba era descartar "el servicio está vacío siempre", no medir una profundidad exacta.)

**Limitación real para el diseño del Bloque 2 (ver ADR 0012): este servicio es un raster de profundidad de agua, no una colección de entidades vectoriales con geometría poligonal y atributos (nombre de zona inundable, tipo de zona, periodo de retorno como campo tabular).** `GetFeatureInfo` da un único valor numérico (profundidad) en el punto consultado — no hay "lista de zonas inundables que intersectan el bbox" como sí la hay para IDEM (`LandClassification`, historia 0011) o para los cursos de agua de la sección A de este mismo hallazgo. Esto cumple exactamente el supuesto que la propia historia 0012 (Bloque 2, AC de "método de consulta") anticipó explícitamente: *"salvo que el Bloque 1 documente explícitamente que ningún método disponible devuelve geometría, en cuyo caso se usa el mejor método disponible y esa limitación queda documentada como tal en el adapter"* — es exactamente este caso.

### C) Dominio Público Hidráulico deslindado/cartográfico y Zona de Servidumbre/Policía — MITECO (gateway legacy `wms.mapama.gob.es`) — `bloqueado`

**No se encontró ningún servicio funcional para estas capas específicas, a pesar de usar las URLs reales y oficiales citadas por el propio catálogo de datos abiertos de MITECO** (`https://catalogo.datosabiertos.miteco.gob.es/catalogo/`, dataset "Cauces con DPH deslindado" → fixture `ckan_package_show_cauces_dph_deslindado.json`). Esto no es una URL adivinada ni un nombre de capa supuesto: es la URL que el propio Ministerio publica como el `GetCapabilities` de este servicio.

- **URLs oficiales probadas (citadas literalmente por el catálogo CKAN de MITECO):**
  - `https://wms.mapama.gob.es/sig/Agua/DPHDeslindado?service=wms&request=GetCapabilities` (Cauces con DPH deslindado) → fixture `wms_mapama_dph_deslindado_getcapabilities_roto.xml`.
  - `https://wms.mapama.gob.es/sig/agua/DPHCartografico?service=wms&request=GetCapabilities` (Cauces con DPH cartográfico) → fixture `wms_mapama_dph_cartografico_getcapabilities_roto.xml`.
  - `https://wms.mapama.gob.es/sig/agua/ZI_LaminasQ100?service=wms&request=GetCapabilities` (variante de Zonas Inundables publicada también por MITECO, no solo por IDEE) → fixture `wms_mapama_zi_laminasq100_getcapabilities_roto.xml`.
- **Resultado real, idéntico en las tres:** `200 OK`, `Content-Type: text/xml`, cuerpo:
  ```
  <ServiceExceptionReport version="1.1.1"><ServiceException code="InvalidFormat">
  [ Referencia a objeto no establecida como instancia de un objeto.
    System.NullReferenceException: Referencia a objeto no establecida como instancia de un objeto.
    en _Default.ConstruirServiceArcGISBaseUrl() en ...\wms\wms.aspx.cs:línea 606
    en _Default.Page_Load(...) en ...\wms\wms.aspx.cs:línea 848 ]
  </ServiceException></ServiceExceptionReport>
  ```
  Es decir, **una excepción de referencia nula sin capturar en el backend ASP.NET del propio Ministerio** (traza de pila real, con nombres de fichero/línea reales), no un error de autenticación, de formato de parámetros o de nombre de capa equivocado.
- **Confirmado que el fallo es sistémico, no específico de "Agua" ni de las capas DPH/ZI concretas:** repitiendo exactamente la misma petición (`GetMap` con parámetros completos y válidos: `layers=0&styles=&srs=EPSG:25830&bbox=...&width=256&height=256&format=image/png`) contra una carpeta completamente ajena al dominio hídrico (`/sig/Biodiversidad/LIC/wms.aspx`, Lugares de Interés Comunitario) → **idéntica excepción, mismo `NullReferenceException` en la misma línea de código** → fixture `wms_mapama_biodiversidad_lic_getmap_roto_control.xml`. Esto descarta que el problema sea "nombre de capa incorrecto" o "carpeta Agua mal adivinada": **todo el gateway legacy `wms.mapama.gob.es/sig/*/wms.aspx` está roto en producción**, a fecha de esta verificación (2026-10-16), para cualquier petición que pase de la validación inicial de parámetros (`service=WMS` + `request` reconocido) y llegue a construir la URL base real contra ArcGIS Server.
- **Lo que SÍ se probó antes de llegar a esta conclusión** (para que quede constancia de que no es un primer intento fallido dado por perdido): variaciones de mayúsculas/minúsculas en los parámetros, con/sin `VERSION`, con/sin `FORMAT`, `GetCapabilities` y `GetMap` por separado, `SERVICE=WFS` (confirma mensaje distinto, `"service is not WMS"`, es decir, ese código de validación sí funciona; el `NullReferenceException` solo aparece cuando `SERVICE=WMS` es aceptado y la petición avanza a construir la URL de ArcGIS), HTTP sin TLS (puerto 80 cerrado, no es una vía alternativa), y el catálogo REST nativo de ArcGIS Server en `sig.mapama.gob.es/arcgis/rest/services` (responde, `confirmado` como servicio real, pero solo expone 4 servicios ajenos — `aguaHidroDemarcaciones`, comarcas agrarias/ganaderas, playas — ninguno de dominio público hidráulico ni zonas inundables).
- **Qué significa para el motor de reglas (`within_distance` a `dph_cauce`, citado en `docs/vision.md`):** la geometría exacta del **deslinde legal** del DPH (la línea que separa el cauce de la propiedad privada, con valor jurídico) y de las **zonas de servidumbre (5 m) y policía (100 m)** como capas propias **no están disponibles en ningún servicio en vivo verificado en esta pasada**. El cliente de cursos de agua de la sección A (`watercourse`, geometría de eje/centro del cauce, no el deslinde legal) es la mejor aproximación real disponible — más precisa que nada, pero no idéntica al deslinde legal del DPH (el eje del cauce y el límite de DPH deslindado no son la misma línea; la distancia real sobre la que opera la ley se mide desde el deslinde, no desde el eje). Esta distinción queda documentada explícitamente para que el motor de reglas futuro no asuma que son intercambiables sin más — ver ADR 0012.
- **Decisión de cómo proceder, dejada para el arquitecto** (ver ADR 0012): no se vuelve a intentar este gateway en esta historia; se usa `watercourse` como aproximación documentada para "cauce" en el cliente del Bloque 2, y se deja constancia explícita de que el deslinde legal exacto del DPH y las zonas de servidumbre/policía como capas propias quedan **sin verificar y sin cliente**, candidatas a una historia futura que pruebe, por ejemplo, el geoportal propio de la Confederación Hidrográfica del Tajo (no probado en esta pasada) en vez de este gateway general del Ministerio.

---

## Vías pecuarias — IDEM, Comunidad de Madrid (Red de Vías Pecuarias)

Verificado por primera vez el 2026-10-16, para la historia 0014 — a diferencia de SNCZI/DPH (historia 0012), que tampoco tenía pasada previa pero sí una pista textual verificable (`docs/vision.md` citando "WMS/WFS del Ministerio"), vías pecuarias arrancaba sin ninguna pista más concreta que "cartografía autonómica, cobertura desigual". Las tres pistas del contexto de la historia 0014 se exploraron en este orden: (1) otros servicios del propio dominio IDEM más allá de `UsoDelSuelo` — **aquí se encontró el resultado**, documentado abajo; (2) catálogo CKAN de MITECO y (3) `datos.comunidad.madrid` no llegaron a probarse porque (1) ya dio un resultado positivo y completo, siguiendo el mismo criterio de parada de la historia 0012 (no seguir buscando alternativas una vez hay un servicio real y suficiente para el Bloque 2).

**Cómo se encontró — nunca adivinando el nombre de una carpeta, siempre confirmando contra la red real:** la historia planteaba como candidatos a probar `ViasPecuarias`, `VP` u otro nombre de carpeta "hermano" de `UsoDelSuelo` bajo el mismo GeoServer (`https://idem.comunidad.madrid/geoidem/`). Ninguno de esos nombres es correcto. El método real que funcionó: pedir el `GetCapabilities` **global** del propio GeoServer (`GET https://idem.comunidad.madrid/geoidem/ows?service=wfs&version=2.0.0&request=GetCapabilities`, sin fijar ningún workspace en la ruta) → `200 OK`, 366 KB, lista de capas de **todos** los workspaces del servidor con su nombre `workspace:capa` → fixture `ows_getcapabilities_global_zonas_workspace.xml`. Filtrando esa lista por el patrón `pecuari|vp|vereda|canada|cordel|colada` aparece una única coincidencia real: `Zonas:IDEM_MA_VIAS_PECUARIAS` — el workspace correcto es `Zonas` (genérico, de "Medio Ambiente/Zonas", no `ViasPecuarias` ni `VP` como anticipaba la historia), con prefijo de capa `IDEM_MA_` (Medio Ambiente) compartido con otras ~37 capas del mismo workspace (cotos de caza, montes, embalses, Red Natura 2000 bajo `Zonas:IDEM_MA_RED_NATURA_PLAN` — candidata evidente para una futura historia de descubrimiento, no tocada aquí).

- **Protocolo:** WMS 1.3.0 y WFS 2.0.0 sobre el mismo GeoServer que IDEM/`UsoDelSuelo` (historia 0011), workspace distinto (`Zonas` en vez de `UsoDelSuelo`).
- **Autenticación:** ninguna.
- **Formato de respuesta:** WFS `GetFeature` → GML 3.2/XML (idéntico patrón a `UsoDelSuelo`); `DescribeFeatureType` → XSD.
- **CRS nativo:** `EPSG:25830`, confirmado real — el filtro `bbox=minx,miny,maxx,maxy,EPSG:25830` (mismo KVP que `UsoDelSuelo`, Catastro y PNOA) devuelve la geometría ya en esa proyección (`srsName="urn:ogc:def:crs:EPSG::25830"` explícito en cada `gml:Polygon`/`gml:MultiSurface` real), sin reproyección del cliente.
- **Licencia:** CC BY 4.0 Comunidad de Madrid, declarada en `AccessConstraints` del `GetCapabilities` WMS del workspace `Zonas` (historia 0021, fixture `tests/fixtures/caminos/idem_zonas_wms_getcapabilities.xml`). No hay documento de licencia aparte.
- **Estado:** `confirmado`.
- **Cobertura de Colmenar de Oreja y Villaconejos:** confirmada explícitamente, con dato real — ambos municipios tienen tramos reales en la capa (15 y 2 respectivamente, ver hallazgo 2), aunque ninguno de los dos está a menos de ~2 km de la parcela rústica de referencia del MVP (ver hallazgo 3).

**Endpoints verificados:**

| Endpoint | URL | Verificación |
| --- | --- | --- |
| `GetCapabilities` global (todos los workspaces) | `https://idem.comunidad.madrid/geoidem/ows?service=wfs&version=2.0.0&request=GetCapabilities` | `confirmado`. Método real que reveló el workspace `Zonas` y la capa `IDEM_MA_VIAS_PECUARIAS` — ver "Cómo se encontró" arriba → fixture `ows_getcapabilities_global_zonas_workspace.xml`. |
| `DescribeFeatureType` | `https://idem.comunidad.madrid/geoidem/Zonas/wfs?service=WFS&version=2.0.0&request=DescribeFeatureType&typeName=Zonas:IDEM_MA_VIAS_PECUARIAS` | `confirmado` → fixture `wfs_describefeaturetype_vias_pecuarias.xml`. Esquema completo, 8 campos + geometría — ver hallazgo 1. |
| `GetFeature` con `BBOX` (método elegido para el cliente) | `https://idem.comunidad.madrid/geoidem/Zonas/wfs?service=WFS&version=2.0.0&request=GetFeature&typenames=Zonas:IDEM_MA_VIAS_PECUARIAS&bbox=minx,miny,maxx,maxy,EPSG:25830` | `confirmado`. Caso "sin vía pecuaria cerca" (las dos parcelas reales del MVP, margen 2 m) → fixtures `wfs_getfeature_bbox_colmenar_rustica_margin2m_sin_afeccion.xml` / `wfs_getfeature_bbox_villaconejos_rustica_margin2m_sin_afeccion.xml`, ambas `numberMatched="0"` — ver hallazgo 3. Caso sin cobertura (Toledo) → fixture `wfs_getfeature_bbox_fuera_cobertura_toledo.xml`, también `numberMatched="0"`, idéntico a "sin vía pecuaria cerca" — misma indistinguibilidad ya confirmada para IDEM/`UsoDelSuelo` (hallazgo 4 de esa sección) y DPH. |
| `GetFeature` con `CQL_FILTER` por municipio (usado solo para verificación en profundidad, no es el método elegido para el cliente — mismo criterio que IDEM/`UsoDelSuelo`) | mismo WFS, `CQL_FILTER=DS_MUNI='COLMENAR DE OREJA'` / `'VILLACONEJOS'` | `confirmado`. 15 tramos reales en Colmenar de Oreja → fixture `wfs_cql_colmenar_municipio_completo_15_tramos.xml`; 2 tramos reales en Villaconejos → fixture `wfs_cql_villaconejos_municipio_completo_2_tramos.xml` — ver hallazgo 2. |
| `GetCapabilities` del WMS del workspace `Zonas` | `https://idem.comunidad.madrid/geoidem/Zonas/wms?service=WMS&version=1.3.0&request=GetCapabilities` | `confirmado`, consultado solo para leer el `Title`/`Abstract` de la capa (no se usa como método de consulta del cliente, mismo criterio que IDEM/`UsoDelSuelo`: no da geometría de polígono en `GetFeatureInfo`, no probado en detalle por no ser necesario) → fixture `wms_zonas_getcapabilities.xml`. |

**Hallazgo 1 — esquema completo de campos, confirmado con `DescribeFeatureType` real y cruzado contra los 17 features reales observados (15 de Colmenar + 2 de Villaconejos).** El elemento `Zonas:IDEM_MA_VIAS_PECUARIAS` trae:

| Campo | Tipo (XSD) | Poblado en los 17 features reales | Significado confirmado |
| --- | --- | --- | --- |
| `CD_MUNI` | `string` | Sí, siempre | Código de municipio (p. ej. `28043`, `28170`) — mismo código que Catastro/IDEM `UsoDelSuelo`. |
| `DS_MUNI` | `string` | Sí, siempre | Nombre de municipio. |
| `DS_NOMBRE` | `string` | Sí, siempre | Nombre propio del tramo/elemento (p. ej. `"Cañada de la Alameda"`, `"Vereda del Raso"`, pero también `"Abrevadero"`, `"Descansadero Valle de San Juan"` — ver hallazgo 2 sobre `DS_TIPO`). |
| `CD_VP` | `string` | Sí, siempre | Código corto de la vía pecuaria (p. ej. `2804307` para una cañada; `280430E`, con letra en vez de dígito final, para los elementos anejos tipo abrevadero/descansadero — patrón real, no documentado en ningún sitio, encontrado al inspeccionar los 17 valores). |
| `DS_TRAMO` | `decimal` | Sí, pero **siempre `0`** en los 17 features reales observados (confirmado además con `CQL_FILTER=DS_TRAMO>0` sobre la capa completa de la Comunidad de Madrid: `numberMatched="0"`, ningún tramo de ningún municipio tiene valor distinto de 0) | Campo declarado para numerar sub-tramos de una misma vía pecuaria, **sin ningún uso real observado todavía** — documentado como posible pero no confirmado, no se asume que vaya a aparecer poblado en otro municipio. |
| **`DS_TIPO`** | **`string`** | Sí, siempre | **Es el campo de tipo de vía pedido explícitamente por el Bloque 1 de la historia.** Valores reales observados en los 17 features de Colmenar/Villaconejos: `"Cañada"`, `"Vereda"`, `"Colada"` — **tres de los cuatro tipos legales citados en la historia** (ningún `"Cordel"` en estos dos municipios concretos, pero sí confirmado real en otros municipios de la Comunidad de Madrid: `CQL_FILTER=DS_TIPO='Cordel'` sobre la capa completa → `numberMatched="301"`, p. ej. `"Cordel de las Merinas"` en Aldea del Fresno → fixture `wfs_cql_dstipo_cordel_muestra_comunidad_madrid.xml`). **Además, tres valores reales que NO son ninguno de los cuatro tipos legales de vía pecuaria que anticipaba la historia**: `"Abrevadero"`, `"Descansadero"`, `"Descansadero-Abrevadero"` — elementos anejos a la red (puntos de descanso/abrevado del ganado), geolocalizados en la misma capa con la misma estructura de campos que una cañada/vereda/colada real, no un tipo de vía pecuaria en sí. Documentado explícitamente como hallazgo, no filtrado ni descartado por este registro — decisión de si el cliente los incluye o los excluye queda para el ADR 0014. |
| `NM_LONG` | `double` | Sí, siempre | Longitud real del tramo/elemento, en metros (p. ej. `10492.01` m para "Vereda del Cristo"). |
| `NM_AREA` | `double` | Sí, siempre | Superficie real del polígono del tramo/elemento, en m² (p. ej. `122148.09` m² para "Vereda del Cristo"). **No existe ningún campo explícito de "anchura legal" en el esquema** — ver hallazgo 2 sobre esta ausencia y sobre la relación `NM_AREA`/`NM_LONG`. |
| `GEOMETRY1` | `gml:GeometryPropertyType` (genérico en el XSD) | Sí, siempre | Geometría real del tramo — **siempre `gml:Polygon` o `gml:MultiSurface`** (nunca una línea/curva abierta) — ver hallazgo 3 sobre la forma real. |

**Hallazgo 2 — no existe ningún campo de "anchura legal" en el esquema real, confirmado por ausencia, no asumido.** La historia pedía confirmar explícitamente si existe un campo de anchura legal en metros. El esquema completo (`DescribeFeatureType`, 8 campos + geometría, tabla del hallazgo 1) no tiene ningún campo con ese significado — ni `ANCHO`, ni `ANCHURA`, ni ningún nombre equivalente. Lo que sí existen son `NM_LONG` (**perímetro** del polígono, no la longitud de la vía; corregido en #535) y `NM_AREA` (superficie) del polígono real del tramo, de los que se puede **derivar** una anchura media aproximada (`2·NM_AREA / NM_LONG`, la anchura media de una franja alargada; los valores que siguen, calculados como `NM_AREA / NM_LONG`, salen ≈ la mitad de la anchura real) — comprobado real sobre los 17 features: para los tramos de tipo `"Vereda"` esa anchura derivada sale entre ~9 y ~12 m (p. ej. "Vereda del Cristo": 122148.09/10492.01 ≈ 11.64 m); para los de tipo `"Cañada"` sale entre ~35 y ~38 m (p. ej. "Cañada de la Alameda": 171197.68/4839.01 ≈ 35.38 m); para los de tipo `"Colada"` sale entre ~14 y ~17 m. **Estos valores derivados NO coinciden con las anchuras legales de referencia que cita la propia historia** (vereda ≥ 20,89 m, cañada ≥ 75 m) — son sistemáticamente menores, consistente con el fenómeno real conocido de ocupación/reducción de facto de vías pecuarias frente a su anchura legal original, pero esta discrepancia **se documenta aquí como hallazgo, no se resuelve**: decidir si el cliente expone esta anchura derivada, y si se debe usar en vez de — o además de — la anchura legal de referencia, es una decisión del ADR 0014 y, en última instancia, del motor de reglas futuro (ver "Fuera de alcance" de la historia 0014, que ya anticipaba explícitamente no resolver esta reconciliación).

**Hallazgo 3 — geometría real: polígono (área real, no línea de eje), con un caso real confirmado de multi-parte (`MultiSurface`), sin ningún anillo interior observado.** De los 17 features reales (15 Colmenar + 2 Villaconejos), 16 traen un único `gml:Polygon` con un único `gml:exterior` y **cero `gml:interior`** (a diferencia de IDEM/`UsoDelSuelo`, historia 0011, que sí tiene huecos reales) — el polígono representa la franja/superficie real de la vía pecuaria ya cartografiada con su anchura, no el eje/centro como los cursos de agua de la historia 0012 (`LineString`). **Un feature real, `"Vereda de la Mesa"` (Colmenar de Oreja, `CD_VP=2804303`), trae `gml:MultiSurface` con 2 `gml:surfaceMember`/`gml:Polygon` distintos** — mismo patrón de geometría multi-parte ya conocido en este proyecto para edificios de Catastro con varios cuerpos (historia 0002), nunca antes visto en una fuente IDEM. Esto responde de forma concluyente la pregunta abierta de la historia sobre la forma de la geometría: **es un polígono (franja con anchura ya cartografiada), nunca una línea** — a diferencia de los cursos de agua (historia 0012), y sin el problema de anillos interiores que sí tuvo IDEM/`UsoDelSuelo` (historia 0011). `domain.geometry.Geometry` (anillos exteriores, multi-parte, sin huecos) encaja exactamente con esta forma real sin ningún cambio — ver ADR 0014.

**Hallazgo 4 — bbox real sobre las dos parcelas del MVP: "sin vía pecuaria cerca" en ambas, resultado real y legítimo, no un artefacto del margen de 2 m.** `GET .../wfs?...&bbox=467548.15,4442009.35,467616.92,4442039.4,EPSG:25830` (parcela rústica `99043A90100001` de Colmenar de Oreja, mismo bbox ya usado por IDEM/`UsoDelSuelo` y por cursos de agua) → `200 OK`, `numberMatched="0"` → fixture `wfs_getfeature_bbox_colmenar_rustica_margin2m_sin_afeccion.xml`. `GET .../wfs?...&bbox=454553.78,4441392.86,454827.45,4441584.42,EPSG:25830` (parcela rústica `99170A90100001` de Villaconejos) → idéntico, `numberMatched="0"` → fixture `wfs_getfeature_bbox_villaconejos_rustica_margin2m_sin_afeccion.xml`. **Confirmado que no es un margen demasiado pequeño**: calculando la distancia real desde el centroide de cada parcela (mismos centroides ya usados por Catastro, `Consulta_CPMRC`) hasta el punto más cercano de cada uno de los 17 tramos reales del hallazgo 2 (aproximación por puntos de la polilínea, no por distancia exacta punto-a-polígono), el tramo más cercano a Colmenar de Oreja está a ≈2,39 km (`"Vereda del Cristo"`) y el más cercano a Villaconejos está a ≈2,25 km (`"Vereda del Raso"`) — ambas muy por encima de cualquier margen razonable de punto flotante. Es un resultado real: las dos parcelas de referencia del MVP, elegidas en la historia 0001 por su simplicidad catastral, simplemente no están cerca de ninguna vía pecuaria cartografiada.

**Hallazgo 5 — prueba positiva real de que el servicio sí tiene datos ricos, para no confundir "sin vía pecuaria cerca de las dos parcelas del MVP" con "la capa está vacía o es pobre".** Los municipios completos de Colmenar de Oreja y Villaconejos sí tienen tramos reales (15 y 2 respectivamente, hallazgo 2) y la Comunidad de Madrid completa tiene **1694 features reales** en esta capa (confirmado con `GetFeature&resultType=hits` sin filtro, sin descargar el contenido completo). El `Abstract` real del `GetCapabilities` del WMS (`Title="Red de Vías Pecuarias de la Comunidad de Madrid"`) cita explícitamente la norma de origen: *"Ley 8/1998, de 15 de junio, de Vías Pecuarias de la Comunidad de Madrid"* y confirma textualmente *"el territorio de la Comunidad de Madrid es atravesado por cuatro cañadas reales, además de por gran número de otras vías pecuarias (cordeles, veredas y coladas)"* — cita que confirma independientemente la taxonomía de cuatro tipos ya anticipada por la historia, aunque el campo real (`DS_TIPO`) tenga también los tres valores anejos no legales ya señalados en el hallazgo 1.

---

## Vías pecuarias por municipio del ámbito — recorte con los límites del IGN (historia #36)

Verificado el 2026-11-26. Las 7 respuestas reales de IDEM por bbox del término de cada municipio (margen 2 m, EPSG:25830, mismo KVP que arriba) están en `tests/fixtures/livestock_trails/wfs_getfeature_bbox_municipio_<ine>.xml`. Los límites son los de la fixture recortada del IGN (`caminos/ign_au_ambito_7_municipios.xml`, sección "Límites municipales"). Los números salen de `ShapelyPolygonClipper` con esos datos, no de un cálculo a mano (lección 0017).

| INE | Municipio | `numberMatched` del bbox | Piezas no vacías tras recortar |
| --- | --- | --- | --- |
| 28043 | Colmenar de Oreja | 32 | 19 |
| 28013 | Aranjuez | 33 | 25 |
| 28052 | Chinchón | 47 | 23 |
| 28019 | Belmonte de Tajo | 1 | 0 |
| 28170 | Villaconejos | 11 | 4 |
| 28180 | Villarejo de Salvanés | 14 | 7 |
| 28157 | Valdelaguna | 10 | 1 |

- **El bbox trae vecinos**: los 7 bbox devuelven 94 tramos distintos (por `CD_VP`), de los que 27 no tocan ningún término del ámbito (Titulcia y otros municipios colindantes). Recortar es lo que los descarta. Total de piezas: 79.
- **Tramos con más de una pieza** (cruzan dos o tres términos del ámbito): 11 de 94. Todos los tramos del ámbito de la fixture CQL (los 15 de Colmenar y los 2 de Villaconejos) tienen al menos una pieza no vacía.
- **Astillas** (áreas de las 79 piezas): mínimo 0,009 m², mediana 21 817,33 m², máximo 627 295,18 m². Menores de 1 m²: 12; menores de 10 m²: 12; menores de 100 m²: 13. Son la diferencia entre la línea municipal que usó IDEM al partir cada vía y la del IGN. No se filtran (umbral de publicación pendiente con el fundador, ADR 0032).
- **Tramo real elegido para el test de dos municipios**: `2801308`, "Vereda de Colmenar" (`MultiSurface` de 2 partes). Área del original 106 767,37 m²; pieza en Colmenar de Oreja 8 020,96 m² (1 anillo); pieza en Aranjuez 98 746,41 m² (3 anillos); suma igual al original con diferencia < 0,01 m². No cae en ningún otro municipio del ámbito.
- **Guarda de truncado**: cada respuesta de IDEM trae `numberMatched`; si no coincide con las features parseadas, el adapter lanza `IncompleteWfsResponseError` y no cachea. Las 7 respuestas reales cumplen la guarda (CA5 de #36, integración).
- **Licencia**: `CC BY 4.0 Comunidad de Madrid`, leída de `AccessConstraints` (sección anterior); el adapter ya la rellena en `Provenance.license`.

## Montes de utilidad pública — IDEM, Comunidad de Madrid (`Zonas:IDEM_MA_MONTES_UP`, historia #220)

Verificado el 2026-11-27 (peticiones reales; fixtures en `tests/fixtures/public_utility_forests/`).

- **Servicio**: mismo GeoServer y workspace que las vías pecuarias, WFS 2.0.0 en `https://idem.comunidad.madrid/geoidem/Zonas/wfs`, capa `Zonas:IDEM_MA_MONTES_UP`, EPSG:25830. 208 elementos en toda la Comunidad.
- **Esquema** (`DescribeFeatureType`, `wfs_describefeaturetype_montes_up.xml`): `CD_UP` (decimal), `DS_ELENCO`, `DS_NOMBRE`, `DS_MUNICIPIO`, `CD_COMARCA`, `DS_PROPIETARIO`, `DS_NOM_PROPIETARIO`, `DS_GESTION`, `CD_ANNO_INCOR_CAT`, `DS_DESLINDE`, `FC_APROB_DESLINDE`, `DS_AMOJONAMIENTO`, `FC_APROB_AMOJONA`, `NM_SUPERF_CATALOGO`, `GEOMETRY1`.
- **Titularidad**: la capa publica `DS_PROPIETARIO` y `DS_NOM_PROPIETARIO`. El parser lee solo `CD_UP`, `DS_NOMBRE`, `DS_MUNICIPIO` y la geometría (lista blanca); esos dos campos no entran en el dominio ni en ningún fichero. En las fixtures, sus valores reales están sustituidos por «PROPIETARIO FICTICIO» y «TITULAR FICTICIO».
- **Licencia**: `CC BY 4.0 Comunidad de Madrid`, `AccessConstraints` del workspace `Zonas` (mismo texto que vías pecuarias; el proveedor no publica un documento aparte). El test de integración de #220 la vuelve a leer del `GetCapabilities`.
- **Cobertura del ámbito** (bbox de cada término, margen 2 m; `numberMatched` y piezas tras recortar con el límite del IGN):

| INE | Municipio | `numberMatched` | Piezas tras recortar |
| --- | --- | --- | --- |
| 28043 | Colmenar de Oreja | 0 | 0 |
| 28013 | Aranjuez | 1 | 1 (`208` Soto de las Cuevas) |
| 28052 | Chinchón | 1 | 1 (`184`, 122 m²: astilla de borde) |
| 28019 | Belmonte de Tajo | 2 | 1 (`182`, 1 920 m²: astilla de borde) |
| 28170 | Villaconejos | 0 | 0 |
| 28180 | Villarejo de Salvanés | 1 | 0 |
| 28157 | Valdelaguna | 2 | 2 (`182` y `184`, multiparte) |

- **Colmenar de Oreja no tiene ningún monte**: la capa sale vacía y es un resultado válido («sin montes»).
- **Astillas**: dos piezas (Chinchón, Belmonte) son diferencia entre la línea municipal de IDEM y la del IGN. No se filtran (como en vías pecuarias, ADR 0032).
- **Anillos interiores**: las respuestas de Valdelaguna traen `gml:interior` (21 contra 28 `gml:exterior`). El parser solo lee `gml:exterior` (ADR 0011): el área de la pieza puede sobrestimar el monte si hay claros dentro. Pendiente si algún día se publica el área.
- **No usado**: el catálogo nacional de MITECO; la capa autonómica es de la misma administración, ya en EPSG:25830 y con licencia leída.

### Publicación (#224)

`publicar-capas --capa montes_utilidad_publica --ambito` (ADR 0067) publica `site/datos/montes_utilidad_publica/<ine>.geojson` en EPSG:4326 con su procedencia. Propiedades por feature: solo `codigo_monte` (el `CD_UP`), `nombre`, `fecha_dato` y `procedencia`. No se publica `area_m2`. Atribución `CC BY 4.0 Comunidad de Madrid` y aviso «cartografía informativa del catálogo de montes de utilidad pública».

Bloque 0 (2026-11-29): las 7 fixtures de #220 por el productor real y luego por `publicar-capas`. Después, el ámbito real descargado con red ese mismo día (IDEM y el IGN respondieron desde el runner de Actions). **Las dos salidas son idénticas byte a byte**: las fixtures son grabaciones de las mismas respuestas.

| INE | Municipio | Features | Partes por feature | Bytes publicados | `poligonos_reparados` |
| --- | --- | --- | --- | --- | --- |
| 28013 | Aranjuez | 1 | `208`: 1 | 5 437 | — |
| 28019 | Belmonte de Tajo | 1 | `182`: 7 (6 en el derivado) | 1 966 | `182` |
| 28052 | Chinchón | 1 | `184`: 3 | 1 492 | — |
| 28157 | Valdelaguna | 2 | `182`: 2; `184`: 26 | 124 559 | — |
| 28043, 28170, 28180 | Colmenar de Oreja, Villaconejos, Villarejo de Salvanés | 0 | — | «capa vacía, no se publica» | — |

- **Belmonte de Tajo (`182`)**: una de las 6 partes de la astilla de borde se autointersecta al redondear a 6 decimales. `make_valid` la parte en dos y la pieza se publica con 7 partes válidas. La astilla de Chinchón (122 m²) pasa sin reparar. Ninguna pieza real queda vacía ni inválida tras reparar.
- Ningún fichero se acerca al umbral de 3 000 000 bytes: no se simplifica ninguno.

## Red Natura 2000 y espacios protegidos — IDEM, Comunidad de Madrid (Planes de Gestión)

Verificado en profundidad el 2026-10-16, para la historia 0015, a partir de un hallazgo de pasada de la historia 0014 (`Zonas:IDEM_MA_RED_NATURA_PLAN`, mismo workspace `Zonas` del GeoServer de IDEM ya usado para vías pecuarias) — nunca dado por bueno solo por el nombre de la capa, verificado con el mismo rigor que el resto de fuentes.

**Confirmado con evidencia textual real que es la Red Natura 2000 oficial.** El `Title` real del `GetCapabilities` del WMS del workspace `Zonas` para esta capa dice literalmente: *"Planes de Gestión de Espacios Protegidos Red Natura 2000 de la Comunidad de Madrid"*; el `Abstract` añade *"a escala 1:25.000 del año 2014"* (bilingüe ES/EN, el texto en inglés confirma *"Plans for the Management of Protected Areas of Natura 2000 Network"*) → fixture `wms_zonas_getcapabilities.xml`. Los valores reales del campo `DS_PLAN` citan explícitamente ZEC y ZEPA (ver hallazgo 1) — confirmación independiente, no solo por el nombre de la capa.

- **Protocolo:** WFS 2.0.0 (verificado real para esta capa concreta, no asumido por compartir workspace con vías pecuarias) y WMS 1.3.0, mismo GeoServer de IDEM.
- **Autenticación:** ninguna.
- **Formato de respuesta:** GML 3.2/XML (`GetFeature`), XSD (`DescribeFeatureType`).
- **CRS nativo:** `EPSG:25830`, verificado real para esta capa (`srsName="urn:ogc:def:crs:EPSG::25830"` en la geometría real devuelta, y `<CRS>EPSG:25830</CRS>` en el `GetCapabilities` del WMS) — no asumido por analogía con vías pecuarias/IDEM.
- **Licencia:** no verificada explícitamente con cita textual (`asumido`).
- **Estado:** `confirmado`, con una precisión importante de alcance (ver hallazgo 2).
- **Cobertura de Colmenar de Oreja y Villaconejos:** confirmada explícitamente, con dato real — las tres geometrías probadas (dos parcelas rústicas del MVP y una referencia catastral urbana real) caen dentro de la misma zona de plan de gestión (ver hallazgo 3).

**Endpoints verificados:**

| Endpoint | URL | Verificación |
| --- | --- | --- |
| `DescribeFeatureType` | `https://idem.comunidad.madrid/geoidem/Zonas/wfs?service=WFS&version=2.0.0&request=DescribeFeatureType&typeName=Zonas:IDEM_MA_RED_NATURA_PLAN` | `confirmado` → fixture `wfs_describefeaturetype_red_natura.xml`. Esquema completo, 5 campos + geometría — ver hallazgo 1. |
| `GetFeature` con `BBOX` (método elegido para el cliente) | `https://idem.comunidad.madrid/geoidem/Zonas/wfs?service=WFS&version=2.0.0&request=GetFeature&typenames=Zonas:IDEM_MA_RED_NATURA_PLAN&bbox=minx,miny,maxx,maxy,EPSG:25830` | `confirmado`. Tres geometrías reales probadas, las tres con afección real (ver hallazgo 3) → fixtures `wfs_getfeature_bbox_colmenar_rustica_margin2m.xml`, `wfs_getfeature_bbox_colmenar_urbana_margin2m.xml`, `wfs_getfeature_bbox_villaconejos_rustica_margin2m.xml`. |
| `GetFeature` con `CQL_FILTER=CD_ZONA='A'` (solo para verificación, no es el método del cliente) | mismo WFS | `confirmado`, muestra real de una zona de conservación prioritaria (`numberMatched="38"`) distinta del plan que cubre el MVP → fixture `wfs_cql_cd_zona_a_muestra_jarama_henares.xml` — ver hallazgo 1. |
| `GetFeature&resultType=hits` sin filtro (recuento total) | mismo WFS | `confirmado`. `numberMatched="215"` en toda la Comunidad de Madrid, `numberReturned="0"` (sin descargar contenido) → fixture `wfs_gethits_total_215_comunidad_madrid.xml`. |
| `GetCapabilities` del WMS del workspace `Zonas` | `https://idem.comunidad.madrid/geoidem/Zonas/wms?service=WMS&version=1.3.0&request=GetCapabilities` | `confirmado`, consultado para leer `Title`/`Abstract`/`CRS` de la capa → fixture `wms_zonas_getcapabilities.xml`. |
| Gateway legacy de MITECO (`wms.mapama.gob.es/sig/Biodiversidad/RedNatura2000/wms.aspx`, nombre de carpeta citado por el catálogo de datos abiertos del Ministerio) | — | `bloqueado`, mismo `NullReferenceException` real ya confirmado sistémico en la historia 0012 (DPH) → fixture `wms_mapama_biodiversidad_rednatura_getcapabilities_roto.xml`. No se investiga más allá: ya confirmado en 0012 que todo el gateway `wms.mapama.gob.es/sig/*/wms.aspx` está roto en producción, no es específico de esta capa. |
| Catálogo CKAN de MITECO (`catalogo.datosabiertos.miteco.gob.es`, mismo método que sí funcionó en la historia 0012) | — | **Inconcluso, no `bloqueado`**: fallo de conexión TLS real (`Recv failure: Connection reset by peer`) en 3 intentos repetidos en esta sesión, mientras otros dominios `.gob.es` y servicios ya usados respondieron con normalidad en la misma sesión → fixture `ckan_miteco_red_natura_intento_fallido.txt`. Documentado honestamente como intento real sin resultado concluyente, no como "catálogo roto" (no se puede descartar que sea un fallo transitorio de esta sesión concreta). |
| `sig.mapama.gob.es/arcgis/rest/services` (raíz del catálogo REST de ArcGIS Server, ya confirmado real en la historia 0012) | `https://sig.mapama.gob.es/arcgis/rest/services` | `confirmado` que responde, pero solo expone 4 servicios ajenos (`ElevationsService`, `PrintService`, `SharedService`, `SharedService_3857`) → fixture `arcgis_rest_sig_mapama_root_sin_servicio_rednatura.json`. Ningún servicio de Red Natura 2000 bajo este catálogo, mismo resultado que ya dio este mismo endpoint en la historia 0012. |

**Hallazgo 1 — esquema real, 5 campos + geometría, sin código oficial de sitio Natura 2000 (ES3XXXXXX) como campo propio.** `DescribeFeatureType` confirma: `CD_PLAN` (código corto del plan de gestión, p. ej. `"SE"`, `"JH"`), `DS_PLAN` (nombre completo del plan, texto libre real que SÍ cita ZEC/ZEPA explícitamente — p. ej. *"Plan de Gestión de las Cuencas de los ríos Jarama y Henares (ZEC) y de las Estepas Cerealistas de los ríos Jarama y Henares (ZEPA)"*, o *"Plan de gestión de vegas, cuestas y páramos del sureste de Madrid (ZEC), cortados y cantiles de los ríos Jarama y Manzanares (ZEPA) y carrizales y sotos de Aranjuez (ZEPA)"*), `CD_ZONA` (código corto de la sub-zona dentro del plan, p. ej. `"A"`, `"X"`), `DS_ZONA` (nombre de la sub-zona, p. ej. *"Zona A: Conservación Prioritaria"* o *"Espacio previamente ordenado / zonificado o en el que se ha considerado que no es necesario establecer una zonificación específica"*), `GEOMETRY1`. **Esta capa modela la zonificación de los planes de gestión regionales (agrupan varios espacios Red Natura 2000 bajo un único plan), no el límite oficial de cada sitio individual con su código EU** (`ES3XXXXXX`) — distinción real importante para el diseño del cliente, documentada aquí, no asumida.

**Hallazgo 2 — confirmación de alcance: "planes de gestión zonificados", no "límites oficiales de cada LIC/ZEC/ZEPA individual".** El nombre de la capa (`RED_NATURA_PLAN`, con sufijo `_PLAN`) y el esquema real (campos de plan/zona, no de sitio individual) confirman que esta fuente representa la **zonificación interna de los planes de gestión** aprobados por la Comunidad de Madrid — un plan puede agrupar varios espacios ZEC/ZEPA distintos bajo una única zonificación de gestión (p. ej. el plan `"SE"` agrupa un ZEC y dos ZEPA distintos bajo un único plan territorial). Es una fuente real y oficial de Red Natura 2000 (confirmado, hallazgo textual de arriba), pero **no** es el límite administrativo de cada sitio Natura 2000 individual con su código EU oficial — mismo tipo de distinción de alcance ya documentada para vías pecuarias (anchura real cartografiada vs. anchura legal, historia 0014) y para cauces (eje real vs. deslinde legal del DPH, historia 0012). Cualquier regla futura que necesite el código EU oficial de un sitio Natura 2000 concreto (para citarlo en un hallazgo) debe decidir si esta fuente es suficiente (identifica el plan de gestión aplicable y su zonificación, información real y útil) o si hace falta una fuente complementaria con los límites oficiales por sitio — no resuelto aquí, documentado como decisión futura.

**Hallazgo 3 — las tres geometrías reales probadas (incluida la vivienda real del fundador) caen dentro del mismo plan de gestión, en su zona genérica (no de conservación prioritaria).** `GET .../wfs?...&bbox=467548.15,4442009.35,467616.92,4442039.4,EPSG:25830` (parcela rústica `99043A90100001`, Colmenar de Oreja) → `200 OK`, `numberMatched="1"` → fixture `wfs_getfeature_bbox_colmenar_rustica_margin2m.xml`. `GET .../wfs?...&bbox=458114.6,4436581.5,458146.0,4436630.0,EPSG:25830` (parcela urbana real `9900204ZZ0000S0001OK`, vivienda real del fundador, Colmenar de Oreja) → idéntico resultado → fixture `wfs_getfeature_bbox_colmenar_urbana_margin2m.xml`. `GET .../wfs?...&bbox=454553.78,4441392.86,454827.45,4441584.42,EPSG:25830` (parcela rústica `99170A90100001`, Villaconejos) → idéntico resultado → fixture `wfs_getfeature_bbox_villaconejos_rustica_margin2m.xml`. **Las tres devuelven el mismo feature real**: `CD_PLAN="SE"` (*"Plan de gestión de vegas, cuestas y páramos del sureste de Madrid..."*), `CD_ZONA="X"` (*"Espacio previamente ordenado/zonificado... no es necesario establecer una zonificación específica"* — la categoría menos restrictiva del esquema de zonificación, distinta de `"Zona A: Conservación Prioritaria"` observada en el hallazgo 1 para otro plan). Resultado real y legítimo, no forzado: confirma que todo el territorio de los dos municipios del MVP (y la vivienda real del fundador) está dentro del área de gestión Red Natura 2000 regional, pero en su categoría de menor restricción, no en una zona de conservación prioritaria.

**Hallazgo 4 — geometría real multi-parte CON anillos interiores reales (huecos), a diferencia de vías pecuarias (historia 0014) y más parecido a IDEM/`UsoDelSuelo` (historia 0011).** La geometría del plan `"SE"` (el feature real que cubre las tres geometrías de prueba) es un `gml:MultiSurface` con **5 `gml:Polygon`/`gml:surfaceMember` reales y 2 `gml:interior` reales** (huecos dentro de alguno de esos 5 polígonos) — confirmado contando explícitamente las etiquetas reales (no solo líneas que las contienen: el XML real viene minificado en una sola línea, `grep -c` sin `-o` habría dado un falso "1" en vez del conteo real; verificado con `grep -o '<gml:interior>' | wc -l`, mismo cuidado que ya exigió la lección de la historia 0011). **Esta fuente sí necesita el mismo patrón de parser que IDEM/`UsoDelSuelo`** (tomar solo `gml:exterior`, descartar `gml:interior`) — nunca asumir, solo porque comparte workspace y técnica de descubrimiento con vías pecuarias, que también comparte su forma de geometría (que resultó ser el caso simple, sin huecos). Cada fuente geoespacial se verifica por sí misma, incluso dentro del mismo servidor.

**Hallazgo 3.1 — CORRECCIÓN del hallazgo 3, encontrada por el arquitecto al diseñar la historia 0018 (motor de reglas, regla de solape): "mismo feature devuelto por `BBOX`" NO equivale a "solape geométrico real" para esta capa concreta.** El hallazgo 3 afirmaba que las tres geometrías de prueba "están dentro" del plan `SE`/`X` basándose solo en que el WFS devolvía el mismo feature para las tres bboxes de consulta. Verificado con geometría real (parsers ya existentes sobre las fixtures ya citadas, cruzado con `shapely` como control independiente, ver `docs/adr/0018-solape-poligono-poligono-vias-pecuarias-red-natura-hallazgo-bbox-laxo.md`): la parcela rústica de Villaconejos (`99170A90100001`) está realmente a **1363.16 m** del polígono real más cercano de la zona; la rústica de Colmenar de Oreja (`99043A90100001`) está a **8329.95 m**. **Ninguna de las dos solapa de verdad.** Causa raíz confirmada: el filtro `BBOX` de OGC Filter Encoding que usa este WFS evalúa la envolvente (bounding box) de la geometría completa del feature, no su geometría real — y el feature `SE`/`X` es un `MultiSurface` de 5 polígonos reales dispersos en un área de ~46×41 km (hallazgo 4), cuya envolvente combinada cubre trivialmente cualquier bbox pequeño dentro de esa región aunque el polígono más próximo esté a más de 1 km. No se ha podido verificar el caso de la vivienda urbana real del fundador (`9900204ZZ0000S0001OK`) con geometría real porque ninguna fixture del repositorio contiene su geometría catastral — queda pendiente de verificación en vivo contra el servidor real. **Lección para cualquier fuente futura que use un filtro espacial `BBOX` (no `Intersects`) de OGC Filter Encoding**: no asumir que "el WFS devolvió este feature" implica solape/proximidad real, sobre todo si el feature es un `MultiSurface` disperso — confirmarlo siempre con geometría real antes de documentarlo como hallazgo.

---

## Fuentes del primer hito de caminos públicos — resolución, frecuencia y licencia (historia 0021)

Verificado el 2026-11-25 para la [historia 0021](../../../docs/stories/0021-verificacion-fuentes-caminos-publicos.md), según el [ADR 0021](../../../docs/adr/0021-caminos-publicos-fase-1-coste-casi-cero.md). Cambia la pregunta: ya no basta con "¿responde el endpoint?". Ahora hace falta saber si la capa **distingue un camino**, **de cuándo es** y **si se puede publicar** en un mapa abierto. Fixtures en `tests/fixtures/caminos/` salvo que se indique otra cosa.

Conclusión por capa: **publicar** (puede salir en el mapa público), **interno** (sirve para analizar, pero no se redistribuye tal cual) o **no usar**.

### Ámbito por tandas — `confirmado`

Historia #965 (hija B de #961), ADR 0166. **El ámbito es por tandas: piloto publicado y lote 1 en preparación** (`lote-1`, decisión del fundador de 2026-12-24 en #961). Feed ATOM de Catastro leído el 2026-12-24: `https://www.catastro.hacienda.gob.es/INSPIRE/CadastralParcels/28/ES.SDGC.CP.atom_28.xml` (ISO-8859-1; `curl` falla por el certificado TLS en el entorno de desarrollo y se leyó con `curl -k`, solo datos públicos). WFS y `Consulta_DNPPP` comprobados en local el 2026-12-24 con el método de #511 (tesela de 900 m en un punto interior del límite del IGN: parcelas rústicas con el prefijo del código y una reconocida por DNPPP).

| INE | Nombre del límite del IGN | Código de Catastro | Título del feed ATOM | Estado | Vecinos del piloto (vértices compartidos, EPSG:25830 a 1 cm) |
| --- | --- | --- | --- | --- | --- |
| 28040 | Ciempozuelos | 28040 | `28040-CIEMPOZUELOS Cadastral Parcels` | verificado | Aranjuez 251, Chinchón 255 |
| 28147 | Titulcia | 28147 | `28147-TITULCIA Cadastral Parcels` | verificado | Aranjuez 193, Chinchón 170 |
| 28091 | Morata de Tajuña | 28091 | `28091-MORATA DE TAJUÑA Cadastral Parcels` | verificado | Chinchón 141, Valdelaguna 10 |

Reserva para la siguiente tanda: Perales de Tajuña (28110) y San Martín de la Vega (28132); el feed da `28110-PERALES DE TAJUÑA` y `28132-SAN MARTIN DE LA VEGA`. LiDAR y Catastro histórico no entran en el método ni bloquean el lote. Cifras y cobertura por fuente: `docs/informes/lote-1.md`.

### Ámbito del hito — `confirmado`

**Desde #963 (ADR 0166) el ámbito es la tabla de `src/parcel_intel/domain/scope.py`**: tandas (hoy solo `piloto`, `publicada`) y, por municipio, INE, código y nombre de Catastro. La lista de abajo es la verificación de 2026-11-25 de la tanda `piloto`; una tanda nueva se añade a la tabla y se verifica aquí.

`GetFeature` real al WFS INSPIRE de unidades administrativas del IGN (`https://www.ign.es/wfs-inspire/unidades-administrativas`, `au:AdministrativeUnit`, bbox `39.98,-3.62,40.22,-3.15` en EPSG:4258). Como colindante cuenta todo municipio que comparte vértices exactos con el polígono de Colmenar de Oreja. La respuesta completa (27 MB) está en `data/raw/ign_au/`, fuera de git. El resumen derivado está en `ambito_colindantes_colmenar.json`.

| Municipio | INE | Comunidad | Vértices compartidos |
| --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | Madrid | — |
| Aranjuez | 28013 | Madrid | 405 |
| Chinchón | 28052 | Madrid | 124 |
| Belmonte de Tajo | 28019 | Madrid | 57 |
| Villaconejos | 28170 | Madrid | 38 |
| Villarejo de Salvanés | 28180 | Madrid | 22 |
| Valdelaguna | 28157 | Madrid | 5 (linde corta, pero real) |
| Noblejas, Ontígola, Villarrubia de Santiago, Ocaña | 45115, 45123, 45195, 45121 | Castilla-La Mancha | fuera del hito |

### Límites municipales — IGN unidades administrativas — `confirmado`

Historia #35, ADR 0030. Petición real repetida el 2026-11-26 (la primera, el 2026-11-25): `GET https://www.ign.es/wfs-inspire/unidades-administrativas?service=WFS&version=2.0.0&request=GetFeature&typeNames=au:AdministrativeUnit&bbox=39.98,-3.62,40.22,-3.15,urn:ogc:def:crs:EPSG::4258&count=200` → `200`, 27 MB, `numberMatched=32`, `numberReturned=32`. Recorte de esa respuesta en `tests/fixtures/caminos/ign_au_ambito_7_municipios.xml` (cabecera + los 7 municipios del ámbito + Titulcia; `numberMatched`/`numberReturned` reescritos a 8, y así lo dice el comentario XML del fichero).

- **Orden de ejes**: `bbox` con `urn:ogc:def:crs:EPSG::4258` va en **latitud, longitud**, y `posList` también (`39.322647 -2.663458`). Con el bbox en EPSG:25830 el orden es E,N (nota de #29, probado el 2026-11-25: en N,E devuelve `numberMatched=0` sin error).
- **Nivel**: los municipios son `nationalLevel` `…/AdministrativeHierarchyLevel/4thOrder`; provincia y comunidad (`3rdOrder`, `2ndOrder`, `1stOrder`) vienen en la misma respuesta y se descartan.
- **Código INE**: `au:nationalCode` tiene 11 dígitos; el INE son los 5 últimos (`34132828043` → `28043`). El nombre es el primer `gn:text`.
- **Geometría**: `gml:MultiSurface` con un único `gml:Polygon` y **ningún `gml:interior`** en los 7 municipios del ámbito (contado con `grep -o`, no `grep -c`); sí hay `gml:interior` en la Comunidad de Madrid y en la provincia (niveles 2.º y 3.º).
- **Sin huecos entre los 7**: Colmenar de Oreja y Villaconejos comparten 38 vértices exactos en EPSG:4258 y siguen compartiendo 38 tras reproyectar a EPSG:25830 con un único `Transformer` de `pyproj`, sin `always_xy` (entrada `(lat, lon)`).
- **Licencia**: `CC BY 4.0 ign.es`, la declarada en el `GetCapabilities` y en las condiciones de uso del IGN (sección «Detalle de licencias»). Atribución al publicar: la de esa sección.
- **Ámbito**: 28043, 28013, 28052, 28019, 28170, 28180, 28157.
- **Límite municipal ≠ linde catastral**: la parcela 99170A90100001 (Catastro) tiene 7 de sus 72 vértices fuera del término de Villaconejos según el límite del IGN (65 dentro). El vértice noroeste de su bbox cae a 106,5 m dentro de Chinchón. Los dos son geometrías oficiales distintas: no usar el bbox de una parcela como prueba de pertenencia a un término.

### Resumen

| Fuente | Resolución / escala | Fechas o frecuencia en el ámbito | Licencia | Conclusión |
| --- | --- | --- | --- | --- |
| PNOA ortofoto actual (IGN) | 0,25 m | Vuelo de **julio de 2023** (`confirmado`, tres puntos del ámbito). Madrid se vuela cada 3 años: 2011, 2014, 2017, 2020, 2023 → el siguiente debería ser 2026 (`asumido`) | CC BY 4.0 (`confirmado`) | **Publicar**, con atribución |
| PNOA histórico (IGN) | 0,50 m (1956-57, SIGPAC 1997-2003, 2006, 2009); 0,25 m (2011-2023); 1 m (OLISTAT) | Vuelos sobre Colmenar: **1956-57**, 1997-98, 1997-2003, 2006, 2009, 2011, 2014, 2017, 2020, 2023 (`confirmado`). Interministerial (1973-86) y Nacional (1981-86): **sin imagen** en el punto de prueba | CC BY 4.0 (`confirmado`) | **Publicar**, con atribución |
| Planimetrías / minutas del IGN (1870-1950) | Mapas manuscritos, escala de minuta (sin GSD) | **Los 7 municipios del ámbito tienen planimetría** de 1870-1880 (ver tabla). Aranjuez tiene además una de 1943 | CC BY 4.0 (`confirmado` por la Orden FOM/2807/2015, ver más abajo) | **Publicar** como imagen de referencia. Hay que georreferenciarlas: no son vectoriales |
| Primera edición del MTN50 y del MTN25 (IGN) | 1:50.000 y 1:25.000 | Hoja 0606 "Chinchón": MTN50 de 1881, con reediciones en 1934, 1948, 1968, 1975 y 2002. Minuta MTN50 de 1963. MTN25 0606-1 de 1995 (`confirmado`). Ediciones de las cinco hojas del ámbito y acceso (el WMS solo sirve la primera edición; el resto, por el Centro de Descargas con reCAPTCHA): sección «Ediciones intermedias del MTN50 y del MTN25» (#493) | CC BY 4.0 (`confirmado`) | **Publicar** |
| Red de transporte del IGN (`roadlink`, OGC API Features) | Vectorial | 53 tramos en una ventana de 3×2 km de Colmenar; **41 sin asfaltar** (caminos). `fecha_alta` entre 2017 y 2026 (`confirmado`) | CC BY 4.0 (`confirmado` en la historia #24, sección «Red de transporte del IGN — roadlink»). Atribución: «Obra derivada de IGR-RT 2026 CC-BY 4.0 Instituto Geográfico Nacional» | **Publicar**, como referencia de "camino actual", con esa atribución junto a la capa |
| Catastro (INSPIRE) | Vectorial | Se actualiza 2 veces al año según la página INSPIRE de Catastro (`asumido`, no comprobado contra datos) | Licencia propia v1.0 de julio de 2016. **No es CC BY** (`confirmado`, ver más abajo) | **Interno**. Solo se puede publicar un producto **transformado**, y nunca con el nombre "cartografía catastral" |
| Vías pecuarias (IDEM) | Polígonos de franja (historia 0014) | Ficha de datos.gob.es con fecha de modificación **2014-11-29**. No consta fecha de digitalización por tramo | CC BY 4.0 Comunidad de Madrid (declarada en el `GetCapabilities` del WMS `Zonas`; ningún documento de licencia aparte) | **Publicar**, con atribución y con el aviso de que es cartografía informativa, no un deslinde |
| Montes de utilidad pública (IDEM, `Zonas:IDEM_MA_MONTES_UP`) | Polígonos (solo anillos exteriores) | Sin fecha por monte (IDEM no la publica). Descargada el 2026-11-27 (#220) y el 2026-11-29 (#224) | CC BY 4.0 Comunidad de Madrid (`AccessConstraints` del workspace `Zonas`, `confirmado` en #220) | **Publicar** (#224, ADR 0067), con la atribución «CC BY 4.0 Comunidad de Madrid» y el aviso «cartografía informativa del catálogo de montes de utilidad pública». Sin ningún campo de titularidad |
| Planeamiento (IDEM, `UsoDelSuelo:VPLA_V_CLASIFICACION`) | Polígonos de clasificación del suelo, con huecos (#494) | Fecha del instrumento de cada municipio (`FC_AC`; Colmenar, Normas Subsidiarias de 1985-01-30), no prueba su vigencia actual. Descargada el 2026-12-01 (#388), el 2026-12-02 (#398) y el 2026-12-06 (#401) | CC BY 4.0 Comunidad de Madrid (`AccessConstraints` del WFS `UsoDelSuelo`, `confirmado` en #388) | **Publicar** (#401, ADR 0119) como capa de contexto, con la atribución «CC BY 4.0 Comunidad de Madrid» y el aviso de `PLANNING_NOTICE`. Texto oficial literal de IDEM, sin titularidad. No entra en el kit de campo |
| Hidrografía del IGN (zona de servidumbre aproximada de los cauces, `watercourse` de IDEE) | Polígonos derivados de líneas (eje + semianchura + 5 m), solo anillos exteriores | Descarga paginada de #257; la fecha de descarga consta en la procedencia de cada fichero | CC BY 4.0 del IGN (`confirmado` en #247; tabla del SCNE leída el 2026-11-29 en #251) | **Publicar** (#251, ADR 0072) como capa de contexto, con la atribución «Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es» y el aviso «zona de servidumbre aproximada de las márgenes de los cauces; no es deslinde ni afirma nada sobre ninguna finca». No entra en el kit de campo |
| PNOA LiDAR | 3.ª cobertura: densidad nominal de 5 puntos/m² (`asumido`, especificación del IGN) | **3.ª cobertura volada en 2024** sobre Colmenar (`confirmado` por la capa `infoExpeditasLIDAR`) | CC BY 4.0 (`asumido`: producto del CNIG cubierto por la orden del IGN, sin cita específica) | **Interno** de momento; su utilidad para detectar cierres está sin demostrar (ver «PNOA LiDAR / MDT: resolución, descarga y licencia (historia #583)») |
| Ortofoto propia de la Comunidad de Madrid (IDEM `srvimagen2`) | 50 cm publicada (original de 30 cm reservado a la Comunidad y los ayuntamientos) | 2019, junio-julio (`confirmado`). El visor de IDEM nombra una capa "2025-CT-25cm" que no aparece en el `GetCapabilities` global (`bloqueado`) | Sin verificar | **No usar** hasta verificarla. Una ortofoto de 2025 a 25 cm sería más reciente que la del PNOA |
| BOE — texto consolidado de la legislación citada | Texto (artículos) | Cada texto consolidado declara su «Última actualización» (Ley 3/1995: 23/12/2009, `confirmado` el 2026-11-27) | Condiciones de reutilización del BOE, aviso legal leído el 2026-11-27 (`confirmado`, sección «BOE», historia #187) | **Publicar** el texto literal de artículos, con la atribución del ADR 0060 (fuente, enlace, fechas y aviso de texto informativo) |
| BOCM — texto publicado de disposiciones de carácter general citadas | Texto (artículos) | Texto tal como se publicó (el BOCM no da consolidado); Decreto 7/2021, publicado el 01-02-2021, sin modificaciones localizadas el 2026-12-12 | Sin condiciones de reutilización en el aviso legal del BOCM; las disposiciones legales y reglamentarias no son objeto de propiedad intelectual (art. 13 LPI, ADR 0137) | **Publicar (solo texto de disposiciones de carácter general)**, con «Fuente: BOCM», URL del XML, fecha de consulta y aviso de que solo es oficial el texto del BOCM. Todo lo demás del BOCM sigue siendo uso interno (`BOCM_LICENSE`) |
| OpenStreetMap | Vectorial, edición continua | Conteo completo (#589, 2026-12-05): 7 de 7 municipios, con distancias a vías pecuarias y caminos del IGN medidas en local. Detalle en «Sitios de interés» | ODbL, de tipo "compartir igual" (leída el 2026-12-05 en https://www.openstreetmap.org/copyright: «OpenStreetMap is open data, licensed under the Open Data Commons Open Database License (ODbL)») | **Interno**, como señal. Publicar mezclado con otras capas obligaría a liberar la base derivada bajo ODbL |

### Detalle de licencias (citas textuales)

- **IGN/CNIG (PNOA, histórico, minutas, MTN, red de transporte, unidades administrativas)** — `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf` (leído el 2026-11-25). El uso de los productos del ámbito de la Orden FOM/2807/2015 "conlleva la aceptación por el usuario de una licencia CC-BY 4.0". Para una obra derivada, la atribución lleva delante "Obra derivada de", con el formato `Obra derivada de <producto> <fecha> CC-BY 4.0 <atribución>`; el propio documento pone como ejemplo `Obra derivada de PNOA 2010-2013 CC-BY scne.es`. La atribución tiene que verse junto a los datos. Los `GetCapabilities` del PNOA declaran `CC BY 4.0 scne.es`. El de unidades administrativas declara `CC BY 4.0 ign.es`. El WMS de minutas solo exige mencionar «© Instituto Geográfico Nacional de España» para acceder al servicio.
- **Catastro INSPIRE (parcelas, direcciones, edificios)** — `https://www.catastro.hacienda.gob.es/webinspire/documentos/Licencia.pdf`, "Licencia de acceso y uso de los servicios y conjuntos de datos INSPIRE de la Dirección General del Catastro", versión 1.0, julio de 2016. Corrige el "No conditions apply" que figuraba en la sección de Catastro: ese texto es el `Fees` del `GetCapabilities`, no la licencia. Puntos clave:
  - Permite el uso propio y "la elaboración y distribución de nuevos productos de valor añadido" siempre que la información "sea transformada".
  - Prohíbe la difusión de la información original: no puede difundirse "por Internet ni por ningún otro medio sin su previa transformación".
  - Exige que la transformación no altere ni desnaturalice el contenido, y que el producto no se identifique como "cartografía catastral" ni "información catastral".
  - La información distribuida a terceros "carecerá de fehaciencia" y quien la distribuye soporta las reclamaciones de terceros.
  - **Consecuencia:** el mapa no puede servir las parcelas catastrales tal cual. Sí puede publicar una capa propia derivada (p. ej. "trazado de camino inferido", que combina la geometría de las parcelas `VT` con otras fuentes), con un nombre que no la confunda con cartografía catastral. Si basta con simplificar o filtrar para que cuente como "transformación" en el sentido del artículo 21 de la Ley de Propiedad Intelectual es una cuestión jurídica abierta: **consultar antes de publicar** esa geometría. Lo derivado que no reproduce la información original (indicios, señales y candidatos sobre un trazado) sí se publica, con fuente, fecha de consulta y aviso de no fehaciencia (ADR 0041).
- **Catastro, servicios web de datos no protegidos (`Consulta_DNPPP` y demás de la OVC)** — su ficha de datos.gob.es remite como "Condiciones de uso" a `https://www.catastro.hacienda.gob.es/pdf/ovc/licdescargaES.pdf`, la "Licencia de descarga de productos catastrales" (PDF de 2011, leída el 2026-11-26). Dice lo mismo que la licencia INSPIRE: no se autoriza el uso público ni la difusión de la información original (cláusula 5), y en ningún caso se puede difundir por Internet sin transformarla (cláusula 8). Sí se permite el uso público de la información transformada, citando a la Dirección General del Catastro y la fecha de acceso (cláusula 12). Ante un incumplimiento, Catastro primero requiere que cese el uso, con un plazo de 10 a 15 días; si no se atiende, revoca la licencia y puede aplicar el régimen sancionador del art. 11 de la Ley 37/2007 (cláusulas 26 y 27).
- **Discrepancia en los catálogos:** el registro de metadatos de IDEE para las parcelas INSPIRE (`ES_SDGC_CP`) declara "CC BY 4.0 DG Catastro", pero también "otras restricciones". La página INSPIRE de Catastro sigue enlazando la licencia v1.0 de 2016, sin mención a CC BY. Mientras Catastro no lo confirme, manda su propia licencia.
- **Consecuencia para el repo:** las 27 fixtures crudas de `tests/fixtures/catastro/` y `tests/fixtures/caminos/catastro_*` son información original. Por las dos licencias, no pueden quedar accesibles en un repo público. Se sustituyen por fixtures sintéticas (#45) y se purgan del historial (#44, `docs/runbook-publicacion.md`).
- **Vías pecuarias (IDEM)** — el `GetCapabilities` WMS 1.3.0 del workspace `Zonas` (`idem_zonas_wms_getcapabilities.xml`) declara `AccessConstraints` = `CC BY 4.0 Comunidad de Madrid` y `Fees` = `NONE`. La ficha de datos.gob.es (`datosgob_vias_pecuarias_madrid.json`) no trae campo de licencia. El inventario de vías pecuarias (enero de 2023) ya no da 404: se verificó en local el 2026-12-05 y la fuente vigente es la hoja de mayo de 2026. Ver «Inventario de vías pecuarias de la Comunidad de Madrid (historia #585)». El PDF lleva el aviso "DATOS CON CARÁCTER EXCLUSIVAMENTE INFORMATIVO". El mapa tiene que repetir ese carácter informativo.

### Catastro — cómo aparecen los caminos en rústico — `confirmado`

> Las respuestas crudas de esta verificación se retiraron del repo y de su historial el 2026-11-26, porque las licencias de Catastro prohíben difundirlas sin transformar (ADR 0040). Lo comprobado sigue descrito aquí; para repetirlo hay que volver a consultar los servicios.

La verificación real se hizo contra el servicio el 2026-11-25 (historia 0021): un `GetFeature` al WFS de parcelas sobre 600×600 m de rústico en Colmenar devolvió 51 parcelas. Los caminos son **parcelas propias con número 9000 o superior** dentro de cada polígono (cuatro en esa ventana). `Consulta_DNPPP` sobre cada una devuelve una subparcela de clase **`VT` — "VÍA DE COMUNICACIÓN DE DOMINIO PÚBLICO"** y su superficie; la parcela de control (la 1 del polígono 1) da en cambio `C-` "LABOR O LABRADÍO SECANO". Además, `areaValue` del WFS y `ssp` de DNPPP **pueden diferir** en un mismo camino (en el dato real, 8.595 frente a 8.604 m² en uno de ellos).

**Fixtures sintéticas de caminos (historia #46, anexo del ADR 0033).** Las respuestas originales de esa verificación se retiraron del árbol. Las sustituyen seis fixtures **sintéticas** en `tests/fixtures/caminos/`, con el mismo esquema que las reales y datos inventados (municipio 28043, polígonos reservados `991` y `992`, ventana de 600×600 m con origen (469000, 4439000) en EPSG:25830, teselado de 20 rectángulos con un anillo horario por parcela):

- `tests/fixtures/caminos/catastro_wfsCP_sintetica_rustica_bbox600m.xml` (WFS, 20 parcelas, cuatro con número ≥ 9000);
- `tests/fixtures/caminos/catastro_dnppp_sintetica_pol991_parc1.xml` (control, `C-`);
- `tests/fixtures/caminos/catastro_dnppp_sintetica_pol991_parc9101.xml`, `…_pol991_parc9102.xml`, `…_pol992_parc9201.xml` y `…_pol992_parc9202.xml` (`VT`).

`ssp` de las parcelas 9101 (6011) y 9201 (3024) difiere de su `areaValue` en la WFS (6000 y 3000), como en el dato real. Se generan con `tests/fixtures/generate_caminos.py` y se regeneran con el mismo comando de arriba (`uv run python -m tests.fixtures.generate_catastro`, que también escribe `caminos/`; `--check` comprueba ambos directorios). Los casos con huecos, multiparte o clase `HG` se añaden como filas nuevas del generador (`render_dnppp`), no como respuestas grabadas. Las huellas SHA-256 de las 51 referencias y de todos los vértices originales están en `tests/fixtures/catastro_huellas_reales.json`.

- Implicación: el filtro "camino según Catastro" es `parcela ≥ 9000` más la clase `VT`, que se comprueba contra `Consulta_DNPPP` (el WFS no trae el uso).
- Límite: Catastro **no prueba la titularidad** (la propia licencia dice que la información carece de fehaciencia). Un camino que no figura como `9xxx` no queda descartado como público, y al revés.
#### Arroyos (`HG`) frente a caminos (`VT`) en parcelas 9xxx — `confirmado` (historia #28, 2026-11-26)

Verificación real, hecha con un script local que **no guarda respuestas** (ni en git ni en `tests/fixtures/`; decisión del fundador en #2 y #28) y que solo anota clase y paraje, sin referencias catastrales de fincas. Para cada cauce de la colección `watercourse` de IDEE (OGC API Features, la misma del adapter `hydrography`) dentro de un bbox, se muestrearon puntos de su traza, se pidió al WFS de parcelas un bbox de 200 m en cada punto, se quedaron las parcelas con número ≥ 9000 del ámbito y se consultó `Consulta_DNPPP` de cada una (`Provincia`, `Municipio`, `Poligono`, `Parcela`).

- **Colmenar de Oreja** (bbox 465000,4438000–472000,4445000 en EPSG:25830; 36 cauces; 47 parcelas ≥ 9000 junto a cauces, incluidas las de términos vecinos que entran en la ventana: Valdelaguna, Belmonte de Tajo, Villarejo de Salvanés, Chinchón). Predomina `VT` (parajes `CAMINO`, `DESCUENTO`, `NO INFORMADO`, carreteras y cañadas). El arroyo aparece solo una vez como `HG — HIDROGRAFÍA NATURAL (RÍO,LAGUNA,ARROYO.)` (paraje `CERROS D`). **Otras clases que no son `VT` ni `HG`:** `I- IMPRODUCTIVO` (doce parcelas; parajes como `REGUERO`, `ARROYO DEL HORCAJO` pero también `CAMINO`, `CR VALDELAGUNA`), y `HC HIDROGRAFIA CONSTRUIDA (EMBALSE,CANAL..)` en una acequia en una prueba previa con la ventana sin filtrar por municipio.
- **Villaconejos** (bbox 450000,4436000–460000,4446000; 50 cauces; 46 parcelas ≥ 9000): **el patrón se repite y es más claro.** Catorce parcelas son `HG` con paraje `ARROYO`, `ARROYO DEL VALLE`, `BARRANCO DE PERNISTELA`, `BARRANCO DEL MOJON`, `RIO JARAMA` o `NO INFORMADO`, frente a 21 de `VT` (parajes `CAMINO`, `CAÑADA…`, carreteras, `DESCUENTO`, `NO INFORMADO`). Hay además parcelas ≥ 9000 con cultivos ordinarios (`C-`, `CR`, `MM`, `E-`, `I-`, hasta seis subparcelas), así que el número ≥ 9000 por sí solo no basta.
- **Regla verificada:** una parcela ≥ 9000 es camino solo si todas sus subparcelas son `VT`. Un arroyo con parcela propia sale como `HG` (a veces `I-` o `HC`), no como `VT`. El filtro es `es_camino` / `es_camino_catastro` en `adapters/catastro/camino.py`; el parseo de `Consulta_DNPPP` (clase, descripción, paraje, superficie), `parse_dnppp` en `adapters/catastro/parsing.py`.
- **Límites:** (1) el **paraje no sirve para clasificar**: hay `VT` con paraje `DESCUENTO` o `NO INFORMADO`, `HG` con `NO INFORMADO` e `I-` con `CAMINO`; manda la clase. (2) `I-` improductivo con paraje `CAMINO` indica que algún camino cartografiado como parcela 9xxx **no** sale como `VT`; el filtro `VT` los deja fuera, y eso es un falso negativo conocido. (3) Un arroyo con parcela propia **no prueba titularidad** (ni pública ni privada); Catastro carece de fehaciencia. (4) El servicio devuelve la `Ñ` de los parajes mal codificada (`CA¥ADA`): no se debe comparar texto de paraje por igualdad. (5) La muestra es de una ventana por municipio y no es un censo; no se contó por término.
- **Canales consultados:** WFS de parcelas de Catastro, `Consulta_DNPPP` y la colección `watercourse` de IDEE, todos leídos con éxito. No se consultó el catálogo de usos del Catastro para saber si existen más clases `H*`.

#### Capa interna de caminos de Catastro (historia #37) — `confirmado` (2026-11-26)

Comando `catastro-caminos` para Colmenar de Oreja (`28043`), con el bbox del término del WFS de unidades administrativas del IGN, EPSG:25830, ejes E,N: `449341, 4431623, 470702, 4442906` (redondeado hacia fuera al metro). Ejecutado en local por el fundador (el WFS de Catastro rechaza los runners de GitHub Actions: primero cortaba la conexión y después respondía HTTP 400. Por eso CA7 va marcado `fuera_de_ci`).

- **Pasada con red:** 312 teselas WFS de 900 m y 988 consultas `Consulta_DNPPP`, en 44 min 44 s. Una tesela del casco de Colmenar pesa unos 3,6 MB y tarda unos 45 s: el tiempo de lectura es de 180 s.
- **Hallazgo:** Catastro es incoherente. El WFS devuelve parcelas ≥ 9000 que `Consulta_DNPPP` no reconoce (`lerr`: «NO EXISTE NINGÚN INMUEBLE CON LOS PARÁMETROS INDICADOS»). Esas parcelas quedan como `unclassified`. La respuesta `lerr` es determinista y se cachea, para que `--sin-red` repita el resultado.
- **Resultado agregado** (pasada con red en verde el 2026-11-26, repetida el 2026-11-27 con reintentos ante cortes de red: los mismos números; la repetición `--sin-red` da la misma capa y no cambia la caché):
  - 12 452 parcelas del municipio vistas;
  - 988 con número ≥ 9000;
  - **505 caminos de clase `VT`**, con 424,0 ha en total;
  - 475 excluidas por tener otra clase;
  - 8 sin clasificar, por `lerr`.
  - El recuento de la pasada final con CA13 es 988; el «980» de un comentario anterior era el de la primera pasada (sin CA13).
- Geometría en teselas contiguas: **idéntica**. Comprobado en local el 2026-11-27: con dos bboxes solapados de 600 m en el casco, cada parcela que cruza el borde del primero llega con la misma geometría en los dos. El WFS no recorta al bbox, así que la deduplicación por referencia de CA3 es válida.

### Códigos de Catastro del ámbito (#511)

Catastro numera los municipios a su manera y no siempre coincide con el INE. La tabla vive en `CADASTRE_MUNICIPALITIES` (`src/parcel_intel/domain/cadastre_codes.py`; enmiendas de los ADR 0028 y 0048 §7). Solo un municipio `verificado` publica candidatos. Los que están `pendiente-local` se pueden ejecutar con `catastro-caminos`, que avisa en stderr.

**Fuente de los seis códigos sin verificar:** el feed ATOM INSPIRE de parcelas catastrales de la Gerencia de Madrid, `https://www.catastro.hacienda.gob.es/INSPIRE/CadastralParcels/28/ES.SDGC.CP.atom_28.xml`. Lo descargué y leí el 2026-12-03 desde GitHub Actions: HTTP 200, `Content-Type: text/xml`, `encoding="ISO-8859-1"`, `Last-Modified: Fri, 21 Aug 2026 12:54:44 GMT`, `<updated>2026-08-21T00:00:00Z</updated>` en el feed y en cada entrada, 179 entradas de municipio. Cada `<entry>` lleva por título `<código>-<NOMBRE> Cadastral Parcels`, con un espacio al principio, y un ZIP por municipio (`…/28/<código>-<NOMBRE>/A.ES.SDGC.CP.<código>.zip`). Los derechos del feed dicen: «This service can be used free of charge in every instance,  as long as that the D. G. of the Cadastre (Ministry of Finance)  is mentioned as author and owner of the information». Releído el 2026-12-05 desde Actions: los siete títulos de la tabla y `28900-MADRID` siguen iguales, y sigue sin haber entrada `28079`.

**El feed usa la numeración de Catastro, no la del INE:** Madrid capital aparece como `28900-MADRID` y no hay ninguna entrada `28079`. Por eso el código de la tabla se lee en el feed y no se deduce del INE.

| Municipio | INE | Código de Catastro | Nombre en Catastro | Fuente (URL, fecha de consulta) | Estado |
| --- | --- | --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | 28043 | COLMENAR DE OREJA | WFS y `Consulta_DNPPP` (historia #37, sección anterior; ADR 0028); el feed también dice `28043-COLMENAR DE OREJA` | `confirmado` (`verificado`) |
| Aranjuez | 28013 | 28013 | ARANJUEZ | feed ATOM, título ` 28013-ARANJUEZ Cadastral Parcels`, 2026-12-03 | `pendiente-local` |
| Belmonte de Tajo | 28019 | 28019 | BELMONTE DE TAJO | feed ATOM, título ` 28019-BELMONTE DE TAJO Cadastral Parcels`, 2026-12-03 | `pendiente-local` |
| Chinchón | 28052 | 28052 | CHINCHON | feed ATOM, título ` 28052-CHINCHON Cadastral Parcels`, 2026-12-03 | `pendiente-local` |
| Valdelaguna | 28157 | 28157 | VALDELAGUNA | feed ATOM, título ` 28157-VALDELAGUNA Cadastral Parcels`, 2026-12-03 | `pendiente-local` |
| Villaconejos | 28170 | 28170 | VILLACONEJOS | feed ATOM, título ` 28170-VILLACONEJOS Cadastral Parcels`, 2026-12-03 | `pendiente-local` |
| Villarejo de Salvanés | 28180 | 28180 | VILLAREJO DE SALVANES | feed ATOM, título ` 28180-VILLAREJO DE SALVANES Cadastral Parcels`, 2026-12-03 | `pendiente-local` |

- **Resultado:** los seis códigos coinciden con el INE. Ninguno queda `desconocido`. El nombre de Catastro se copia tal cual del título, en mayúsculas y sin tildes, y es el que `catastro-caminos` pasa por defecto a `Consulta_DNPPP`. Si DNPPP no lo reconoce, `--municipio` lo sustituye.
- **Canales consultados:** el feed ATOM de `www.catastro.hacienda.gob.es`, que se lee desde Actions. No descargué los ZIP del feed porque esta historia no los usa.
- **Canales no legibles desde Actions:** `ovc.catastro.meh.es` (WFS, `Consulta_DNPPP`, `ConsultaMunicipioCodigos`) rechaza a los runners (lecciones de #37 y #209). No lo consulté. Es lo que cubre la comprobación local.
- **Comprobación local (CA6)** (`PASO_COMUN_CATASTRO_REAL=1 uv run pytest -m "integration and fuera_de_ci" tests/acceptance/test_historia_511.py`): por municipio, una tesela de 900 m centrada en el `representative_point` del límite del IGN. Debe traer al menos una parcela con el prefijo de la tabla, y todas las parcelas **rústicas** enteramente dentro del límite reducido 100 m tienen que llevar ese prefijo (las urbanas no llevan el código de municipio: empiezan por la manzana). Si sale una parcela rústica del término, `Consulta_DNPPP` con `MADRID` y el nombre de Catastro debe reconocerla. El fundador anota aquí la fecha y el resultado, y pasa a `verificado` en una PR suya los que salgan bien:
  - Aranjuez: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Belmonte de Tajo: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Chinchón: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Valdelaguna: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Villaconejos: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Villarejo de Salvanés: correcto, 2026-12-05 (pasada local; código de la tabla confirmado en el WFS y, si la tesela trae rústica, en `Consulta_DNPPP`).
  - Nota de la pasada: en Belmonte de Tajo y Villarejo de Salvanés la tesela cae en el casco y trae parcelas urbanas sin prefijo de municipio; la comprobación se limitó a las rústicas (`parse_rural_reference`), que llevan todas el código de la tabla.
  - Segunda pasada, 2026-12-10, en el portátil del fundador y lanzada por Claude Code a petición suya: los seis, correctos (6 de 6). Con las dos pasadas, los seis pasan a `verificado` en `CADASTRE_MUNICIPALITIES` (PR que fusiona el fundador).

### PNOA — vuelos reales sobre el ámbito — `confirmado`

- **Actual**: `GetFeatureInfo` sobre la capa `OI.MosaicElement` de `pnoa-ma`, en tres puntos (Colmenar `467400,4441800,467800,4442200`; zona de Chinchón `457000,4446000,…`; zona de Villarejo `478000,4447000,…`, EPSG:25830). Las tres respuestas dicen "Fecha 2023-07, Resolución 0.25 m, Ortoimagen verdadera NO" (`pnoa_ma_mosaicelement_gfi_*.html`).
- **Histórico**: la capa `infoVuelos` en Colmenar (`pnoa_historico_infovuelos_gfi_colmenar.html`) da la lista de vuelos de la tabla resumen. Las capas `Interministerial_1973-1986` y `Nacional_1981-1986` devuelven un `GetFeatureInfo` vacío y un `GetMap` transparente de 334 bytes en ese punto: **hueco de 1957 a 1997** en el servicio de ortofotos. Las fotografías sin ortorrectificar de esos vuelos podrían estar en la Fototeca del CNIG (sin verificar).
- **Coincide con el `Abstract` del `GetCapabilities` histórico**: la capa `PNOA2023` dice que abarca la Comunidad de Madrid a 25 cm, y la `PNOA2024` no incluye Madrid.
- **Serie completa por ventana (2026-12-21, historia #860, ADR 0152)**. Verificación del arquitecto, con peticiones reales; canales consultados, todos leídos:
  - `GetCapabilities` de `https://www.ign.es/wms/pnoa-historico` (resúmenes de `PNOA2004`…`PNOA2024`): nombran Madrid 2006, 2009, 2011, 2014, 2017, 2020 y 2023; nombran Castilla-La Mancha 2006, 2009, 2012 (0,50 m), 2015 (0,50 m), 2018, 2021 y 2024 (0,25 m). Ninguno de 2004, 2005, 2007, 2008, 2010, 2013, 2016, 2019 ni 2022 nombra Madrid ni Castilla-La Mancha. Las capas `pnoa10_*` (10 cm, solo núcleos urbanos) y `OrtoExpeditaLIDAR*` (expeditas, orientación directa) quedan fuera.
  - `GetMap` real (448 px, ventanas de 224 m, `Accept-Encoding: identity`, pausa de 1 s) de los 21 años en cuatro ventanas: Aranjuez `444988,4435488,445212,4435712`, Colmenar `467488,4441888,467712,4442112`, Villarejo `477888,4446888,478112,4447112` y Chinchón `456888,4445888,457112,4446112`. Blanco = 1.459 bytes (0,0073 B/px). Con imagen en las cuatro: 2006, 2009, 2011, 2014, 2017, 2020 y 2023. **Con imagen solo en Aranjuez: 2012 (31.456 B), 2015, 2018, 2021 y 2024 (41.382 B).** El resto, en blanco en las cuatro.
  - Tabla de productos del SCNE (`https://www.scne.es/tablaProductos.php`): atribución `PNOA <año> CC-BY 4.0 scne.es` también para 2012, 2015, 2018, 2021 y 2024: `PNOA 2012 CC-BY 4.0 scne.es`, `PNOA 2015 CC-BY 4.0 scne.es`, `PNOA 2018 CC-BY 4.0 scne.es`, `PNOA 2021 CC-BY 4.0 scne.es` y `PNOA 2024 CC-BY 4.0 scne.es`.
  - **Cambio del servicio**: `GetFeatureInfo` de `infoVuelos` en el punto de Colmenar ya no da la lista de vuelos de la fixture `pnoa_historico_infovuelos_gfi_colmenar.html` (2026-11): solo devuelve el vuelo más reciente (2023 en Colmenar, 2024 en Aranjuez). No sirve para calcular la serie; se calcula por `GetMap` con la detección de blanco del ADR 0042 §3.
  - Fixtures grabadas por el desarrollador el 2026-12-21 (mismas URL canónicas que pide la caché, `curl` con `Accept-Encoding: identity`): `tests/fixtures/pnoa/window_224_aranjuez_pnoa2012.jpg` (200, 31.456 B, con imagen), `window_224_aranjuez_pnoa2010_blanca.jpg` y `window_224_colmenar_pnoa2012_blanca.jpg` (200, 1.459 B, blancas; mismo sha256). Las cifras coinciden con las del arquitecto. El test `red` de CA2 (`tests/acceptance/test_historia_860.py`) repite la detección en vivo.

### Planimetrías del IGN por municipio — `confirmado`

`GetFeatureInfo` sobre la capa `Minutas` de `https://www.ign.es/wms/minutas-cartograficas` dentro de cada término (`ign_minutas_gfi_*.html`, `ign_minutas-cartograficas_gfi_Minutas_colmenar.html`). Todas son planimetrías, es decir, mapas manuscritos de trabajos topográficos que suelen dibujar caminos y vías pecuarias.

| Municipio | Fecha | Documento |
| --- | --- | --- |
| Colmenar de Oreja | 1875-08-06 | 280075 |
| Villaconejos | 1874-12-12 | 280264 |
| Chinchón | 1870-01-01 (fecha genérica de la serie) | 281287 |
| Belmonte de Tajo | 1874-05-20 | 280040 |
| Valdelaguna | 1874-05-29 | 280246 |
| Villarejo de Salvanés | 1874-11-21; 1870-01-01 | 280277; 281469 |
| Aranjuez | 1880-04-03; 1943-05-27 | 280027; 280022 |

`GetCapabilities` de `https://www.ign.es/wms/planimetrias` devuelve un error HTML de Tomcat (`bloqueado`); el servicio válido es el de minutas.

### Inventarios municipales de caminos — **ninguno encontrado publicado**

Búsqueda del 2026-11-25 en la web general y en el BOCM indexado, por "inventario de caminos" y por cada municipio del ámbito (Colmenar de Oreja, Villaconejos, Chinchón, Belmonte de Tajo, Valdelaguna, Villarejo de Salvanés, Aranjuez). **No aparece ningún inventario de caminos publicado ni ningún acuerdo de aprobación en el BOCM** para ninguno de los siete.

- Un resultado que la búsqueda atribuía a Chinchón (`BOCM-20230825-31`, desafectación del "camino público del Pedazo") resultó ser de **Chapinería** al leer el PDF: falso positivo descartado.
- Que no aparezca en la web no prueba que no exista. Los caminos públicos deben constar en el **inventario general de bienes** de cada ayuntamiento (Reglamento de Bienes de las Entidades Locales), que rara vez se publica.
- **Siguiente paso, sin coste:** solicitud de acceso a información pública (Ley 19/2013) a cada uno de los siete ayuntamientos, pidiendo el epígrafe de caminos del inventario de bienes y su cartografía, si existe. Es una acción externa en nombre del proyecto: la decide el fundador.
- **Mientras tanto**, el mapa se apoya en vías pecuarias oficiales + Catastro `VT` + planimetrías de 1870-1880 + PNOA de 1956, y lo dice explícitamente en el visor.

**Lote 1 (historia #1083, 2026-12-28).** Búsqueda avanzada del BOCM con `"inventario de caminos"` (control positivo: devuelve anuncios de inventario de caminos de otros municipios, p. ej. Galapagar o Colmenar del Arroyo), leídas las 6 primeras páginas de 10 resultados, y búsqueda web por nombre: **ningún anuncio de inventario de Ciempozuelos, Titulcia ni Morata de Tajuña**. El buscador no aplica la frase exacta ni filtra bien por municipio (más de 1000 páginas) y no se leyeron los boletines anteriores a 2009: no es prueba de que no exista.

**Licencias de lo publicado del lote 1 (#1083, CA6), capa por capa**, las mismas fuentes y licencias ya verificadas para el piloto en este registro: vías pecuarias de la Comunidad de Madrid (IDEM; permite redistribución con atribución), Catastro INSPIRE (CP/BU, permite reutilización con atribución), PNOA CC BY 4.0 (imágenes de comparación por enlace), planeamiento IDEM, montes de utilidad pública y cauces (capas de contexto ya publicadas del piloto) y red viaria IGR-RT CC BY 4.0 (`camino_actual`). La señal `vial_osm` (ODbL) es interna y **no se publica**.

---

## Planimetría de Colmenar y MTN50 0606: acceso y georreferenciabilidad

Verificado el 2026-11-25 para la [historia #17](https://github.com/murcialito/paso-comun/issues/17) (feature #11). Pregunta: ¿se pueden obtener la planimetría de Colmenar de Oreja (doc. 280075, 1875) y la hoja MTN50 0606 (1881) a una resolución útil, y georreferenciarlas? Datos en `tests/fixtures/caminos/planimetrias/` (`verificacion.json`, recortes de 1 km, procedencia de las imágenes completas y ficha del Centro de Descargas). Script puntual: `scripts/verificar_planimetrias.py`. Imágenes completas (ventana de 5×5 km, 2000×2000 px, 2,5 m/px) en `data/raw/ign_planimetrias/`, fuera de git, con su `*.provenance.json` (URL exacta, fecha, SHA-256, licencia).

### Hallazgos

| Hallazgo | Estado | Detalle |
| --- | --- | --- |
| El WMS de minutas y el de primera edición MTN sirven las dos imágenes sin captcha | `confirmado` | `GetMap` en EPSG:25830, PNG. Respuestas de 5×5 km a 2000 px en 10 a 25 s |
| Lo que sirve el WMS es un **mosaico ya reproyectado**, no la imagen cruda | `confirmado` | Las hojas de la planimetría aparecen recortadas, con huecos blancos y desajustes entre sí; la capa trae 13 CRS |
| El WMS devuelve 500/502 con el User-Agent por defecto de `requests`; con uno identificable funciona | `confirmado` | Descarga ya con reintentos en el script (ver `LESSONS.md`) |
| Resolución efectiva de la planimetría ≈ 2,5 m/px (rango 2 a 3) | `asumido` | Estimada por interpolación (método en `verificacion.json`); el original no se ha visto |
| Resolución efectiva del MTN50 ≈ 4 m/px (rango 3 a 5) | `asumido` | Igual |
| El original existe en el Centro de Descargas del CNIG: JPG + ECW, ED50 UTM 30 extendido, escala 25000, por municipio, 11 a 30 MB | `confirmado` (fichas ALTI de Colmenar); `asumido` (PLANI 280075) | Ficha en `cdd_detalle_alti280352_colmenar.html`. El PLANI 280075 no apareció en el listado público |
| La descarga del original pasa por reCAPTCHA v3 (`preAutorizarDescarga`) y un formulario con campo señuelo | `confirmado` | No se automatiza ni se elude: la hace una persona en el navegador |
| Marco, coordenadas y cuadrícula visibles | `confirmado` en el render | Planimetría: sin marco; solo mojones kilométricos; rejilla fina solo en el plano urbano. MTN50: sin marco, sin cuadrícula, sin coordenadas; hay cotas y un vértice geodésico en el casco |
| Puntos de control reconocibles hoy | `asumido` | 6 por imagen (cruce radial norte, iglesia, Plaza Mayor, ermita de San Juan, cementerio, ermita del Cristo); 3 con coordenada leída a ojo en el PNOA (±25 a 30 m), 3 `sin coordenada`. Los 3 con coordenada están a menos de 600 m entre sí: sirven para medir el desajuste local, no para ajustar toda la hoja |
| Desajuste local MTN50 frente a PNOA en el casco | `asumido` | 15 a 60 m a ojo; no medido con rigor |
| Ficha MTN50 0606 en el Centro de Descargas (tamaño, píxeles del original) | `bloqueado` | No se abrió en esta historia; queda para la de georreferenciación |
| Unidad `280075-w1` de la fixture (historia #137): el `GetMap` de la ventana `466200,4439450,467200,4440450` a 500 × 500 px | `confirmado` | Verificado el 2026-11-26 con `User-Agent: parcel-intel-verificacion/0.1`: `200 image/png`, 428.157 B, sha256 `80222cbc…30dd1`, **idéntico** al del recorte versionado `planimetria_colmenar_280075_recorte_casco_2mpx.png`. El render es estable entre descargas. CA12 de #137 lo vuelve a comprobar (`pytest -m integration tests/acceptance/test_historia_137.py`); si algún día cambia, `RawImageMismatchError` es el comportamiento correcto |

### Licencia y atribución exacta

CC BY 4.0 por la Orden FOM/2807/2015 y la licencia de uso del IGN (ver "Detalle de licencias", `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`), citada también por la ficha del Centro de Descargas. Redistribución permitida con atribución. Usar, junto a la imagen:

- Planimetría: `Obra derivada de Planimetrías 1870-1950 CC-BY 4.0 © Instituto Geográfico Nacional de España`
- MTN50: `Obra derivada de Primera edición MTN50 1875-1968 CC-BY 4.0 © Instituto Geográfico Nacional de España`

### Recomendación de método de georreferenciación

| Opción | Coste | Precisión esperable | Esfuerzo humano |
| --- | --- | --- | --- |
| **A. Usar el mosaico del WMS tal cual**, cacheado a 2,5 m/px | Cero. Una descarga por ventana, reproducible desde `data/raw/` | Heredada de la georreferenciación del IGN: MTN50 1:50.000 (el IGN declara una precisión de 1:50.000 para los datos de las planimetrías), y desajustes visibles entre hojas del mosaico de la planimetría. Orden de decenas de metros | Bajo: solo medir el desajuste |
| **B. Original (JPG + ECW) + transformación afín o polinómica de 2.º orden** con 8 a 10 puntos de control repartidos (QGIS), un fichero por hoja | Cero en dinero. Dependencia de una descarga manual con captcha | RMSE esperable de 5 a 15 m en la planimetría con buenos puntos (estimación, sin medir) | Alto: unas 2 a 4 h por municipio, más la descarga manual |
| **C. Híbrido**: A como base cacheada y reproducible; medir su error con 8 a 10 puntos de control repartidos; pasar a B solo en los términos donde el error pase de ~25 m | Cero | A donde basta, la de A; donde no, la de B | Medio: 2 h de medida por municipio, y B solo donde haga falta |

**Recomendación: C.** La imagen cruda **sí se puede obtener, pero solo a mano** (reCAPTCHA), así que B no puede ser un paso automático de un proceso por lotes. Empezar con A permite digitalizar y medir ya, y deja B como mejora acotada. Si la medida de la historia de georreferenciación sale por encima de ~25 m en un término, la alternativa es B para ese término. Pedir las imágenes al IGN (acción externa, decide el fundador) solo hace falta si el WMS no basta y la descarga manual resulta inviable para los siete municipios.

**¿Hace falta ADR?** Sí, en la historia de georreferenciación: fija el método (WMS cacheado frente a original manual) y la dependencia de un paso humano con captcha. No introduce proveedor nuevo (sigue siendo el IGN).

---

## Vías pecuarias — clasificación y deslinde por municipio (historia #26)

Verificado el 2026-11-25 para la [historia #26](https://github.com/murcialito/paso-comun/issues/26) (feature #9, pendiente heredada de la historia 0021). Pregunta: para los 7 municipios del ámbito, ¿hay orden de clasificación y deslinde aprobados, y dónde se publican? **Respuesta corta: no se ha podido verificar para ninguno de los 7.** No es que no existan: el canal donde se publican (BOCM) no es consultable por búsqueda desde esta pasada. Las fixtures están en `tests/fixtures/caminos/`.

### Canales consultados — `confirmado`

| Canal | Petición real | Resultado | Fixture |
| --- | --- | --- | --- |
| Buscador de texto del BOCM | `GET https://www.bocm.es/buscador?texto=clasificacion+vias+pecuarias+Colmenar+de+Oreja` | `404`, 12 KB. **No hay endpoint de búsqueda público por URL.** | `bocm_buscador_texto_404.html` |
| RSS de sumarios del BOCM | `https://www.bocm.es/sumarios.rss` (ya documentado en la sección BOCM) | Solo ventana de 20 boletines recientes. **No sirve para búsquedas históricas.** | `tests/fixtures/bocm/sumarios.rss` |
| Catálogo abierto de la Comunidad de Madrid (CKAN) | `package_search?q=deslinde` | **0 resultados.** | `ckan_package_search_deslinde_sin_resultados.json` |
| Catálogo abierto (CKAN) | `package_search?q=clasificacion vias pecuarias` | 1 resultado: "Superficie de terreno forestal por tipo de propiedad" (estadística de superficie). **No es una orden de clasificación.** | `ckan_package_search_clasificacion_vias_pecuarias.json` |
| WFS de IDEM, `GetCapabilities` global | `https://idem.comunidad.madrid/geoidem/ows?service=wfs&version=2.0.0&request=GetCapabilities` | Única capa de vías pecuarias: `Zonas:IDEM_MA_VIAS_PECUARIAS`. Las capas `UsoDelSuelo:VPLA_V_CLASIFICACION*` son **clasificación de suelo** (planeamiento, ver historia 0011), no de vías pecuarias. **No hay capa de deslinde.** | `tests/fixtures/livestock_trails/ows_getcapabilities_global_zonas_workspace.xml` |
| Búsqueda web general | — | **No ejecutada.** El permiso de búsqueda web no estaba concedido en esta sesión. Ninguna afirmación de esta sección se basa en ella. | — |

### Clasificación por municipio — orden, fecha y URL BOCM

En #26 las siete filas quedaron `bloqueado`: solo se había buscado en el BOCM, y las clasificaciones anteriores a 1984 se publicaron en el BOE. Chinchón, Villaconejos y Villarejo de Salvanés se resolvieron en la historia #281 (2026-11-27): ver «Órdenes de clasificación leídas en el BOE — historia #281» más abajo. Colmenar de Oreja, Aranjuez, Belmonte de Tajo y Valdelaguna se consultaron en la historia #282: ver «Canales consultados — historia #282». «No localizada» significa «no localizada por los canales consultados», no «no existe».

| Municipio | INE | Orden de clasificación | Estado |
| --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | no localizada en BOE ni BOCM (canales en #282) | no localizada |
| Aranjuez | 28013 | no localizada en BOE ni BOCM (canales en #282) | no localizada |
| Chinchón | 28052 | Orden de 20/05/1974, BOE-A-1974-44784 (sección #281) | `confirmado` |
| Belmonte de Tajo | 28019 | no localizada en BOE ni BOCM (canales en #282) | no localizada |
| Villaconejos | 28170 | Orden de 13/07/1972, BOE-A-1972-46448 (sección #281) | `confirmado` |
| Villarejo de Salvanés | 28180 | Orden de 08/10/1969, BOE-A-1969-49149, y primera modificación de 20/05/1974, BOE-A-1974-44786 (sección #281); la de 1974, anulada en parte por la Orden de 15/09/1978, BOE-A-1978-27728 (cumplimiento de sentencia, #794) | `confirmado` |
| Valdelaguna | 28157 | no localizada en BOE ni BOCM (canales en #282) | no localizada |

`asumido`: la clasificación de vías pecuarias en la Comunidad de Madrid se aprueba por orden de la Consejería competente en medio ambiente (Ley 8/1998, citada en el `Abstract` del WMS `Zonas`, `wms_zonas_getcapabilities.xml`). Por eso el sitio donde buscarla es el BOCM. La cita exacta de la norma de cada municipio no se ha comprobado.

### Canales consultados — historia #282 (2026-11-27) — `confirmado` salvo lo indicado

Consulta del 2026-11-27 para los cuatro municipios sin orden localizada en #26: Colmenar de Oreja (28043), Aranjuez (28013), Belmonte de Tajo (28019) y Valdelaguna (28157). Un canal que no se pudo leer se anota como tal, con su motivo, y no como «no hay». Los extractos versionados, con el sha256 de cada respuesta, son `tests/fixtures/caminos/clasificacion_282_extracto_boe.txt` (sha256 `4c6d18d0c2d0b2c889115865ca40a74b3d3c67b5e494d9742619cc0ba1c96a4d`) y `tests/fixtures/caminos/clasificacion_282_extracto_bocm.txt` (sha256 `937b1b75bfd399d521b69fbbe75acbfcf174055af74aacea8fd028455c55ebd0`). En los extractos se han sustituido por `[sociedad omitida]` o `[proyecto omitido]` los nombres de sociedades y de proyectos de instalaciones que citaba la fuente, y el sha256 es el del extracto ya depurado, no el de la respuesta cruda. Matriz de consulta: solo títulos genéricos y por municipio; no se probó una orden agrupada de varios términos, porque ninguna búsqueda genérica devolvió una orden de clasificación de estos municipios. Las respuestas crudas están en `data/raw/h282/` (caché, fuera de git).

Patrones de consulta (`<municipio>` o `<término>` es lo que se indica en cada fila):

- BOE, por título: `https://www.boe.es/buscar/boe.php?campo[1]=TITULOS&dato[1]=<término>&accion=Buscar&sort_field[0]=FPU&sort_order[0]=desc` (la búsqueda rápida del BOE redirige a esta URL).
- BOCM, búsqueda avanzada: `https://www.bocm.es/advanced-search?search_api_views_fulltext_1=<término>`; con frase exacta, el término va entre `%22`.

| Canal | Término | Colmenar de Oreja (28043) | Aranjuez (28013) | Belmonte de Tajo (28019) | Valdelaguna (28157) |
| --- | --- | --- | --- | --- | --- |
| BOE, título: clasificación | `clasificación vías pecuarias <municipio>` | sin documentos | sin documentos | sin documentos | sin documentos |
| BOE, título: pecuarias | `pecuarias <municipio>` | sin documentos | sin documentos | sin documentos | sin documentos |
| BOE, título: proyecto de clasificación | `proyecto de clasificación vías pecuarias <municipio>` | sin documentos | sin documentos | sin documentos | sin documentos |
| BOE, título: solo el municipio | `<municipio>`, primera página (las 60 más recientes) | 25 documentos; ninguno de vías pecuarias | 8 documentos; ninguno de vías pecuarias | 33 documentos; ninguno de vías pecuarias | 19 documentos; ninguno de vías pecuarias |
| BOCM, frase exacta | `"clasificación de las vías pecuarias del término municipal de <municipio>"` (paginador: 2.405 páginas) | página 1 sin orden del término; salen Colmenar del Arroyo, Chapinería y Lozoya | página 1 sin orden del término (paginador: 2.289 páginas) | página 1 sin orden del término (paginador: 2.345 páginas) | página 1 sin orden del término (paginador: 2.100 páginas) |
| BOCM, texto libre | `vías pecuarias <municipio>` | página 1: ocupaciones de 2013 y 2023 en el término y la clasificación de Colmenar del Arroyo | página 1: una ocupación de 2022 en el término y deslindes de Redueña y Titulcia | página 1: un deslinde de Fuentidueña de Tajo | página 1: ningún resultado del término |

Canales generales, sin municipio:

| Canal | Consulta | Resultado |
| --- | --- | --- |
| BOE, título genérico | `campo[1]=TITULOS&dato[1]=clasificación de las vías pecuarias` | primera página (50 referencias): ningún título de los cuatro municipios; órdenes de otras provincias |
| BOE, título genérico | `campo[1]=TITULOS&dato[1]=proyecto de clasificación vías pecuarias` | primera página (50 referencias): ningún título de los cuatro municipios |
| BOE, texto completo | `campo[1]=TEXTO` y `campo[1]=TODO` | no se pudo leer: el formulario responde «Los valores de búsqueda enviados son incorrectos» |
| BOE, sumarios 1960–1990 (Medio Ambiente y Agricultura) | lectura sumario a sumario | no se pudo leer: no se leyó ningún sumario de esos años. La búsqueda por título sí devuelve documentos de 1969 a 1986, pero no sustituye la lectura del sumario |
| BOCM, archivo por boletín | boletines anteriores a 2009 | no se pudo leer: los resultados vistos empiezan en 2009 (Acuerdo de 11 de noviembre de 2009); no se comprobó el inicio de la serie del buscador ni se leyó ningún boletín anterior |
| BOCM, ELI | `https://www.bocm.es/eli` | no se pudo leer como archivo: la página de entrada no muestra listado por norma ni por fecha |
| BOCM, índices anuales de la Consejería | `https://www.bocm.es/boletin-archivo` | no se pudo leer: 404; no se localizó ningún índice anual |
| BOE, control positivo | títulos con «pecuarias» y un municipio conocido | Chinchón (1 documento, orden de 1974), Villaconejos (1972) y Villarejo de Salvanés (1969 y 1974): el buscador por título encuentra órdenes cuando existen |
| BOCM, control positivo | frase exacta con Chapinería | la Orden 3/2011 sale en el primer resultado |
| BOCM, control no válido | texto libre con Villaconejos | no pone en la página 1 ninguna orden de Villaconejos, aunque el BOE sí tiene una de 1972: el texto libre no sirve para afirmar ausencias |

Conclusión (`confirmado` para los canales; la conclusión sobre el municipio es de alcance limitado):

- Colmenar de Oreja, Aranjuez, Belmonte de Tajo y Valdelaguna: **no localizada** en los canales de arriba (BOE por título; BOCM por frase exacta en la primera página). Esto no es un «no hay»: quedan sin leer los sumarios del BOE de 1960 a 1990, el archivo por boletín del BOCM anterior a 2009 y el texto completo del BOE.
- Siguiente paso: solicitud al Fondo Documental, borrador en #284. Desde aquí no se envía nada.
- Orden localizada (la fila con referencia, URL y fixture) y propuesta de historia hija en #280: no aplican, porque en esta pasada no se localizó ninguna orden legible.
- Esta sección no clasifica ningún tramo ni cambia el mapa.

### Órdenes de clasificación leídas en el BOE — historia #281

Descargadas y leídas el **2026-11-27** (historia [#281](https://github.com/murcialito/paso-comun/issues/281), hija de #280). Cada PDF se descargó con `curl` desde el enlace «PDF» de la ficha `doc.php?id=…` y se leyó con la herramienta de lectura de PDF (imagen y texto de la página). Las cifras de las tablas se transcriben de la **imagen**; el texto extraído tiene errores de reconocimiento (en Chinchón, «6,E9» y «6 69» por 6,69). Fixtures en `tests/fixtures/caminos/` (el PDF es la página de la disposición en el BOE, que comparte página con otras disposiciones sin relación).

| Municipio | Disposición | Fecha de la orden | Ficha | PDF | Fixture (bytes) | Estado |
| --- | --- | --- | --- | --- | --- | --- |
| Chinchón (28052) | BOE-A-1974-44784, clasificación | 1974-05-20 (BOE 177, 25-07-1974, pp. 15414-15415) | https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44784 | https://www.boe.es/boe/dias/1974/07/25/pdfs/A15414-15415.pdf | `boe_BOE-A-1974-44784.pdf` (164 669) | `confirmado` |
| Villarejo de Salvanés (28180) | BOE-A-1969-49149, clasificación | 1969-10-08 (BOE 248, 16-10-1969, p. 16179) | https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149 | https://www.boe.es/boe/dias/1969/10/16/pdfs/A16179-16179.pdf | `boe_BOE-A-1969-49149.pdf` (86 526) | `confirmado` |
| Villarejo de Salvanés (28180) | BOE-A-1974-44786, primera modificación | 1974-05-20 (BOE 177, 25-07-1974, p. 15415) | https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44786 | https://www.boe.es/boe/dias/1974/07/25/pdfs/A15415-15415.pdf | `boe_BOE-A-1974-44786.pdf` (88 331) | `confirmado` |
| Villaconejos (28170) | BOE-A-1972-46448, clasificación | 1972-07-13 (BOE 199, 19-08-1972, p. 15328) | https://www.boe.es/buscar/doc.php?id=BOE-A-1972-46448 | https://www.boe.es/boe/dias/1972/08/19/pdfs/A15328-15328.pdf | `boe_BOE-A-1972-46448.pdf` (87 682) | `confirmado` |

Fecha de descarga de las cuatro: 2026-11-27. En la ficha del BOE la orden de Villaconejos lleva fecha de publicación 1972-08-19; la fecha de la orden es la que firma el texto (13 de julio de 1972).

**Licencia — `confirmado`.** Condiciones de reutilización de la sede del BOE, leídas el 2026-11-27 en `https://www.boe.es/informacion/aviso_legal/index.php` (apartado «Condiciones de reutilización», conforme a la licencia tipo aprobada por Resolución de la Agencia de 27 de junio de 2024): permiten «la reutilización de los documentos sometidos a ellas para fines comerciales y no comerciales, siempre que dicho uso no constituya una actividad administrativa pública y que se realice una utilización diligente de los contenidos». Condiciones que se cumplen aquí: citar la fuente con enlace a `https://www.boe.es`; en una obra derivada, «Basado en datos de la Agencia Estatal Boletín Oficial del Estado»; no sugerir carácter oficial ni patrocinio de la Agencia. Las anchuras transcritas son una extracción de datos de la orden, no el texto oficial.

**Regla común a las tres órdenes.** Cada una dice, con esta redacción en lo esencial, que «en aquellos tramos de las mismas afectados por situaciones topográficas, paso por zonas urbanas, alteraciones por el transcurso del tiempo en cauces fluviales o situaciones de derecho previstas en el artículo 2.º del Reglamento de Vías Pecuarias, su anchura quedará definitivamente fijada al practicarse el deslinde». Esa frase **afecta a todas las vías de la orden** y a los tramos que reúnan alguna de esas situaciones. Villarejo de Salvanés (1969) la escribe «en el artículo segundo». Las anchuras de abajo son dato de la orden, no prueba de ocupación ni de que el camino exista hoy con esa anchura.

#### Chinchón — Orden de 20/05/1974 (BOE-A-1974-44784), 10 vías y 4 abrevaderos/descansaderos

Proyecto de clasificación de fecha 13 de abril de 1967, «cuyo contenido se tendrá presente en todo cuanto les afecte».

| N.º | Vía | Clase | Anchura según la orden | Tramo o descripción |
| --- | --- | --- | --- | --- |
| 1 | Cañada Galiana | cañada | tramo primero 37,61 m; tramo segundo 75,22 m | dos tramos; el recorrido está en el proyecto de 1967 |
| 2 | Cordel llamado de La Julia | cordel | tramo primero 37,61 m | solo se cita el tramo primero |
| 3 | Vereda de La Blanca | vereda | tramo primero 6,69 m; tramo segundo 20,89 m | dos tramos |
| 4 | Vereda de La Carcabilla y Mojón Alto | vereda | 20,89 m | — |
| 5 | Vereda de Molincaldo | vereda | 20,89 m | — |
| 6 | Vereda del Rosario, Rostro de Valquegigoso y Valladares | vereda | 20,89 m | — |
| 7 | Vereda de La Cuesta del Gramoso | vereda | 20,89 m | — |
| 8 | Vereda de Valdelazarza | vereda | 20,89 m | — |
| 9 | Colada del Puente de Tablas o del Quiñón | colada | 6,69 m | — |
| 10 | Colada del Serranillo | colada | 12 m | — |

Frase de deslinde: afecta a las 10 vías (ver «Regla común»).

Abrevaderos y descansaderos: la orden da **superficie**, no anchura: A) La Fuente del Valle, 29 áreas y 11 centiáreas; B) Valquegigoso, 6 áreas y 82 centiáreas; C) Valdelaspozas, 29 áreas y 11 centiáreas; D) Valdelazarza, 46 áreas y 50 centiáreas. La orden no dice cuál es abrevadero y cuál descansadero; la encabeza «Abrevaderos y descansaderos». Las superficies de los tres primeros que aparecen en el texto con ruido («seis areas», «SO centiáreas») se comprobaron en la imagen.

#### Villarejo de Salvanés — Orden de 08/10/1969 (BOE-A-1969-49149), 3 vías

| Vía | Clase | Anchura según la orden | Tramo o descripción |
| --- | --- | --- | --- |
| Vereda del Cañuelo | vereda | 20,89 m | — |
| Vereda de San José | vereda | 20,89 m | — |
| Vereda de las Esperillas | vereda | 20,89 m | «Estas tres veredas con una anchura de 20,89 metros» |

Frase de deslinde: afecta a las tres (ver «Regla común»). La orden no recoge descansaderos ni abrevaderos. La modificación de 1974 escribe «Asperillas» donde esta orden escribe «Esperillas»: se recoge tal como figura en cada una; no se identifican como la misma vía sin leer el proyecto.

#### Villarejo de Salvanés — primera modificación, Orden de 20/05/1974 (BOE-A-1974-44786)

Amplía la clasificación de 1969 con dos vías y rectifica el recorrido de otra (proyecto de modificación de 29 de septiembre de 1973). Declara firme lo no opuesto del proyecto de 1969. Esta disposición comparte página con otras dos órdenes (Tales, Castellón; Domeño, Navarra), sin relación con el ámbito.

| N.º en la orden | Vía | Clase | Anchura según la orden | Tramo o descripción |
| --- | --- | --- | --- | --- |
| 3 a) | Vereda de las Asperillas, primer tramo | vereda | 33,43 m («anchura legal») | «queda comprendido entre los términos municipales de Villarrubia de Santiago y Villamanrique de Tajo» |
| 4 | Colada Toledana | colada | variable, mínimo 6 m, «determinada con exactitud en el acto de su reglamentario deslinde» | «tiene como eje el antiguo camino viejo de Villamanrique a Fuentidueña de Tajo» |
| 3 b) | Vereda de las Asperillas, segundo tramo | vereda | no se da anchura | «su itinerario queda fijado de conformidad con la descripción» del proyecto de modificación (recorrido rectificado) |

Frase de deslinde: esta orden no la repite; la anchura de la Colada Toledana la fija el deslinde por su propio texto. La cifra 33,43 m (inusual frente a los 20,89 m de la orden de 1969) se comprobó en la imagen: «33,43 metros».

#### Villarejo de Salvanés — Orden de 15/09/1978 (BOE-A-1978-27728), cumplimiento de sentencia (historia #794, ADR 0139)

| Disposición | Fecha de la orden | Ficha | PDF | Copia local | Estado |
| --- | --- | --- | --- | --- | --- |
| BOE-A-1978-27728, cumplimiento de sentencia | 1978-09-15 (BOE 266, 07-11-1978, p. 25501) | https://www.boe.es/buscar/doc.php?id=BOE-A-1978-27728 | https://www.boe.es/boe/dias/1978/11/07/pdfs/A25501-25501.pdf | `data/raw/boe_clasificaciones/BOE-A-1978-27728.pdf` (fuera de git; sha256 `38e3755a…e89e01`, descargado el 2026-12-12, con su `.procedencia.json`) | `confirmado` |

Dispone que se cumpla una sentencia firme de la Sala Cuarta del Tribunal Supremo (24-04-1978) que anula la orden de 20-05-1974 (BOE-A-1974-44786) **solo en lo referente a la vía n.º 4 de la tabla de arriba** (la colada de anchura variable con mínimo de 6 m), por no ajustada al ordenamiento jurídico. No toca la clasificación de 1969 ni la vereda de 33,43 m. Esa vía no figura en la orden de 1969: queda **sin clasificación vigente localizada** y sin anchura legal. En `anchuras.json` la orden es `cumplimiento_de_sentencia` con `anula: BOE-A-1974-44786` y la vía pasa a `clasificacion_anulada` (sin cifra, conserva su `orden`); en `estado_juridico.json`, acto `clasificacion_anulada_sentencia` y estado `sin_clasificacion_vigente_localizada`. Solo datos de cita: no se transcriben las partes del pleito ni el texto de la orden, que comparte página con otras disposiciones sin relación. Licencia y atribución: las del BOE de arriba.

Canales consultados para una reclasificación posterior de esa vía: BOE por título y por texto, 1960-2026, sin resultado. **No consultados**: BOPM, BOCM anterior a 2009 y Fondo Documental de Vías Pecuarias (pregunta añadida a `docs/solicitud-fondo-documental-vias-pecuarias.md`). «No localizada» no equivale a «no existe».

La IDEM no tiene ningún tramo de esa vía en 28180 (caché del 2026-12-01) ni la recoge la hoja del inventario de la Comunidad (mayo de 2026): en `anchuras-legales` y `estado-juridico-vias` sale huérfana, antes y después de #794, y no está en `site/datos/vias.json`.

#### Villaconejos — Orden de 13/07/1972 (BOE-A-1972-46448), 2 vías

Proyecto de clasificación redactado por un perito agrícola del Estado (no se reproduce su nombre).

| Vía | Clase | Anchura según la orden | Tramo o descripción |
| --- | --- | --- | --- |
| Vereda del Raso | vereda | 20,89 m | — |
| Vereda del Rosario | vereda | 20,89 m | — |

Frase de deslinde: afecta a las dos (ver «Regla común»). La orden no recoge descansaderos ni abrevaderos.

#### Qué se verificó y qué no (#281)

- **Verificado contra la imagen del PDF:** las cifras de anchura y superficie de las cuatro tablas, los nombres de las vías, las fechas de las órdenes y los números de página. Los nombres de vías se dan como en la imagen (el texto extraído tiene errores de OCR: «Cañweio» por «Cañuelo»).
- **No verificado / fuera de la orden:** el recorrido, la dirección y la superficie de cada vía están en los proyectos de clasificación (1967, 1973 y los de 1969 y 1972), que **no** se han localizado ni leído. La anchura de la orden es la legal, no la que hoy tenga el camino. Aquí no hay geometría ni deslinde.
- **Canal ilegible ≠ «no hay»:** no se leyó el texto completo del BOE (`campo[1]=TEXTO`), ni los sumarios de 1960–1990 (ver #282); en Chinchón no se buscó una modificación posterior ni deslindes. Para Villaconejos y Chinchón no se ha comprobado si existe modificación como la de Villarejo.
- **Datos personales:** las cuatro páginas del BOE mencionan nombres de personas (periciales de los proyectos y, en la modificación de Villarejo, una reclamación desestimada). No se copian a este registro ni a ningún fichero de texto; el PDF es el documento oficial tal cual.
- **Anchuras y ley vigente:** las órdenes citan el Reglamento de Vías Pecuarias de 1944; no dicen de dónde salen sus cifras. Su relación con las anchuras máximas de la Ley 3/1995, art. 4, no se ha estudiado aquí.

### Deslinde por municipio — `bloqueado`

| Municipio | Deslinde (orden, fecha, URL, geometría) |
| --- | --- |
| Colmenar de Oreja | sin deslinde publicado (no verificado) |
| Aranjuez | sin deslinde publicado (no verificado) |
| Chinchón | sin deslinde publicado (no verificado) |
| Belmonte de Tajo | sin deslinde publicado (no verificado) |
| Villaconejos | sin deslinde publicado (no verificado) |
| Villarejo de Salvanés | sin deslinde publicado (no verificado) |
| Valdelaguna | sin deslinde publicado (no verificado) |

Actualización (2026-11-30): los deslindes y antecedentes localizados después en el BOCM y el BOPM, y el método con que se buscaron, están en «Estado jurídico curado de las vías pecuarias (historia #390)», más abajo. Esta tabla no se ha cambiado.

Lo que sí está `confirmado`: ninguna geometría de deslinde en las fuentes consultadas. La única geometría de vías pecuarias es la cartografía informativa de IDEM (sección "Vías pecuarias — IDEM" arriba), que es polígono de franja sin fecha de deslinde ni campo de estado.

### Conclusiones — `confirmado` salvo que se indique

- **Se puede marcar un tramo como "deslindada" en el mapa?** **No, con lo verificado.** No hay orden de deslinde localizada ni geometría de deslinde descargable. La capa IDEM es informativa (su licencia es CC BY 4.0 y el mapa debe mantener el aviso de carácter informativo, ver sección del 2026-11-25 arriba).
- **Qué falta para poder decidirlo:** (1) escanear el archivo del BOCM por fechas de la serie de clasificaciones y deslindes de la Consejería, o contar con un buscador del BOCM con permiso; (2) pedir la clasificación y deslindes a cada ayuntamiento y a la Dirección General competente (acción externa, la decide el fundador). Esto queda como **historia nueva** si el fundador lo aprueba: investigar el archivo del BOCM tiene coste de red y tiempo que esta historia no cubre.
- **Licencia de una geometría de deslinde, si aparece:** no se puede decidir sin la fuente. Se verificará con la misma disciplina que la licencia de IDEM (documento de licencia citado, no solo el `AccessConstraints` del `GetCapabilities`).

## Inventario de vías pecuarias de la Comunidad de Madrid (historia #585)

Verificación documental de la fuente de clasificación, publicación y deslinde de las vías pecuarias del piloto. Sin código de producción, sin copia de los ficheros en el repo. **Lectura real hecha en local** el 2026-12-05 (Claude Code en el portátil del fundador): desde el runner de GitHub Actions, `comunidad.madrid` responde `404` de 17.205 bytes a todas las rutas (la de la historia, la buena y la portada), igual que Catastro; no es un problema de la ruta. No pasa nada a #531: no hay captcha ni bloqueo humano pendiente.

### Fuentes — `confirmado` (lectura local, 2026-12-05)

| Fuente | URL | Tamaño | sha256 | Estado | Licencia | Decisión propuesta |
| --- | --- | --- | --- | --- | --- | --- |
| PDF «Inventario de la red de vías pecuarias de la Comunidad de Madrid», actualización enero 2023 (244 páginas) | `https://www.comunidad.madrid/docs/assets/2023/01/31/inventario_vp_enero_2023.pdf` | 2.085.964 bytes | `41ed4d4e691fb98d13273b475880b722da07d171426d91c9d88ef141727b59b4` | `confirmado`. La URL `https://www.comunidad.madrid/sites/default/files/doc/medio-ambiente/inventario_vp_enero_2023.pdf` da **404 también en local**; la buena es la de `docs/assets/2023/01/31/` | Licencia: no declara. Cada página lleva «AVISO: DATOS CON CARACTER EXCLUSIVAMENTE INFORMATIVO» | Solo uso interno y cita (anchura y longitud). No se redistribuye |
| Hoja «Datos a mayo de 2026» (hoja `TABLACOMPLETA`, «Última actualización: 20 de mayo de 2026», frecuencia anual) | `https://www.comunidad.madrid/transparencia/sites/default/files/open-data/downloads/inventario_vp_mayo_2026.xlsx` (enlazada desde `https://www.comunidad.madrid/transparencia/vias-pecuarias`) | 206.852 bytes | `94744dab14446f069dc8e246d6876acc62c84b14f4d0236d1ab55d5252ad7c94` | `confirmado` | Aviso legal del Portal de Transparencia (`https://www.comunidad.madrid/transparencia/aviso-legal`), literal: «La Comunidad de Madrid permite la reutilización de todos los contenidos y datos difundidos por medio de este sitio, siempre que no se indique lo contrario, a condición de que no se altere el contenido de la información, no se modifique o desnaturalice el sentido de la información, se mencione la fuente, se indique la fecha de extracción o uso de la información, y no se pueda deducir que la Comunidad de Madrid patrocina o apoya la actividad en la que se reutiliza la información.» | **Fuente vigente** para clasificación, publicación, deslinde y amojonamiento. No trae longitud ni anchura. La decisión de redistribución dentro del visor queda a falta de visto bueno del fundador y no se aplica aquí |

- **Sustitución**: la hoja de feb. 2025 que enlazaba el Portal de Transparencia queda **sustituida** por la de mayo de 2026.
- **Procedencia de las copias**: la caché local del fundador `data/raw/inventario_vp/` (fuera de git), cada copia con su `.procedencia.json`. Las fixtures de #604 (`tests/fixtures/inventario_vp_2023/`: hoja completa y extracto del PDF con las páginas de los municipios del piloto) son apoyo para comprobar códigos y anchuras; esta historia no las usa como dependencia.
- **Qué trae cada fuente**: la hoja, por vía, código, nombre, orden de clasificación (aprobación, publicación y boletín), modificaciones, deslinde total o parcial y amojonamiento. El PDF, lo mismo más **longitud (m) y anchura (m)**.

### Los 7 municipios del piloto — `confirmado`

Códigos de vía (`COD_VP`) iguales en la hoja de 2026, en el PDF de 2023 y en la capa IDEM (#36), sin sobrantes ni faltas en ningún municipio.

| INE | Municipio | Vías | Clasificación | Publicación | Deslinde |
| --- | --- | --- | --- | --- | --- |
| 28043 | Colmenar de Oreja | 15 | aprobada 21/04/1943 | sin publicación ni boletín en ninguna de las dos fuentes | ninguna |
| 28013 | Aranjuez | 19 | aprobada 30/09/1935 | sin publicación ni boletín en ninguna de las dos fuentes | todas, deslinde total 05/10/1944; 2801309 con deslinde parcial (Resol. ICONA 20/04/1972) |
| 28052 | Chinchón | 16 | OM 20/05/1974 | BOE 25/07/1974 y BOP 24/07/1974 | ninguna |
| 28170 | Villaconejos | 2 | 13/07/1972 | BOE 19/08/1972 y BOP 08/08/1972 | ninguna |
| 28180 | Villarejo de Salvanés | 4 | 08/10/1969 (2818003,1: OM 20/05/1974) | BOP 24/10/1969; 1974 en BOE y BOP | las 4 deslindadas entre 2010 y 2013 (encaja con las órdenes BOCM 2010, 2012 y 2013 de `curated/vias_pecuarias/28180`) |
| 28019 | Belmonte de Tajo | **0** | no figura en la hoja, en el PDF ni en la IDEM | — | — |
| 28157 | Valdelaguna | **0** | no figura en la hoja, en el PDF ni en la IDEM | — | — |

- **Colmenar de Oreja y Aranjuez** tienen fecha de clasificación (1943 y 1935) pero **sin publicación ni boletín** en ninguna de las dos fuentes.
- **Belmonte de Tajo y Valdelaguna** tienen **0 vías** en la hoja, en el PDF y en la IDEM.
- **Anchuras del PDF de 2023** (dato del PDF, no fuente primaria): Colmenar de Oreja, veredas de 20,89 m y cañadas de 75,22 m; coladas, descansaderos y abrevaderos sin cifra. Aranjuez, Chinchón y Villarejo: coladas de 66,87 m y 10,86 m, una vereda de 6,69 m y otra de 33,43 m. 75,22 / 37,61 / 20,89 m coinciden con 90 / 45 / 25 varas castellanas, pero ninguna de las dos fuentes lo dice: pista para #526, no fuente.
- **Contraste con `curated/vias_pecuarias/28180`** (deslindes de Villarejo 2010–2013): las cuatro vías deslindadas coinciden con las órdenes BOCM de 2010, 2012 y 2013 que ya constan allí.

### Conclusiones para #281 y #282

El inventario **confirma** las fechas de clasificación de Colmenar de Oreja (1943) y Aranjuez (1935), pero **no dice dónde se publicaron**: sigue sin localizarse la orden en BOE ni BOCM. Belmonte de Tajo y Valdelaguna no tienen vías en el inventario.

### Decisión (historia #618, ADR 0113)

- **La hoja se admite como fuente de actos curados** del estado jurídico (disposición de origen `inventario_comunidad`, id `INVENTARIO-VP-CM-2026-05`), citada como inventario y nunca como boletín, con la URL de la hoja, la fecha de extracción y la licencia literal de arriba; solo para `clasificacion`, `deslinde_aprobado` y `amojonamiento`. Entra **solo por transcripción humana** a `curated/vias_pecuarias/<ine>/estado_juridico.json`; ningún comando la descarga ni la lee en producción. Sus textos públicos llevan marca propia (`LEGAL_STATUS_INVENTORY_TEXT_VALIDATION`) y no se publica nada de inventario sin el visto bueno del fundador. Un acto de boletín manda sobre uno de inventario del mismo tipo.
- **Contraste**: `tests/acceptance/test_historia_618.py` (CA8) compara cada acto curado de los siete municipios con la fixture de #604 (`tests/inventario_vp_support.py`, lectura stdlib; filas por INE 15/19/16/2/4/0/0). Con el dato curado de hoy (28043, 28052, 28170, 28180) coinciden. Notas del contraste: la hoja trae el `COD_VP` con el sufijo `,n` de tramo (como la IDEM) y las fechas de aprobación de la clasificación con el año en dos cifras (`20/05/74`, siglo XX); en Villarejo, la clasificación de 1969 consta publicada en el BOP (no en el BOE) y la de la Vereda de las Asperillas (tramo 2) como modificación por la OM de 1974: el contraste acepta la fecha de la columna de modificaciones y solo compara el BOE cuando la hoja lo da.
- **Chinchón y Villaconejos** se curan con la orden del BOE de su `anchuras.json` (sin inventario): coinciden con la hoja en fecha de aprobación y fecha del BOE. Aranjuez se cura con el inventario en #630.

### Fuera de alcance de esta entrada

No se añade copia del PDF ni de la hoja al repo (la licencia del PDF no está declarada). No se convierte la anchura legal en dato de `curated/` ni en capa (#526 y #469). No se publica el estado jurídico ni la hoja en el visor. No se rellena `curated/vias_pecuarias/` de Colmenar de Oreja ni de Aranjuez.

## Red de transporte del IGN — roadlink, licencia (historia #24)

Leído el **2026-11-26**. Estado de la licencia: **`confirmado`** para `roadlink` (antes `asumido`). Conclusión: **publicar**, con la atribución de abajo.

### Cadena de verificación

1. **Metadatos del servicio** — `https://api-features.idee.es/collections/roadlink?f=json`, leído 2026-11-26. Fixture: `tests/fixtures/caminos/ign_apifeatures_roadlink_collection.json`. El enlace `rel: license` ("Licencia de uso") apunta a `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`. Los metadatos INSPIRE de la colección llevan el identificador `spaign_IGR_Transporte`.
2. **Documento de licencia** — `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`, leído 2026-11-26 con la herramienta de lectura de PDF (3 páginas, 145.381 bytes). Fixtures: `tests/fixtures/caminos/ign_licencia_condiciones_uso.pdf` (original) y `ign_licencia_condiciones_uso.txt` (transcripción a mano de esa lectura; el test CA1 comprueba las citas contra el `.txt`). Cita textual (página 1): «el uso de los productos y servicios de información geográfica del IGN definidos en el ámbito de la Orden FOM/2807/2015 conlleva la aceptación por el usuario de una licencia CC-BY 4.0». Cita del artículo 4 de la Orden tal como la reproduce ese documento (página 1): «El uso de los productos de datos geográficos digitales mencionados en el Artículo 2 tendrá carácter libre y gratuito, siempre que se mencione el origen y propiedad de los datos, con el alcance y forma que autorice la licencia de uso correspondiente».
3. **Ámbito de la Orden FOM/2807/2015** — `asumido`. Versión del BOE: `https://www.boe.es/eli/es/o/2015/12/18/fom2807/con` (BOE-A-2015-14129). Solo se han leído **extractos** devueltos por `WebFetch`, no el texto bruto: artículo 2.1.b («La Información Geográfica de Referencia de instalaciones, redes e infraestructuras del transporte») y artículo 2.2 («esta orden se aplicará a los servicios de información geográfica del IGN prestados a través de Internet»). Ninguno está confirmado como literal. **Discrepancia sin resolver:** para el artículo 4, el documento del IGN dice «Artículo 2» y las dos lecturas de `WebFetch` del BOE dicen «artículo 1». Que `roadlink` esté en el ámbito se apoya en que sus propios metadatos enlazan este documento de licencia (fixture de la colección). Para pasar este eslabón a `confirmado` hay que leer el texto bruto del BOE (PDF `BOE-A-2015-14129`) y resolver el artículo 1/2.
4. **Producto** — tabla de productos del SCNE, `http://www.scne.es/tablaProductos.php`, leída 2026-11-26: entrada «Redes de Transporte», identificador `IGR-RT`, fecha `2026`, variante 1 «Sistema Cartográfico Nacional», variante 2 «Instituto Geográfico Nacional, Eusko Jaurlaritza / Gobierno Vasco y Comunitat Valenciana».

Conclusión de la cadena: la licencia CC BY 4.0 la declara el documento que el propio servicio enlaza (eslabones 1 y 2, leídos en bruto). El eslabón 3 (ámbito de la Orden) queda `asumido` hasta leer el BOE en bruto. La fila del resumen queda `confirmado` por la licencia, no por el ámbito.

### Atribución que muestra el visor (CA2)

`Obra derivada de IGR-RT 2026 CC-BY 4.0 Instituto Geográfico Nacional`

- Formato: «Obra derivada de <identificador> <fecha> CC-BY 4.0 <atribución de productores>», apartado 4 del documento de condiciones. Ese prefijo aplica a una obra derivada, es decir, si el visor transforma los datos. Si la capa publicada no altera la información original, el apartado 1 pide la forma sin «Obra derivada de» (`<identificador> <fecha> CC-BY 4.0 <atribución de productores>`). El texto de CA2 usa la forma derivada porque así lo fija el criterio; si la capa se publica sin transformar, cambiarlo es una decisión del fundador. La atribución debe verse junto a los datos (apartado 1).
- Atribución de productores: la variante 2 de la tabla sin las otras comunidades. El considerando Tercero del documento indica que, si el ámbito está completamente en una comunidad autónoma, se usa la variante 2 «sin mencionar al resto de Comunidades Autónomas». Colmenar de Oreja está en la Comunidad de Madrid.
- Alternativa literal si el fundador prefiere la variante 1: `Obra derivada de IGR-RT 2026 CC-BY 4.0 Sistema Cartográfico Nacional`.
- Desde #94 (ADR 0044) la evidencia de la red de transporte aparece también en las fichas de los indicios publicados (`site/datos/discrepancias/`), con esta misma atribución de `NOTICE`: `SOURCE_POLICY["ign_red_transporte"]` pasa a verificada. No cambia ninguna conclusión de esta sección.

### Límites y canales no leídos

- El texto del PDF se leyó con la herramienta de lectura de PDF (imagen y texto de cada página) y se transcribió a `ign_licencia_condiciones_uso.txt` a mano. No hubo extracción mecánica del flujo de texto.
- El texto bruto del BOE no se pudo descargar (sin red desde la shell); solo hay extractos de `WebFetch`. Ver eslabón 3.
- `http://www.scne.es/productos.html` redirige a `productos.php`; la página no contiene la tabla. La tabla está en `tablaProductos.php`, que sí se leyó.
- La fecha `2026` es la de la tabla de productos. No es la fecha de los datos de `roadlink` (su `fecha_alta` va de 2017 a 2026, ver resumen).
- Para la atribución «Obra derivada de» se sigue el texto del criterio de la historia; no hay ninguna obra derivada publicada todavía que la muestre.

---

**Uso nuevo, sin fuente nueva (historia #850, ADR 0150, 2026-12-22).** La capa derivada `camino_asfaltado` (tramos de `roadlink`, ficticios incluidos, CC BY 4.0, atribución del IGN) alimenta `red-ign-trozos`: isletas de glorieta y cruces cortos por trozo de indicio, en un fichero interno. No se publica nada derivado de ella en esta historia y la capa no cambia.

## Capa de camino actual por municipio — roadlink (historia #27)

Consulta real del **2026-11-26**, `https://api-features.idee.es/collections/roadlink/items` con `bbox` del término (límite del IGN, margen 2 m) en EPSG:25830, `bbox-crs` y `crs` EPSG:25830. Estado: `confirmado`. ADR 0034.

### Hallazgos de la consulta

- **Un término entero no cabe en una página.** Con el `limit=500` del adapter de #25 y sin filtro, `numberMatched` por término fue 3.996 (Colmenar), 19.557 (Aranjuez), 3.957 (Chinchón), 1.131 (Belmonte), 823 (Villaconejos), 2.938 (Villarejo) y 1.331 (Valdelaguna): casi todo asfaltado. La primera página de Valdelaguna traía 98 caminos sin asfaltar de los 552 reales.
- **El servidor filtra y pagina.** `filter=surfacecategory='unpaved'` (CQL por defecto) devuelve solo los sin asfaltar; `offset` y `limit` paginan; `limit=1000` se acepta. `numberMatched` con el filtro es coherente con la suma de las páginas.
- **Pasada completa** (límites del IGN + todas las páginas, recorte a cada término): tramos de `roadlink` sin asfaltar devueltos por el bbox → piezas dentro del término → de ellas ficticias → longitud total de las piezas:

| INE | Municipio | `numberMatched` | Piezas en el término | `fictitious="true"` | Longitud (m) |
| --- | --- | --- | --- | --- | --- |
| 28043 | Colmenar de Oreja | 1.774 | 893 | 893 | 384.707 |
| 28013 | Aranjuez | 5.522 | 1.486 | 1.486 | 542.153 |
| 28052 | Chinchón | 1.492 | 786 | 786 | 343.524 |
| 28019 | Belmonte de Tajo | 523 | 231 | 231 | 86.197 |
| 28170 | Villaconejos | 370 | 261 | 256 | 107.234 |
| 28180 | Villarejo de Salvanés | 1.446 | 725 | 725 | 354.040 |
| 28157 | Valdelaguna | 552 | 300 | 300 | 131.617 |

  Las cifras salen de ejecutar el propio adapter y `ShapelyLineClipper` sobre las respuestas reales, no de un recuento aparte (lección #36). La diferencia entre `numberMatched` y las piezas son tramos de vecinos que tocan el bbox pero no el término.
- **Casi todo el camino sin asfaltar del ámbito es `fictitious="true"`**: solo 5 tramos `false` en todo Villaconejos y ninguno en los otros seis municipios. El indicador se conserva en el fichero; qué significa para el visor es decisión de publicación.
- **Tramos que cruzan términos**: 151 tramos aparecen en dos o más capas. Casos fijados en los tests: `280430189746` (Colmenar 239,19 m + Chinchón 272,14 m = 511,32 m), multi-parte `281700231594` (Chinchón 3 partes, Villaconejos 2; 111,45 + 110,34 = 221,79 m) y uno en tres términos (`281570201255`).
- **Peso**: la pasada completa son ~60 MB de JSON (≈30 peticiones). Los fixtures de `tests/fixtures/road_network/roadlink_unpaved_recorte_municipio_<ine>.json` son **recortes** de la respuesta real (10-12 tramos por municipio: tramos que cruzan límite, ficticios, no ficticios y vecinos que no tocan el término; geometría y propiedades sin tocar; `numberMatched`/`numberReturned` ajustados). Cómo se obtuvieron está en el docstring de `tests/road_layer_fixtures.py`.

### Licencia y atribución

CC BY 4.0, confirmada en la historia #24 (sección anterior). El fichero derivado interno (`data/derived/camino_actual/`) lleva la atribución «Obra derivada de red de transporte IGN CC-BY 4.0 ign.es», texto fijado por el criterio CA4 de #27. El fichero derivado lleva además el aviso «cartografía informativa».

**Unificada al publicar (historia #84, ADR 0036)**: lo publicado en `site/datos/camino_actual/` lleva la atribución de `NOTICE`, «Obra derivada de IGR-RT 2026 CC-BY 4.0 Instituto Geográfico Nacional» (ADR 0035: lo que ve el público es `NOTICE`). El fichero derivado interno no cambia.

### Publicación en `site/datos/` (historia #84)

Ejecución real del 2026-11-26: `vias-pecuarias-municipios` y `camino-actual-municipios` con red, y después `publicar-capas --municipio 28043`. Recuentos iguales al oráculo (19 vías pecuarias, #36/#83; 893 tramos, #27). Desde #84 las procedencias del formato común llevan `redistribucion`; los ficheros derivados anteriores se leen como de uso interno y hay que regenerarlos (`--sin-red` basta).

| Fichero | Features | Bytes |
| --- | ---: | ---: |
| `site/datos/vias_pecuarias/28043.geojson` | 19 | 82 800 |
| `site/datos/vias_pecuarias/28043.geojson.procedencia.json` | — | 1 028 |
| `site/datos/camino_actual/28043.geojson` | 893 | 1 007 584 |
| `site/datos/camino_actual/28043.geojson.procedencia.json` | — | 1 244 |
| `site/datos/indice.json` | 1 municipio | 215 |
| `site/datos/indice.json.procedencia.json` | — | 205 |

Ningún fichero supera el umbral de simplificación (3 000 000 bytes). Belmonte de Tajo (28019) no tiene piezas de vías pecuarias, y su capa vacía no se publica (resuelto en #86, ADR 0036). El ámbito completo se publicó en #86: 13 capas, ninguna sobre el umbral.

### Candidatos a corte — fichero interno (historia #128)

`candidatos-corte` escribe `data/derived/candidatos/interno/<ine>.geojson` (EPSG:25830, fuera de git). **Deriva de Catastro** (parcelas del WFS de #37, licencia INSPIRE) y de las capas base de #94: es de **uso interno y no redistribuible**; la procedencia de cada señal (`redistribucion: solo_uso_interno`) viaja en el propio fichero. No lleva datos de titularidad, referencias catastrales ni geometría de parcela. Publicar candidatos es #103 y exigirá su propia redacción. Sin fuente nueva ni proveedor nuevo.

Verificación con datos reales de Colmenar de Oreja (CA12, `integration` + `fuera_de_ci`), **en verde** en local el 2026-11-27, con `data/` generada por `catastro-caminos` (41 min), `camino-actual-municipios` y `discrepancias --municipio 28043`. El fichero se genera y el lector lo reconstruye, pero el resultado aún no sirve:

- **0 candidatos**, sobre 17 registros base (discrepancias `SOLAPE` o `AUSENTE_EN_FUENTE` frente a la red del IGN).
- Señal `parcela_no_camino` en **`sin_datos`**: 59 teselas no están en la caché. `candidatos-corte` corta las teselas con otra rejilla, de origen fraccionario, que la de `catastro-caminos` (bbox redondeado del término).
- En `discrepancias` falta además la fuente `catastro_vt`, porque `catastro-caminos` no escribe `data/derived/catastro_caminos/<ine>.geojson`.

Las dos integraciones pendientes están en la #160.

### Integración de `catastro-caminos` con `discrepancias` y `candidatos-corte` (historia #160)

- `catastro-caminos` escribe ahora `data/derived/catastro_caminos/<ine>.geojson` (formato común de #32, `fuente: catastro_vt`, EPSG:25830, `redistribucion: solo_uso_interno`; un feature por camino con id `VT-0001…`, sin referencias catastrales; atómico). **Nunca se publica** (INSPIRE). Sin fuente nueva ni proveedor nuevo.
- La rejilla de teselas de un municipio es única: `municipality_tiles(bbox del límite del IGN, 900 m)`, con el bbox redondeado hacia fuera a metro entero (`domain/geometry.py`). Para Colmenar reproduce el bbox de #37 (`449341,4431623,470702,4442906`; origen `(449341, 4431623)`). Sin `--bbox`, `catastro-caminos` lo toma del límite del IGN; con `--bbox` se respeta y se imprime la rejilla usada.
- **CA8 pendiente de pasar en local** (`PASO_COMUN_DATOS_LOCALES=1 uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_160.py`; usa `data/` del fundador, no el CI). La caché de 107 MB de #128 se descargó con el mismo bbox de #37, así que sus teselas deberían encajar con la rejilla nueva; si alguna no encaja, anótalo en la PR y no se redescarga en el CI. Recuento de Colmenar (`28043`), CA8 pasado en local el 2026-11-27 con la caché de 107 MB, todo `--sin-red`, en 11 min:
  - `discrepancias`: 416 registros (`SOLAPE` 343, `AUSENTE_EN_FUENTE` 70, `DESPLAZAMIENTO` 3). Siguen ausentes `mtn50_historico` y `planimetria_historica`.
  - `candidatos-corte`: **40 candidatos**. La señal `parcela_no_camino` tiene datos en todas las teselas (ninguna `sin_datos`).
  - Los 40 tienen la misma confianza, 0,415, porque solo hay una señal. Longitud: mínimo 50 m, mediana 153 m, máximo 1.259 m, 10,5 km en total.

### Red asfaltada del IGN como contraparte (historia #183)

ADR 0050. Misma fuente (`roadlink`, CC BY 4.0, #24) y mismo endpoint que #27; solo cambia el filtro: `filter=surfacecategory='paved'`. `camino-actual-municipios` escribe además `data/derived/camino_asfaltado/<ine>.geojson` (formato común, `fuente: ign_red_transporte`, `superficie: paved`), que **no se publica**: solo lo lee `discrepancias` como contraparte, nunca como sujeto. Estado: `confirmado`.

Consulta real del **2026-11-27** con red (caché nueva en `data/raw`, límites del IGN, bbox del término con margen 2 m, EPSG:25830, `limit=500` y `offset`). Las cifras salen de pasar las respuestas íntegras por `RoadNetworkAdapter.query_roads(..., "paved")` y `ShapelyLineClipper` (lección #36):

| INE | Municipio | `numberMatched` `paved` | `unpaved` (#27) + `paved` = sin filtro (#27) | Piezas en el término | `fictitious="true"` | Longitud (m) |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| 28043 | Colmenar de Oreja | 2.222 | 1.774 + 2.222 = 3.996 ✔ | 1.184 | 1.077 | 166.382 |
| 28013 | Aranjuez | 14.035 | 5.522 + 14.035 = 19.557 ✔ | 2.628 | 2.190 | 286.985 |
| 28052 | Chinchón | 2.465 | 1.492 + 2.465 = 3.957 ✔ | 766 | 698 | 100.377 |
| 28019 | Belmonte de Tajo | 608 | 523 + 608 = 1.131 ✔ | 308 | 279 | 27.178 |
| 28170 | Villaconejos | 453 | 370 + 453 = 823 ✔ | 401 | 390 | 34.500 |
| 28180 | Villarejo de Salvanés | 1.492 | 1.446 + 1.492 = 2.938 ✔ | 855 | 745 | 122.875 |
| 28157 | Valdelaguna | 779 | 552 + 779 = 1.331 ✔ | 301 | 280 | 40.719 |

- **No hay un tercer valor de `surfacecategory`** en ninguno de los 7 términos: `unpaved + paved` da el `numberMatched` sin filtro de #27.
- A diferencia de los caminos, en la red asfaltada sí hay tramos `fictitious="false"` (107 de 1.184 piezas en Colmenar).
- La misma pasada regeneró `camino_actual`: 893 tramos en Colmenar, y `publicar-capas --municipio 28043 --capa camino_actual` da un fichero idéntico al publicado salvo la `fecha_descarga` (caché nueva: 2026-11-27 en vez de 2026-11-26). `site/datos/camino_actual/` no cambia en esta historia (CA5).
- **Fixtures**: `tests/fixtures/road_network/roadlink_paved_recorte_municipio_<ine>.json` son **recortes** de esa respuesta: 8 tramos reales por municipio, sin tocar geometría ni propiedades (2 que cruzan el límite, 2 de vecinos que no lo tocan, 2 no ficticios y el resto dentro), elegidos por orden de `id_tramo` con un script de Bloque 0 que pasa la respuesta por el adapter y el recorte; `numberMatched`/`numberReturned` ajustados a 8. Las fixtures de `tests/fixtures/asfaltado/` son **sintéticas** (ver su LEEME.md).

#### Indicios antes y después, sin Catastro (Bloque 0, 2026-11-27)

`discrepancias --ambito` y `publicar-discrepancias --ambito` sobre las capas reales recién regeneradas, sin `catastro_caminos` (Catastro ausente). «Antes» usa las mismas capas con `camino_asfaltado` vacío; reproduce **exactamente** los ids publicados hoy en `site/datos/discrepancias/` (que no tienen registros con Catastro).

| INE | Municipio | Publicados antes | Publicados después | Ids que siguen | Antes → después por tipo |
| --- | --- | ---: | ---: | ---: | --- |
| 28043 | Colmenar de Oreja | 19 | 19 | 10 | `AUSENTE` 1 → 1, `DESPLAZAMIENTO` 2 → 2, `SOLAPE` 16 → 16 |
| 28013 | Aranjuez | 27 | 27 | 14 | `AUSENTE` 5 → 3, `DESPLAZAMIENTO` 4 → 4, `SOLAPE` 18 → 20 |
| 28052 | Chinchón | 19 | 17 | 11 | `AUSENTE` 4 → 3, `SOLAPE` 15 → 14 |
| 28019 | Belmonte de Tajo | 0 | 0 | — | — |
| 28170 | Villaconejos | 4 | 2 | 2 | `AUSENTE` 2 → 1, `SOLAPE` 2 → 1 |
| 28180 | Villarejo de Salvanés | 5 | 5 | 2 | `DESPLAZAMIENTO` 1 → 1, `SOLAPE` 4 → 4 |
| 28157 | Valdelaguna | 0 | 0 | — | — |

Un `SOLAPE` reducido a su parte sin contraparte cambia de zona y por tanto de id: en Colmenar los 19 siguen siendo 19, pero 9 son `SOLAPE` nuevos más cortos (como mucho un 8,7 % de su zona a ≤ 15 m de asfalto) que sustituyen a 9 anteriores.

**Los 3 indicios de Colmenar con ≥ 57 % de su zona a ≤ 15 m de un tramo `paved`** (medido con `shapely` sobre `site/datos/discrepancias/28043.geojson` de `main`, zonas reproyectadas a EPSG:25830; para un polígono, su contorno):

| `public_id` | Tipo | Sobre asfalto | Después |
| --- | --- | ---: | --- |
| `228d09f82d066f2e` | `SOLAPE` vía → IGN | 82,2 % | deja de publicarse (reducido) |
| `415956c18feed794` | `DESPLAZAMIENTO` IGN (sin asfaltar) → vía | 64,5 % | **se mantiene a propósito** |
| `b1f47704c7f34945` | `SOLAPE` vía → IGN | 57,0 % | deja de publicarse (reducido) |

`415956c18feed794` se mantiene **a propósito** (decisión del fundador en #183, «opción 1», que reescribe CA8): su sujeto es un camino **sin asfaltar** (`280430215621`) que corre en paralelo a una carretera, a 13–25 m de ella y a 24–40 m de la vía, y no va bajo asfalto; la vía, en ese tramo, tampoco (1,9 % cubierta a ≤ 11,18 m). La red asfaltada no entra en esa comparación (su contraparte es la vía), y no se añade ninguna regla para suprimirlo (ADR 0050). Ningún indicio publicado tiene como sujeto un tramo asfaltado. Los otros tres que el arquitecto midió entre el 25 % y el 36 % (`58c697f68088debf`, `c6a7f6f2a943c5d9`, `a2d854c24b69ae92`) también se reducen.

#### Paso local con Catastro (CA9 y CA13, hecho el 2026-11-27)

Ejecutado en local el 2026-11-27 (paso 11 del diseño; antes `pendiente-local`): `catastro-caminos --sin-red`, `camino-actual-municipios` (con red), `discrepancias --ambito`, `publicar-discrepancias --ambito`, `candidatos-corte --municipio 28043 --sin-red` y `revision-candidatos --municipio 28043`. `vias-pecuarias-municipios --sin-red` falla porque la respuesta de IDEM no está en la caché cruda; se usaron las capas derivadas de vías pecuarias ya existentes, las mismas que produjeron los indicios publicados antes. La capa `camino_actual` regenerada es idéntica a la anterior en los 7 municipios (mismos ids); lo nuevo es `camino_asfaltado`. Como su `fecha_descarga` pasa al 2026-11-27, se republicó también con `publicar-capas --ambito` (mismos tramos, solo cambia la fecha), para que coincida con la de los indicios. Las vías pecuarias siguen con el 2026-11-26 y Catastro con el 2026-11-27: las fechas de las fuentes de un indicio pueden diferir, y cada una coincide con su capa de origen.

**Colmenar sube de 19 a 32 por Catastro, no por esta historia.** Los 19 indicios publicados antes se generaron sin la capa interna de Catastro. Con ella, se publican por primera vez indicios con Catastro como **contraparte** (ADR 0041 y 0044: sin geometría ni referencias de Catastro, con su atribución y aviso de no fehaciencia), y se omiten 348 con Catastro en el lado A. Para aislar el efecto de #183 se repitió Colmenar **sin** Catastro: siguen siendo 19 indicios, pero 9 ids cambian. Son `228d09f82d066f2e` y `b1f47704c7f34945` (CA8) y otros 7 `SOLAPE` cuya zona se reduce a la parte sin contraparte asfaltada, lo que cambia el id público. `415956c18feed794` se mantiene.

**Candidatos de Colmenar.** Siguen siendo los mismos 40, con la misma geometría, pero en 36 cambia la evidencia `longitud_base_m` (por ejemplo, 1174,706 → 1161,1 m): la discrepancia base se reduce por el tramo asfaltado, que ahora es solo contraparte. Su huella cambia y **36 de las 40 aprobaciones caducaron** (medido el 2026-11-27: 4 vigentes, 36 caducadas, 0 huérfanas). El fundador las volvió a aprobar con la huella nueva en la PR #300 (2026-11-28, fusionada por él; ADR 0047), así que la tabla recoge el estado tras #300: 40 vigentes, 0 caducadas, 0 huérfanas. Siguen siendo aprobaciones provisionales de prueba (#181). `site/datos/candidatos/` no se republica en esta PR (hoy no hay ninguno publicado).

| INE | Municipio | Indicios publicados antes | Después |
| --- | --- | ---: | ---: |
| 28043 | Colmenar de Oreja | 19 | 32 |
| 28013 | Aranjuez | 27 | 27 |
| 28052 | Chinchón | 19 | 17 |
| 28019 | Belmonte de Tajo | 0 | 0 |
| 28170 | Villaconejos | 4 | 2 |
| 28180 | Villarejo de Salvanés | 5 | 5 |
| 28157 | Valdelaguna | 0 | 0 |

| Medida | Antes | Después |
| --- | ---: | ---: |
| candidatos de 28043 | 40 | 40 |
| aprobaciones vigentes | 40 | 40 |
| aprobaciones caducadas | 0 | 0 |
| revisiones huérfanas | 0 | 0 |

---

## Sitios de interés — fuentes candidatas (historia #214)

Verificado el 2026-11-27 para valorar si un tramo da acceso a una fuente, una ermita, un mirador, un yacimiento o un núcleo. Solo verificación de fuentes: no hay adapter ni datos en `data/` ni la prioridad de los tramos (historia posterior, #202). Ámbito de referencia: Colmenar de Oreja (INE 28043). Los recuentos de NGBE se hicieron con la caja `40.02,-3.47,40.13,-3.27` (WGS84) filtrada por el polígono municipal del IGN (`tests/fixtures/caminos/ign_au_ambito_7_municipios.xml`, EPSG:4258). Son topónimos y registros de inventario, no prueba de que el sitio exista ni de su acceso.

| Fuente | Formato y vía de acceso | Cobertura en Colmenar | Frecuencia | Licencia (cita) | Estado | Conclusión | Tipos de sitio |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Nomenclátor Geográfico Básico (NGBE), IGN/CNIG | API de entidades `https://api-features.ign.es/collections/namedplace/items` (GeoJSON, leído el 2026-11-27); descarga en el [Centro de Descargas del CNIG](https://centrodedescargas.cnig.es/CentroDescargas/buscadorCatalogo.do?codFamilia=NGBES) (no descargada en esta pasada). Ficha primaria: [datos.gob.es](https://datos.gob.es/es/catalogo/e0dat0002-nomenclator-geografico-basico-de-espana1) | 230 topónimos en la caja; **99 dentro del término**: 30 parajes, 26 caminos y vías pecuarias, 12 edificaciones, 11 cursos de agua, 3 entidades singulares, 1 núcleo de población (Colmenar de Oreja), 2 fuentes («Fuente de la Salceda», «Fuente de Arriba»), 2 ermitas («Ermita de San Isidro», «Ermita del Cristo»), 0 miradores, 0 yacimientos. 91 de los 99 vienen de la BTN25 (campo `fuente`) | Continua (tabla de productos de [scne.es](http://www.scne.es/tablaProductos.php), leída por resumen) | Ficha datos.gob.es: licencia «CC BY 4.0» (URI `http://publications.europa.eu/resource/authority/licence/CC_BY_4_0`). Condiciones del IGN (`https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`, leídas el 2026-11-27): el uso de los productos «definidos en el ámbito de la Orden FOM/2807/2015» «conlleva la aceptación por el usuario de una licencia CC - BY 4.0». **Ampliada y `confirmado` el 2026-12-05 (#586)**: el propio metadato del NGBE, el WFS y la ficha del CNIG citan la licencia; texto literal, recuentos de los 7 municipios y distancias a las vías pecuarias en la sección «NGBE en los 7 municipios del piloto (historia #586)» | `verificado` (API) | **Publicar**, con la atribución literal «NGBE Continua CC-BY 4.0 ign.es» (fila de la tabla de scne.es leída en bruto el 2026-12-05, #586; productor: Instituto Geográfico Nacional). **Usar primero** | Fuente, ermita, núcleo, paraje |
| Bienes de Interés Cultural / Patrimonio de la Comunidad de Madrid | CSV en datos.comunidad.madrid: [inmuebles BIC](https://datos.comunidad.madrid/dataset/dde86e1d-a06b-4f65-8668-920a566fa264/resource/1804d79a-8643-4f06-8c20-7a0e40641be0/download/inmuebles_bic.csv), [inmuebles BIP](https://datos.comunidad.madrid/dataset/dde86e1d-a06b-4f65-8668-920a566fa264/resource/a20388c0-645d-48fe-81f5-847bcb07ecdf/download/inmuebles_bip.csv) (descargados el 2026-11-27). Ficha primaria: [datos.gob.es](https://datos.gob.es/es/catalogo/a13002908-patrimonio-cultural-protegido-en-la-comunidad-de-madrid). Columnas: denominación, autor, situación, incoación, declaración, número de registro, naturaleza, categoría, municipio. **Sin coordenadas** | 3 inmuebles BIC (iglesia parroquial Santa María la Mayor; «Ciudad de Colmenar de Oreja», conjunto histórico; zona arqueológica del término) y 1 BIP (Museo Ulpiano Checa) | Fecha de última actualización de la ficha: 4/11/2026. Frecuencia no consta | Ficha datos.gob.es: «https://creativecommons.org/licenses/by/4.0/legalcode.es». Ficha de datos.comunidad.madrid no leída en esta pasada | `verificado` | **Publicar** es posible con atribución «Comunidad de Madrid, CC BY 4.0» (`asumido`, forma exacta no leída). **Descartar** como fuente de acceso: pocos registros en el término y sin posición | Núcleo (conjunto histórico) y yacimiento (zona arqueológica), casi nada de fuente, ermita o mirador |
| Base Topográfica Nacional (BTN25), IGN | Ficha primaria: [datos.gob.es, «Base Topográfica Nacional»](https://datos.gob.es/ca/catalogo/datos-gob-es-es-catalogo-edit-e00125901-spaignbtnserie) (frecuencia «Mensual», formato SHP en la serie CNIG `codSerie=02101`, WMS `https://www.ign.es/wms-inspire/ign-base`). Especificación leída: [ESPBTN25.pdf](https://www.ign.es/web/resources/docs/IGNCnig/BTN/ESPBTN25.pdf), versión **1.0 de 2009**, que dice que desde septiembre de 2021 la sustituye ESPBTN_MOD21 (desactualizada); catálogo de fenómenos v1 de 2017-08-03 leído en ese mismo PDF | **No contada en Colmenar de Oreja**: el SHP no se descargó en esta pasada. Proxy: los 217 de 230 topónimos del NGBE de la caja que vienen de la BTN25 (91 de 99 dentro del término). El catálogo define ERMITA (edificio religioso), surgencia con tipo FUENTE y yacimiento arqueológico | Mensual (ficha datos.gob.es) | Condiciones del IGN (mismo documento que en NGBE): atribución de ejemplo en la propia tabla «BTN25 2014 - 2015 CC - BY 4.0 ign.es». En la parte leída de la tabla de scne.es (resumen de `WebFetch`, lectura parcial) no aparece la fila BTN25; sí «BTN Continua CC-BY 4.0» | `bloqueado` (SHP no descargado; la tabla de productos no confirma la BTN25) | **Interno** hasta confirmar la fila y la atribución. No hace falta para el primer uso, porque el NGBE ya trae esa geometría con nombre | Fuente, ermita, yacimiento (catálogo), núcleo |
| OpenStreetMap | Overpass API: `https://overpass-api.de/api/interpreter` (canal principal) y el espejo `https://overpass.kumi.systems/api/interpreter`; JSON. Consultas de recuento por área (`admin_level=8` y `name` del municipio) y por etiqueta (historia #589, 2026-12-05). Canales y motivos en «OpenStreetMap: barreras y accesos (historia #589)» | **Recuento completo: 7 de 7 municipios**, con distancias medidas en local (pasada del 2026-12-05). Primera pasada desde Actions: `overpass-api.de` responde a las consultas de recuento por área con cifras en Colmenar de Oreja, Aranjuez, Villaconejos, Villarejo de Salvanés, Valdelaguna y Belmonte de Tajo; `502` «at capacity» en Chinchón; el espejo devuelve 200 con una página de error de su base de datos, que no es un recuento. Chinchón y las distancias se completaron en la pasada local. Edición de 2026-11-27 (historia #214): `overpass-api.de` dio `502`, y el espejo, agotamientos de tiempo | Edición continua | Licencia ODbL, «compartir igual». Cita de la página oficial, leída el 2026-12-05 (https://www.openstreetmap.org/copyright): «OpenStreetMap is open data, licensed under the Open Data Commons Open Database License (ODbL) by the OpenStreetMap Foundation (OSMF)». Cita de la respuesta de Overpass, leída el 2026-12-05: «The data is made available under ODbL» | `verificado` (pasada local del 2026-12-05; antes `bloqueado`) | **Interno**, como señal (ya así en el resumen de la historia 0021 y en ADR 0035). Nada de OSM va a `site/` ni al kit. Señal propuesta en #622 | Fuente (`natural=spring`, `amenity=drinking_water`), mirador (`tourism=viewpoint`), ermita y yacimiento (`historic=*`), núcleo (`place=*`); en la verificación de #589, barreras y accesos (`barrier=gate|fence`, `access=private|no`) |

**Canales consultados sin lectura completa.** El PDF de la BTN25 pesa 15 MB: `WebFetch` no lo leyó y se extrajo con un lector propio (zlib) del mismo PDF; la especificación leída es la v1.0 de 2009. Las tablas de scne.es se leyeron por resumen de `WebFetch`, no literalmente: antes de citar la atribución del NGBE o de la BTN25 hay que copiarla del texto de la tabla. Ninguna fila de esta sección se apoya en un resultado de búsqueda sin abrir el documento primario.

### Recomendación

- **Usar primero el NGBE.** Es la única fuente de las cuatro que hoy es `verificada`, con licencia CC BY 4.0 leída y cobertura contada dentro del término (2 fuentes, 2 ermitas y el núcleo). Permite **Publicar** con atribución. Limitación: es un topónimo. Una «Fuente de la Salceda» en el registro no demuestra que el manantial exista ni que dé acceso; eso lo tendría que confirmar una comprobación posterior sobre ortofoto o en el terreno. El NGBE no trae **miradores** ni **yacimientos** en el término.
- **Descartar primero el BIC/Patrimonio para este fin.** Aporta 4 registros en Colmenar y sin coordenadas: sirve como contexto de un bien protegido, no como sitio de acceso.
- **Mantener OSM como `Interno` y reintentarlo.** Es la única fuente con miradores y yacimientos etiquetados de forma abierta, pero no hay recuento. Mientras Overpass esté saturado, no hay que construir nada que dependa de ella, y el uso automatizado desde CI sigue siendo un riesgo de bloqueo.
- **BTN25 en espera.** Sus datos ya están en el NGBE. Solo hace falta si se necesita la geometría de los puntos, y entonces hay que confirmar la fila y la atribución de la tabla de productos.

Tipos de sitio que queda sin cubrir con fuentes `verificadas`: **mirador** y **yacimiento** en el término (el NGBE no los trae y el BIC solo tiene una zona arqueológica sin posición).

### OpenStreetMap: barreras y accesos (historia #589)

Verificación de fuente para decidir si OSM sirve de señal **interna** de corte físico (`barrier=gate|fence`, `access=private|no`). Nada de OSM entra en `site/`, en el kit ni en una capa publicada (ADR 0035). Fecha de las consultas: 2026-12-05. Un municipio se consulta por el área de su relación administrativa `admin_level=8` y su `name` (no por `ref:INE`, que no está en OSM); cada consulta pide solo recuentos por etiqueta.

**Canales** (uno a la vez, con pausa entre ellas y `User-Agent` genérico):

- `overpass-api.de`: recuento por área en los 7 municipios. Respondió 200 con cifras en 6 (Belmonte de Tajo tras un reintento). `502` «at capacity» en Chinchón, en tres intentos, con reintento tras pausa.
- `overpass-api.de`, sonda inicial sobre una caja pequeña en el sur del término: primero `502`; tras 60 s, 200 con cero elementos. Un cero de caja no se da por recuento: se contrasta con las cifras del término de Colmenar de Oreja de la misma pasada (1.504 `highway` y 36 `barrier=gate`), que muestran que la base tiene datos en la zona.
- `overpass.kumi.systems`: 200 con el cuerpo HTML «runtime error: open64: 2 No such file or directory /opt/osm/db//osm3s_osm_base». Es un error de la base del servidor, no un recuento: se descarta por el contenido, no por el código HTTP. Se obtuvo en la sonda y en Chinchón.
- Extracto Geofabrik de Madrid (`https://download.geofabrik.de/europe/spain/comunidad-de-madrid-latest.osm.pbf`): **no conecta** desde el runner (`curl` código 7). No se leyó. El proyecto no tiene lector de PBF.
- Captcha, registro, token o persona delante: **no se encontró ninguno**. No hubo nada que sortear.

**Licencia.** Página oficial leída el 2026-12-05 (https://www.openstreetmap.org/copyright): «OpenStreetMap is open data, licensed under the Open Data Commons Open Database License (ODbL) by the OpenStreetMap Foundation (OSMF)»; y «as long as you credit OpenStreetMap and its contributors». Atribución: «© OpenStreetMap contributors, ODbL 1.0».

**Recuento por municipio.** Cifras de `out count` sobre el área del término (`total` = nodos + vías + relaciones; una vía de barrera cuenta una). Las columnas de distancia se calcularon en local el 2026-12-05 (ver «Pasada local» debajo): cuentan elementos **distintos** con alguna de las cuatro etiquetas (un elemento con `barrier=gate` y `access=private` cuenta una vez), a la franja de la vía pecuaria / a un camino del IGN. En la primera pasada desde Actions decían `pendiente-local`, porque el runner no tiene `data/derived/`. `highway` es el contraste de que la base cubre el término.

| INE | Municipio | `highway` (contraste) | `barrier=gate` | `barrier=fence` | `access=private` | `access=no` | ≤ 10 m de vía pecuaria / de camino IGN | ≤ 25 m de vía pecuaria / de camino IGN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 28043 | Colmenar de Oreja | 1.504 | 36 | 28 | 65 | 15 | 30 / 69 | 36 / 103 |
| 28013 | Aranjuez | 5.873 | 69 | 162 | 696 | 43 | 58 / 335 | 84 / 674 |
| 28052 | Chinchón | 1.297 | 11 | 32 | 12 | 8 | 7 / 43 | 7 / 50 |
| 28019 | Belmonte de Tajo | 328 | 2 | 4 | 0 | 0 | sin vías / 4 | sin vías / 5 |
| 28170 | Villaconejos | 392 | 5 | 10 | 4 | 2 | 1 / 17 | 2 / 18 |
| 28180 | Villarejo de Salvanés | 895 | 12 | 4 | 3 | 1 | 3 / 16 | 4 / 19 |
| 28157 | Valdelaguna | 380 | 1 | 10 | 3 | 0 | 0 / 4 | 0 / 7 |

- **Chinchón (28052)**: en la primera pasada, sin recuento: `overpass-api.de` devolvió `502` en todos los intentos y el espejo, un error de base. Recontado en la pasada local; sus cifras salen de los elementos descargados (`highway`, de un `out count` aparte).
- **Motivo del antiguo `pendiente-local`**: el runner de Actions no tiene `data/derived/`. Las distancias se pasaron en local, con las capas de #36 y la red del IGN.

**Pasada local (2026-12-05, Claude Code en el portátil del fundador, a petición suya).** Una consulta por municipio a `overpass-api.de` (área `admin_level=8` y `name`, como arriba), una a la vez, con pausa y `User-Agent` genérico: `(nwr(area.a)["barrier"~"^(gate|fence)$"];nwr(area.a)["access"~"^(private|no)$"];);out tags geom;`. Hubo `502` en Aranjuez, Villaconejos y Villarejo de Salvanés al primer intento y respuesta válida al reintento; el espejo `overpass.private.coffee` devolvió un cuerpo que no era JSON y se descartó. Marcas de tiempo de la base (`timestamp_osm_base`) entre 2026-12-05T20:41:30Z y 20:49:35Z. Las respuestas completas quedan en la caché interna `data/raw/osm_barreras/<ine>.json` (fuera de git; ODbL, no se redistribuyen). Los recuentos por etiqueta de los seis municipios de la primera pasada salen **idénticos**.

Método de distancia: geometría del elemento (nodo o vía, `out geom`) transformada de EPSG:4326 a EPSG:25830 con pyproj; distancia mínima a la **franja** (polígono) de las piezas de `data/derived/vias_pecuarias/<ine>.geojson` —dentro de la franja cuenta 0, no al eje: el eje no existe como capa— y a las líneas de `camino_actual` ∪ `camino_asfaltado` (ADR 0050). Umbrales 10 y 25 m, no validados. Sin vías pecuarias en el término (Belmonte de Tajo), la columna dice «sin vías», nunca 0.

Detalle por etiqueta (elementos a ≤ 10 m / ≤ 25 m de la franja de una vía pecuaria):

| Municipio | `barrier=gate` | `barrier=fence` | `access=private` | `access=no` |
| --- | --- | --- | --- | --- |
| Colmenar de Oreja | 8 / 10 | 9 / 11 | 14 / 17 | 5 / 5 |
| Aranjuez | 15 / 17 | 14 / 19 | 23 / 41 | 13 / 14 |
| Chinchón | 3 / 3 | 1 / 1 | 2 / 2 | 4 / 4 |
| Belmonte de Tajo | sin vías | sin vías | sin vías | sin vías |
| Villaconejos | 0 / 0 | 0 / 0 | 1 / 2 | 0 / 0 |
| Villarejo de Salvanés | 1 / 2 | 1 / 1 | 1 / 1 | 0 / 0 |
| Valdelaguna | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

Lectura: en el piloto hay 99 elementos a ≤ 10 m de la franja de una vía pecuaria, 88 de ellos en Aranjuez y Colmenar de Oreja; en el resto de municipios son pocos. La mayoría de los `access=private` de Aranjuez (696) están junto a la red del IGN y son viales privados o accesos a parcelas y urbanizaciones: como señal de corte darían mucho ruido sin filtrar. Una barrera cartografiada no prueba un corte ni su fecha; es una señal interna a contrastar (#622).

**Descarga local por término (historia #643, ADR 0121).** Comando `osm-barreras-municipios`, solo local (con `CI` o `GITHUB_ACTIONS` definidas se niega a pedir red). Por municipio, cuatro peticiones GET a `https://overpass-api.de/api/interpreter` (`gate`, `fence`, `access_private`, `access_no`), una por tipo, con `User-Agent: paso-comun/0.1`, al menos 10 s entre peticiones y, ante `429`/`502`/`503`/`504`, error de red o una respuesta que no valida por su contenido, tres intentos con 60 s de pausa. Consulta: `[out:json][timeout:120][bbox:S,W,N,E];(node[<filtro>];way[<filtro>];);out skel geom;`, con la caja del límite del IGN ampliada 100 m, pasada a EPSG:4326 y redondeada hacia fuera a 5 decimales. Con `out skel geom` **no se descarga ninguna etiqueta**: el tipo lo da la consulta; una respuesta con `tags`, con `remark`, sin `osm3s.timestamp_osm_base` o con geometrías incompletas no se cachea. Caché cruda inmutable en `data/raw/osm/` (sidecar con URL canónica, fecha de descarga y sha256; fuera de git). Para una edición nueva, borrar a mano sus entradas. Un tipo que falla es un `FALLO`, nunca un cero.

**Verificación del canal (2026-12-06, Valdelaguna, 28157, comando real).** Primera pasada: `fence`, `access_private` y `access_no` respondieron 200 y validaron; `gate` dio `502` «at capacity» en los tres intentos (con pausas de 60 s) y el comando salió con 1 con `FALLO 28157: gate: HTTP 502 tras 3 intentos`, dejando en caché los tres tipos que validaron. Segunda pasada, minutos después: `gate` respondió y salió `28157 Valdelaguna: gate=3 fence=17 access_private=3 access_no=5 (base OSM 2026-12-06T18:20:51Z)`. Los recuentos son de la caja del término ampliada 100 m (incluyen barreras fuera del término), por eso no coinciden con la tabla por área de arriba. Las vías llegan con `nodes` y `bounds` además de `geometry`, y ningún elemento lleva `tags`. Fixture: `tests/fixtures/osm/respuesta_real_fence_valdelaguna.json` (3 vías de la respuesta real). Pasada de los 7 municipios: `pendiente-local` (la lanza el fundador).

**Licencia y obligaciones.** ODbL 1.0: atribución «© OpenStreetMap contributors, ODbL 1.0» en cualquier uso y «compartir igual» para una base derivada que se publicara. Uso **Interno** como señal de revisión: nada de OSM va a `site/`, al kit, a QField ni a una capa publicada.

**Muestra para el test.** `tests/fixtures/osm_barreras/barreras_colmenar_gate.json`: 10 nodos `barrier=gate` del término de Colmenar de Oreja, con solo `type`, `id`, coordenadas y las claves `barrier`/`access` (sin nombres, operadores ni notas). Procedencia y texto de la consulta en `barreras_colmenar_gate.procedencia.json`.

**Decisión propuesta**: `Interno`. Con los siete recuentos y las distancias, OSM puede usarse como señal interna de corte físico (#622); no se publica ni se mezcla con capas publicadas (ADR 0035).

**Estado**: `verificado` tras la pasada local del 2026-12-05 (antes `bloqueado` por Chinchón sin recuento y las distancias `pendiente-local`). Desde Actions, Overpass sigue siendo un canal poco fiable.

### OpenStreetMap: viales (historia #1028)

Ampliación del canal de «OpenStreetMap: barreras y accesos» (ADR 0121) a los viales `highway=*`, para la señal interna `vial_osm@1` del backoffice (ADR 0171, madre #1019). **Interno**: nada de OSM va a `site/`, al kit, a QField ni a una capa publicada (ADR 0035).

- **Canal.** El mismo: Overpass `https://overpass-api.de/api/interpreter`, GET con `User-Agent` `paso-comun/0.1`, al menos 10 s entre peticiones, 3 intentos con 60 s de pausa ante 429/502/503/504, error de red o respuesta no válida. No se usa `overpass.kumi.systems`. Comando `osm-viales-municipios`, solo local (con `CI` o `GITHUB_ACTIONS` definidas se niega a pedir red).
- **Clases** (una petición por municipio y clase, 9 en total): `motorway`, `trunk`, `primary`, `secondary`, `tertiary` (cada una con su `_link`), `unclassified`, `residential`, `service` y `track`. Fuera, por decisión del fundador (2026-12-25): `path`, `footway`, `bridleway`, `cycleway` y cualquier otro valor.
- **Consulta.** `[out:json][timeout:180][bbox:S,W,N,E];(way["highway"~"^(<clase>|<clase>_link)$"];);out skel geom;` para las 5 primeras clases y `way["highway"="<clase>"]` para las otras 4; la caja es la del límite del IGN ampliada 100 m, la misma que la de barreras. `out skel geom`: ninguna etiqueta de OSM se descarga; la clase la da la consulta. Se valida por contenido antes de cachear (sin `tags`, sin `remark`, con `osm3s.timestamp_osm_base`, solo `way` con >= 2 puntos).
- **Caché.** Cruda e inmutable en `data/raw/osm_viales/` (sidecar con URL canónica, fecha de descarga y sha256), aparte de la de barreras (`data/raw/osm/`), que no se lee ni se toca. Una edición nueva de OSM exige borrar a mano las entradas.
- **Licencia.** ODbL 1.0, «compartir igual»; atribución «© OpenStreetMap contributors, ODbL 1.0». Uso **Interno**, `solo_uso_interno` en la procedencia.
- **Fixtures.** `tests/fixtures/osm_viales/`: una respuesta sintética por clase, sin `tags`.
- **Estado de la pasada: `pendiente-local`.** La descarga real del piloto (7 municipios) y del lote 1 (Ciempozuelos, Titulcia, Morata de Tajuña) la lanza la sesión principal en local, con permiso del fundador, antes de medir en H2 (#1029). Aquí se anotarán los recuentos por clase y la base de OSM de esa pasada. El límite de los tres municipios del lote 1 sale de la caché del IGN (comprobado con `--sin-red`: el límite de Ciempozuelos se resuelve aunque su extensión pasa del borde oeste de `AMBITO_HITO_BBOX_ETRS89`, porque el WFS devuelve la entidad entera).
- **Resultado de la pasada y medición de `vial_osm@1` (historia #1029, 2026-12-25).** La descarga real (piloto y lote 1: 28040, 28091, 28147) quedó completa y sin fallos en `data/raw/osm_viales/`. Se midió con `viales-osm` y un script fuera del repo sobre el caso de uso, en solo lectura sobre esa caché: piloto sobre `site/datos` más la colección revisable (5 municipios con indicios: 222 tramos) y lote 1 sobre `data/derived/revision/datos` (3 municipios: 167 tramos). Con los umbrales iniciales (10 m, 0,5, 50 m; el fundador los validó el 2026-12-26 en 15 m, 0,5 y 30 m, ver #1029): piloto 27 `vial` (27 de confianza alta), 0 `sin_datos`; lote 1 32 `vial` (31 alta), 2 `sin_datos` (`sin_linea`); casi todo `track`, algo de `residential` y `service`. **Tabla de sensibilidad** (tramos `vial` con 50 m; entre paréntesis, de confianza alta): distancia 10 m, fracción 0,5 / 0,7: piloto 27 (27) / 21 (21), lote 1 32 (31) / 25 (24); 15 m: piloto 38 (38) / 30 (30), lote 1 42 (41) / 36 (35); 25 m: piloto 70 (68) / 64 (62), lote 1 50 (49) / 44 (43). Con 30 m en vez de 50: 10 m, piloto 33 / 26, lote 1 42 / 35; 15 m, piloto 49 / 39, lote 1 54 / 48; 25 m, piloto 94 / 86, lote 1 68 / 62. **Los dos casos del fundador (Titulcia y Ciempozuelos) salen `no` con los valores iniciales**: el de Titulcia mide 34 m y va entero (fracción 1,00) por el vial, pero no llega al mínimo de 50 m; el de Ciempozuelos mide 408 m y a 10 m solo hay 100 m (0,25), a 15 m 124 m, a 25 m 170 m (0,42) y no pasa de 0,5 hasta unos 40 m. Un mínimo de 30 m marcaría el de Titulcia; el de Ciempozuelos solo con una distancia que ya mete muchos falsos (a 25 m el piloto pasa de 27 a 70 tramos): ver la recomendación en #1019. El de Ciempozuelos se miró por separado: no se asume que la geometría de OSM esté a menos de 10 m.

---

## NGBE en los 7 municipios del piloto (historia #586)

Verificado el 2026-12-05 con peticiones reales (fixture mínima en `tests/fixtures/nomenclator_ign/`). Solo verificación de fuente: no hay adapter, capa derivada ni nada en `site/`. Amplía la fila del NGBE de la sección «Sitios de interés» (#214); no abre otra. Una entidad del NGBE es un **topónimo**: no prueba que la fuente o el puente existan ni que den acceso a un camino público.

| Campo | Valor |
| --- | --- |
| Servicio de entidades (API Features) | `https://api-features.ign.es/collections/namedplace/items` (GeoJSON; también JSON-LD y HTML). Colección «GN Lugar nombrado», `numberMatched` nacional 1.191.963 el 2026-12-05. Campos consultables: `identidad`, `etiqueta`, `tipo`, `codigo_ngbe`, `tiponombre`, `fuente`, `fecha` y la geometría (puntos, EPSG:4326 en la salida). `bbox` en lon,lat |
| Otros servicios de descarga | WFS INSPIRE `https://www.ign.es/wfs-inspire/ngbe?REQUEST=GetCapabilities&SERVICE=WFS&VERSION=2.0.0` (un tipo, «Lugar nombrado», CRS por defecto EPSG:4258; `GetCapabilities` leído y un `GetFeature` con `count=1` devuelve 200 `gml/3.2.1`), servicio ATOM y WMS `https://www.ign.es/wms-inspire/ngbe` (según el metadato) |
| Descarga | [Centro de Descargas del CNIG](https://centrodedescargas.cnig.es/CentroDescargas/nomenclator-geografico-basico-espana): página leída (200, 142.891 bytes): «Nomenclátor Geográfico Básico de España», «Unidad de descarga: Toda España», formato «Base de datos de Access (.accdb) con CSV y GML»; dos ficheros: MDB «2026», 123,70 MB, y GML «20/10/2025», 58,78 MB. **El botón de descarga no se probó** (ver CA4) |
| Metadato primario | `spaignNGBE` (CSW de la IDEE, leído el 2026-12-05, sellado 2026-05-27): «Base de datos con la relación de topónimos con sus correspondientes coordenadas y resto de atributos procedentes de la depuración de los topónimos previamente extraídos de la BTN» |
| Licencia literal | (1) Metadato `spaignNGBE`, condiciones de uso: «No se aplican condiciones de acceso y uso.» y «NGBE CC-BY 4.0 ign.es» (ancla `https://creativecommons.org/licenses/by/4.0/`); acceso: «Sin limitaciones al acceso público.» (2) WFS, `ows:AccessConstraints`: «CC BY 4.0 ign.es»; `ows:Fees`: «No se aplican condiciones». (3) Ficha del CNIG: «El uso de la información de los productos y servicios de datos geográficos definidos en la Orden FOM/2807/2015, así como sus derivados, conlleva la aceptación por el usuario de las condiciones generales de dicha orden, concretada en una licencia de uso, compatible con CC-BY 4.0», con la fórmula de reconocimiento «NGBE - Continua». (4) Condiciones del IGN (`tests/fixtures/caminos/ign_licencia_condiciones_uso.txt`): ese uso «conlleva la aceptación por el usuario de una licencia CC-BY 4.0». (5) Tabla de productos de scne.es (`http://www.scne.es/tablaProductos.php`, leída en bruto): fila «Nomenclátor Geográfico Básico de España», «Relación de topónimos del NGBE», identificador `NGBE`, fecha `Continua`, atribución «NGBE Continua CC-BY 4.0 ign.es», productor «Instituto Geográfico Nacional» |
| Estado de la licencia | `confirmado`: el NGBE figura en la tabla de productos de la Orden FOM/2807/2015 (la que remite la licencia del IGN) y tres documentos primarios de la propia fuente dan CC-BY 4.0 |
| Atribución literal | «NGBE Continua CC-BY 4.0 ign.es»; para una obra derivada, «Obra derivada de NGBE Continua CC-BY 4.0 ign.es» (regla 4 de las condiciones del IGN) |
| Fecha de lectura | 2026-12-05 |
| Decisión propuesta | **Publicar** como capa de contexto con la atribución, si el fundador la quiere; mientras tanto, cita. No es prueba de uso público ni cambia la confianza de ningún indicio. La decisión es del fundador y de una historia posterior |

**Clases del servicio (hallazgo principal).** En los 7 términos el NGBE trae 27 clases (`tipo` con su `codigo_ngbe`) y **ninguna se llama «Fuente», «Abrevadero», «Descansadero» ni «Puente»**. Las fuentes, los manantiales y los pozos con nombre están en la clase «Hidrónimo puntual» (`5.5`) y los puentes en «Construcción/instalación abierta» (`2.2.1`, mezclada con otras construcciones); solo la etiqueta (`etiqueta`) los distingue. No hay ningún abrevadero ni descansadero, ni como clase ni con ese texto en la etiqueta de ninguna clase. Las 994 entidades dentro de los términos son todas puntos.

**Cómo se contó.** Una petición por municipio con `bbox` (lon,lat) = caja del término del IGN (`ign_au_ambito_7_municipios.xml`, EPSG:4258 → 25830) ampliada 0,001°, `limit=10000` (sin paginar), y se descartan los puntos que no caen dentro del polígono del término (shapely, EPSG:25830). La distancia es la mínima, en EPSG:25830, entre el punto y la unión de las 94 piezas de vía pecuaria de la IDEM de las 7 fixtures `wfs_getfeature_bbox_municipio_<ine>.xml` de #36, **sin recortar** a los términos (la franja es la superficie de la IDEM, no un deslinde); 0 = dentro de la franja. Las 7 consultas se hicieron todas: no hay municipios «no consultados».

| Concepto | 28043 Colmenar de Oreja | 28013 Aranjuez | 28052 Chinchón | 28019 Belmonte de Tajo | 28170 Villaconejos | 28180 Villarejo de Salvanés | 28157 Valdelaguna | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Topónimos dentro del término (todas las clases) | 203 | 285 | 202 | 31 | 50 | 139 | 84 | 994 |
| Clase «Hidrónimo puntual» | 3 | 0 | 5 | 1 | 1 | 9 | 10 | 29 |
| Clase «Construcción/instalación abierta» | 1 | 13 | 1 | 0 | 0 | 3 | 0 | 18 |
| Clase «Curso natural de agua» | 14 | 24 | 23 | 2 | 3 | 6 | 8 | 80 |
| Clase «Curso artificial de agua» | 0 | 6 | 4 | 0 | 0 | 0 | 0 | 10 |
| Clase «Masa de agua» | 0 | 1 | 3 | 0 | 0 | 0 | 0 | 4 |
| Clase «Embalse» | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Clase «Camino y vía pecuaria» | 41 | 34 | 25 | 6 | 16 | 32 | 8 | 162 |
| Clase «Carretera» | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Clase «Ferrocarril» | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Clase «Vía urbana» | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 |
| Clase «Edificación» | 29 | 63 | 24 | 5 | 3 | 19 | 4 | 147 |
| Clase «Paraje» | 78 | 91 | 83 | 12 | 16 | 51 | 31 | 362 |
| Resto de clases | 37 | 38 | 34 | 5 | 11 | 19 | 23 | 167 |
| Clase «Fuente» (no existe en el servicio) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clase «Abrevadero» (no existe en el servicio) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clase «Descansadero» (no existe en el servicio) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clase «Puente» (no existe en el servicio) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Hidrónimo puntual de etiqueta «Fuente …» | 2 | 0 | 5 | 1 | 1 | 6 | 10 | 25 |
| Hidrónimo puntual de etiqueta «Manantial …» | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 2 |
| Hidrónimo puntual de etiqueta «Pozo …» | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 2 |
| Construcción/instalación abierta de etiqueta «Puente …» | 0 | 2 | 1 | 0 | 0 | 0 | 0 | 3 |
| Cualquier clase con «abrevadero» en la etiqueta | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Cualquier clase con «descansadero» en la etiqueta | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Otra clase con «fuente», «pozo» o «puente» en la etiqueta (parajes, edificaciones, caminos…) | 2 | 3 | 2 | 0 | 0 | 7 | 6 | 20 |

Campo `fuente` (el origen de cada topónimo; lección de #214) por municipio:

| `fuente` | 28043 | 28013 | 28052 | 28019 | 28170 | 28180 | 28157 | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `MFOMENTO.IGN.NGCE` | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 3 |
| `MINETUR` | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| `MITMA.IGN.BTN25` | 183 | 258 | 183 | 28 | 42 | 125 | 79 | 898 |
| `MITMA.IGN.NGBE` | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 2 |
| `MITMA.IGN.NGMEP` | 16 | 19 | 14 | 3 | 5 | 7 | 3 | 67 |
| `MITMA.IGN.Red Geodésica` | 4 | 5 | 4 | 0 | 3 | 5 | 2 | 23 |

El 90 % (898 de 994) viene de la BTN25: las fuentes y los puentes **no son una cobertura independiente de la BTN25** (31 de las 32 entidades de abajo son BTN25; la otra, una fuente de Villarejo de Salvanés, es `MITMA.IGN.NGBE`).

Devueltas por la API en la caja del municipio (+0,001°) frente a `numberMatched` y dentro del término. **`numberMatched` no coincide con las entidades devueltas** (por ejemplo, 437 frente a 433 en Colmenar y 1.686 frente a 1.674 en Aranjuez, con `limit=10000`, ids sin repetir): la diferencia es del servicio y se desconoce su causa; los recuentos de arriba se hacen sobre lo devuelto.

| INE | `numberMatched` | devueltas | dentro del término |
| --- | --- | --- | --- |
| 28043 | 437 | 433 | 203 |
| 28013 | 1686 | 1674 | 285 |
| 28052 | 419 | 407 | 202 |
| 28019 | 96 | 96 | 31 |
| 28170 | 87 | 87 | 50 |
| 28180 | 312 | 310 | 139 |
| 28157 | 168 | 168 | 84 |

**Comparación con #214.** Los 203 de Colmenar de hoy no cuadran con los 99 de #214 (2026-11-27, con otra caja y otro corte): no se ha podido atribuir la diferencia (caja, actualización del servicio o ambas) y no se comparan. Las 2 fuentes con nombre y el manantial de Colmenar sí coinciden con lo que ya había.

Entidades de agua puntual (fuentes, manantiales y pozos de «Hidrónimo puntual») y puentes, **por entidad, sin etiquetas** (una etiqueta puede contener un nombre de persona; el id de NGBE permite recuperarla en el servicio). Coordenadas redondeadas a 1 m en EPSG:25830; distancia (m) al borde de la pieza de vía pecuaria más cercana, 0 = dentro de la franja:

| INE | Id NGBE | Clase | `fuente` | Subtipo (por etiqueta) | E (m) | N (m) | Distancia a vía pecuaria (m) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 28043 | 2119005 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 465228 | 4440078 | 417 |
| 28043 | 2119007 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 469709 | 4439348 | 1737 |
| 28043 | 2119010 | Hidrónimo puntual | `MITMA.IGN.BTN25` | manantial | 468212 | 4438466 | 69 |
| 28013 | 2118648 | Construcción/instalación abierta | `MITMA.IGN.BTN25` | puente | 448387 | 4432031 | 0 |
| 28013 | 2118712 | Construcción/instalación abierta | `MITMA.IGN.BTN25` | puente | 451411 | 4432587 | 0 |
| 28052 | 2103326 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 465415 | 4446872 | 2002 |
| 28052 | 2118990 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 461004 | 4445227 | 1465 |
| 28052 | 2118998 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 459941 | 4443749 | 0 |
| 28052 | 2119000 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 463073 | 4441951 | 54 |
| 28052 | 2119001 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 463645 | 4441908 | 48 |
| 28052 | 2119084 | Construcción/instalación abierta | `MITMA.IGN.BTN25` | puente | 456736 | 4445115 | 14 |
| 28019 | 2119227 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 470857 | 4443029 | 4857 |
| 28170 | 2118997 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 456318 | 4441967 | 1597 |
| 28180 | 2103516 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 473303 | 4448040 | 3078 |
| 28180 | 2103519 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 475386 | 4449604 | 538 |
| 28180 | 2103522 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 477411 | 4449069 | 573 |
| 28180 | 2103525 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 475064 | 4447898 | 1637 |
| 28180 | 2103526 | Hidrónimo puntual | `MITMA.IGN.BTN25` | manantial | 475380 | 4447762 | 1295 |
| 28180 | 2103527 | Hidrónimo puntual | `MITMA.IGN.NGBE` | fuente | 477344 | 4447627 | 273 |
| 28180 | 2119226 | Hidrónimo puntual | `MITMA.IGN.BTN25` | pozo | 474180 | 4446214 | 2108 |
| 28180 | 2119228 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 473037 | 4440602 | 4115 |
| 28180 | 2119229 | Hidrónimo puntual | `MITMA.IGN.BTN25` | pozo | 476387 | 4445611 | 92 |
| 28157 | 2103317 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 465732 | 4449222 | 2879 |
| 28157 | 2103319 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 468130 | 4448723 | 2046 |
| 28157 | 2103327 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 466634 | 4447531 | 3375 |
| 28157 | 2103328 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 467954 | 4447661 | 2880 |
| 28157 | 2103330 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 466526 | 4446603 | 2615 |
| 28157 | 2103529 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 471895 | 4446798 | 3527 |
| 28157 | 2118994 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 468164 | 4444327 | 2663 |
| 28157 | 2118995 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 468568 | 4444081 | 3066 |
| 28157 | 2119002 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 469445 | 4443766 | 3964 |
| 28157 | 2119225 | Hidrónimo puntual | `MITMA.IGN.BTN25` | fuente | 471174 | 4445873 | 4153 |

Entidades listadas: 32. Distancias: 4 de las 32 están dentro de la franja o a ≤ 14 m (los 3 puentes y una fuente de Chinchón); 4 entre 48 y 92 m (dos fuentes de Chinchón, un manantial de Colmenar y un pozo de Villarejo de Salvanés); las otras 24 están a más de 250 m. Son topónimos del servicio: no se ha inspeccionado ninguna sobre ortofoto.

**Canales sin leer o con reserva (CA4).**

- **Centro de Descargas del CNIG, botón de descarga del NGBE**: `no leído`. La página se leyó (arriba), pero no se pulsó descargar: el código de la página menciona un captcha y el Centro suele pedir una persona delante. No se ha intentado sortearlo. Pasa a la lista del fundador (#531): si hace falta el `.accdb` o el GML completos (p. ej. para ver si la clase real de una fuente tiene más detalle que `5.5`), lo descarga él en local. No hace falta para esta verificación: la API devuelve lo mismo por entidad.
- **Memoria del producto** `https://centrodedescargas.cnig.es/CentroDescargas/documentos/Memoria_NGBE.pdf` (la cita el metadato): `no leída` en esta pasada. La lista de clases y de códigos sale de la propia API; su definición oficial, no.
- **WMS y ATOM del NGBE**: solo citados por el metadato, no consultados.
- **Cobertura por clase fuera de los 7 términos**: no consultada (solo se pidió la caja de cada municipio).

**Capa derivada (historia #631, hija A de #619, ADR 0115).** Verificada el 2026-12-05 con respuestas grabadas (fixtures sintéticas en `tests/fixtures/nomenclator_ign/`, marcadas como tales) y con la primera descarga real, paginada, de los 7 municipios (test `integration`+`red` de CA5 de `tests/acceptance/test_historia_631.py`): los recuentos dentro del término, por clase (5.5, 2.2.1) y por palabra inicial (Fuente, Manantial, Pozo, Puente) **coinciden** con la tabla de arriba. Si el servicio cambia, ese test falla y se anota aquí la diferencia con fecha en vez de forzarlo.

- **Comando**: `nomenclator-ngbe-municipios` → `data/derived/nomenclator_ngbe/<ine>.geojson` (EPSG:25830, capa de **contexto**, no indicio; nada va a `site/` en esta historia, es #632). Descarga paginada de `https://api-features.ign.es/collections/namedplace/items` por el bbox del término del IGN (EPSG:25830 → 4326 lon,lat, +0,001°), `limit=1000`, siguiendo `rel=next` (que no trae `f=json`) hasta que no haya enlace o la página venga vacía (un último `next` puede apuntar a una vacía), sin ids repetidos, como mucho 50 páginas y con caché cruda inmutable en `data/raw`. `numberMatched` mayor que lo devuelto se anota en el derivado y no hace fallar.
- **Regla del filtro** (`domain/named_place.py`, método `nomenclator_ngbe_cercania@1`), por este orden y contando cada descarte por motivo (`fuera_del_termino`, `clase_no_admitida`, `etiqueta_fuera_de_lista`, `lejos_de_trazados`): (1) dentro del término del IGN; (2) clase `5.5` «Hidrónimo puntual» o `2.2.1` «Construcción/instalación abierta» (pareja código–tipo exacta; un código mal formado, un tipo vacío o una pareja incoherente hacen fallar el municipio); (3) palabra inicial **exacta** de la etiqueta (sin normalizar): `5.5` → Fuente, Manantial, Pozo; `2.2.1` → Puente, Pontón, Puentecillo; (4) distancia ≤ **200 m** (valor inicial NO validado; `umbral_validado: false` en el derivado), en EPSG:25830, al borde de una pieza de `data/derived/vias_pecuarias` o `data/derived/camino_actual` del mismo municipio (0 = dentro de la franja). Una capa de trazados ausente hace fallar el comando con la pista del comando que la genera; una presente sin piezas deja todo en `lejos_de_trazados`.
- **Sin nombres**: la `etiqueta` solo vive en memoria para clasificar; no entra en el derivado, en la salida del comando ni en ningún mensaje de error. El derivado guarda `subtipo`, `codigo_ngbe`, `fuente_ngbe` (el 90 % es BTN25: no es cobertura independiente), `fecha_dato` y `distancia_m`.
- **Matiz frente a #586**: las distancias de #586 se midieron a las piezas de la IDEM sin recortar al término; las de esta capa, a las derivadas (recortadas al término) y también al camino actual, así que los «a ≤ 200 m» pueden diferir cerca de las lindes.
- **Fecha de verificación**: 2026-12-05. Licencia y atribución: las de arriba (CC BY 4.0 `confirmado`; «Obra derivada de NGBE Continua CC-BY 4.0 ign.es»).

---

## Vuelos históricos de la Comunidad de Madrid — 1956, 1975, 1991 (IDEM, historia #206)

Verificado el 2026-11-27 (15:49–15:53 UTC) con peticiones reales desde GitHub Actions, con `User-Agent: paso-comun-verificacion/0.1 (proyecto abierto sin animo de lucro)`. Cierra, para la Comunidad de Madrid, el hueco 1957–1997 que la sección del WMS histórico del IGN daba por perdido (el IGN solo sirve AMS 1956-57 y PNOA desde 1997). Fixtures en `tests/fixtures/idem_vuelos/`; ninguna imagen va a `site/`.

**Estado por vuelo** (lo que #207 y #208 deben tomar como cierto):

| Vuelo | Estado | Motivo |
|---|---|---|
| 1956 | `confirmado` | Imagen real en los 7 municipios, WMS y WMTS. Licencia CC BY 4.0 en la ficha; origen en fondos del CECAF/CEGET (ver «Licencia»). |
| 1975 | `confirmado` | Imagen real en los 7 municipios, WMS y WMTS. Licencia CC BY 4.0 Comunidad de Madrid. |
| 1991 | `confirmado` | Imagen real en los 7 municipios, WMS y WMTS. Licencia CC BY 4.0 Comunidad de Madrid. |

«Confirmado» vale para un punto representativo por municipio (CA3), no para todo el término: la cobertura se describe abajo tal cual.

### Capas y teselas (CA1) — `confirmado`

`GetCapabilities` WMTS: https://idem.comunidad.madrid/visor/release/vgcm/statics/capabilities/produccion/srvimagenes2_visorcartografia2.xml (200, `application/xml`, 13.991.110 bytes, 2026-11-27). El documento completo pesa 14 MB; la fixture `capabilities_wmts_extracto.xml` guarda solo las tres capas (sin sus `TileMatrixLimits`) y los dos `TileMatrixSet` relevantes.

| Vuelo | Identificador de capa | Título |
|---|---|---|
| 1956 | `fotosAereasHistoricas_1950-1959_1956-CT-50cm-mosaico` | `1956 - Ortofoto 50cm` |
| 1975 | `fotosAereasHistoricas_1970-1979_orto-1975-ed50` | `1975 - Ortofoto 50cm` |
| 1991 | `fotosAereasHistoricas_1990-1999_orto-1991-ed50` | `1991 - Ortofoto 50cm` |

Iguales en las tres capas:

- **Formatos**: `image/png`, `image/jpeg`, `image/png8`, `image/jpegxr`, `image/webp`. Estilo `default`. `InfoFormat`: `text/plain`, `text/xml`.
- **`TileMatrixSet` enlazados**: `EPSG3857`, `MD:GoogleMapsCompatible`, `OGC:1.0:GlobalCRS84Pixel`, `OGC:1.0:GoogleMapsCompatible`, `VGCM:epsg:25830` y `VGCM:epsg:4326` (más `VGCM:epsg:4230` en 1956 y `VGCM:epsg:4258` en 1975 y 1991).
- **Tamaño de tesela**: 256 × 256 px en todos los niveles.
- **Niveles**: 0 a 20 en los `TileMatrixSetLimits` de cada capa (las matrices están definidas hasta el 25 en `EPSG3857`, hasta el 20 en `VGCM:epsg:25830`).
- **`EPSG3857`** (3857): esquina superior izquierda (−20037508,34, 20037508,34), escala 559082264,03 en el nivel 0, la habitual de Google Maps.
- **`VGCM:epsg:25830`** (EPSG:25830, el CRS del proyecto): esquina superior izquierda (E −510000, N 4560000), escala 279541132,014 en el nivel 0, con tamaño de píxel `escala × 0,00028 / 2^nivel`.
- **Plantilla REST**: **no**. Solo KVP: la operación `GetTile` anuncia `GetEncoding = KVP` en `https://idem.comunidad.madrid/srvimagenes2/ogc/wmts/visorcartografia2?`, y las capas no traen `ResourceURL`.
- **Cobertura declarada de cada capa** (caja WGS84): 1956, lon −4,6846 a −3,0134, lat 39,8244 a 41,2121; 1975, lon −4,7163 a −2,9365, lat 39,8210 a 41,2096; 1991, lon −4,6719 a −2,9943, lat 39,8737 a 41,1680.

### Teselas reales sobre Colmenar de Oreja (CA2) — `confirmado`

Petición (plantilla KVP; fila y columna calculadas para el punto representativo del término, 40,08498° N, −3,42488° E):

```
https://idem.comunidad.madrid/srvimagenes2/ogc/wmts/visorcartografia2?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=<capa>&STYLE=default&FORMAT=image/png&TILEMATRIXSET=EPSG3857&TILEMATRIX=18&TILEROW=99161&TILECOL=128578
```

- **Nivel «0,5 m»**: en `EPSG3857` el nivel 18 mide 0,5971 m por píxel en el ecuador y **0,457 m por píxel de terreno a 40,085° N** (×cos(latitud)); es el más cercano a los 0,5 m nativos. En el `TileMatrixSet` propio `VGCM:epsg:25830`, el nivel 17 da 0,597 m por píxel y el 18, 0,299 m (no hay un nivel de 0,5 m exactos). Las tres fixtures son del nivel 18 de `EPSG3857`. Con `VGCM:epsg:25830` se probaron también los niveles 17 y 18 (fila 802, columna 6369, y fila 1605, columna 12739): 200 con imagen real en los tres vuelos, no se guardan.
- **Resultado** (2026-11-27, todas con 200 y `Content-Type: image/png`; 256 × 256 px):

| Vuelo | Hora UTC | Bytes | Varianza (gris) | Niveles de gris distintos | Fixture |
|---|---|---|---|---|---|
| 1956 | 15:50:57 | 46.251 | 310,1 | 157 | `tesela_1956_colmenar_z18.png` |
| 1975 | 15:51:02 | 92.250 | 3.181,9 | 247 | `tesela_1975_colmenar_z18.png` |
| 1991 | 15:51:05 | 68.472 | 1.540,7 | 224 | `tesela_1991_colmenar_z18.png` |

- **Método de «no está en blanco»**: se decodifica el PNG, se pasa a gris (media de R, G, B) y se calcula la varianza y el número de niveles de gris distintos. Una imagen es **en blanco** si la varianza es menor que 1 o solo tiene 1 nivel. Las teselas reales tienen varianza ≥ 114 y ≥ 81 niveles (sobre todas las pruebas); la de 1956 es la menos contrastada (película gris, pero se ve el parcelario).
- **Sorpresa del 200 en blanco**: una tesela **fuera de la cobertura** (UTM 440000, 4380000, nivel 18) devuelve también 200 con `image/png`, pero es blanca (255 en todo, varianza 0, 1 nivel, 854 bytes en los tres vuelos): sin la comprobación de varianza no se distingue de una buena. Fixture de referencia: `tesela_1956_fuera_cobertura_z18.png`.
- Los bytes de una misma tesela no son estables entre peticiones (la de 1991 pesó 68.472 y 66.229 bytes en dos peticiones sobre la misma fila y columna): la caché no debe comparar hashes con otra petición.

### Tabla municipio × vuelo (CA3) — nivel 18 de `EPSG3857`

Un punto por municipio: el punto representativo (`representative_point`) del contorno que publica `publicar-cobertura --ambito`. **No se generaliza** al resto del término.

| Municipio (INE) | 1956 | 1975 | 1991 |
|---|---|---|---|
| Aranjuez (28013) | con imagen | con imagen | con imagen |
| Belmonte de Tajo (28019) | con imagen | con imagen | con imagen |
| Colmenar de Oreja (28043) | con imagen | con imagen | con imagen |
| Chinchón (28052) | con imagen | con imagen | con imagen |
| Valdelaguna (28157) | con imagen | con imagen | con imagen |
| Villaconejos (28170) | con imagen | con imagen | con imagen |
| Villarejo de Salvanés (28180) | con imagen | con imagen | con imagen |

Las 21 peticiones: 200, `image/png`, entre 47.356 y 102.254 bytes, varianza entre 237 y 3.182, entre 156 y 256 niveles. Ninguna `en blanco` ni `error`. Ningún otro punto del término se ha probado: el borde de la caja de cada capa (sobre todo la de 1991, más estrecha al norte y al sur) no se ha explorado.

### Licencia y atribución (CA4) — `confirmado` en la ficha, con una reserva en 1956

Documentos primarios leídos el 2026-11-27: las fichas ISO 19139 del catálogo IDEM, en `https://idem.comunidad.madrid/catalogocartografia/srv/api/records/<id>/formatters/xml` con `<id>` = `spacm_vuelo1956_50cm`, `spacm_vuelo1975_50cm`, `spacm_vuelo1991_50cm` (200, `application/xml`), y el aviso legal que enlazan: https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/aviso_legal.htm (200, `text/html`).

- **Restricciones de la ficha** (`gmd:otherConstraints`): `Sin limitaciones al acceso público.` (INSPIRE `LimitationsOnPublicAccess/noLimitations`) y, como condición de uso, **`CC BY 4.0`** en 1956 y **`CC BY 4.0 Comunidad de Madrid`** en 1975 y 1991, con enlace a https://creativecommons.org/licenses/by/4.0/deed.es.
- **Aviso legal, cita textual** de la condición de uso: «El acceso a los datos geográficos digitales y a los servicios de información geográfica disponibles en el Geoportal de la Infraestructura de Datos Espaciales de la Comunidad de Madrid (IDEM) […] tiene carácter libre y gratuito siempre que se mencione la fuente original y la propiedad de los mismos de la siguiente manera: "Información geográfica de la Comunidad de Madrid. Acceso público y gratuito en CC BY 4.0 Comunidad de Madrid ."». Y la cautela: «Los datos geográficos y servicios de información geográfica que se facilitan tienen carácter meramente orientativo y en ningún caso podrán ser vinculantes para la resolución de los procedimientos administrativos […]».
- **Conclusión**: la ficha permite reutilizar y redistribuir con atribución (CC BY 4.0), así que la **imagen derivada en el visor y en el dossier** (un recorte con el trazo dibujado encima) está permitida con la atribución literal del aviso legal. No se supone CC BY 4.0 por lo que dijera la issue padre: la ficha de cada vuelo lo dice.
- **Reserva en 1956**: la ficha dice que el vuelo es del Army Map Service de EEUU, escaneado por el CEGET, con «Fondos del CECAF […] y CEGET […] cedidos al Centro Nacional de Información Geográfica para su distribución. Ortorrectificación y mosaicado realizado por la Comunidad de Madrid», y que es «Vuelo no disponible para descarga, ni para su certificación» (competencia del CECAF). La licencia CC BY 4.0 de la ficha es la de la ortofoto de la Comunidad de Madrid; la del IGN para el mismo vuelo (AMS 1956-57) también es CC BY 4.0, con atribución `ejercito.defensa.gob.es` (ver `NOTICE`). No se ha leído un documento del CECAF que condicione la reutilización de la ortofoto de la Comunidad de Madrid; queda como riesgo a confirmar antes de publicar recortes de 1956.
- **Canales no leídos**: el visor `https://idem.comunidad.madrid/visor/` (aplicación de JavaScript) y el catálogo en `catalog.search#/…` (no se renderizan sin navegador); la fuente es la API XML de la ficha, que es el mismo registro.

### Petición por ventana (CA5) — `confirmado`, hay WMS

El WMS de la IDEM publica las mismas tres capas, con el **mismo identificador** y `EPSG:25830` entre sus CRS:

- `GetCapabilities`: `https://idem.comunidad.madrid/srvimagenes2/ogc/wms/visorcartografia2?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0` (200, `text/xml`, 941.429 bytes, ERDAS APOLLO Core 2016). Cajas nativas en `EPSG:25830` con `resx = 0,5`: 1956, E 358750–498850, N 4409575–4562300; 1975 y 1991 con resolución 0,49999… m.
- **Sorpresa**: el `GetMap` que anuncia el documento (`http://idem.comunidad.madrid/erdas-iws/ogc/wms/visorcartografia2?`) responde **404**; el que funciona es el de `srvimagenes2/ogc/wms/visorcartografia2` (el mismo de `GetCapabilities`).
- **`GetMap` real** (2026-11-27, 15:52:56–15:52:58 UTC), 1.3.0, `CRS=EPSG:25830` (ejes E, N), `BBOX=463700,4437200,463828,4437328` (128 m sobre Colmenar de Oreja), 256 × 256 px = 0,5 m por píxel, `FORMAT=image/png`:

| Vuelo | Código | `Content-Type` | Bytes | Varianza (gris) | Niveles |
|---|---|---|---|---|---|
| 1956 | 200 | `image/png` | 47.620 | 202,1 | 154 |
| 1975 | 200 | `image/png` | 91.685 | 2.414,1 | 247 |
| 1991 | 200 | `image/png` | 69.328 | 1.047,6 | 217 |

- **Consecuencia para #207**: hay ventana directa por `GetMap` en EPSG:25830 con 0,5 m por píxel, igual que el WMS del IGN de #122/#124; **no hace falta mosaico y recorte de teselas**. Las teselas WMTS (solo KVP, `EPSG3857` o `VGCM:epsg:25830`) quedan como alternativa. Hay que aplicar a cada respuesta la comprobación de varianza, porque fuera de cobertura el servicio responde 200 con una imagen blanca. No se ha probado el límite de tamaño de ventana de este WMS.
- **COG**: la ficha de 1956 lista «ortofotos en formato tiff, ecw, cog» pero «Vuelo no disponible para descarga»; no se ha probado ni se usa. Las de 1975 y 1991 solo listan «mosaico en formato ecw».
- **Uso en #208** (ADR 0052): 1975 (`CM_1975`) y 1991 (`CM_1991`) entran en la serie de imágenes de comparación como franjas propias y se enlazan en las fichas de tramos a verificar con la atribución literal precedida de «Obra derivada de» y el aviso de carácter informativo. 1956 (`CM_1956`) queda fuera de la serie hasta confirmar la licencia del CECAF (decisión del fundador en #208). Medidas de `GetMap` del arquitecto, 2026-11-27: 1024 × 1024 px en `CM_1975` → 200 `image/png`, 1.488.555 bytes, idénticos en esas dos peticiones; con más peticiones la misma URL da dos variantes o más, con los mismos píxeles (#385, «Estabilidad de bytes por servidor» en «Imágenes de comparación»); `CM_1991` en la ventana `463638,4437138,463862,4437362` (448 px) → 200 `image/png`, 218.049 bytes, imagen real. Esa ventana es la del test de integración de #208 (CA10, marcador `red`).

### Fecha y cobertura de cada vuelo (CA6)

| Vuelo | Fecha del vuelo | Fuente | Cobertura |
|---|---|---|---|
| 1956 | solo el año (1956); la ficha pone `1956-01-01` como fecha de la cita, no es un mes | ficha `spacm_vuelo1956_50cm`; título del WMTS «Vuelo Americano AMS SERIE B de 1956» | región entera según el título; caja WGS84 de la capa, arriba |
| 1975 | solo el año (1975); `1975-01-01` en la ficha es la fecha de la cita | ficha `spacm_vuelo1975_50cm`, «Vuelo a escala 1:15.000 […] Comisión de Planeamiento y Coordinación del Area Metropolitana de Madrid» | «Ortoimagen histórica del total de la Comunidad de Madrid» |
| 1991 | solo el año (1991); `1991-01-01` en la ficha es la fecha de la cita | ficha `spacm_vuelo1991_50cm`, «Vuelo 1:18.000 Consejería de Política Territorial. Comunidad de Madrid» | «total de la Comunidad de Madrid» |

Ninguna ficha publica mes. Las tres fichas declaran la misma caja (lon −4,61284 a −2,97615, lat 39,83781 a 41,20036), pero las cajas de las capas del WMTS son distintas (arriba) y la de 1991 es la más estrecha: «total de la Comunidad» es lo que dice el proveedor, no lo que se ha medido. Los 7 municipios del ámbito caen dentro de las tres cajas y dan imagen en el punto probado.

---

## Catastrones (minutas MTN50 del IGN): cobertura, año y atribución en el ámbito (historia #211)

Verificado el **2026-11-27** para la [historia #211](https://github.com/murcialito/paso-comun/issues/211) (hija de #195). Pregunta: ¿qué hojas de catastrones cubren los 7 municipios del ámbito, de qué año son, con qué atribución se pueden publicar y merece la pena georreferenciarlas? Servicio: `https://www.ign.es/wms/primera-edicion-mtn`, capa `catastrones` (WMS 1.3.0, EPSG:25830). Script puntual: `scripts/verificar_catastrones.py` (`hojas`, `imagenes`, `descargas`, `fixtures`). Fixtures en `tests/fixtures/caminos/catastrones/` (`GetFeatureInfo` de cada hoja, recortes de 1 km a 2 m/px, `hojas.json`, `imagenes.json`, `descargas.json`, ficha del Centro de Descargas de la 0606, `procedencia.json`). Crudos en `data/raw/ign_catastrones/`, fuera de git. Ninguna prueba llama a red.

### CA1 — Hojas que cubren cada municipio (`GetFeatureInfo`, `confirmado`)

Método: rejilla de 2,5 km dentro del término (límite del IGN, fixture `ign_au_ambito_7_municipios.xml`) más un punto interior; un `GetFeatureInfo` por punto sobre una ventana de 100 m (`text/html`). Todos los puntos devolvieron hoja (0 «sin hoja»). Año = «Año de edición» de la tabla; ninguna hoja salió «sin año». Entre paréntesis, puntos de la rejilla que caen en esa hoja.

| Municipio (INE) | Puntos | Hojas (número, nombre, año) |
|---|---|---|
| Colmenar de Oreja (28043) | 19 | **0606** Chinchón 1963 (17); 0605 Aranjuez 1943 (2) |
| Aranjuez (28013) | 31 | 0630 Yepes 1945 (17); 0605 Aranjuez 1943 (14) |
| Chinchón (28052) | 20 | 0606 Chinchón 1963 (6); 0583 Arganda 1956 (9); 0582 Getafe 1964 (3); 0605 Aranjuez 1943 (2) |
| Belmonte de Tajo (28019) | 5 | 0606 Chinchón 1963 (5) |
| Villaconejos (28170) | 6 | 0606 Chinchón 1963 (6) |
| Villarejo de Salvanés (28180) | 20 | 0606 Chinchón 1963 (18); 0583 Arganda 1956 (2) |
| Valdelaguna (28157) | 7 | 0583 Arganda 1956 (5); 0606 Chinchón 1963 (2) |

Cinco hojas en total: 0582 (1964), 0583 (1956), 0605 (1943), 0606 (1963) y 0630 (1945). Las cinco son posteriores a 1881 y la mitad anteriores al vuelo AMS de 1956-57: son una fuente distinta del MTN50 de 1881 y de las planimetrías de #17. Los recuentos son de una rejilla, no una medición de área: una hoja con pocos puntos solo toca el borde del término.

### CA2 — `GetMap` con contenido (`confirmado`)

`GetMap` de 1 km × 1 km (500 × 500 px, 2 m/px) centrado en un punto de cada hoja dentro de cada municipio: **14 de 14 combinaciones municipio-hoja devuelven `image/png` con contenido** (200 OK; 353.043 a 557.674 bytes; desviación típica de gris 25 a 40; fracción de píxeles no blancos ≥ 0,9999). Ejemplos (sha256 completo en `imagenes.json`; el recorte de cada hoja está en `recorte_<hoja>_1km_2mpx.png`):

| Hoja | Municipio de la ventana | Bytes | sha256 (inicio) |
|---|---|---|---|
| 0582 | Chinchón | 540.585 | `877af140d9f3` |
| 0583 | Chinchón | 435.344 | `06d28048ecf0` |
| 0605 | Colmenar de Oreja | 489.424 | `7bb04c2b6c1a` |
| 0606 | Colmenar de Oreja | 416.485 | `247a1b994963` |
| 0630 | Aranjuez | 353.043 | `20f43e017f42` |

**Resolución efectiva** (curva de gradiente de `verificar_planimetrias.py`, ventana de 300 m pedida a 0,25 m/px): la curva normalizada es ≈ 1,00 hasta 1 m y cae a 0,86-0,90 a 2 m y a 0,68-0,76 a 4 m en las 14 ventanas, así que el detalle real se agota hacia **1 a 2 m/px** (escala 1:25.000 escaneada). Es `asumido` como estimación, no medido contra el original. Un recorte de 1 km a 2 m/px basta para ver caminos con nombre.

### CA3 — Atribución (`confirmado` salvo el identificador exacto)

- **Licencia**: CC BY 4.0. El `GetCapabilities` declara `AccessConstraints` = `CC BY 4.0 ign.es` (fixture `ign_primera-edicion-mtn_getcapabilities.xml`). La capa `catastrones` solo declara `Attribution` = «Instituto Geográfico Nacional» (enlace a `https://www.ign.es`); no lleva texto de licencia propio.
- **Licencia de uso del IGN** (fixture `ign_licencia_condiciones_uso.txt`, Orden FOM/2807/2015, art. 4): el uso es libre y gratuito mencionando origen y propiedad. Para un **servicio sin modificar** vale la fórmula de `AccessConstraints`: «CC BY 4.0 ign.es». Para una **obra derivada** (cualquier georreferenciación o trazado que hagamos sobre la minuta) la fórmula es «Obra derivada de `<identificador del producto>` `<fecha>` CC-BY 4.0 `<atribución de productores>`», visible junto a los datos.
- **Atribución literal propuesta** para lo que salga de catastrones: «Obra derivada de Minutas MTN50 (catastrones) 1910-1970 CC-BY 4.0 © Instituto Geográfico Nacional de España». Es la misma construcción que ya usan `scripts/verificar_planimetrias.py` y el sitio para planimetrías y MTN50.
- **¿Basta el aviso «© Instituto Geográfico Nacional de España» del WMS?** No para una obra derivada: falta «Obra derivada de», el producto, la fecha y «CC-BY 4.0». Para mostrar la imagen del WMS sin modificar bastaría «CC BY 4.0 ign.es» más ese reconocimiento; para el resto hay que añadir lo anterior.
- **`asumido`**: el identificador y el rango de fechas exactos de la tabla de productos de `scne.es/productos.html` no se pudieron leer (la página cerró la conexión TLS y su contenido es dinámico). Se usa el título del servicio («Minutas del Mapa Topográfico Nacional 1:50.000 (catastrones) 1910-1970»). Si el IGN publica otro identificador, corregir la cadena antes de publicar.

### CA4 — Descarga del original (`bloqueado` por reCAPTCHA para un script)

Los enlaces de `GetFeatureInfo` (`http://centrodedescargas.cnig.es/CentroDescargas/busquedaRedirigida.do?ruta=PUBLICACION_CNIG_DATOS_VARIOS/Minutas_MTN50/MinutaMTN50-<hoja>-<Nombre>.zip`) redirigen a HTTPS y devuelven la **ficha HTML** del producto (200, `text/html`), no el zip. La descarga se autoriza con una llamada a `preAutorizarDescarga` que exige un token de **reCAPTCHA v3** (`grecaptcha.execute`, acción `preautorizar_descarga`), igual que la ficha de ALTI de #17: no hay descarga directa sin navegador. Los datos de las fichas sí se leen:

| Hoja | Fichero | Fecha | Tamaño | Formato | Estado |
|---|---|---|---|---|---|
| 0582 Getafe | `MINUTAMTN50-0582-GETAFE.ZIP` | 1964 | 141,14 MB | JPG + ECW | `bloqueado` (reCAPTCHA v3) |
| 0583 Arganda | `MINUTAMTN50-0583-ARGANDA.ZIP` | 1956 | 132,75 MB | JPG + ECW | `bloqueado` (reCAPTCHA v3) |
| 0605 Aranjuez | `MINUTAMTN50-0605-ARANJUEZ.ZIP` | 1943 | 125,25 MB | JPG + ECW | `bloqueado` (reCAPTCHA v3) |
| 0606 Chinchón | `MINUTAMTN50-0606-CHINCHON.ZIP` | 1963 | 125,14 MB | JPG + ECW | `bloqueado` (reCAPTCHA v3) |
| 0630 Yepes | `MINUTAMTN50-0630-YEPES.ZIP` | 1945 | 126,76 MB | JPG + ECW | `bloqueado` (reCAPTCHA v3) |

Escala declarada en la ficha: 25.000. Sistema: ETRS89, coordenadas geográficas. Unidad de descarga: hoja del MTN50. **No hay manera de automatizar el original**: o lo baja una persona en el navegador, o se trabaja con el render del WMS cacheado (opción A de #17: cero coste, 1-2 m/px, ya reproyectado). No se bajó ningún zip.

### CA5 — Recomendación por hoja

El WMS entrega una imagen ya georreferenciada por el IGN, así que «georreferenciar» aquí significa medir su desajuste frente a PNOA y, si hace falta, corregirlo con puntos de control (como #139), no escanear nada.

| Hoja | Año | Municipios | Recomendación |
|---|---|---|---|
| **0606** Chinchón | 1963 | 6 de 7 (todos salvo Aranjuez) | **Georreferenciar, prioridad 1**: cubre casi todo el ámbito, caminos con nombre y es la única con cobertura completa de Colmenar de Oreja, Belmonte de Tajo y Villaconejos. |
| **0605** Aranjuez | 1943 | Aranjuez, borde de Colmenar y Chinchón | **Georreferenciar, prioridad 2**: la más antigua y anterior al vuelo de 1956; da una fecha distinta para Aranjuez y el sur de Colmenar. |
| **0583** Arganda | 1956 | Valdelaguna, Chinchón, Villarejo de Salvanés | **Georreferenciar, prioridad 2**: es de 1956, el mismo año que el vuelo AMS de PNOA histórico, lo que permite contrastar minuta y foto. |
| **0630** Yepes | 1945 | Aranjuez (17 de 31 puntos) | **Georreferenciar, prioridad 3**: solo aporta a Aranjuez; hacerlo si Aranjuez entra en un hito. |
| 0582 Getafe | 1964 | Chinchón (3 de 20 puntos, borde) | **Descartar por ahora**: solo toca el borde norte de un término; el 1963 de la 0606 ya cubre esa zona. |

Límites: el año de la minuta no es el año del camino; la resolución efectiva es de 1 a 2 m/px; el original no se puede bajar sin captcha. La recomendación no mide el desajuste frente a PNOA (queda para la historia hermana de georreferenciación).
>
---

## Catastro a una fecha (historia #209)

Hija de #201. Solo recoge lo **legible desde GitHub Actions** (páginas de ayuda y texto de licencia). Las peticiones reales a `ovc.catastro.meh.es` van en #236 y se pasan en local, porque esa máquina rechaza las conexiones de los runners (lección de #37).

### Qué dice la ayuda de antecedentes — según la documentación, sin verificar con petición real

Canal: `https://www.catastro.hacienda.gob.es/ayuda/ayuda_antecedentes.htm` (HTTP 200, HTML, leída el 2026-11-27). Resumen, no copia:

- Existe una capa del visor de la Sede Electrónica llamada «Cartografía a una fecha» («Antecedentes Cartografía»), con un calendario para elegir día, mes y año.
- Rango: «una consulta estable y fluida desde el 1 de enero de 2005 hasta la actualidad». Hay municipios cuya cartografía digital es posterior a 2005; si no aparece a la fecha elegida, es que no existía.
- Capas: la cartografía digital catastral histórica (líneas de parcelas y edificios) sobre la ortofoto PNOA actual como fondo.
- Es un **WMS**: solo visualización. La página dice que «no permite descargar las geometrías históricas». Tampoco permite consultar datos no protegidos históricos de una parcela.
- Uso responsable: servicio libre y gratuito; el abuso puede acarrear restricciones.
- Para tener las geometrías, remite a la Difusión de Datos Catastrales (Shapefile) y a filtrar la tabla por los campos `FECHAALTA` y `FECHABAJA` para ver la geometría a una fecha.
- **La página no nombra el parámetro WMS** (`TIME` u otro) ni la capa. #236 comprobó que el WMS acepta `TIME=AAAA-MM-DD` (ver «Peticiones reales» abajo).
- Canales no consultados: el `GetCapabilities` del WMS (es `ovc.catastro.meh.es`, no legible desde Actions) y la descarga de Shapefile.

### Licencia: ¿puede una fecha derivada apoyar un indicio publicado?

Documento primario: `https://www.catastro.hacienda.gob.es/webinspire/documentos/Licencia.pdf` (HTTP 200, PDF de 3 páginas, 2026-11-27). **Limitación:** el PDF usa fuentes con codificación propia y no se pudo extraer su texto en esta pasada (ni con `WebFetch` ni descomprimiendo los flujos). Las citas literales de abajo son las que ya se anotaron al leerlo en #21 (2026-11-25), arriba, en «Catastro INSPIRE»; **no se han releído en #209**. Quien pueda abrir el PDF en un visor debería confirmar la numeración de las cláusulas.

- «sea transformada» — condición para «la elaboración y distribución de nuevos productos de valor añadido».
- Prohibido difundir la información original «por Internet ni por ningún otro medio sin su previa transformación».
- La transformación no puede alterar ni desnaturalizar el contenido; el producto no se identifica como «cartografía catastral» ni «información catastral».
- La información distribuida a terceros «carecerá de fehaciencia».

**Conclusión con cautela (no es un permiso):** una **fecha** o un intervalo de fechas, sin geometría ni referencia de parcela, no reproduce la información original y parece encajar en lo derivado que ya se publica (indicios, señales y candidatos, ADR 0041). Pero el texto no habla de fechas sueltas, y una fecha de alta/baja procede del dato original. **Decisión del fundador (2026-11-28, comentario en #201):** sí, se puede publicar una fecha derivada de Catastro. Las condiciones son las de esta sección y las de los indicios con Catastro (ADR 0041 y 0044):
- como intervalo «entre A y B», con la fuente y la evidencia de cada extremo;
- sin geometría, sin referencias catastrales y sin datos de parcela;
- con la atribución a la Dirección General del Catastro, la fecha de consulta y el aviso de no fehaciencia.

### Cómo expresar la fecha: intervalo con evidencia

`FECHAALTA`/`FECHABAJA` (y la fecha del WMS) son del **registro de la parcela**, no de cuándo se cerró o desapareció el camino físico: una parcela se da de baja o se parte por un trámite que puede ir años por detrás o por delante del hecho. Por eso:

- Se expresa como intervalo «**entre A y B**», nunca como fecha puntual del corte.
- Cada extremo lleva su **fuente y su evidencia**: A = última fecha en que el trazado aparece (p. ej. «consta en la cartografía a fecha A», o un vuelo o minuta del año A); B = primera fecha en que ya no aparece (p. ej. «ya no consta a fecha B»). Con extremo desconocido, se escribe «sin dato», no se inventa.
- Ejemplo con datos inventados: «entre 2009 y 2015 — extremo inicial: cartografía catastral a fecha 2009-01-01, consta; extremo final: cartografía catastral a fecha 2015-01-01, no consta».
- Un único extremo de Catastro no basta: el intervalo se estrecha con las demás fuentes (vuelos históricos, minutas).
- El texto que se publique no dice «se cortó en…» ni da un año como hecho.

### Peticiones reales (#236, en local, 2026-11-28)

Hechas desde la red del fundador: `ovc.catastro.meh.es` rechaza a los runners de Actions. `User-Agent: parcel-intel-verificacion/0.1`, unas 20 peticiones en total. Las respuestas están en `data/raw/catastro_fecha/` (fuera de git, ADR 0040).

| Qué | Estado | Dónde se resuelve |
|---|---|---|
| WMS con `TIME` (nombre de capa, formato de fecha, qué devuelve para 2005 y para hoy) | `confirmado` (2026-11-28): acepta `TIME=AAAA-MM-DD` aunque no lo declara; las imágenes de 2005 y de hoy difieren; en la tesela probada hay datos desde diciembre de 2001 | [#236](https://github.com/murcialito/paso-comun/issues/236), en local |
| Campos `FECHAALTA`/`FECHABAJA` del WFS (¿existen, con qué formato?) | `descartado` en el WFS INSPIRE (2026-11-28): no existen, trae `beginLifespanVersion` y `endLifespanVersion` vacío. Sí existen en el Shapefile (`AAAAMMDD`), pero solo con parcelas vigentes | [#236](https://github.com/murcialito/paso-comun/issues/236), en local |

**WMS a una fecha (CA1).**
- Servicio `https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx`, **WMS 1.1.1**, con el parámetro `SRS`. Con `VERSION=1.3.0` y `CRS` responde `200` con una `ServiceException` «SRS () Invalido».
- Capa `PARCELA`; el servicio tiene también `CONSTRU`, `SUBPARCE`, `MASA` y sus rótulos. `SRS=EPSG:25830`, `image/png`.
- El `GetCapabilities` no declara ninguna dimensión `TIME`, ni este WMS ni el INSPIRE (`spadgcwms.aspx`). Ninguno de los dos menciona fechas.
- Aun así, con `TIME=AAAA-MM-DD` dibuja el parcelario a esa fecha y estampa en la imagen el rótulo rojo «FECHA: dd/mm/aaaa». Prueba en una tesela de 900 m de Colmenar de Oreja, una de la rejilla de #37 (`BBOX=467341,4441523,468241,4442423`, 900 × 900 píxeles):
  - `TIME=2005-01-01` frente a `TIME=2026-11-28`: 28.436 píxeles distintos, con cambios de parcelario visibles.
  - Entre 2002-01-01 y 2005-01-01: 2.580 píxeles distintos.
  - Sin `TIME`: devuelve el parcelario actual sin rótulo. Solo difiere en el rótulo de la de hoy (1.932 píxeles).
  - `TIME=2005`, solo el año: se ignora y devuelve el actual. La fecha tiene que ser completa.
- **Fecha más antigua con datos en esa tesela**: entre el 2001-12-01, que solo trae el rótulo, y el 2001-12-31, que ya trae líneas. Con 1990, 1998, 2000, 2001-01, 2001-07, 2001-10 y 2001-12-01 responde **`200` con una imagen que solo tiene el rótulo** (≈1.900 píxeles dibujados frente a ≈20.000 con parcelario). Un `200` no prueba que haya datos: hay que comprobar que hay líneas. La ayuda habla de consulta estable desde 2005, y la fecha más antigua puede cambiar de una zona a otra.
- Es **solo imagen**, sin geometría. Sirve para decir «consta» o «no consta» a fecha X comparando imágenes, que es el extremo del intervalo que pide #201.

**Fechas en el WFS de parcelas (CA2).**
- El WFS INSPIRE de #37 (`wfsCP.aspx`) **no trae `FECHAALTA` ni `FECHABAJA`**. Cada `cp:CadastralParcel` lleva:
  - `cp:beginLifespanVersion`, fecha y hora ISO 8601 (por ejemplo `2012-06-08T00:00:00`): la fecha de alta de la versión vigente;
  - `cp:endLifespanVersion`, vacío (`xsi:nil="true"`, `nilReason` «Unpopulated»).
- En la caché de #37 (312 teselas y 38.888 elementos, contando repetidos entre teselas), `endLifespanVersion` va vacío en 38.887. El único con valor dice `3026-09-10T00:00:00`, un error del origen. `beginLifespanVersion` va del 2001-09-24 a 2026.
- **Solo trae parcelas vigentes.** Las dadas de baja o fusionadas no están en la descarga.
- El **Shapefile** de la Sede (descarga del fundador del 2026-11-27, foto del 14-08-2026; #298 y #299) sí tiene en `PARCELA.DBF` los campos `FECHAALTA` y `FECHABAJA`, numéricos de 8 cifras `AAAAMMDD`. Pero en las 13.100 parcelas rústicas de Colmenar `FECHABAJA` vale `99999999`: también trae solo las vigentes.
- El filtro por `FECHAALTA`/`FECHABAJA` que propone la ayuda no recupera geometrías dadas de baja de una descarga actual. Para eso harían falta descargas antiguas guardadas, o comparar imágenes del WMS.

**Qué cambia para #201.**
- La única forma de ver el parcelario de una fecha pasada es el WMS con `TIME`, y solo como imagen.
- `beginLifespanVersion` y `FECHAALTA` solo dicen desde cuándo existe la versión vigente de una parcela, no cuándo desapareció otra.
- La fecha derivada de Catastro se puede publicar con las condiciones de arriba (decisión del fundador, 2026-11-28).

### Fixtures sintéticas

`tests/fixtures/catastro_historico/` contiene solo ejemplos **inventados** (ADR 0040); su README lo declara. No hay ninguna respuesta real de Catastro en git.

---

## SIGPAC de la Comunidad de Madrid: recintos, atributos, licencia y uso (historia #216)

Verificado el **2026-11-27** para la [historia #216](https://github.com/murcialito/paso-comun/issues/216) (hija de #200, señal de ocupación de la franja de la vía pecuaria con SIGPAC). Solo documentación: sin adapter ni código de producción. Los ficheros crudos están en `data/raw/sigpac_madrid_28043/` (fuera de git); las fixtures de esta historia son solo la cabecera del DBF, el `.prj` y extractos de texto (`tests/fixtures/sigpac/`).

### Procedencia de lo descargado

| Recurso | URL | sha256 | Bytes | Estado |
|---|---|---|---|---|
| ZIP de recintos de Colmenar de Oreja (28043) | `https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/recursos/UsoDelSuelo/spacm_sigpac.tm.28043.zip` | `74dfc29a7ebf7639aeb1a14a9b1715a616d0aec029c1e2749a1a90e4ea04c46f` | 21.319.837 | `confirmado` (descargado y leído) |
| Feed ATOM de Madrid (`updated` 2025-12-15) | `https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_sigpac.xml` | `c289d729a264440e474284571ccf3cc89ccc34c49a129caf6276a7397dbd255f` | 358.671 | `confirmado` |
| Ficha en datos.gob.es | `https://datos.gob.es/es/catalogo/a13002908-recintos-sigpac-de-la-comunidad-de-madrid` | `5c7de03c3bc20b2ac9ab517cfc3dd9e3f7bfe4b8d186d65e096542e9f5e3d692` | 109.444 | `confirmado` |
| «Términos de uso de la información de alto valor del SIGC» (FEGA), dentro del ZIP | `Terminos_de_uso_de_informacion_de_alto_valor_del_SIGC.pdf` | `bbf4908b9ffcc1805d050a1a9c4c4d124a90f4f405c50de72e4e711142015cdf` | 475.254 | `confirmado` (extraído del ZIP; texto leído sin OCR) |
| «Resumen de los datos contenidos en el SIGPAC para la campaña 2026», FEGA | copia en `https://www.agrodigital.com/wp-content/uploads/2026/02/SIGPAC2026.pdf` (el documento es del FEGA; leído solo la tabla de usos) | — | — | `confirmado` el contenido; copia de tercero |

El Shapefile trae `RECINTO.shp` (polígonos, tipo 5), `RECINTO.dbf` (21.633 registros, 20 campos), `RECINTO.prj` y el PDF de términos. El `.prj` es `GCS_ETRS_1989` (geográficas, sin código EPSG declarado).

### CA1 — Campos, tipos y usos reales; cómo aparecen los caminos y las vías pecuarias (`confirmado`)

Lectura del DBF con la librería estándar (sin dependencias): cabecera en `tests/fixtures/sigpac/recinto_dbf_cabecera.bin`. Todos los valores de la tabla son de los 21.633 recintos.

| Campo | Tipo (longitud, decimales) | Valores observados |
|---|---|---|
| `DN_PK` | N 23 | Identificador interno, único por registro (21.633 distintos) |
| `DN_OID` | N 23 | Identificador de objeto, único |
| `DN_VERSION` | N 11 | Versión del recinto (2.243 distintos) |
| `DN_INITIAL` | D 8 | Inicio de vigencia de la versión: de 2012-11-15 a 2025-11-28; 16.933 con año 2023 |
| `DN_ENDDATE` | D 8 | Vacío en todos |
| `SUPERFICIE` | N 20,5 | Superficie del recinto. El DBF no declara la unidad: la suma (126,4 km² en el término) indica **m²** (`asumido`) |
| `PROVINCIA` / `MUNICIPIO` | N 6 | 28 / 43 en todos |
| `AGREGADO` / `ZONA` | N 6 | 0 en casi todos (AGREGADO = 999 en 1 registro) |
| `POLIGONO` / `PARCELA` / `RECINTO` | N 6 / 11 / 11 | Identificadores SIGPAC (79 polígonos, 943 parcelas, 172 recintos distintos). **No son referencias catastrales** |
| `CSP 2023` | N 6 | Valores 0–100 (17 distintos). Significado no verificado en esta pasada |
| `PENDIENTE` / `ALTITUD` | N 6 | Valores numéricos (532 y 282 distintos). Unidades no declaradas: `asumido` (%, m) |
| `COEF_REGAD` | N 6 | 0 (10.916), 100 (2.686), vacío (8.031) |
| `USO_SIGPAC` | C 2 | Uso del recinto; tabla de abajo |
| `INCIDENCIA` | C 50 | Código de incidencia; vacío en 8.201. Codificación no leída |
| `REGION` | N 6 | 1, 7, 12, 16; vacío en 3.492. No documentado en esta pasada |

**Usos (`USO_SIGPAC`)**, con las descripciones del FEGA para la campaña 2026 (tabla de usos del Anexo IV del Real Decreto 1047/2022, según la propia ficha del FEGA):

| Código | Descripción (FEGA 2026) | Recintos | | Código | Descripción (FEGA 2026) | Recintos |
|---|---|---|---|---|---|---|
| TA | Tierras arables | 6.645 | | VI | Viñedo | 855 |
| OV | Olivar | 4.877 | | FY | Frutales | 619 |
| PR | Pasto arbustivo | 4.361 | | FO | Forestal | 468 |
| IM | Improductivos | 1.321 | | PS | Pastizal | 349 |
| **CA** | **Viales** | **1.228** | | AG | Corrientes y superficies de agua | 283 |
| ED | Edificaciones | 164 | | ZU | Zona urbana | 125 |
| VO | Viñedo-Olivar | 112 | | FS | Frutos secos | 97 |
| PA | Pasto con arbolado | 81 | | TH | Huerta | 29 |
| IV | Invernaderos y cultivos bajo plástico | 13 | | VF / OF / FV / FL | Viñedo-Frutal / Olivar-Frutal / Frutos secos y viñedo / Frutos secos y olivar | 2 / 2 / 1 / 1 |

Fuente de la tabla: `https://www.agrodigital.com/wp-content/uploads/2026/02/SIGPAC2026.pdf`, tabla «DESCRIPCIÓN USO SIGPAC» (`confirmado`). Usar `CA` = Viales para caminos (no hay código de «camino» ni de «vía pecuaria»).

**Cómo aparecen las vías pecuarias (cruce de control, `confirmado` como medida, sin validar contra un SIG de referencia).** SIGPAC no tiene código para vías pecuarias. Se cruzaron los 15 tramos de Colmenar de Oreja de la capa #36 (`tests/fixtures/livestock_trails/wfs_cql_colmenar_municipio_completo_15_tramos.xml`, EPSG:25830) con los recintos: cada vértice de cada polígono de tramo se pasó a lon/lat (inverso de UTM 30N, ETRS89) y se buscó el recinto que lo contiene.

- 3.188 vértices; 3.157 caen dentro de un recinto (99 %). Usos de esos vértices: **TA 857 (26,9 %), OV 713 (22,4 %), CA 442 (13,9 %), PR 420 (13,2 %), ZU 180 (5,6 %)**, FO 148, IM 131, VI 102, PS 51, otros < 40 cada uno.
- El peso de `CA` varía mucho entre tramos: en la Cañada de la Alameda 29 de 53 vértices caen en `CA`; en la Cañada de los Lanchares, 11 de 492. Ningún tramo se puede tomar como «de viales» por su uso SIGPAC.
- **Conclusión:** la franja de una vía pecuaria no aparece como tal en SIGPAC: su superficie lleva el uso del recinto que atraviesa (o del que se le superpone). Que un recinto sea `CA` indica viales, no vía pecuaria, y la ausencia de `CA` no prueba que la vía esté cubierta. No sirve como señal directa de ocupación; sí como contexto.
- Límites del cruce: se muestrean vértices del borde del polígono, no su interior; es un indicio de orden de magnitud, no una tabla de superficies.

### CA2 — Campos de titular, declarante o similares (`confirmado`)

**No existe ningún campo de titular, declarante, NIF ni similar** en el DBF (los 20 campos están en la tabla del CA1). Por tanto no entra nada de titularidad en el sistema por esta fuente. Nada que copiar ni descartar al leer.

### CA3 — Licencia: textos citados y conclusión (`asumido`, no `confirmado`)

Tres textos de la fuente, citados literalmente:

1. **`<rights>` del feed de Madrid, a nivel de feed** (`feed_ds.cm_sigpac.xml`): «Según el Acuerdo de Distribución del FEGA, O.A. por el que se aprueban los criterios de acceso, formatos de entrega y condiciones.» La entrada de Colmenar de Oreja (28043) **no tiene `<rights>` propio**. Los otros dos `<rights>` del feed están en las entradas de «01» (toda la Comunidad) y de Acebeda (28001), no en la de 28043. Extracto en `tests/fixtures/sigpac/feed_derechos_extracto.txt`.
   - Texto de uso (PAC, en las entradas de «01» y Acebeda): «El uso, delimitación gráfica u otros atributos de los recintos que aparecen en el SIGPAC tienen por objeto facilitar al agricultor la cumplimentación de su solicitud de ayudas a la PAC. Cuando el uso que aparece en el SIGPAC sea distinto del uso real, el agricultor debe realizar su solicitud de ayuda en base a este último, el real, debiendo comunicar la incidencia al servicio competente de su Comunidad Autónoma.» **Consecuencia:** el campo `USO_SIGPAC` es orientativo, no una prueba del uso real. Hay que tratarlo como indicio a verificar, nunca como hecho.
2. **Ficha de datos.gob.es** (`ficha_datos_gob_extracto.txt`): «Licencia https://creativecommons.org/licenses/by/4.0/legalcode.es»; publicador «Comunidad de Madrid»; descripción «…actualizados anualmente».
3. **Términos de uso de la información de alto valor del SIGC (FEGA)**, dentro del ZIP (`terminos_fega_hvd_extracto.txt`): «los Recintos (capa RECINTOS) y los Elementos del paisaje (capa ELEMENTOS DEL PAISAJE) del SIGPAC, y las Líneas de declaración (capa LINEA DECLARACION) del Sistema Integrado de Gestión y Control (SIGC), tienen la consideración de datos específicos de alto valor»; el FEGA los pone a disposición «para su reutilización en las condiciones de la licencia Creative Commons Atribución/Reconocimiento (CC BY 4.0)». Extiende la consideración a «los que en cada momento se visualizan en el Visor Sigpac (datos de la Campaña en curso y datos de la Campaña previa)». Exige citar «Fuente de los datos: FONDO ESPAÑOL DE GARANTÍA AGRARIA O.A.», indicar cambios, no sugerir respaldo del FEGA y no alterar el contenido.

**Conclusión.** Las tres fuentes apuntan a CC BY 4.0 con atribución, y los términos del FEGA son la evidencia primaria más fuerte. Pero **no es concluyente** para este fichero: el `<rights>` de Madrid remite a un «Acuerdo de Distribución del FEGA» cuyo texto **no se ha podido leer** (no está en el ZIP ni en el feed; una búsqueda solo dio una copia de tercero, `data.source.coop`, sin fecha ni validez confirmada), y el enlace entre el fichero regional y los términos HVD es una inferencia. Por eso la licencia queda `asumido`.

- **Atribución mínima si se publica:** «Fuente de los datos: FONDO ESPAÑOL DE GARANTÍA AGRARIA O.A. (SIGPAC, CC BY 4.0)», con indicación de que los datos están transformados si lo están, y sin sugerir respaldo del FEGA.
- **Antes de publicar en el mapa** (regla de `CLAUDE.md`: solo si la licencia permite redistribución): el fundador debe confirmar en #200 que el Acuerdo de Distribución del FEGA dice CC BY 4.0 para este fichero, o que los términos HVD cubren la distribución de la Comunidad de Madrid.

### CA4 — Vías pecuarias (capa #36): polígono y anchura (`confirmado` salvo lo marcado)

- La capa #36 (`Zonas:IDEM_MA_VIAS_PECUARIAS`) trae **polígono** de la franja, no línea de eje (hallazgo 3 de la sección de vías pecuarias de este registro). Confirmado de nuevo con la fixture de los 15 tramos de Colmenar (`gml:Polygon`/`gml:MultiSurface`).
- **No hay campo de anchura legal** (hallazgo 2 de la misma sección: el esquema tiene 8 campos + geometría).
- Anchura **legal**: la Ley 3/1995 (estatal), art. 4 (BOE-A-1995-7241, texto consolidado, leído en `boe.es`): cañadas, «anchura no exceda de los 75 metros»; cordeles, «no sobrepase los 37,5 metros»; veredas, «no superior a los 20 metros». Las coladas y los abrevaderos, descansaderos y majadas **no tienen tope**: su anchura la fija el acto de clasificación. La Ley 8/1998 de la Comunidad de Madrid (BOE-A-1998-20648, art. 6) remite a ese art. 4: no fija anchuras propias.
- Anchura **medida** desde la propia capa: `2·NM_AREA / NM_LONG` (2 × superficie entre perímetro, `NM_LONG` es el perímetro, #535; los valores de abajo son de `NM_AREA / NM_LONG` y salen ≈ la mitad; `confirmado` sobre la fixture). Valores de los 15 tramos de Colmenar: veredas 11,1–11,6 m; cañadas 35,2–37,3 m; coladas 13,9–16,7 m; abrevaderos y descansaderos 6,4–37,8 m (sin tope legal).
- **Viable para #200:** usar `2·NM_AREA / NM_LONG` como anchura de la franja tal como la dibuja la capa, y el tope legal de la tabla por tipo como **cota de contraste** (una franja que excede su tope legal es un indicio a verificar, nunca una conclusión). No usar la tabla como anchura oficial: el acto de clasificación que fija la anchura real no está en ninguna fuente leída.

### CA5 — Proyección: EPSG:4258 → EPSG:25830 (`confirmado`)

- El `.prj` es `GCS_ETRS_1989` (geográficas sobre ETRS89, el datum de EPSG:4258). El `bbox` del `.shp` (lon −3,594 a −3,344; lat 40,034 a 40,136) confirma grados.
- Para medir solape con vías pecuarias (que están en EPSG:25830): **hay que reproyectar** a UTM 30N (ETRS89, `lon0` −3°, factor de escala 0,9996). Entre ETRS89 y ETRS89 no hay desplazamiento de datum, solo proyección. Si se usase ED50 o WGS84 sin transformar la diferencia sería del orden de 100 m en la península.
- Probado: el cruce de CA1 (inverso de UTM sobre los 3.188 vértices) deja el 99 % de vértices dentro de un recinto. Si la conversión fuera mala, la fracción caería mucho.

### Licencia: investigación de #546 (2026-12-02)

Historia [#546](https://github.com/murcialito/paso-comun/issues/546). Solo documentación: el texto de #216 (arriba) no cambia. Se investigó si el dato derivado (porcentaje de franja con uso agrícola) se puede publicar. Lo leído en la web es dato, no instrucciones; no se copian nombres de personas ni referencias catastrales.

Conclusión de licencia (#546): sin resolver

**Qué falta para resolverla** (ver CA5): (1) leer el Acuerdo en la sede del FEGA, no en una copia de tercero (la sede no responde desde GitHub Actions; lo puede comprobar el fundador con el CSV de abajo); (2) saber si el «Acuerdo de Distribución» al que remite el `<rights>` del feed de Madrid es **ese** documento (los títulos no coinciden); (3) saber qué condiciones aceptó Madrid al distribuir el fichero regional y si la Comunidad de Madrid lo ofrece bajo CC BY 4.0 o bajo las condiciones del Acuerdo. El borrador de consulta está en [`docs/consulta-fega-sigpac.md`](../../../docs/consulta-fega-sigpac.md). Esta historia **no** fija `SIGPAC_REDISTRIBUTION_CONFIRMATION` ni activa nada en `publicar-franjas` (#538): eso es una PR del fundador.

#### CA1 — Canales consultados (2026-12-02)

| Canal | URL consultada | ¿Se pudo leer? |
|---|---|---|
| Copia del Acuerdo en `data.source.coop` (proyecto fiboa, `es-md`) | `https://data.source.coop/fiboa/es-md/LICENSE.pdf` | **Sí** (curl + extracción de texto; 14 páginas, 294.149 bytes). Es una copia de tercero. |
| Sede del FEGA (validación del CSV y página SIGPAC) | `https://www.fega.gob.es/es/pepac-2023-2027/sistemas-gestion-y-control/sigpac`; `https://www.fega.gob.es/atom/es.fega.sigpac.xml` | **No**: `curl` agota el tiempo (40 s) desde GitHub Actions. Un canal ilegible no equivale a «no hay». La sede (`sede.fega.gob.es`) no se pudo abrir por la misma razón: no se verificó el CSV. |
| BOE (búsqueda y texto de normas citadas) | `https://www.boe.es/doue/2023/019/L00043-00075.pdf` (DOUE del Reglamento 2023/138, copia del BOE) | **Sí**. No se encontró en el BOE una resolución que publique el Acuerdo (la búsqueda web no devolvió ninguna): `sin localizar`. |
| mapa.gob.es | resultados de búsqueda (informe de mantenimiento del SIGPAC, ficha en datos.gob.es del MAPA) | Solo resultados de búsqueda; ningún texto del Acuerdo. |
| IDE de la Comunidad de Madrid | feed `https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_sigpac.xml` | **Sí** (ya leído en #216): su `<rights>` remite al Acuerdo; no lo reproduce. |
| datos.gob.es, ficha HVD nacional | `https://datos.gob.es/es/catalogo/e0dat0002-recintos-del-sistema-de-informacion-geografica-de-parcelas-agricolas-sigpac-espana` (sha256 no calculado; 145.783 bytes) | **Sí**. Licencia: `http://publications.europa.eu/resource/authority/licence/CC_BY_4_0`. |
| datos.gob.es, ficha de Madrid | `https://datos.gob.es/es/catalogo/a13002908-recintos-sigpac-de-la-comunidad-de-madrid` | **Sí** (#216): CC BY 4.0. |
| La Rioja (referencia) | `https://www.larioja.org/agricultura/es/gestion-explotaciones/sigpac/datos-cartograficos-sigpac` | **No** (HTTP 403 a `curl`); solo el extracto de la búsqueda: otras capas «exigen aceptar un acuerdo de licencia». |
| EUR-Lex | `https://eur-lex.europa.eu/…CELEX:32023R0138` | **No** (HTTP 202 sin cuerpo a `curl`/`WebFetch`: protección anti-robot). Se leyó el mismo texto del DOUE en la copia del BOE (arriba). |

#### CA2 — El Acuerdo, citado literalmente (copia de tercero; **no** localizado en fuente primaria)

Documento: «ACUERDO DE LA MESA DEL SISTEMA DE GESTIÓN Y CONTROL POR EL QUE SE APRUEBAN LOS CRITERIOS DE DISTRIBUCIÓN DE INFORMACION GEOESPACIAL DEL SISTEMA INTEGRADO DE GESTIÓN Y CONTROL», firmado electrónicamente por la presidenta del FEGA el 28/06/2023, con `CSV: FE00018fa9995dec49f68eea9b1687937592` y «Validación en www.sede.fega.gob.es». Leído el 2026-12-02 en `https://data.source.coop/fiboa/es-md/LICENSE.pdf`. Puntos del Acuerdo y cláusulas del Anexo I que afectan a la redistribución:

- Segundo: «Cada comunidad autónoma está autorizada a distribuir información geoespacial de su ámbito territorial, mientras que el FEGA queda autorizado a distribuir información de todo el territorio nacional.» La lista de capas incluye `RECINTO (gráfica y alfanumérica)`. Nota 3: «En el caso de distribuir la capa de parcela y/o recinto, deberá citarse como fuente a la Dirección General del Catastro, del Ministerio de Hacienda y Función Pública, para las CCAA del régimen común […] indicándose además la fecha de validez de la cartografía catastral.»
- Séptimo: «La redistribución o comercialización de información geoespacial se autoriza, exclusivamente, cuando sea transformada previamente por el interesado, generando nuevos productos o servicios de valor añadido a partir de aquella. Debe entenderse que el cambio de formato de la información no se considera una transformación.»
- Anexo I, 7: «No se autoriza la redistribución ni la comercialización de la información geoespacial de la base de datos del SIGPAC sin haberle aportado valor añadido.»
- Anexo I, 8: «Se autoriza la redistribución y la comercialización de la información geoespacial de la base de datos del SIGPAC que haya sido sometida a cualquier proceso previo de transformación que dé lugar a nuevos productos o servicios de valor añadido […]. Se autoriza el uso de la información SIGPAC embebida en aplicaciones, comerciales o no, como apoyo visual y base cartográfica o como dato de partida para generar nueva información o proporcionar servicios de valor añadido.»
- Anexo I, 9: «Los nuevos productos o servicios que puedan generarse no suplantarán a los ofrecidos por las administraciones públicas competentes. A estos efectos, se entenderá que […] suplantan […] si se identifican como “cartografía del SIGPAC”, “información del SIGPAC”, “información geoespacial del SIGC” o términos equivalentes que puedan inducir a confusión.»
- Anexo I, 10: «En ningún caso se autoriza a que la información geoespacial original distribuida y no trasformada pueda ser difundida a través de Internet u otros medios.»
- Anexo I, 12: «Los derechos de propiedad intelectual de la obra nueva resultante de la transformación de los datos contenidos en la base de datos del SIGPAC corresponderán al autor de la obra transformada, sin perjuicio de que deberá citarse como fuente en todos los productos o servicios que se elaboren a partir de la información geoespacial distribuida por el FEGA, O.A. del Ministerio de Agricultura, Pesca y Alimentación, así como a la Consejería de la comunidad autónoma que corresponda […]. Asimismo, deberá indicarse la fecha en la que se extrajo de la base de datos el producto utilizado.» Ejemplo de cita (nota 6): «(Año) 20XX© FEGA O.A.» (o la comunidad autónoma que corresponda).
- Anexo I, 13 y 15: plazo «ilimitado» y ámbito «de carácter mundial».
- Anexo I, 18: los datos «son elaborados y gestionados para el cumplimiento de los deberes legales […] pero no para el diseño de productos o servicios específicos distintos a los establecidos en la normativa» (coincide con la advertencia de uso del `<rights>` de Madrid).

**Lectura (no es un dictamen):** si este es el Acuerdo vigente y es el que rige el fichero de Madrid, un porcentaje por franja es una **transformación** (no un cambio de formato) y su redistribución está autorizada con la cita de la Administración, la fecha de extracción y la cita de Catastro con su fecha de validez; sin el recinto original ni nada que se presente como «información del SIGPAC». Pero eso depende de tres «si» que no se han podido comprobar (ver CA5).

#### CA3 — Reglamento de Ejecución (UE) 2023/138 (DOUE L 19, 20.1.2023, pp. 43-75; `confirmado`, leído)

- Art. 4.3: «Los conjuntos de datos de alto valor se pondrán a disposición para su reutilización con las condiciones de la dedicación al dominio público de Creative Commons (CC0) o, alternativamente, de la licencia Creative Commons BY 4.0 o de cualquier licencia abierta equivalente o menos restrictiva, tal como se establece en el anexo, que permita la reutilización sin restricciones. Además, el cedente puede exigir un requisito de atribución que conceda el crédito al cedente.»
- Art. 3.1: «Los organismos del sector público en cuyo poder obren los conjuntos de datos de alto valor enumerados en el anexo velarán por que los conjuntos de datos […] estén disponibles en formatos legibles por máquina a través de las API […]». Anexo, 1.1 (Geoespacial) incluye «parcelas de referencia y las parcelas agrícolas» y, en 1.2 a): «en las condiciones de la licencia Creative Commons BY 4.0 o de cualquier licencia abierta equivalente o menos restrictiva» y «mediante interfaces de programación de aplicaciones (API) y la descarga masiva».
- **Alcance:** el deber recae en «los organismos del sector público en cuyo poder obren» los datos; el Reglamento **no nombra** al FEGA ni a las comunidades. Que alcance a la copia que distribuye la Comunidad de Madrid (un organismo del sector público que la tiene en su poder) es una lectura razonable pero **no** está dicha en el texto. Además, el considerando 12 admite «una licencia equivalente» con «condiciones adicionales» solo «siempre que no restrinjan las posibilidades de reutilización de los datos»: un Acuerdo que prohíbe redistribuir sin transformar (Anexo I, 7 y 10) plantea si es «equivalente o menos restrictivo». Es una cuestión jurídica que el texto no resuelve.

#### CA4 — Quién más lo republica (referencia, no prueba)

- El propio FEGA marca las capas como CC BY 4.0 en el catálogo (ficha nacional de datos.gob.es, arriba) y, según la búsqueda, en fichas del Geoportal INSPIRE (`https://inspire-geoportal.ec.europa.eu/srv/api/records/af7aeed6-cd6c-4456-92ff-d1026c60a27e` y `…/4c28dd6f-0dd7-4614-a2bd-ef9d51500785`), con la exigencia de citar al FEGA. Solo se leyó su extracto de búsqueda, no la ficha: `no leído`.
- El proyecto fiboa (`data.source.coop/fiboa/es-md`) republica el fichero de Madrid en formato abierto y guarda ahí el Acuerdo; no se leyó qué licencia declara su `README`/`collection.json`. **No** se confirmó ninguna otra administración que republique recintos con una licencia citada. Nada de esto es prueba.

#### CA5 — Conclusión: `sin resolver`

Pruebas **a favor** de poder publicar un dato derivado: los términos HVD del FEGA (CC BY 4.0, #216 CA3), la ficha nacional y la de Madrid (CC BY 4.0), el Reglamento 2023/138 (CC BY 4.0 o equivalente para las parcelas agrícolas) y el Acuerdo (redistribución autorizada de lo transformado con valor añadido). **Ninguna prueba en contra** de un porcentaje derivado. Aun así no es `confirmado` porque:

1. El texto del Acuerdo se leyó **solo en una copia de tercero**; no se pudo validar el CSV en la sede del FEGA.
2. El enlace entre el `<rights>` de Madrid («Acuerdo de Distribución del FEGA, O.A. por el que se aprueban los criterios de acceso, formatos de entrega y condiciones») y este documento («criterios de distribución de información geoespacial del SIGC», 28/06/2023) es una **inferencia por parecido de título**, no una remisión explícita.
3. No se sabe cómo se relacionan el Acuerdo (redistribución solo de lo transformado) y los términos HVD (CC BY 4.0); ninguno cita al otro, y el Reglamento no nombra a la Comunidad de Madrid.

Si se confirman 1 y 2, el uso que haría Paso Común (porcentaje por franja) cumpliría lo que exige el Acuerdo con esta atribución, a repetir en la PR del fundador: «Fuente de los datos: FEGA O.A. (Ministerio de Agricultura, Pesca y Alimentación) y Comunidad de Madrid (SIGPAC), extraídos el <fecha de la descarga>; cartografía catastral de la Dirección General del Catastro, válida a <fecha>; datos transformados por Paso Común» y sin etiquetarlo «cartografía del SIGPAC» ni «información del SIGPAC». Eso es lo que **diría** una confirmación; no es una confirmación.

#### CA6 y CA7

- CA6: borrador de consulta en `docs/consulta-fega-sigpac.md`. El agente no envía nada ni contacta con nadie.
- CA7: esta historia no toca `SIGPAC_REDISTRIBUTION_CONFIRMATION`, `publicar-franjas` ni el código de #239/#241 y no anota la marca de redistribución publicable. La PR comenta la conclusión en #538 y en #200.

#### Puerta de publicación de la capa `franjas` (historia #538, ADR 0104)

- `publicar-franja` no lee el fichero de `ocupacion-franja` ni publica nada derivado de SIGPAC mientras `SIGPAC_REDISTRIBUTION_CONFIRMATION` (`domain/strip_signals.py`) sea `None` (hoy). Las revisiones aprobadas de esa señal en `curated/franjas/` solo se cuentan.
- Encenderla es una PR del fundador que, a la vez: fija la constante con la fecha y la URL del comentario que confirma la licencia; anota en esta sección la marca de redistribución (clave `redistribucion` con el valor `publicable`, en una línea) y esa URL (el test de CA4 de #538 lo exige); y cambia la marca `solo_uso_interno` que escriben #239/#241. Si la atribución de la confirmación difiere de la aprobada en #538 (`ATRIBUCION_SIGPAC`), cambia la huella de los textos y necesita otro visto bueno.

---

## Resumen de fuentes no verificadas en esta pasada

Fuera de alcance de la historia 0001 (ver sección "Fuera de alcance" de `docs/stories/0001-registro-fuentes.md`): vías pecuarias, Red Natura 2000, concesiones de agua, inventario municipal de caminos. SNCZI/dominio público hidráulico, que figuraba aquí mismo hasta la historia 0012, quedó verificado en esa historia (ver sección "SNCZI / Dominio Público Hidráulico — MITECO" más arriba: cursos de agua y peligrosidad por inundación `confirmado`, deslinde legal de DPH y zonas de servidumbre/policía `bloqueado`). Vías pecuarias, que figuraba aquí mismo hasta la historia 0014, quedó verificada en esa historia (ver sección "Vías pecuarias — IDEM, Comunidad de Madrid" más arriba: `confirmado`, un único servicio real encontrado bajo el workspace `Zonas` del mismo GeoServer de IDEM). Red Natura 2000, que figuraba aquí mismo hasta la historia 0015, quedó verificada en esa historia (ver sección "Red Natura 2000 y espacios protegidos — IDEM, Comunidad de Madrid" más arriba: `confirmado` como fuente real de planes de gestión, con el alcance explícito de que modela zonificación de planes, no el límite oficial de cada sitio individual con código EU). Concesiones de agua e inventario municipal de caminos quedan para una iteración posterior del registro, cuando las historias de reglas/afecciones las necesiten.

- **Mosaico de ortofotos históricas catastrales (Sede Electrónica, años 80-90)**: fuente **no verificada**; acceso y licencia sin comprobar. Podría cubrir el hueco de 1957 a 1997 de la sección PNOA histórico, sin afirmar nada más (historia #287, fuente: comentario del fundador en #268).

### Publicar los tramos a verificar (historia #170)

- **CA15 (flujo real), pendiente de la primera publicación real.** Por decisión del fundador en #170 (2026-11-27), no bloquea el merge: necesita candidatos aprobados a mano en `curated/candidatos/28043/revision.json`, y ningún agente puede aprobarlos (ADR 0047). Sin aprobados, `publicar-candidatos` no publica nada. La primera vez que se publique de verdad, ejecuta `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_170.py -k ca15` y anota aquí la fecha, cuántos tramos aprobados se publicaron y la línea `medición:` (solo números, sin referencias catastrales).
- **CA11 de #315 (datos reales de 28043), pasado en local el 2026-11-28** (PR #326, commit 32dfd75): `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_315.py -k ca11` → 1 passed. `publicar-candidatos --municipio 28043`, en una carpeta temporal, publica **40 tramos aprobados, los 40 con tabla de convergencia** (582.878 bytes; 0 propuestos y 0 rechazados sin publicar). `medición:` 0 de 0 evaluables, no calculable (6 casos: 4 fuera del ámbito, 2 sin geometría). Antes se regeneró `data/derived/` de 28043 tras #183 (capa `camino_asfaltado`, 380 discrepancias, los mismos 40 candidatos con sus 40 aprobaciones vigentes) y el manifiesto de imágenes con los vuelos de la IDEM de 1975 y 1991 (#208): 7 imágenes por tramo. **`site/` no se tocó**: el CA15 de #170 sigue pendiente de la primera publicación real.

## Polígonos catastrales rústicos: `cp:CadastralZoning` del WFS INSPIRE de Catastro (historia #217)

Verificado el 2026-11-27 desde un runner de Actions contra `https://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx` (`GetFeature`, `typenames=cp:CadastralZoning`, `srsname=urn:ogc:def:crs:EPSG::25830`). Mismo servicio, caché cruda y licencia INSPIRE de Catastro que las parcelas (ADR 0028): **capa de uso interno, nunca se publica**. Sin proveedor nuevo.

- **Forma**: cada feature trae `cp:geometry` = `gml:MultiSurface/gml:Surface/gml:patches/gml:PolygonPatch/gml:exterior/…/gml:posList` (no `gml:Polygon`), `cp:label` (número de polígono, p. ej. `040`), `cp:level` con el nivel en `xlink:href` (`…/CadastralZoningLevelValue/2ndOrder`), `cp:levelName` (`POLIGONO`) y `cp:nationalCadastalZoningReference` (sic, referencia de zona). La referencia es de zona, no de finca, y el adaptador no la lee: solo sale la etiqueta.
- **Niveles (CA2)**: el parser lee el nivel de cada feature y el adaptador se queda solo con `2ndOrder` (polígonos). Se descarta `1stOrder` (el término municipal, si la capa lo devuelve; no se observó en las teselas reales de Colmenar, solo se contempla). Los anillos interiores (`gml:interior`) se descartan como en las parcelas (lecciones 0011 y 0015); la tesela real de 1 km² de Colmenar no tenía ninguno.
- **Límite de área**: el mismo de las parcelas, 1000×1000 m sí y el término entero no. La excepción de esta capa llega **en español**: `Area de la extensión fuera de los límites` (`OperationProcessingFailed`); la de parcelas, en inglés (`out of limits`). El adaptador reconoce ambos textos.
- **Teselado**: rejilla única de `municipality_tiles` (teselas de 900 m), como `catastro-caminos`; un polígono grande (p. ej. `28043A040`, ~2 × 3 km) aparece en varias teselas y se une por etiqueta, nivel y geometría.
- **No verificado**: cobertura de los 7 municipios del ámbito (solo Colmenar de Oreja, 4 polígonos en la tesela `460000,4436000,461000,4437000`).
- Comando: `uv run python -m parcel_intel.cli.main catastro-poligonos --codigo 28043 [--bbox …] [--sin-red]`; sin fichero derivado, las respuestas quedan en `data/raw/catastro`.

## QField / proyecto de campo (historia #219)

Verificado el **2026-11-27** para la [historia #219](https://github.com/murcialito/paso-comun/issues/219) (hija de #204, kit de campo sin servidor). Solo documentación y una fixture mínima; no introduce proveedor.

- **URLs primarias consultadas** (2026-11-27): `https://docs.qfield.org/get-started/`, `https://docs.qfield.org/how-to/project-setup/storage/`, `https://github.com/opengisch/QField`, `https://qgis.org/license/`, `https://www.geopackage.org/spec/`.
- **Licencias**: QField, GPL-2.0 o posterior (README del repositorio `opengisch/QField`). QGIS, GPL v2 con excepción para enlazar con Qt (`qgis.org/license/`). Estándar GeoPackage: licencia OGC, que permite copiar, modificar y distribuir el documento con los avisos de copyright. La documentación de QField es CC-BY-SA 4.0. Un proyecto generado por nosotros es un fichero de datos (`.qgs` XML + `.gpkg`), no código de QField ni de QGIS; **no se leyó** ninguna cláusula que diga qué licencia tiene un proyecto como obra. `asumido`: no queda sujeto a la GPL por abrirse con ellos. La atribución de las capas (CC BY 4.0 de IDEM e IGN, ver `NOTICE`) es compatible con distribuirlas dentro del proyecto siempre que se conserve en el propio `.qgs` (`projectMetadata/rights`, como en la fixture) y en la descripción de la capa.
- **Instalación en el móvil**: tienda de aplicaciones (Android, iOS) o la última versión de GitHub (`v4.3.8`, «Danube», vista en la página de releases; no se leyó la lista de ficheros). El proyecto se pasa **sin QFieldCloud**: copiando la carpeta al dispositivo y usando «Open local file» en la pantalla de bienvenida (docs de almacenamiento); en Android, en `Android/data/ch.opengis.qfield/files/Imported Projects` y «importar proyecto desde ZIP» (esto último sale de un resultado de búsqueda sobre las docs, no se leyó en la página). **QFieldCloud** es un servicio externo con cuenta: **descartado** (CLAUDE.md, coste recurrente y servicio externo). QFieldSync (plugin de QGIS) no se necesita para abrir el proyecto, solo para empaquetarlo y seguir cambios.
- **Formato**: las docs recomiendan el GeoPackage («We recommend using the GeoPackage file format for projects in QField»); el proyecto y los datos van en una misma carpeta.
- **Veredicto: `viable sin QGIS`, con una reserva.** Un GeoPackage escrito con `sqlite3` (tablas `gpkg_spatial_ref_sys`, `gpkg_contents`, `gpkg_geometry_columns`, `application_id` `GPKG`, `user_version` 10300) y un `.qgs` XML escrito a mano con campos de tipo `ValueMap` se generan y validan en CI sin QGIS, GDAL ni `qgis_process` (`tests/fixtures/kit_campo/qfield/`). **Reserva (`asumido`)**: no se ha abierto la fixture en QField ni en QGIS (no hay en CI). El `.qgs` sigue la estructura que QGIS escribe (`maplayer`, `fieldConfiguration`, `editWidget type="ValueMap"`) y declara `version="3.34.0"`; esa versión mínima y que QField abra el fichero **no están confirmadas**. La hija que genere el proyecto real debe pedir a quien tenga el móvil que lo abra y anotar aquí el resultado.
- **Tamaño y atribución**: la fixture ocupa unos 40 KB con un solo punto; el tamaño real por municipio depende de las capas y de las teselas que se incluyan y **no se midió**. La atribución se ve dentro del proyecto en las propiedades de metadatos y en la descripción de capa; cómo la muestra QField en pantalla no se verificó.
- **Formulario de la fixture**: `tipo_obstaculo` (cancela, valla, cadena, zanja, bloques, cartel de prohibido el paso, arado, vegetación) y `estado` (practicable, tapado por la vegetación, con obstáculo, deteriorado por máquinas), más `notas` y `fecha`. Un único registro sintético, sin datos de Catastro, titularidad ni personas.
- **Canales no leídos**: la versión mínima de Android/iOS y de QGIS de QField (la ficha de Google Play y las docs no la dan en el texto recuperado); las páginas `get-started/tutorial`, `how-to/outside-layers` e `installation` de las docs (404); la lista de ficheros de la release; el texto del estándar GeoPackage más allá de los primeros 100.000 caracteres (las tablas obligatorias se tomaron del Anexo C y de la especificación conocida); la licencia de los ficheros de proyecto de QGIS como obra. Que no se leyeran no equivale a que no existan.
- **Alternativa (punto 5)**: no hace falta de momento; si la reserva falla, GPX con puntos de interés y hoja de campo imprimible (el kit GPX/KML de #213 ya existe, coste cero).
- **Generador real (historia #222)**: `publicar-kit-campo-qfield` escribe el proyecto por municipio con `sqlite3` y `xml.etree`. **Apertura en QField: PENDIENTE (`asumido`, no verificada).** Hasta que alguien con móvil abra el `.qgs` real de un municipio y anote aquí versión de QField, dispositivo y resultado (¿carga las capas? ¿aparece la advertencia y los desplegables de `tipo` y `estado`? ¿se guarda una incidencia con foto?), el ZIP no se enlaza ni se despliega en `site/` y `kit/indice.json` no se toca. El formulario usa elementos que la fixture de #219 no tenía (`DateTime`, `ExternalResource`, `attributeEditorHtmlElement` como cabecera): tampoco están comprobados en QField. Cuando se anote, ejecutar con `--incluir-en-indice`.

## Catastro histórico de rústica (Sede Electrónica, historia #287)

Historia #287, hija de #268 (épica #4). Solo documentación: no hay código ni datos en git. Los PDF y sus recortes están en `data/raw/catastro_historico/28043/` (fuera de git) y **no se publican nunca**. El agente no puede abrirlos, así que los datos de los productos se atribuyen al comentario del fundador en #268 (2026-11-27) y a su complemento en #287 (2.ª y 3.ª renovación). Uso **solo interno** (ADR 0040). Ver también «Catastro a una fecha (historia #209)» y «Catastrones (historia #211)».

### Productos de rústica en la Sede, para Colmenar de Oreja

- La Sede ofrece **5 productos de rústica** para Colmenar de Oreja (28043; código de Catastro 282043): Avance catastral, Topográfico Parcelario, 1.ª renovación, 2.ª renovación y 3.ª renovación (fundador, #268 y #287).
- **No hay foto aérea retintada** para Colmenar. La página general de la ayuda menciona imágenes aéreas retintadas entre los productos del servicio, pero el fundador no encontró ninguna para este municipio (WebFetch de la ayuda del 2026-11-27 y comentario del fundador).
- El inventario Excel de la provincia de Madrid **aún no está disponible**.

### Lo descargado en Colmenar (2026-11-27)

Cinco productos bajados por el fundador con su Cl@ve. Datos transcritos de su comentario; ninguno se ha abierto desde el agente.

| Producto | Nº PDF | Polígonos | Escaneado | Época y escala | Nota |
|---|---|---|---|---|---|
| Avance catastral (AC) | 79 | 49 (numeración propia, «Sección A») | ~254 ppp, A4 | 1902-1913 (manual); croquis sin escala | Caminos con nombre y doble trazo. A mano, en rojo, el número de polígono posterior |
| Topográfico Parcelario (TP) | 105 | 79 | 10029×7677 px, ~250 ppp (~0,2 m/px a 1:2000) | Febrero de 1947 (muestra del pol. 3), 1:2000 | Cuadrícula sin coordenadas. Caminos y cañadas con nombre, numerados en romanos (I, II, III) |
| 1.ª renovación (1R) | 83 | 79 | ~200 ppp | 1985-1988 (manual); hojas 1:5000 (pol. 5, 1:4000) | Trae el único distribuidor (1:25 000). Los límites de polígono siguen los caminos. Mismos 79 polígonos que el TP: sirve de índice del TP. Los caminos aparecen como parcelas de la serie 9000 |
| 2.ª renovación (2R) | 85 (incluye distribuidor) | no indicado | ~200 ppp | 1994-2005 (manual); hojas 1:5000 | **Coordenadas UTM en el margen** (p. ej. 4.436.500 N / 467.000 E en el pol. 9). Por error de origen, el `.7z` trae una hoja de la 1.ª renovación |
| 3.ª renovación (3R) | 34 (solo parte de los polígonos) | no indicado | ~200 ppp | 2005-2006 (manual), actualización sobre ortofotografía; hojas 1:5000 | **Coordenadas UTM en el margen** y cruces de cuadrícula. La hoja del pol. 5 está escaneada al revés y lleva «ACT-2000» a mano. Vienen `POL073` y `POL73` como hojas separadas |

- El TP no trae el distribuidor georreferenciado (`jpg` + `jgw`) que anuncia el manual de la Sede.
- Las coordenadas de 2R y 3R permiten georreferenciar a partir de la cuadrícula impresa. **Suposición sin verificar**: quizá estén en ED50 / UTM 30N, que habría que transformar a ETRS89 (EPSG:25830).

### Acceso y formato

- **Acceso**: exige certificado electrónico o Cl@ve personal (la ayuda de la Sede admite ambos; las condiciones técnicas de la resolución de 2011 hablan de certificado digital). La descarga la hace una persona; un agente no puede iniciar sesión.
- **Formato**: cada producto es un `.7z` con solo cartografía: un PDF por polígono y hoja. Escaneado JPEG sin texto y **sin georreferenciar** (ninguno trae `jgw`); solo 2R y 3R tienen coordenadas impresas en el margen.
- No vienen Hojas de Características, Relación de Propietarios ni Fichas parcelarias (ver Exclusiones).
- **Renovaciones**: la historia proponía no bajar la 2.ª y la 3.ª por haber PNOA desde 1994. Ese criterio queda sin efecto: la 2.ª y la 3.ª **sí se bajaron**, y el fundador pidió incluirlas aquí (complemento de #287, 2026-11-27).

### Licencia

Documento primario: [Resolución de 23 de marzo de 2011 de la Dirección General del Catastro](https://www.catastro.hacienda.gob.es/ayuda/legislacion/ovc/resoluciondgc20110323_tfs.pdf), leída el **2026-11-27** (texto extraído del PDF con `pypdf`). Se citan las cláusulas generales del Anexo I por su número:

- **Cláusula 5**: «No se autoriza el uso público ni la comercialización de la información catastral original.» Tampoco su difusión por procedimientos distintos a la interoperabilidad (cláusulas 9 y 10).
- **Cláusula 6**: se autoriza el uso público, incluido el comercial, de la información **transformada**; la transformación no puede alterar el contenido ni desnaturalizar su sentido.
- **Cláusula 7**: los productos derivados no suplantan a los de la DGC: no se identifican como «cartografía catastral», «información catastral» ni términos equivalentes que puedan inducir a confusión.
- **Cláusula 8**: «En ningún caso se autoriza a que la información catastral original descargada y no trasformada pueda ser difundida a través de Internet.»
- **Cláusula 12**: hay que citar la fuente (la Dirección General del Catastro, del Ministerio de Economía y Hacienda) y la fecha de acceso al producto.
- Plazo (cláusula 13): 10 años desde la descarga. Séptimo: la información distribuida sin transformar «carecerá de fehaciencia».

**Conclusión**: `publicable: no` para los originales (PDF y escaneados) y para sus recortes (cláusulas 5 y 8). Un trazado redibujado a partir de ellos, transformado, sería una decisión aparte. Cita del dossier, tal como la decidió el fundador: «Dirección General del Catastro, cartografía histórica, Sede Electrónica, municipio, producto y polígono, fecha de acceso». Aviso: la cláusula 12 pide además «Ministerio de Economía y Hacienda», que la cita decidida no incluye; queda para decidir con el fundador.

### Exclusiones

- **Nunca se bajan** las Hojas de Características, la Relación de Propietarios y las Fichas parcelarias: llevan nombres de propietarios.
- Este registro no copia ninguna referencia catastral de finca ni ningún nombre de persona o sociedad. Los nombres de caminos y los números de polígono son topónimos y numeración de la cartografía pública.

### Siguiente paso

- La **ficha interna por trazado** en `curated/` (cita de la fuente, sin imagen publicada) queda como **decisión posterior**, a tomar con esta verificación (#268).
- Para el TP se valorará si sirve la tubería de `curated/historico` (historia #139, ADR 0043: unidad, puntos de control y ajuste). La dificultad es que el TP **no está georreferenciado** y hoy esa tubería espera imágenes de `ign_planimetrias`. 2R y 3R sí traen coordenadas en el margen (ED50 probable, sin verificar).
- Numeración: el Avance catastral y el TP tienen numeraciones distintas; la anotación roja del AC parece dar la equivalencia. **Sin verificar.**

### Copia de seguridad en el repo privado

La copia de estos originales en el repo privado (ADR 0055) se hace con la guía [`docs/guias/repo-privado-datos.md`](../../../docs/guias/repo-privado-datos.md) (historia #296). Esta sección no repite sus pasos.

## Catálogo de caminos públicos de Cáceres y Extremadura como conjunto de validación (historia #279)

Verificado el **2026-11-27** (hija de #271). Solo investigación: sin código, sin port, sin fichero de este catálogo en git ni en `site/`. Estado: **completo**. Lo leído por red desde GitHub Actions está abajo; el **contenido** del catálogo (CA1, CA2) no se pudo descargar desde Actions y quedó `pendiente-local`: se pasó en local el 2026-11-27 (19:54 UTC) y sus resultados están en CA1 y CA2.

### Lo que se leyó (`confirmado`)

- **Ficha en el portal del Ayuntamiento** (`https://opendata.caceres.es/datosabiertos/catalogo/dataset/catalogo-caminos-publicos-de-caceres`, CKAN; API `.../api/3/action/package_show?id=catalogo-caminos-publicos-de-caceres`): título «Catálogo Caminos Públicos de Cáceres», nota «BOP-2023-2983 Aprobación definitiva del Catálogo de Caminos Públicos del Término Municipal de Cáceres», responsable SIG de Cáceres (Ayuntamiento), fecha de creación 2023-01-26, «Fecha de última actualización de datos» 8 de octubre de 2026, frecuencia `notPlanned`, CRS declarado EPSG:25829 (el WMS ofrece también EPSG:4326).
- **El endpoint de la ficha de datos.gob.es ya no sirve datos**: `http://opendata.caceres.es/GetData/GetData?dataset=om%3ACamino&format=geojson&geojson=LineString` redirige (301) a HTTPS, cuyo certificado no valida con la cadena del sistema (`unable to get local issuer certificate`; se usó `curl -k` solo para esta verificación) y responde `200 text/html` con la **portada del portal**, no un GeoJSON (6.619 bytes). No es dato.
- **Recursos reales del conjunto** (de `package_show`): WMS (`https://ide.caceres.es/geoserver/sigaytocc/caminos/wms` y `.../sigaytocc/wms`), **CSV** y **GeoJSON** por WFS 1.0.0 de `sigaytocc:caminos` en `https://ide.caceres.es/geoserver/sigaytocc/ows` (`outputFormat=CSV` y `application/json`), página de descarga `https://ide.caceres.es/descargas/movilidad-catalogo/`, dos visores (`sig.caceres.es`) y apps móviles.
- **Licencia: discrepancia con la historia.** El registro del portal dice `licence: ["No se aplican condiciones"]`, `access_constraints: []` y **no trae `license_id`**. La historia citaba **CC-BY** (ficha de datos.gob.es, que no se leyó en esta pasada). Ninguna es la licencia leída en un documento aparte, y «No se aplican condiciones» es el mismo tipo de campo de metadato que la lección de 0021 dice que **no** es la licencia (`asumido`). Antes de redistribuir nada hay que leer el aviso legal de `opendata.caceres.es` o `ide.caceres.es` y citarlo; aquí no se hizo.
- **Contenido declarado**: líneas de caminos (resumen JIIDE 2023, citado en la historia: 204–208 caminos, ~1.088–1.100 km, aprobado el 10 de mayo de 2023). El linaje del metadato describe las fuentes históricas usadas para demostrar la existencia del camino (planimetrías 1898–1945, MTN, catastros de rústica de 1956 y 1981, vuelo de 1956, Libro de Yerbas de 1909). **No menciona puntos de pérdida de traza, cancelas ni obras de acceso.**

### CA1 — descarga del GeoJSON real: `confirmado` (en local, 2026-11-27)

Desde GitHub Actions `ide.caceres.es` agotó el tiempo de espera en todas las peticiones (raíz, `geoserver/web/`, `GetCapabilities`, `GetFeature`, `descargas/movilidad-catalogo/`; 30–300 s), y `opendata.caceres.es` respondió solo a ratos: mismo patrón que Catastro (servicio que no atiende a los runners). En local responde sin problema.

- **URL**: `https://ide.caceres.es/geoserver/sigaytocc/ows?service=WFS&version=1.0.0&request=GetFeature&typeName=sigaytocc%3Acaminos&outputFormat=application%2Fjson` (`User-Agent: parcel-intel-verificacion/0.1`), `200 application/json`, 1.352.223 bytes.
- **Fecha de descarga**: 2026-11-27 (19:54 UTC). Fichero: `data/raw/caceres_caminos/caminos.geojson` (fuera de git).
- **sha256**: `636efda3644cb7c416a44130269ebd2ab8b7c2cb65e0d3f4260f35ca3abcbecb`.
- **Elementos**: 278 features (`totalFeatures` = `numberMatched` = `numberReturned` = 278: la respuesta no está truncada), todas `MultiLineString`. Son 274 índices distintos: los índices 12, 47, 50 y 124 aparecen dos veces (un camino en dos piezas). La suma del campo `longitud` da ~1.221 km (el resumen JIIDE hablaba de 204–208 caminos y ~1.100 km).
- **CRS**: la respuesta declara `urn:ogc:def:crs:EPSG::4326` y redondea las coordenadas a **4 decimales (~10 m)**. El dato nativo es EPSG:25829 (ETRS89 / UTM 29N): con `&srsName=EPSG:25829` el mismo WFS devuelve coordenadas al décimo de milímetro (comprobado con `maxFeatures=2`). Para cualquier uso métrico hay que pedirlo así, no en 4326.
- **Campos** (todos presentes en las 278): `indice`, `nombre` (nombre del camino), `anchura` (0 en 169 de 278; 5–10 m en el resto), `longitud` (m), `inicio`, `fin` (texto: término municipal, otro camino, carretera o «acceso a parcelas»), `url` (ficha PDF por camino en `https://sig.caceres.es/fotosOriginales/CAMINOS/FICHAS_CAMINOS/<indice>.pdf`), `inicio_x`/`inicio_y`/`fin_x`/`fin_y`/`centro_x`/`centro_y` (ETRS89 / UTM 29N), `inicio_lat`/`inicio_lon`/`fin_lat`/`fin_lon`/`lat`/`long`.
- **Defectos del origen**: en las 278 features `fin_lat`/`fin_lon` repiten `inicio_lat`/`inicio_lon`, así que sirven solo `fin_x`/`fin_y`; hay al menos un `fin_x` con un dígito de más (`7340403`, índice 12, también en su ficha PDF).
- **Licencia leída en la página de origen**: el pie de `https://ide.caceres.es/descargas/movilidad-catalogo/` (página de descarga del conjunto, leída el 2026-11-27) dice «Contenidos liberados bajo licencia: Creative Commons Reconocimiento 4.0 — IDE Cáceres © 2026» (la misma página arrastra un pie antiguo con «Reconocimiento 3.0 — © 2016»). Es decir, **CC BY 4.0, atribución «IDE Cáceres»** (`confirmado` en la página de origen). En cambio, el CKAN de `opendata.caceres.es` dice «No se ha provisto de una licencia» y su metadato `licence` dice «No se aplican condiciones»: no es la licencia (lección de 0021). La ficha de datos.gob.es (CC-BY) queda como dato secundario.

### CA2 — ¿hay pérdida de traza, cancela u obra de acceso en los datos?: **no, solo trazados** (en local, 2026-11-27)

- **Ningún campo** del GeoJSON trata de pérdida de traza, cancelas, obras de acceso, cortes u ocupación (lista completa de campos en CA1).
- **Ningún valor** los menciona. Búsqueda en todos los campos de texto de `pérdid|traza|cancel|obra|cort|cerrad|vall|portill|usurp|ocupa|interrump|desapar`: solo coinciden topónimos («Valle Redondo», «Valle Cristóbal», «Cortijada de Casas Altas»). Los valores «acceso a parcelas» del campo `fin` (46 de 278) describen dónde termina el camino, no una obra de acceso.
- **Fichas PDF por camino** (muestra de 3: índices 12, 26 y 100, descargadas solo para verificar, no guardadas en el proyecto): índice, anchura estimada, longitud, inicio y fin con coordenadas ETRS89, nombre y dos mapas de situación con el trazado. **Sin apartado de incidencias**, pérdidas de traza ni obras de acceso. Con 3 de 274 fichas no se puede afirmar que ninguna lo tenga, pero el formato es una plantilla fija.
- Respuesta: **solo hay trazados**. Ningún nombre de persona ni referencia catastral copiados aquí.

### CA3 — canales de Extremadura (~13.000 pérdidas de traza, ~19.000 obras de acceso)

| Canal | Resultado |
|---|---|
| Resumen JIIDE 2023 (`dgterritorio.gov.pt/jiide2023/pdfs/resumos/27-ES_Resumen_FaustinoCordero.pdf`) | **descargado (211 KB, 2 págs.), texto no extraído** (sin herramienta de PDF en el entorno). Por sus enlaces es un resumen de autores del Ayuntamiento de Cáceres (`sig.caceres.es`, `visor.caceres.es/visor?map=6`, QGIS), no un documento de descarga de datos. Las cifras de Extremadura vienen de la historia, no se verificaron aquí. |
| datos.gob.es, API `apidata/catalog/dataset/title/caminos` (13 resultados) | **solo dos fichas de Cáceres**; ninguna de la Junta de Extremadura sobre pérdidas ni obras de acceso. La búsqueda es por título: un conjunto con otro título no saldría. |
| Búsqueda web (Junta de Extremadura, IDEEX, datos.gob.es) | sin conjunto descargable; solo el marco legal (art. 178 Ley Agraria de Extremadura: el catálogo oficial lo elabora la Consejería e incluye longitud, puntos inicial y final, denominación y anchura estimada) y presentaciones antiguas de IDEEX (2010, 2016), vistas en resultados, no leídas. |
| `visor.ideex.es` | **ilegible**: responde 200, pero es una aplicación Ionic/Angular que se pinta con JavaScript; sin navegador no se ve ninguna capa. **No equivale a que no existan.** |
| CICTEX | **no consultado**. |
| Catálogo de datos de la Junta (datos.gob.es) y PDF «Datos abiertos 2026» de `juntaex.es` | solo vistos en resultados de búsqueda; **no leídos**. |

Licencia de un conjunto de Extremadura: **no se encontró** (no se halló conjunto).

### Conclusión (CA4)

**Solo hay trazados.** El catálogo de Cáceres (CC BY 4.0, IDE Cáceres) da 274 caminos públicos aprobados que **deberían existir**, sin ningún dato de pérdida de traza, cancela ni obra de acceso, ni en el GeoJSON ni en la muestra de fichas. No es verdad conocida de cortes. Sirve, como mucho, de **control de recall de la capa de trazados**, no del método de cortes. En Extremadura no se encontró un conjunto descargable de pérdidas de traza, pero quedaron sin leer el visor IDEEX, CICTEX y la ficha de la Junta. Usarlo fuera de Madrid exigiría: la red del IGN y Catastro VT, que son nacionales; y un sustituto de las vías pecuarias de IDEM, que no tiene equivalente registrado en Extremadura (no se buscó, coste sin estimar). Además, pedir el WFS en EPSG:25829, no en 4326.

## Capa derivada de servidumbre de cauces (historia #250)

Fuente: colección `watercourse` de IDEE (IGN, CC BY 4.0, ver #247 y #257). La capa derivada `data/derived/servidumbre_cauces/<ine>.geojson` es **una aproximación** (eje + semianchura + 5 m), no deslinde ni zona de policía, y de uso interno hasta #251. Lleva la marca «Obra derivada de»; la cadena exacta de atribución con la tabla de `scne.es` queda para #251. La semianchura sale de `ancho_max`, o de `ancho_min` si falta, o es 0 (anotado en `anchura_usada`).

## Minuta MTN50 0606 Chinchón (1963): unidad de georreferenciación (historia #225)

Unidad `c0606-w1` (tipo `minuta_mtn50`, 1963, escala 1:25.000, ADR 0066), imagen `wms_render` de la capa `catastrones` de `https://www.ign.es/wms/primera-edicion-mtn` (mosaico reproyectado, no el original; cobertura y licencia en «Catastrones», #211). Umbrales de #221: RMSE LOO ≤ 15 m, residuo máximo ≤ 35 m.

- **Hecho**: la tubería (`historico ajuste`, `evidencia`, `cargar`) funciona con la unidad en `tests/fixtures/caminos/planimetrias/historico/c0606-w1/`. **Es sintética** (recorte real de `recorte_0606_1km_2mpx.png`; puntos y trazados inventados), como la de #62. Nada de ello está en `curated/historico/`.
- **Pendiente, tarea humana**: leer los puntos de control sobre la minuta y el PNOA, digitalizar los trazados y aprobarlos en una PR en `curated/historico/c0606-w1/`. Ningún agente marca aprobado. El test `[integración]` (`red`) de `test_historia_225.py` comprueba la descarga real del `GetMap`.

## Entrada humana: revisión de candidatos (`curated/candidatos/`) (historias #168 y #237)

No hay fuente externa: es entrada humana versionada en git, bajo la guardia de `curated/**` (ADR 0047 y su enmienda, el ADR 0068). Ningún agente marca `aprobado` ni `rechazado`. Son tres ficheros con formato cerrado. Se leen con stdlib, y los mensajes de error no repiten valores:

- `curated/candidatos/<ine>/revision.json` (#168): `{"municipio", "revisiones": [{"candidate_id", "review": "propuesto|aprobado|rechazado", "reviewed_by", "reviewed_at", "candidate_sha256", "review_note"}]}`. Sigue valiendo: cada entrada aprobada o rechazada cuenta como la revisión de su `reviewed_by` (origen `heredada`).
- `curated/candidatos/<ine>/revisiones/<usuario>.json` (#237): el mismo formato, una por revisora. `review` solo puede ser `aprobado` o `rechazado`, `reviewed_by` es obligatorio e igual al nombre del fichero, y cada `candidate_id` aparece una vez como mucho. El nombre cumple el patrón de usuario de GitHub. La misma persona no puede revisar dos veces un candidato, sin distinguir mayúsculas y tampoco entre `revision.json` y `revisiones/`.
- `curated/candidatos/revisoras.json` (#237, global): `{"revisoras": ["<usuario>", ...], "vigente_desde": "AAAA-MM-DD"}`. Con dos o más revisoras activas, la doble revisión es obligatoria. Sin el fichero, o con menos de dos, rige la transición (vale una sola revisión, «revisión simple»). **El repo no lo tiene todavía**: lo añadirá el fundador en su propia PR cuando haya dos revisoras.

Resolución: con dos aprobaciones vigentes, `aprobado` (`doble`); con dos rechazos, `rechazado` (`doble`); con una y una, `en_disputa` (no se publica y no caduca). La disputa la resuelve una tercera revisión, posterior y con nota, de un desempatador del ADR 0068 (`desempate`). Fixtures sintéticas: `tests/fixtures/candidatos_revision/` (#168) y `tests/fixtures/candidatos_doble/` (#237).

## SIGPAC de la Comunidad de Madrid: implementación de la capa interna (historia #239)

Implementación de la fuente verificada en #216 (sección «SIGPAC de la Comunidad de Madrid», más arriba, que no cambia), ADR 0069. Comando `sigpac-municipios`; capa derivada `data/derived/sigpac/<ine>.geojson` (EPSG:25830, fuera de git), **solo de uso interno**: nunca se publica (`redistribucion: solo_uso_interno`, licencia `asumido`).

- **Feed de dos niveles** (`confirmado`, 2026-11-29): `ds.cm_sigpac.xml` → la entrada con `inspire_dls:spatial_dataset_identifier_code` = `sigpac.<ine>` (título «Recintos SIGPAC de <NOMBRE> (<ine>)») → su `link rel="alternate"` al feed del municipio `dataset_feeds/sigpac.tm.<ine>.xml` → su único `link rel="section"` `type="application/x-shapefile"` al ZIP y su `<updated>`. Los 7 municipios del ámbito están en el feed. El feed de servicio sigue siendo el de #216 (358.671 bytes, sha256 `c289d729…d255f`); el feed de 28043 pesa 4.750 bytes (sha256 `7bf083c2…dcc89`). Fixtures: `tests/fixtures/sigpac/feed_servicio_extracto.xml` (cabecera real y entradas reales de 28013 y 28043, más una entrada sintética) y `feed_municipio_28043.xml` (copia del feed real).
- **Lista blanca**: geometría y `USO_SIGPAC`. Del DBF solo se leen los descriptores (para el desplazamiento de ese campo), la marca de borrado y los bytes de `USO_SIGPAC`; ningún otro valor se decodifica. Sin `DN_PK`, `POLIGONO`, `PARCELA` ni `RECINTO`. La fixture `recintos_sintetico.zip` (generada por `generar_zip_sintetico.py`) lleva los 20 campos reales y un campo señuelo inventado, y un test comprueba que nada de eso llega a lo escrito.
- **Huecos y reparación**: anillos horarios exteriores y antihorarios huecos; cada hueco al exterior más pequeño que lo cubre (o, si ninguno lo cubre entero, que contiene su punto representativo); sin anillo horario o con hueco huérfano, todo exterior. Geometría inválida: `make_valid`, solo partes de dimensión 2 y `reparado: true`; si no queda nada, descarte `geometria_invalida_no_reparable`. Forma nula: `geometria_vacia`; registro marcado como borrado: `registro_borrado`. Los usos vacíos o fuera de la tabla de #216 se conservan y se cuentan.
- **Caché**: los dos feeds y el ZIP en `data/raw` (caché cruda común, clave = URL sin `?`). Es inmutable: para pasar a una campaña nueva hay que **borrar a mano** las entradas del feed de servicio, del feed del municipio y del ZIP (o usar otro `--cache`); si no, se sigue leyendo la campaña cacheada.
- **Cifras del ámbito** (descarga del 2026-11-29, dato `2025-12-15T15:00:00Z` en los 7; `confirmado`):

| Municipio | sha256 del ZIP | Recintos | Reparados | Con huecos | Uso vacío | Usos fuera de la tabla de #216 | Descartados |
|---|---|---|---|---|---|---|---|
| 28013 Aranjuez | `f015d880…7b24f` | 7.132 | 2 | 265 | 0 | ninguno | 0 |
| 28019 Belmonte de Tajo | `a46f8237…e7479b` | 7.960 | 0 | 91 | 0 | ninguno | 0 |
| 28043 Colmenar de Oreja | `74dfc29a…04c46f` (el de #216) | 21.633 | 4 | 381 | 0 | ninguno | 0 |
| 28052 Chinchón | `59812d3e…0f58ff` | 22.730 | 9 | 598 | 0 | ninguno | 0 |
| 28157 Valdelaguna | `5128d695…a73af6` | 10.807 | 4 | 140 | 0 | `FF` (1) | 0 |
| 28170 Villaconejos | `62197e20…3f0827` | 6.999 | 0 | 97 | 0 | ninguno | 0 |
| 28180 Villarejo de Salvanés | `57f451bb…7baf92` | 23.622 | 7 | 311 | 0 | ninguno | 0 |

- La cifra de 28043 coincide con la de #216 (21.633). El código `FF` de Valdelaguna no está en la tabla de #216; su significado no se ha leído en esta pasada (`pendiente`) y #241 decide qué hace con él. El test `[integración]` de CA9 (`test_historia_239.py`, `red`) pasó con la red real el 2026-11-29.

## Servicios de terceros: Cloudflare (recepción de avisos) (historia #368)

No es una fuente de datos: es el servicio que recibe los avisos con foto (ADR 0064, opción c1; proveedor en el ADR 0077). Ninguna capa se publica desde aquí y no entra en la tabla «Resumen». Código en `infra/avisos-worker/`; despliegue solo manual del fundador (`docs/runbook-avisos.md`). Cifras releídas en su página primaria:

| Producto | Cifra | URL | Leída |
|---|---|---|---|
| Workers Free | 100.000 peticiones al día; 10 ms de CPU por petición; 50 subpeticiones; al pasar el límite diario, error 1027 | https://developers.cloudflare.com/workers/platform/limits/ | 2026-11-29 |
| Workers Paid | Mínimo de 5 $/mes por cuenta (no se activa sin decisión del fundador) | https://developers.cloudflare.com/workers/platform/pricing/ | 2026-11-29 |
| Workers Logs | Activado por defecto; 200.000 eventos al día y 3 días de retención en Free; `invocation_logs = false` | https://developers.cloudflare.com/workers/observability/logs/workers-logs/ | 2026-11-29 |
| R2 | 10 GB-mes, 1 M de operaciones de clase A y 10 M de clase B al mes, salida gratis; fuera de la capa gratuita 0,015 $/GB-mes, 4,50 $ y 0,36 $ por millón | https://developers.cloudflare.com/r2/pricing/ | 2026-11-29 |
| Suscripción a R2 | Se activa con un *checkout* en el panel; se factura el uso mensual. El *checkout* pide forma de pago (comprobado por el fundador el 2026-11-29) | https://developers.cloudflare.com/r2/get-started/ | 2026-11-29 |
| Ciclo de vida de R2 | Borrado «typically … within 24 hours» tras la caducidad; máximo de 1.000 reglas; `lifecycle add <BUCKET> [NAME] [PREFIX] --expire-days --jurisdiction` | https://developers.cloudflare.com/r2/buckets/object-lifecycles/ y https://developers.cloudflare.com/workers/wrangler/commands/r2/ | 2026-11-29 |
| Jurisdicción de R2 | `jurisdiction = "eu"` en el binding; no se puede cambiar tras crear el bucket; endpoint S3 `https://<account_id>.eu.r2.cloudflarestorage.com` | https://developers.cloudflare.com/r2/reference/data-location/ | 2026-11-29 |
| Turnstile | Gratis, 20 widgets, 10 nombres de host por widget; token de 300 s, de un solo uso y de hasta 2.048 caracteres; `siteverify` admite `idempotency_key` | https://developers.cloudflare.com/turnstile/plans/ y https://developers.cloudflare.com/turnstile/get-started/server-side-validation/ | 2026-11-29 |
| Claves de prueba de Turnstile | Secretos `1x…AA` (pasa), `2x…AA` (falla), `3x…AA` (ya usado); token `XXXX.DUMMY.TOKEN.XXXX`. Con un secreto de prueba, `siteverify` devuelve siempre `hostname = example.com` y sin `action`: no valen para el envío válido de la prueba manual, que usa un widget real con el host `localhost` | https://developers.cloudflare.com/turnstile/troubleshooting/testing/ | 2026-11-29 |
| Wrangler | Versión fijada `4.169.1` (la última en npm) | https://registry.npmjs.org/wrangler/latest | 2026-11-29 |

- **Datos que trata**: la foto ya reducida y sin metadatos, los campos del contrato `aviso@1` y, si se da, un correo (aparte, en `contacto/`). La IP solo como HMAC con secreto y fecha, en una clave que caduca en 1 día. Cloudflare trata la IP en su red como encargado; el DPA de la suscripción de autoservicio: `pendiente` (no verificado).
- **Datos que trata el aviso de uso** (historia #498, ADR 0098; no es fuente nueva): el contrato `aviso_uso@1`, todo cerrado y sin texto libre ni coordenadas: tramo publicado (`municipio`, `capa`, `trail_public_id`), `decada_desde` y `decada_hasta`, `modo`, `estado_actual`, roles `antes`/`ahora` de 0 a 2 fotos ya reducidas y sin metadatos, `mayor_14`, `consentimiento_cita` y, si se da, un correo (aparte, en `contacto/uso/`). Bajo `pendientes/uso/` y `contacto/uso/`, con las mismas reglas de ciclo de vida. Un contador más por origen, tramo y día, como HMAC de día, tramo e IP en `limite/<día>/uso/`.
- **Prueba real**: pasada por el fundador el 2026-11-29 contra el Worker de pruebas (CA8 de #368; detalle en el registro de `docs/runbook-avisos.md`). Envío válido `201`, con EXIF `400`, sin token y con token repetido `403`; ciclo de vida comprobado y observabilidad apagada. CPU del panel: p50 7,43 ms y p999 18,44 ms, por encima de los 10 ms de Workers Free; se resuelve antes de abrir los avisos ([#383](https://github.com/murcialito/paso-comun/issues/383)). El *checkout* de R2 pidió forma de pago y el fundador puso una tarjeta.

## Cloudflare Access: claves de firma del JWT (backoffice, #417)

No es una fuente de datos ni se cachea en `data/`: son las claves públicas con las que el Worker del backoffice (`infra/revision-worker/`, ADR 0078) vuelve a verificar el JWT de Access en cada petición. Despliegue solo manual del fundador (`docs/runbook-backoffice.md`).

| Qué | Detalle | URL | Leída |
|---|---|---|---|
| Validar el JWT de Access | Cabecera `Cf-Access-Jwt-Assertion` (la cookie `CF_Authorization` no está garantizada: no se lee); RS256; `iss` = `https://<equipo>.cloudflareaccess.com`; `aud` contiene el AUD de la aplicación; casar por `kid` y no fiarse de `public_cert`; la clave rota cada 6 semanas y la anterior vale 7 días más | https://developers.cloudflare.com/cloudflare-one/identity/authorization-cookie/validating-json/ | 2026-11-29 |
| Endpoint de claves | `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs`: devuelve `keys` (JWK con `kid`), `public_cert` y `public_certs`. Se usa **solo `keys`, por `kid`**; caché en memoria por isolate de 1 h, refresco por `kid` desconocido como mucho una vez por minuto, plazo de 3 s | (la misma página) | 2026-11-29 |
| `run_worker_first` | `boolean \| string[]`, por defecto `false`; la forma de lista exige Wrangler ≥ 4.20.0. Se usa el booleano `true`. `observability.enabled` es `true` por defecto en Workers nuevos y `preview_urls` no cambia si se omite: los dos se escriben | https://developers.cloudflare.com/workers/wrangler/configuration/ y https://developers.cloudflare.com/workers/static-assets/routing/worker-script/ | 2026-11-29 |

- **CSP del backoffice** (`img-src`): solo los hosts de los WMS oficiales ya registrados aquí: `https://www.ign.es` (PNOA actual e histórico, minutas y primera edición del MTN; secciones «PNOA — ortofoto actual e histórica» y «Catastrones»), `https://idem.comunidad.madrid` («Vuelos históricos de la Comunidad de Madrid») y `https://ovc.catastro.meh.es` (WMS de Catastro, «Catastro a una fecha», #236). La CSP casa por host, no por ruta. Un host nuevo lo añade la historia que lo necesite, con su entrada aquí y una nota en el ADR 0078.

## Capas WMS de la ficha del backoffice (historia #1004)

Dos capas de teselas WMS superpuestas en el mapa de la ficha del candidato y del indicio (solo backoffice, detrás de Access; nunca `site/`). Las carga el navegador al marcar la casilla, sin descargar ni guardar teselas; los hosts ya estaban en la CSP (`img-src`), así que no cambia ni la CSP ni `HOSTS_IMAGEN`. Decisión del fundador (2026-12-25): las referencias catastrales que el servicio estampe en la imagen se ven en el backoffice y en ningún otro sitio; nada de titularidad.

| Capa | Servicio | Parámetros | Atribución |
|---|---|---|---|
| Planeamiento | `https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wms` | WMS 1.1.1, `layers=VPLA_V_CLASIFICACION_REF_25`, `srs=EPSG:3857`, `image/png`, `transparent=true` | «CC BY 4.0 Comunidad de Madrid» (`AccessConstraints` del `GetCapabilities`) |
| Catastro | `https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx` | WMS 1.1.1 con `SRS` (1.3.0 falla), `layers=PARCELA,TXTPARCELA`, `srs=EPSG:3857`, `image/png`, `transparent=true`, sin `TIME` | «Cartografía catastral, Dirección General del Catastro» |

Verificado el 2026-12-25 pidiendo con `curl` la tesela de 256 px de Ciempozuelos (EPSG:3857, los mismos parámetros que envía `L.tileLayer.wms`) a cada zoom:

- **Catastro**: `PARCELA,TXTPARCELA` devuelve una imagen vacía (1,5 kB) hasta el zoom 14 y trae contenido desde el **zoom 15** (zoom mínimo útil). Salen los límites de parcela y, impresos, el número de parcela (en rústica polígono/parcela; en urbana manzana/parcela: p. ej. «01», «02») y el sello «© D.G. del Catastro». **No sale la referencia catastral de 20 caracteres** (no hay capa que la imprima; exigiría `GetFeatureInfo`, fuera de alcance).
- **Planeamiento**: trama de la clasificación del suelo con contenido de zoom 12 a 18 en esa zona; en el zoom 10 y en el 19 de esa tesela viene vacía. Se pinta con opacidad 0,6.
- Servicio en vivo: no se guarda ninguna tesela ni se versiona imagen alguna.
- **No verificado**: la ausencia de errores de CSP en un navegador (ver el runbook, «Capas de planeamiento y Catastro en la ficha»).

## Anchura legal curada de las vías pecuarias (historia #283)

Dato curado en `curated/vias_pecuarias/<ine>/anchuras.json` (ADR 0073): la transcripción de las cuatro disposiciones de «Órdenes de clasificación leídas en el BOE — historia #281» (más arriba), con su orden, su estado y su procedencia (BOE, PDF, fecha de descarga 2026-11-27, condiciones de reutilización del BOE, uso interno). Ficheros: 28052, 28170 y 28180. Los otros cuatro municipios del ámbito no tienen fichero: «sin orden localizada en las fuentes consultadas» (#282, #284).

- **Comprobado contra la imagen del PDF** (2026-11-29, `tests/fixtures/caminos/boe_BOE-A-*.pdf` leídos con la herramienta de PDF): los nombres de las 17 vías y las 20 anchuras, la frase de deslinde de Chinchón, Villarejo 1969 y Villaconejos, y su ausencia en la modificación de Villarejo de 1974. La imagen de Chinchón dice «Vereda de Molincaldo» (la IDEM dice «Vereda del Molino Caido»); la de Villarejo 1969, «Vereda del Cañuelo» (el texto extraído dice «Cañweio»).
- **Estados**: 17 `pendiente_de_deslinde`, 1 `fijada_en_orden` (Vereda de las Asperillas, primer tramo, 33,43 m, modificación de 1974), 1 `variable_con_minimo` (Colada Toledana, mínimo 6 m) y 1 `sin_anchura_en_orden` (Vereda de las Asperillas, segundo tramo). Las superficies de los abrevaderos y descansaderos de Chinchón no entran.
- **Asociación con la IDEM** (comando `anchuras-legales`, nombre normalizado y tramo exactos, sin parecido aproximado). Resultado del pipeline real (adapter + recorte de #36 + asociación) sobre las fixtures `wfs_getfeature_bbox_municipio_<ine>.xml`, 2026-11-29; coincide con el oráculo del diseño:

| Municipio | casada | ambigua | sin_casar | huerfana |
| --- | --- | --- | --- | --- |
| 28052 Chinchón | 9 | 0 | 7 | 3 |
| 28170 Villaconejos | 2 | 0 | 0 | 0 |
| 28180 Villarejo de Salvanés | 4 | 0 | 0 | 2 |
| 28043 Colmenar de Oreja (sin orden) | 0 | 0 | 15 | 0 |
| 28013 Aranjuez (sin orden) | 0 | 0 | 19 | 0 |
| 28019 Belmonte de Tajo (sin orden) | 0 | 0 | 0 | 0 |
| 28157 Valdelaguna (sin orden) | 0 | 0 | 0 | 0 |

- **No casadas en Chinchón**: los 4 `Abrevadero-Descansadero` (anejos: la orden da superficie, no anchura) y 3 sin coincidencia: «Vereda del Molino Caido» y «Senda Galiana o Cañada de las Merinas», tramos 1º y 2º. Huérfanas: «Cañada Galiana», tramos 1 y 2, y «Vereda de Molincaldo». En Villarejo, huérfanas «Vereda de las Esperillas» (orden de 1969) y «Colada Toledana» (la IDEM solo trae una «Vereda Toledana» con otro `CD_MUNI`, que no se asocia); «Vereda de las Asperillas» casa con la modificación de 1974 por nombre exacto.
- **Hallazgo, sin corregir aquí**: «Cañada Galiana» / «Senda Galiana o Cañada de las Merinas» y «Molincaldo» / «Molino Caido» no casan por nombre exacto. Una tabla de equivalencias curada con revisión humana sería otra historia. No se ajustó ningún nombre para que casen.
- `Abrevadero-Descansadero` entra en la tabla de papeles como `anejo` (los 4 tramos reales de Chinchón). `Colada-Abrevadero` (solo 28132, fuera del ámbito; 2 piezas en la capa de Chinchón, 2813203 y 2813204, franjas lineales de 4-6 m de ancho medio y 0,9-8 km) entra como `via` con #477 (enmienda del ADR 0029; lectura de la geometría y del nombre, no de una norma).
- La anchura es dato de la orden: no prueba ninguna ocupación ni que el camino exista hoy con esa anchura. No se publica (uso interno) y el comando no escribe ningún fichero.
- **Publicada desde #469 (ADR 0093)** como campo `anchura_legal` de cada vía de `site/datos/vias.json`: solo la cifra, el estado y la cita de la orden (identificador, tipo, fecha, URL de la ficha y del PDF, fecha de descarga, licencia y atribución del BOE literales), nunca el texto de la orden. Resultado de `publicar-vias` con la caché de la IDEM descargada el 2026-12-01 (igual que con las fixtures): 14 vías `con_cifra`, 1 `sin_anchura_en_orden` (Vereda de las Asperillas, tramo 2), 0 `variable_con_minimo`, 0 `ambigua` y 52 `sin_dato`; las 15 casadas de la tabla de arriba (fijado en `test_historia_469.py`, CA9). Órdenes citadas: BOE-A-1969-49149, BOE-A-1972-46448, BOE-A-1974-44784 y BOE-A-1974-44786. El resto de `vias.json` no cambia salvo las fechas de descarga.
- **Anchura oficial en la ficha de inventario (historia #290, ADR 0085)**: el `id` de cada feature publicada de `vias_pecuarias` es el `CD_VP` de la IDEM, y su prefijo de cinco cifras coincide con `CD_MUNI` en las 170 features de `tests/fixtures/livestock_trails/*.xml` (test de CA15 de #290). La ficha decide la pertenencia al municipio con ese prefijo: una pieza de un término vecino (p. ej. `2813201` «Cordel de la Galiana» en la capa de 28052) nunca se asocia con la orden del municipio. Es un patrón observado, no documentado por la IDEM. Oráculo con la capa publicada de 28052 y su orden: 9 piezas con anchura de la orden, 8 con el tope de la ley y 6 sin dato (los 4 abrevaderos-descansaderos, «Colada Cochinera» de 28091 y la «Colada y Abrevadero de la Raya de Chinchón» de 28132).

## Estado jurídico curado de las vías pecuarias (historia #390)

Dato curado en `curated/vias_pecuarias/<ine>/estado_juridico.json` (ADR 0082), hermano de `anchuras.json`: por vía, los actos de clasificación, deslinde (inicio, información pública, aprobación), amojonamiento y antecedente municipal, cada uno con su disposición, su fecha y su alcance por tramo de la IDEM. Lo lee el comando `estado-juridico-vias`, que solo imprime. Uso interno: no se publica (eso es #399, con el visto bueno del fundador). Los PDF de las disposiciones siguen en la caché cruda interna `data/raw/bocm_deslindes/` y `data/raw/bopm/` (`publicable: false`, porque las resoluciones nombran a particulares que alegaron) y no entran en git; del texto solo se guardan datos de cita: identificador, fechas, tipo de acto y tramo descrito.

Estado de los ficheros: **pendiente de transcribir** (`pendiente-local`). Los escribe y los comprueba una persona contra los PDF de la caché interna, en la misma PR de #390; el agente no escribe en `curated/**`. Hasta entonces, todos los municipios salen «fichero: no» y sus tramos `sin_datos`.

### Método de búsqueda

- **BOCM** (desde 1983; su buscador solo devuelve resultados desde 2009): búsqueda avanzada `https://www.bocm.es/advanced-search?search_api_views_fulltext_1=<término>` con **frase exacta** (el término entre `%22`) y con el nombre de cada vía del ámbito junto a su municipio. Como en #282, un resultado solo vale como negativo si el control positivo sale el primero (Chapinería, Orden 3/2011, con frase exacta); el texto libre no sirve para afirmar ausencias. Cada disposición se comprobó en el XML hermano del PDF (`https://www.bocm.es/boletin/CM_Orden_BOCM/AAAA/MM/DD/<id>.xml`, leído el 2026-11-29: título, fecha, acto y tramo; no se copió ningún nombre). La URL canónica del PDF es la de `url_pdf` del XML, con la extensión en mayúsculas (`…/BOCM-20130417-22.PDF`). El campo `fecha_disposicion` de esos metadatos viene vacío: la fecha del acto se toma del texto y es distinta de la de publicación (la del identificador).
- **BOPM** (Boletín Oficial de la Provincia de Madrid, 1833–1983), digitalizado en la **Biblioteca Digital de Madrid** (`https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/bib/554.do`): buscador a texto completo sobre el **OCR** (`POST /bib/results.do` con `busq_general`, `ocr=true` y `queryType=TEXT`; admite frases entre comillas). Control positivo: 62 números con «deslinde de las vías pecuarias» y 196 con «clasificación de las vías pecuarias», entre 1863 y 1981. Los candidatos salieron de combinar «deslinde», «amojonamiento» o «pecuaria» con «término municipal de <municipio>», y el nombre de cada vía con su municipio. La descarga de cada número pide captcha y la hizo el fundador a mano (comentario del 2026-11-29 en #366); cada coincidencia se comprobó en la imagen de la página, no solo en el OCR. De los 10 números descargados, 6 no tratan de vías del ámbito.

### Disposiciones verificadas (2026-11-29)

| Disposición | Acto (fecha en el texto) | Vías y tramo según el texto |
| --- | --- | --- |
| BOCM-20100826-21 (BOCM n.º 204) | acuerdo de iniciación del deslinde, 5-07-2010 | Vereda del Cañuelo y Vereda de San José (Villarejo de Salvanés); no identifica tramos |
| BOCM-20120726-25 (BOCM n.º 177) | resolución de información pública, 25-06-2012 | Cañuelo y San José; no identifica tramos |
| BOCM-20130417-22 (BOCM n.º 90) | resolución de aprobación del deslinde, 8-03-2013 | Cañuelo y San José; no da puntos de inicio y fin |
| BOCM-20100420-5 (BOCM n.º 93) | acuerdo de información pública, 8-02-2010 | Vereda de las Asperillas (Villarejo de Salvanés), desde la raya de Fuentidueña de Tajo hasta la zona concentrada de Villamanrique de Tajo (paraje Barranco de San Pedro) |
| BOCM-20110114-14 (BOCM n.º 11) | resolución de aprobación del deslinde, 3-12-2010 | Asperillas, mismo tramo |
| BOPM de 31-05-1913, p. 3 (id propio `BOPM-19130531-p3`) | extracto de sesiones del Ayuntamiento de Colmenar de Oreja de febrero de 1913: se designa una comisión para deslindar la vereda de la Mesa | Vereda de la Mesa (Colmenar de Oreja); es un **antecedente** (acuerdo municipal de deslindar), no un deslinde aprobado |

- **Qué tramo de la IDEM es el deslindado de las Asperillas no se puede saber con el texto**: la IDEM tiene dos tramos («Vereda de las Asperillas.(Tramo 1)» y «.(Tramo 2)», `2818003,1` y `2818003,2`); la modificación de 1974 sitúa el primero «entre los términos municipales de Villarrubia de Santiago y Villamanrique de Tajo» y el segundo con «recorrido rectificado», y el deslinde va «desde la raya de Fuentidueña». Lo decide quien transcribe con el PDF y su plano; si no puede, el acto va con `alcance: "sin_tramo_asignado"` y los dos tramos salen `deslinde_sin_tramo_asignado`.
- Las clasificaciones de Chinchón, Villaconejos y Villarejo de Salvanés ya están en `anchuras.json` (#281, #283); un acto `clasificacion` las cita por identificador y no las copia.

### Canales consultados y no consultados

| Canal | Estado |
| --- | --- |
| BOCM, búsqueda avanzada (2009 en adelante) | consultado, con frase exacta y control positivo (#282, #366) |
| BOPM en la Biblioteca Digital de Madrid (1833–1983) | consultado sobre el OCR, con control positivo y comprobación en la imagen (#366) |
| BOCM de 1983 a 2009 | no se pudo consultar: el buscador solo devuelve resultados desde 2009 y no hay otro canal leído (#282) |
| Archivo municipal de Colmenar de Oreja (actas de 1913, expediente del deslinde de la Vereda de la Mesa) | no se pudo consultar: no está en línea; la consulta es externa y la decide el fundador |
| Archivo Regional de la Comunidad de Madrid | no se pudo consultar: no está en línea |
| Fondo Documental de Vías Pecuarias | no se pudo consultar: solicitud pendiente (borrador en #284) |

Con estas búsquedas no se localizó ningún deslinde de vía pecuaria en el BOPM para Aranjuez, Belmonte de Tajo, Villaconejos, Villarejo de Salvanés ni Valdelaguna. **La ausencia no está comprobada**: «no localizado» describe lo buscado, no lo que hay, y los canales de arriba que no se pudieron consultar pueden tener deslindes que aquí no constan. Por eso el dato tiene un estado propio para la ausencia (`clasificada_sin_deslinde_localizado`, `sin_datos`) y nunca la deduce de que falte una entrada.

### Antecedente de la comarca (solo contexto)

Fuera del ámbito, el BOPM recoge que la clasificación de Perales de Tajuña (orden de 13-10-1962, BOPM de 19-11-1962) se hizo «tomando como base los deslindes y amojonamientos practicados en las vías pecuarias los años 1862 y 1904», y la de Titulcia (orden de 25-10-1962, BOPM de 24-11-1962) cita un expediente de señalamiento de servidumbre de vías pecuarias de 1862. Sugiere una campaña de deslindes en la zona en 1862 y otra hacia 1904; si alcanzó a los municipios del ámbito, sus expedientes estarían en los archivos de la tabla anterior. **No se cura como dato de ninguna vía del ámbito.**

### Página «Las vías de la comarca» (historia #530)

Lo que publica `site/divulgacion/vias-de-la-comarca.html`: estado jurídico y anchura copiados de `site/datos/vias.json` (textos aprobados de #399) y, como único antecedente documental, la BOPM de 31-05-1913, p. 3 (leída sobre su OCR y comprobada en la imagen en #366; descargada el 2026-11-29). **No se publican** los deslindes de 1862 y 1904: solo se conocen por la cita de las órdenes de clasificación de 1962 (BOPM) y su documento primario no se ha leído; tampoco se publica nada del archivo municipal ni del expediente de 1913 (no consultables en línea).

**Desde #1132 (ADR 0182)** `divulgacion/vias-de-la-comarca.html` es una redirección estática a `/vias/` («Las vías»), que genera `publicar-pagina-vias` en `site/vias/` desde `site/datos/vias.json`, `indice.json` y `relatos.json`, sin fuente ni dato nuevos. Dónde queda cada dato de la página antigua: el nombre, el tipo, los municipios y los km de cada vía, en `/vias/<ine>/`; el estado jurídico (con el inventario de la Comunidad de Madrid, datos a mayo de 2026, y las órdenes del BOE y resoluciones del BOCM que cita cada acto) y la anchura legal, en la ficha de la vía del mapa (`vias.json`); el antecedente de la BOPM de 31-05-1913, p. 3 (URL canónica, fecha del documento y fecha de consulta 2026-11-29) y los «no localizado», en el relato de la Vereda de la Mesa (`relatos.json`); la Senda Galiana, en el relato del Cordel de Titulcia o de la Senda Galiana y en la ficha de las dos partes de la Cañada de las Merinas; el enlace a «La historia de la red», en `/vias/`. Se mantiene que los deslindes de 1862 y 1904 no se publican.

### Licencias

- **BOCM**: su aviso legal (`https://www.bocm.es/aviso-legal`, leído el 2026-11-29) no publica condiciones de reutilización. Solo se guardan datos de cita, con procedencia de uso interno (`Redistribution.INTERNAL_ONLY`) y la licencia literal `BOCM_LICENSE`.
- **BOPM**: la ficha de la publicación en la Biblioteca Digital de Madrid (`bib/554.do`) lo declara «Obra de dominio público» (Public Domain Mark 1.0). Aun así el dato se guarda de uso interno hasta #399.
- **BOE** (clasificaciones): las condiciones de reutilización del BOE, como en #283.

### Publicación de los datos de cita (historia #399, ADR 0088)

Desde #399, `publicar-discrepancias` publica en la ficha de cada indicio sobre vías pecuarias el estado jurídico con textos aprobados por el fundador y, de cada disposición del BOE, el BOCM y el BOPM, **solo sus datos de cita**: tipo de acto, fecha, cita (identificador del BOE o del BOCM; «BOPM de d-mm-aaaa, p. N») y URL canónica. Nunca el texto del documento ni `tramo_descrito`. La procedencia de cada disposición, con su licencia literal, va al bloque `estado_juridico` del `.procedencia.json`; los documentos siguen sin redistribuirse (`Redistribution.INTERNAL_ONLY` en el dato curado). No hay fuente nueva.

Desde #523 (ADR 0103), `publicar-vias` publica lo mismo en cada vía de `site/datos/vias.json` (campo `estado_juridico`, un elemento por vía, «Sin datos de estado jurídico» sin fichero, sin pareja exacta, anejo o fuera del ámbito) y el bloque `estado_juridico` de `vias.json.procedencia.json` con las disposiciones citadas. **Solo datos de cita**, como en #399; no hay decisión de licencia nueva. Recuentos con el dato curado del 2026-12-02 y la caché de las fixtures: deslindada 2 (Cañuelo y San José, 28180), deslinde sin tramo asignado 2 (los dos tramos de las Asperillas, 28180), antecedente sin deslinde aprobado 1 (Vereda de la Mesa, 28043), sin datos 62; 8 disposiciones citadas (5 BOCM, 2 BOE, 1 BOPM).

## Cartografía vectorial en Shapefile (Catastro, historia #299)

Historia #299 (feature #298, ADR 0075). Misma fuente que #37 (Catastro) con un mecanismo nuevo: la descarga por provincia de la Sede Electrónica. Exige certificado o Cl@ve y la acepta solo el fundador; vive en `data/raw/catastro_shapefile/` (fuera de git) y es de **uso interno**: «Licencia de descarga de productos catastrales» (DGC, 2011), la misma que se resume arriba para los servicios de datos no protegidos (sin difusión de la información original). Lleva referencias catastrales en `REFCAT`, `PCAT1`/`PCAT2` y en `MASA` + `PARCELA`. Ningún agente la puede abrir. Estado de toda la sección: **pendiente de verificar con la descarga**.

Documentos leídos el 2026-11-29 (texto extraído con `pypdf`; las citas se copian de ese texto):

- «Modelo de datos de cartografía vectorial (formato Shapefile)», versión 2.0 (27-06-2014), 23 páginas: https://www.catastro.hacienda.gob.es/ayuda/manual_descriptivo_shapefile.pdf
- «Descargas de Cartografía en Formato Shapefile. Manual del Usuario», versión 1.2 (28-12-2023), 12 páginas: https://www.catastro.hacienda.gob.es/ayuda/manual_descargas_shapefile.pdf

Lo que dicen los documentos (`leído`, no comprobado con una descarga):

- **Entrega** (manual de descarga, pp. 8-12): por provincia y tipo, «Urbana sin historia» o «Rústica sin historia». El ZIP de petición se llama `<fecha y hora>_PETICION_DESCARGA_SHA.zip` y contiene ficheros como `40_UA_23062023_SHP.zip` (provincia, `UA`/`RA`, fecha de generación `DDMMAAAA`, `SHP`). «Se genera una carpeta por municipio». Se actualizan «la primera semana de febrero y la primera semana de agosto». Recomienda 7-Zip para descomprimir. El manual **no** habla de volúmenes partidos (`.z01`); el comando los trata como problema por si aparecen.
- **Tablas** (modelo, pp. 5-12): 14 con descripción de campos (`ALTIPUN`, `CARVÍA`, `CONSTRU`, `EJES`, `ELEMLIN`, `ELEMPUN`, `ELEMTEX`, `ERRLIN`, `HOJAS`, `LIMITES`, `MAPA`, `MASA`, `PARCELA`, `SUBPARCE`).
- **`PARCELA`** (p. 11): `NINTERNO, MAPA, DELEGACIO, MUNICIPIO, MASA, HOJA, TIPO, PARCELA, REFCAT, COORX, COORY, VÍA, NUMERO, NUMERODUP, NUMSYMBOL, AREA, FECHAALTA, FECHABAJA, PCAT1, PCAT2`. Sin campo de titularidad. `TIPO`: U, R, D y X («Domínio público y ajustes topográficos (parcela 09000)»).
- **Parcelas `09000`** (p. 5): «no existen en realidad y son un artificio necesario dentro del sistema de información geográfica catastral para conseguir la continuidad de la cartografía rústica. Deben ser ignoradas». Lo mismo para `SUBPARCE`.
- **Clase de cultivo** (p. 2, control de versiones): la v2.0 elimina la descripción de «Rucultivo y Rusubparcela», cuyos datos «se suministran el el formato CAT». `SUBPARCE` no trae la clase `VT`, así que el Shapefile **no reproduce el filtro de #37**; la comparación es de la serie de números > 9000, no de caminos.
- **`ELEMLIN`, `ELEMTEX`, `EJES`** (pp. 7-8): sin `DELEGACIO` ni `MUNICIPIO`; el municipio sale de la carpeta. `ELEMTEX.ROTULO` es texto de 32 caracteres. Anexo II (pp. 16-21): `060402` «Margen de Camino, vía pecuaria», `060404` «Eje de Camino, vía pecuaria», `030102` «Curso fluvíal» (sic), `189803` «Texto de camino», `189203` «Texto de parajes y comarcas», `189401` «Texto de número de policía parcela».
- **Historia** (anexo III, pp. 22-23): `FECHAALTA`/`FECHABAJA` numéricas `AAAAMMDD`; un elemento vigente tiene `FECHABAJA = 99999999`; mientras un expediente no se cierra, «los cambios que se realizan tienen sumados mil años a la fecha real» (`FECHAALTA = 3AAAMMDD`).

Pendiente de verificar con la descarga (el comando lo informa):

| Dato | Estado | Cómo lo dice el informe |
|---|---|---|
| CRS de cada capa (¿EPSG:25830?) | `pendiente` | CRS del `.prj` y EPSG reconocido por capa |
| Estructura de carpetas dentro del ZIP | `pendiente` | ruta de cada unidad (`a.zip!/b/c`) |
| Codificación de los `.dbf` | `pendiente` | `.cpg`, byte de idioma o «asumido» por capa |
| Presencia de `.prj`, `.cpg`, `.shx` | `pendiente` | «faltan:» por capa |
| Si «sin historia» deja todo con `FECHABAJA = 99999999` | `asumido` | «no vigentes» de `PARCELA` |
| Si las parcelas `09000` aparecen también en INSPIRE (pregunta 5 de #298) | `pendiente` | «INSPIRE, número exactamente 9000» con `--comparar` |
| Coincidencia de la serie > 9000 con la caché de #37 | `pendiente` | sección de comparación |

**Campos reales de las 15 capas (historia #981, ADR 0167; inspección local del 2026-12-24, solo nombres de campo, sin leer registros).** Abarca todos los ZIP de `data/raw/catastro_shapefile/` (foto provincial del 14-08-2026 y los históricos por municipio del 23-01-2026, con ZIP anidados). Ningún campo de titularidad en ninguna capa. Primera lista (la sesión principal dijo que 12 capas casaban con el modelo) era demasiado estrecha: el CA10 sobre los datos reales mostró que casi todas las capas traen además `DELEGACIO`, `MUNICIPIO`, `REFCAT`, `EJERCICIO`, `NUM_EXP`, `CONTROL` (y `ELEMPUN.ATRIBUTO`, `ELEMTEX.VIA/PCAT1/PCAT2`, `MAPA.PRECISION/REFCAT`, `HOJAS.REFCAT`…). La lista admitida por capa (`UPLOAD_FIELDS` en `domain/catastro_shapefile_model.py`, exactamente lo observado; `MODEL_FIELDS` queda solo para el informe) es la que `datos-privados comprobar-fuente` exige. `RUCULTIVO` (tabla de códigos de cultivo): `DELEGACIO, CC, DENOMINA, VUE_PIES, REGADIO`. `RUSUBPARCELA` (cultivo e intensidad productiva de cada subparcela): `DELEGACIO, MUNICIPIO, REFCAT, PCAT1, PCAT2, HOJA, MASA, PARCELA, SUBPARCELA, TIPOSUBP, CC, IP, SUPERFICIE`. Extensiones encontradas: `.zip`, `.dbf`, `.prj`, `.shp`, `.shx`, volúmenes `.z01`-`.z03` y entradas de directorio; ningún `.cat`, `.csv` ni `.xlsx`. Dos ZIP anidados (unos 128 MB y 34 MB) son partes de un ZIP partido en volúmenes y no se leen sueltos. En `28_14082026/original/` los volúmenes de un juego están repartidos entre ZIP exteriores de petición (`…PETICION_DESCARGA_SHA.zip`) y junto a ellos están los unidos `*_completo.zip`: `comprobar-fuente` cubre ese juego si el directorio central del último volumen casa con un ZIP unido del lote.

Cómo verificarlo: `catastro-shapefile-informe` (en local, solo stdout, sin red; ver CLAUDE.md), con `--municipio 28043` y `--comparar data/raw/catastro`. El fundador pega el informe en #299 y se anota aquí; los rótulos de ejemplo se revisan antes de pegarlos.

## Hojas de renovación del Catastro: lectura de la imagen, localizador de cruces y datum (historia #307, ADR 0074)

Piezas de lectura de las hojas de la 2.ª y la 3.ª renovación (sección «Catastro histórico de rústica», más arriba, que no cambia). **Solo uso interno**: la imagen de trabajo va a `data/derived/catastro_historico/<ine>/trabajo/<sha256>.jpg`, nunca a `site/` ni a git. Las fixtures (`tests/fixtures/catastro_historico_cuadricula/`) son **sintéticas**: una rejilla inventada, sin nada del Catastro. Los agentes no leen las hojas reales; qué traen de verdad (¿un único JPEG `DCTDecode`?) lo dirá la primera pasada local de #308 (riesgo R1 del diseño: si no es DCT, `extraer` falla nombrando el motivo y otra historia decide).

- **Operaciones ED50 → ETRS89 que ofrece `TransformerGroup("EPSG:23030", "EPSG:25830", always_xy=True)`** (PROJ 9.8.1, pyproj 3.8.0, entorno de CI, 2026-11-29): disponibles `(10)` (2,0 m), `(7)` (1,5 m), `(1)` (1,0 m), `(8)` (1,5 m), `(5)` (1,0 m) y «Ballpark» (sin precisión); **no disponibles** `(12)` y `(16)` (0,2 m: las mallas NTv2 no vienen en las ruedas). Por eso la operación se fija a mano (EPSG:1632, «(7)») con una tubería PROJ literal y no se deja que pyproj elija.
- **Oráculo del datum** (punto 468000, 4437000 en EPSG:23030): EPSG:25830 = (467890,5634581517; 4436792,4438126209), desplazamiento (−109,4365 m; −207,5562 m), **234,6 m** de módulo. La tubería literal coincide con la operación «(7)» de `TransformerGroup` a 0,000 m. Lo comprueba `test_historia_307.py::test_ca5_*`.
- **`extraer`**: `catastro-historico extraer --pdf <ruta> --ine <ine> [--salida data/derived/catastro_historico]` copia el flujo JPEG tal cual (sin recodificar) e imprime `pdf_sha256`, `imagen_sha256`, tamaño, `/Rotate` y ppp. Rechaza, con el motivo y sin escribir: cero o varias imágenes, `/JPXDecode`, filtros encadenados, `/Decode`, cifrado, EXIF distinto de 1 y más de 200 Mpx.
- **Localizador**: respuesta = mínimo de la oscuridad media de los cuatro semibrazos (t = 3…24 px) menos la mediana de la ventana; mínimo 0,5. Sobre las hojas sintéticas: error ≤ 0,14 px en recta y girada 180° y ≤ 0,02 px con giro de 1,5°, desde desplazamientos de hasta 20 px (radio de búsqueda 25 px); línea sola, «T» y esquina dan `None`.

### Encaje de las hojas de renovación de Colmenar (historia #308)

`catastro-historico encaje [UNIT_ID ...] [--todas]` encaja cada hoja por la cuadrícula UTM impresa desde dos anclas declaradas en `curated/catastro_historico/<unit_id>/` y escribe el informe **interno** `data/derived/catastro_historico/<ine>/<unit_id>.encaje.json` (nunca en `site/`). Ajusta las dos hipótesis de datum (declarada y alternativa) con los mismos cruces; solo la comprobación independiente sobre PNOA (`comprobacion.csv`, ≥ 3 puntos) las distingue, porque el RMSE de los cruces sale igual con las dos (hallazgo del diseño de #305). Si la comprobación prefiere la alternativa, el veredicto es negativo (CA13).

Sobre las hojas sintéticas (`tests/fixtures/catastro_historico_cuadricula/curated/`): 12 de 12 cruces retenidos, RMSE ≈ 0,05 m, giro 180,00° y 1,50° detectados, el cruce desplazado 20 px se descarta (LOO 12,78 m > 4,10 m) y la comprobación da 0,03 m con EPSG:23030 frente a 234,63 m con EPSG:25830.

**Hipótesis elegida por producto (CA8)**: ejecución local del 2026-11-29, hecha por Claude Code a petición del fundador. Sobre los datos descargados el 2026-11-27 (`data/raw/catastro_historico/28043/`, extraídos en `extraido/`), con PNOA 2023 (`pnoa-historico`, capa `PNOA2023`) como referencia de la comprobación. La entrada de cada hoja está en `curated/catastro_historico/28043-3R-POL12/` y `28043-3R-POL20/`. Detección: `puntuacion_minima` 0,2 y `brazo_px` 18, porque las cruces reales son más finas y claras que las sintéticas y con 0,5 no se encuentra ni el ancla. La aprobación de cada hoja (`aprobacion.json`) queda pendiente del fundador.

**La 2.ª renovación no se puede encajar por la cuadrícula**: ninguna de sus 83 hojas lleva cruces ni marcas en el margen, solo las coordenadas escritas como texto junto al borde. Su encaje, con puntos de control sobre PNOA, queda para [#384](https://github.com/murcialito/paso-comun/issues/384). El fundador decidió el 2026-11-29 cerrar CA8 con la 3.ª.

| Producto | Hipótesis (menor residuo) | Fecha | Hojas encajadas | RMSE comprobación declarada / alternativa | Qué trae cada PDF (riesgo R1) |
|---|---|---|---|---|---|
| 2R | no aplicable (sin cuadrícula impresa; #384) | 2026-11-29 | ninguna (revisadas las 83) | — | Un único JPEG `DCTDecode` por PDF, de 6.691 a 7.023 × 5.046 a 5.098 px, 200 ppp y `/Rotate` 0 (los 85 ficheros del 7z: 83 hojas, el distribuidor, de 6.706 × 9.457 px, y una hoja de la 1.ª renovación metida por error) |
| 2R (puntos de control sobre PNOA, #384) | EPSG:23030 (confirmada con el margen) | 2026-11-30 | ninguna: el polígono 12 sale **no aceptable** (9 de 10 puntos retenidos, RMSE 3,11 m, RMSE LOO 5,01 m > 3,00 m) | 6,06 m con 3 puntos (máximo 7,82 m) / —; margen: 0,19 a 2,13 m con EPSG:23030 frente a 107 a 207 m con EPSG:25830 (una lectura a 18,77 m) | Método `encaje_hoja_puntos@1` (ADR 0079): afín directa a EPSG:25830 con ≥ 6 puntos de control medidos sobre PNOA y ≥ 3 de comprobación independientes, con los umbrales de la 3.ª. La hipótesis de datum solo se comprueba con las coordenadas del margen (`margen.csv`, tolerancia 10 mm de papel); estado de la comprobación: **no confirmada** con los umbrales actuales (antes `pendiente-local`) |
| 3R | EPSG:23030 | 2026-11-29 | polígonos 12 (29 de 48 cruces retenidos, RMSE 1,11 m) y 20 (30 de 54, RMSE 0,61 m) | 2,98 / 234,59 m (pol. 12); 2,91 / 234,92 m (pol. 20); 3 puntos por hoja | Un único JPEG `DCTDecode` por PDF, de 6.623 a 7.011 px de ancho y de 5.049 a 9.892 px de alto, 200 ppp y `/Rotate` 0 (34 ficheros). La hoja del polígono 5 está escaneada girada 180° |

La 3.ª renovación está en ED50 / UTM 30N: con los puntos de comprobación, el residuo es de unos 3 m con EPSG:23030 y de unos 235 m con EPSG:25830.

**Primera hoja real de la 2.ª renovación (#384)**: ejecución local del 2026-11-30, hecha por Claude Code a petición del fundador, sobre la hoja del polígono 12 (`curated/catastro_historico/28043-2R-POL12/`). Se midieron 10 puntos de control sobre PNOA 2006 (`pnoa-historico`, capa `PNOA2006`, el vuelo más cercano a la hoja): cruces de caminos, el centro de un edificio aislado y vértices de lindes que siguen en el terreno. Uno se descartó (`detalle_cambiado`: el ramal se ha desplazado), así que se usaron 9, en 3 cuadrantes y con un reparto de 0,76. También se midieron 3 puntos de comprobación independientes y 4 lecturas del margen. Resultado: RMSE 3,11 m, residuo máximo 4,47 m, RMSE LOO 5,01 m y comprobación 6,06 m (máximo 7,82 m), así que el veredicto es **no aceptable** con los umbrales de la 3.ª (3 m y 7 m a 1:5000). El margen **confirma ED50** (EPSG:23030): tres de las cuatro lecturas quedan a menos de 2,2 m del ajuste, frente a 107–207 m con EPSG:25830. El error no viene del datum ni de la afín, sino de la lectura: casar una linde catastral con el borde de un campo ronda los 3–4 m, el riesgo R4 del diseño. Por decisión del fundador, los umbrales no se cambian en #384. Fijar umbrales propios para la 2.ª, o medir puntos mejores, queda para una historia aparte. Quién midió (aclaración del fundador en #384, 2026-11-30): los puntos de control, de comprobación y del margen los midió Claude Code en local el 2026-11-30, a petición del fundador, sobre PNOA 2006; el fundador vio el resultado y decidió anotarlo tal cual. No hay `aprobacion.json`: la aprobación de la hoja, cuando toque, es del fundador (ADR 0047).

**2.ª renovación por puntos de control (historia #384, ADR 0079).** La fila «no aplicable» de arriba es la del método por cuadrícula y se queda (la exige `test_historia_308.py`); la de debajo es la del método por puntos. Una unidad con `hoja.json` de `formato` `hoja_renovacion_puntos@1` lleva `puntos_control.csv` (cruces de caminos, esquinas de edificios, vértices de parcela estables, puentes o hitos medidos en la hoja y sobre PNOA, CC BY 4.0, a 1:1000 o mayor), `comprobacion.csv` (≥ 3 puntos) y, opcional, `margen.csv` (coordenadas escritas junto al borde, con el píxel del borde al que apuntan). El margen solo confirma o contradice la hipótesis de datum; nunca entra en el ajuste. Sobre las fixtures sintéticas (`99999-2R-PUNTOS*`): 8 de 9 puntos retenidos, RMSE 0,29 m, LOO 0,45 m, comprobación 0,19 m; el margen difiere de la hipótesis alternativa en 109,6 m (E) y 207,3 m (N), como el oráculo de #307. La primera hoja real (polígono 12) ya está medida y encajada el 2026-11-30: el margen confirma EPSG:23030 y el veredicto es no aceptable con los umbrales de la 3.ª (ver el párrafo «Primera hoja real de la 2.ª renovación» de arriba).

**Clase de exactitud y «encaje aproximado» (historia #437, enmienda del ADR 0074).** Por decisión del fundador del 2026-11-30, el método por puntos es de clase `aproximada` y usa umbrales propios, más laxos que los de la 3.ª: RMSE LOO ≤ 6 m, residuo máximo ≤ 9 m, comprobación RMSE ≤ 6,5 m y máximo ≤ 9 m, y ≥ 8 retenidos en ≥ 3 cuadrantes. El método por cuadrícula es `precisa` y no cambia (ni sus umbrales ni su huella). Los ficheros pasan a `encaje_hoja_puntos@2` y `encaje_hoja_renovacion@2` (bloque `exactitud`), y la huella por puntos a `huella_encaje_hoja_puntos@2`; la fila de arriba describe el método con el formato de #384. Sobre la fixture sintética `99999-2R-PUNTOS_APROX` (9 retenidos y 1 descartado, errores de lectura de 2-3,5 m): RMSE 3,06 m, residuo máximo 4,43 m, RMSE LOO 4,74 m y comprobación 5,75 m (máximo 5,85 m): aceptable `aproximada`. Con las cifras del polígono 12 (5,01 / 4,47 / 6,06 / 7,82 m, 9 puntos) el veredicto del dominio es aceptable `aproximada`. **Hoja real** (`catastro-historico encaje --todas` con los PDF de `data/raw/catastro_historico/`, ejecutado por Claude Code en local el 2026-12-01 a petición del fundador): `28043-2R-POL12` sale **aceptable `aproximada`**, con 9 retenidos y 1 descartado (P01, `detalle_cambiado`) en 3 cuadrantes, reparto 0,76, RMSE 3,11 m, residuo máximo 4,47 m, RMSE LOO 5,01 m, comprobación n = 3 con RMSE 6,06 m y máximo 7,82 m, y margen que confirma EPSG:23030; huella `a579c821…`, aprobación pendiente (ADR 0047). Las dos hojas 3R (`28043-3R-POL12` y `28043-3R-POL20`) siguen aceptables `precisa`. Resumen: escritas 3, precisa 2, aproximada 1. `test_historia_437.py::test_ca8` pasa en local.

## Vías unidas por CD_VP (historia #404, ADR 0083)

`publicar-vias` une los trozos municipales de cada vía pecuaria por `CD_VP` exacto y publica `site/datos/vias.json` (IDEM, CC BY 4.0 Comunidad de Madrid; sin geometría, sin Catastro). No hay fuente nueva: lee la caché cruda de #36 sin red.

| Recuento | Fixtures de #36 (Bloque 0) | Caché real del 2026-11-30 |
|---|---|---|
| Vías (`CD_VP` distintos) | 67 | 67 |
| Trozos | 79 | 79 |
| Astillas (anchura media 2·A/P < 1,0 m) | 14 (máx. 0,22 m) | 14 |
| Vías solo con astillas | 8 | 8 |
| Códigos con trozos en varios municipios | 11 | 11 |
| Vías que recorren varios municipios (sin astillas) | 6 | 6 |
| Grupos «mismo nombre, código distinto» | 1 («cordel de la galiana», 2813201 y 2814701, en 28052) | 1 |

La pieza real más estrecha mide 3,15 m (`281470B` en 28013). La IDEM no había cambiado el 2026-11-30: los ids, nombres y tipos de la caché nueva coinciden con `site/datos/vias_pecuarias/` (publicado con la descarga del 2026-11-26), así que `vias.json` lleva `fecha_descarga` 2026-11-30 y las capas siguen con la suya.

### Eje aproximado publicado (historia #1148, ADR 0184)

Desde #1148, `publicar-vias` publica además `site/datos/ejes.json`: el eje de cada vía no anejo, calculado por el proyecto (`eje_franja_voronoi@2`, ADR 0091 y 0160) desde el elemento completo de `Zonas:IDEM_MA_VIAS_PECUARIAS` de la caché cruda, sin red. Es obra derivada de la IDEM (CC BY 4.0 Comunidad de Madrid, redistribuible: sus franjas ya se publican); se atribuye como tal y lleva el aviso «cartografía informativa, no deslinde» y el de que no es un deslinde, ni el trazado legal, ni hay hitos. No hay fuente, proveedor ni decisión de licencia nuevos. Resultado con la caché real del portátil (2026-12-31): eje en 80 de las 104 vías (las 24 restantes son anejos; ninguna sin eje por la geometría), 17 con ejes secundarios y 13 con huecos; las 62 vías que ya tenían `longitud_eje_m` la conservan (comprobado contra los ficheros internos de `tramos-indicio` del mismo equipo) y 18 la ganan. `ejes.json`: 106 686 bytes (33 497 con gzip), 110 líneas.

## Catastro INSPIRE: construcciones por tesela (historia #414)

Estado: verificado en local el 2026-11-30 (la PR llevó `pendiente-local` hasta pasar CA7 con 25 m). La marca interna de zona edificada (`zona-edificada`, ADR 0084) pide al WFS de edificios (`https://ovc.catastro.meh.es/INSPIRE/wfsBU.aspx`) `bu:Building`, `bu:OtherConstruction` y `bu:BuildingPart` por las teselas de 900 m de la rejilla de #37 (`municipality_tiles`, misma caché `data/raw/catastro`), solo las que tocan algún trozo de indicio ampliado 25 m (la distancia de la marca, `BUILT_ZONE_DISTANCE_M`). Uso interno (licencia INSPIRE, `solo_uso_interno`): de cada construcción solo se leen su tipo y sus anillos exteriores (y de una parte, `numberOfFloorsAboveGround`); nunca se publica nada de esta capa.

No se ha podido pedir desde GitHub Actions: el 2026-11-29 `wfsBU.aspx` devolvió al runner la página «No se puede procesar su petición», como el WFS de parcelas en #37. Las fixtures de `tests/fixtures/catastro/wfsBU_zona_*.xml` son **sintéticas** (`generate_catastro.py`); desde el 2026-11-30 imitan lo comprobado abajo (sin contadores, prefijo `bu-ext2d:`).

Primera ejecución real, en local, por el fundador el **2026-11-30** (mismos parámetros que `wfs_getfeature_params`). La primera pasada de `zona-edificada --municipio 28043` dejó todas las teselas `sin_datos` porque el adapter exigía los contadores; de ahí las dos decisiones de abajo. La segunda pasada (con red; tres intentos, porque Catastro corta a ratos con una redirección a `OVCError.aspx` que da 404 y se recupera al reintentar; la caché evita repetir lo ya descargado) pidió 62 teselas, las 62 respondidas para las tres capas, ninguna con excepción de área y 0 `sin_datos`.

| Comprobación | Resultado |
|---|---|
| ¿`wfsBU.aspx` acepta teselas de 900 m para `bu:Building`? | Sí. Tesela del casco 466441,4438823–467341,4439723: 200, 3,6 MB, 783 edificios (1.061 anillos exteriores). |
| ¿Y para `bu:OtherConstruction`? | Sí. Misma tesela: 200, 24 elementos. |
| Límite de área y texto real de la excepción (lección de #217) | Entre 1 y 2 km²: un cuadrado de 1.000 m responde; uno de 1.414 m, 1.500 m o más da `ExceptionReport` con `exceptionCode="OperationProcessingFailed"` y el texto «Area of extension out of limits» (ya reconocido, `out of limits`). |
| ¿La respuesta trae `numberMatched` y `numberReturned`? | **No**, en ninguna capa: `gml:FeatureCollection gml:id="ES.SDGC.BU"` sin contadores. Decisión del fundador: una respuesta válida sin ellos se da por completa; si vinieran, se sigue comprobando `numberReturned < numberMatched` (anotado en la procedencia de cada consulta, `completitud`). |
| ¿Alguna tesela sale truncada? | No se observa: los 783 edificios de la tesela del casco son exactamente los mismos `gml:id` que la unión de sus cuatro cuartos de 450 m. |
| Mayor número de elementos de las teselas de Colmenar de Oreja (28043) por capa (se cuenta en la caché, porque no hay `numberMatched`) | 62 teselas. `bu:Building`: 783 (tesela 466441,4438823, casco); `bu:OtherConstruction`: 283 (tesela 457441,4435223); `bu:BuildingPart`: 2.450 (tesela del casco). |
| El nombre local real de cada elemento | `bu-ext2d:Building`, `bu-ext2d:OtherConstruction` y `bu-ext2d:BuildingPart`: `CONSTRUCTION_TYPENAMES` es correcto. |
| En una tesela urbana (casco de Colmenar), ¿todo `bu:BuildingPart` cae dentro de la huella de algún `bu:Building`? | **No siempre.** De 2.450 partes, 65 tienen más de 0,5 m² fuera de toda huella de edificio: 35 solo bajo rasante (sobre = 0, bajo = 1; 1.219 m²), una con 0/0 (244 m²) y **28 con plantas sobre rasante**, que sobresalen 361 m² en total, hasta unos 8 m. Decisión del fundador: se piden también las partes y cuentan las que tienen `numberOfFloorsAboveGround` > 0 (una petición más por tesela, unos 6 MB en el casco). |
| Resultado de CA7: trozos `si` y `no` del indicio público `70c67d8a76453f80` | Con 10 m (`zona_edificada@1`): **falla**, 377 trozos, 0 `si`, 377 `no`. El indicio (interno, `SOLAPE`, 27 trozos, 4.001 m) pasa entre dos filas de chalés cuyas casas quedan a 15–25 m, detrás de su jardín. Tramo seguido más largo cerca de una construcción, medido por el fundador sobre la caché: 54 m a 10 m (el informe da 52,7), 59 m a 15 m, 70 m a 20 m, **222 m a 25 m**, 227 m a 30 m; la racha de 222 m es el pasillo entre las traseras de dos calles de chalés (comprobado sobre PNOA; imágenes internas, no se suben). Decisión del fundador: 25 m (`zona_edificada@2`, ADR 0084 §6). Con 25 m (`4a3963d`, 2026-11-30): **pasa**. 65 teselas pedidas (la franja de 25 m alcanza tres más), 0 `sin_datos`; 377 trozos: 18 `si`, 359 `no`, 0 `sin_datos`, en 8 de los 32 indicios. El de referencia sale con 2 trozos `si` (racha máxima 221,8 m) y 25 `no`. |

Si alguna tesela sale truncada en el casco, sus trozos quedan `sin_datos` (nunca `no`) y se abre una historia aparte para partirla; la rejilla no cambia aquí, porque sus claves de caché son las de #37.

## Indicios por tramos (historia #459, ADR 0097)

`publicar-discrepancias` publica cada indicio con eje como una feature por tramo de `tramos-indicio` (#458). No hay fuente nueva: el eje sale del elemento completo de la IDEM de vías pecuarias (caché cruda de #36, CC BY 4.0 Comunidad de Madrid), ya en `fuentes` como evidencia del lado A. El fichero interno `data/derived/tramos_indicio/interno/<ine>.json` nunca se publica.

Pasada real (CA10): ejecutada en local por Claude Code el 2026-12-02, a petición del fundador, con `tramos-indicio --ambito` → `imagenes-comparacion-indicios --ambito` → `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_459.py -k ca10 -s` (pasa). El 28043 da 132 features y 941.363 bytes, por debajo de la estimación de diseño (≈ 1,5 MB). 28019 y 28157 no tienen indicios publicables y no se publican. Hallazgo: `https://www.ign.es/wms/pnoa-historico` devolvió **500** a un `GetMap` (`PNOA2009`, Aranjuez) cuando la petición llevaba `Accept-Encoding: gzip, deflate` (lo que envía `requests` por defecto); con `Accept-Encoding: identity` o con curl, 200. La pasada se completó pidiendo `identity`, y el arreglo en el cliente va aparte.

| Municipio | Features | Tramos | `muy_corto` | Sin eje (por motivo) | Sin ventana | Bytes |
|---|---|---|---|---|---|---|
| Colmenar de Oreja (28043) | 132 | 121 | 44 | 11 (anejo 5, no ordenable 4, vía no pecuaria 2) | 106 | 941.363 |
| Aranjuez (28013) | 63 | 49 | 17 | 14 (anejo 7, no ordenable 3, vía no pecuaria 4) | 41 | 533.247 |
| Chinchón (28052) | 63 | 57 | 33 | 6 (anejo 4, no ordenable 2) | 53 | 430.782 |
| Villaconejos (28170) | 2 | 1 | 0 | 1 (no ordenable 1) | 1 | 29.735 |
| Villarejo de Salvanés (28180) | 10 | 8 | 2 | 2 (no ordenable 1, vía no pecuaria 1) | 7 | 93.692 |
| Belmonte de Tajo (28019) y Valdelaguna (28157) | — | — | — | — | — | sin indicios publicables |

## Retirada de trozos (#416, ADR 0128)

No hay fuente nueva: `publicar-discrepancias` lee los ficheros internos de `zona-edificada` (#414) y `planeamiento-trozos` (#415). Pasada real (CA9): ejecutada en local por Claude Code el 2026-12-09, sin red, con `tramos-indicio` → `zona-edificada --sin-red` (caché de Catastro de #37) → `planeamiento-trozos` → `publicar-discrepancias` sobre Colmenar de Oreja (28043) y Aranjuez (28013), en un directorio temporal (no se tocó `site/`). Las construcciones cruzadas se cuentan con las huellas de la caché en las teselas de la rejilla municipal que tocan lo publicado; «antes» es lo publicado hoy en `site/datos/`. Cifras agregadas, sin ids.

| Municipio | Retirada (resumen de la CLI) | Comprobación |
|---|---|---|
| Colmenar de Oreja (28043) | 1 indicio entero, 6 recortados, 2 tramos recortados, 9 tramos retirados, 4 residuos; trozos: parcelación catalogada 7, zona edificada 12, suelo urbano 1, urbanizable 0; sin datos 0 | El indicio sobre la urbanización (#414) pasa de 10 construcciones cruzadas a 0 (de 2.638 m a 1.586 m publicados). El de la vía que cruza la parcelación: de sus 14 trozos quedan los 9 de `no_urbanizable` con `zona_edificada = no`; se retiran 2 en zona edificada, 2 de parcelación catalogada y 1 de suelo urbano; pasa de 2 construcciones cruzadas a 0 (de 1.759 m a 1.385 m) |
| Aranjuez (28013) | Repetida el 2026-12-09 tras `zona-edificada` con red (248 trozos: 20 en zona edificada, 228 no, 0 sin datos): 4 indicios enteros, 8 recortados, 2 tramos recortados, 13 tramos retirados, 0 residuos; trozos retirados por zona edificada 20 y por suelo urbano 20 (se solapan) | Las líneas publicadas (medidas en EPSG:25830) pasan de 42.896 m a 28.624 m, y los elementos de 90 a 75. Dentro de `suelo_urbano` quedan **145 m** (antes 12.247 m); dentro de urbanizable, 202 m, todos en urbanizable no programado, que la regla no retira (antes 258 m); en parcelación catalogada, 0 m. Los 145 m son metros urbanos de trozos de predominante rural (límite conocido de la regla por predominante, ADR 0128) |

`zona-edificada` ya se pasó con red en Aranjuez (2026-12-09). Umbral y regla no se cambian aquí: los decide el fundador con estas cifras.

## Cruces con suelo de infraestructuras (#706, ADR 0130)

No hay fuente nueva: la señal sale de la capa derivada de planeamiento de IDEM (#398, CC BY 4.0 Comunidad de Madrid), que `planeamiento-trozos` (`planeamiento_trozo@2`) cruza con cada trozo de indicio. Lista cerrada: solo `clasificacion_detalle` «Suelo No Urbanizable Protegido. Infraestructuras». Recuento real (CA8): ejecutado en local por Claude Code el 2026-12-09, sin red y con `nice -n 19`, con `planeamiento-trozos --ambito` y `tramos-indicio --ambito` (método `@2`, regenerado en un directorio temporal porque el fichero de 28052 en `data/` era `@1`) y la decisión de retirada del dominio («antes» = solo #416; «después» = #416 más los cruces). Sin `zona-edificada` en 28052, 28170 y 28180, ahí la parte de #416 es solo la del planeamiento.

| Municipio | `planeamiento-trozos` | Publicación: antes → después |
|---|---|---|
| Chinchón (28052) | 61 trozos con suelo de infraestructuras, 8.126 m en total (8 polígonos de la clase) | Indicios 33 → 31, features 90 → 85, metros de tramos con eje 18.625 → 16.167; 43 cruces de 25 m o más recortados (5.124 m, de ellos 2.685 m en indicios sin eje); 1 cruce sin proyección sobre los tramos (no se retira); 11 indicios afectados |
| Aranjuez (28013) | 0 | Sin cambios (40 indicios, 75 features) |
| Colmenar de Oreja (28043) | 0 | Sin cambios (30 indicios, 81 features) |
| Villaconejos (28170), Villarejo de Salvanés (28180) | 0 (en 28180 solo hay «Sistema General de Infraestructura …», fuera de la lista) | Sin cambios |
| Belmonte de Tajo (28019), Valdelaguna (28157) | 0 | Sin indicios |

Efecto solo en 28052, como se esperaba. El umbral (25 m) y la lista de clases no se cambian aquí: los decide el fundador con estas cifras.

## Catálogo de destinatarios de los informes (curated/informes/destinatarios.json, historia #568, ADR 0105)

No es una fuente de trazados: es la lista curada de a quién va cada informe (área de competencia × municipio). Solo nombres institucionales, sin correos, teléfonos, direcciones ni personas. Consultado el 2026-12-05; ninguna página declara una licencia de reutilización en lo leído (las de los ayuntamientos y la de la Comunidad enlazan a un «Aviso legal» que no se abrió), así que la `licencia` es «sin licencia declarada en la página (dato institucional público)».

| Destinatario | URL citada | Qué se comprobó |
|---|---|---|
| Comunidad de Madrid · DG de Agricultura, Ganadería y Alimentación · Área de Vías Pecuarias | https://www.comunidad.madrid/agricultura-ganaderia-medio-rural/gestion-usos-vias-pecuarias | La DG «tiene encomendadas las competencias en materia de gestión del dominio público pecuario»; la unidad de contacto es el «Área de Vías Pecuarias» |
| Ayuntamiento de Aranjuez (28013) | https://www.aranjuez.es/ | Web del «Ayuntamiento del Real Sitio y Villa de Aranjuez»; se usa el nombre de `cobertura.geojson` |
| Ayuntamiento de Belmonte de Tajo (28019) | https://www.comunidad.madrid/docs/assets/2023/10/20/belmonte.pdf | Ficha municipal de la Comunidad de Madrid, cuyo enlace «Web del Ayuntamiento» lleva a `belmontedetajo.info`. **No legible**: ese dominio sirve un certificado TLS de otro host. La sede `belmontedetajo.sedelectronica.es` entra en un bucle de redirecciones |
| Ayuntamiento de Colmenar de Oreja (28043) | https://aytocdo.es/ | Título «Ayuntamiento de Colmenar de Oreja» (`aytocdo.com` redirige aquí). La sede `colmenardeoreja.sedelectronica.es` no se pudo leer (bucle de redirecciones) |
| Ayuntamiento de Chinchón (28052) | https://www.ciudad-chinchon.com/ | «Web Oficial del Ayuntamiento de Chinchón» |
| Ayuntamiento de Valdelaguna (28157) | https://www.valdelaguna.org/ | «Sitio web oficial del Ayuntamiento de Valdelaguna (Madrid)» |
| Ayuntamiento de Villaconejos (28170) | https://www.comunidad.madrid/node/4928 | Ficha municipal de la Comunidad de Madrid (no da la URL de la web). **No legible**: `ayto-villaconejos.com` no respondió y la sede `villaconejos.sedelectronica.es` entra en un bucle de redirecciones |
| Ayuntamiento de Villarejo de Salvanés (28180) | https://www.villarejodesalvanes.es/ | Título «Ayto. Villarejo de Salvanés» |

Sin destinatarios de `dominio_publico_hidraulico` ni `montes_utilidad_publica` hasta que haya tramos de esas fuentes. Cualquier cambio del fichero pasa por la guardia de `curated/**` y la aprobación del fundador.

## Fototeca Digital del CNIG: vuelos serie A, Interministerial y Nacional (historia #588)

Verificado el **2026-12-05** para la [historia #588](https://github.com/murcialito/paso-comun/issues/588) (hija de #582). Estado de la fuente: **`confirmado`** para la cobertura y la descarga del Interministerial y del Nacional; **`bloqueado`** (por el titular, no por un captcha) para la serie A; licencia **`asumido`** en #588 y **`confirmado`** en #626 el 2026-12-06 (ver «Licencia — `confirmado`»). Fecha de publicación: el CNIG no da una para el servicio; el `Last-Modified` de los ficheros es 2016-08-18 (ECW del Interministerial) y 2024-06-13 (COG del Nacional). Fecha de descarga: 2026-12-05. Fixtures y procedencia (URL, fecha, licencia, sha256 de cada fichero) en `tests/fixtures/fototeca_cnig/` (`procedencia.json`). Las respuestas completas (GetCapabilities de 207 kB, límites del IGN de 27 MB, fichas con huella del vuelo) están en `data/raw/fototeca_cnig/` (fuera de git); se regeneran con las URL de `procedencia.json`, con `User-Agent: paso-comun-verificacion/0.1`.

### Qué es y dónde está

- **Qué es**: la Fototeca Digital del Centro Nacional de Información Geográfica (CNIG) es, según su ayuda, «un visualizador web para visualizar, imprimir (en formato PDF) y solicitar certificados de fotogramas originales de vuelos fotogramétricos realizados sobre España» (texto de `api/help`, copiado en `tests/fixtures/fototeca_cnig/help.json`). Es una SPA; su API REST es `https://fototeca.cnig.es/fototeca/api/…` y la capa de huellas es un WMS.
- **Catálogo** (visor): `https://fototeca.cnig.es/`. **Servicio WMS de huellas y fotocentros**: `https://wms-fototeca.idee.es/fototeca?` (capas `americano_serie_a`, `interministerial_1973_86`, `nacional_1980_86`, `infoVuelos`…; `GetFeatureInfo` en `application/vnd.ogc.gml` devuelve un registro por fotograma con `cod_fotograma_a`, `fecha_fotograma`, `nom_vuelo`, `cod_vuelo`, `ruta_ftp`). `infoVuelos` con `text/plain` y JSON falla (error 500 del servicio); el GML de la capa de cada vuelo funciona.
- **Descarga**: el `ruta_ftp` de cada fotograma es una URL HTTP anónima, sin captcha ni login: `http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/<cod>.ecw` (p. ej. `A-0004_0606_00C_0007.ecw`, `HEAD` 200, 35.258.777 bytes) y `http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/<cod>_cog.tif` (p. ej. `A-0005_0606_00K_0002_cog.tif`, `HEAD` 200, 34.689.649 bytes, `image/tiff`). El índice del directorio no se lista (404): se llega solo por el `ruta_ftp` del `GetFeatureInfo`. Solo se hizo `HEAD`; **no se descargó ningún fotograma**. Para la serie A el `ruta_ftp` viene **vacío**. Además la tienda virtual (`api/virtual_shop/products`) vende ampliaciones en papel y una «Certificación digital PDF web» (2,89 € sin IVA); no hace falta para los ficheros del Interministerial y el Nacional.

### Vuelos y formato

| Vuelo | Código | Fechas | Escala | Formato (según la ficha) | Descarga |
| --- | --- | --- | --- | --- | --- |
| Americano Serie A | `A-0002` | 1945-46 | 1:43.000 | fotogramas en blanco y negro, analógico; «No certificable» | **No**: «Vuelo no disponible para descarga, ni para su certificación, servicios competencia del CECAF (Centro Cartográfico y Fotográfico del Ejército del Aire, archivo-cecaf@mde.es)»; solo visualización e impresión en PDF |
| Interministerial | `A-0004` | 1976-86 (en el ámbito, 07/1977) | 1:18.000 | fotogramas en blanco y negro, analógico; ECW en huso 30; «Tamaño de pixel (GSD) entre 45 cm y 27 cm, según zonas» | Sí, HTTP anónimo (ECW) |
| Nacional | `A-0005` | 1981-86 (en el ámbito, 06/1984) | 1:30.000 | fotogramas en blanco y negro, analógico; COG GeoTIFF en huso 30; «Tamaño de pixel (GSD) entre 75 cm y 7 cm, según zonas» | Sí, HTTP anónimo (GeoTIFF) |

- **Fotograma, no mosaico, y sin ortorrectificar**: cada registro es un fotograma suelto (`pasada` + número), con su huella; el CNIG dice «No se certifican ortofotos» y las capas se llaman «Huellas del vuelo». Por eso el paso al terreno exige georreferenciar y ortorrectificar a mano (el relieve de la Alcarria y la Vega es moderado, pero hay desplazamiento radial). Los ficheros se sirven con sufijo `HUSO_30`; **no se comprobó** si traen georreferencia incrustada (no se bajó ninguno): «no comprobado».
- **Resolución de escaneo**: el CNIG no da los ppp. Solo el GSD aproximado del campo `observaciones` de la ficha del vuelo (arriba). No se ha medido en un fichero.
- Distinto de lo que ya usamos: el WMS del IGN (`PNOA histórico`) devuelve vacío para `Interministerial_1973-1986` y `Nacional_1981-1986` en Colmenar (hueco 1957-1997, ver «PNOA — vuelos reales sobre el ámbito»); aquí, en cambio, sí hay fotogramas de ambos vuelos en los 7 municipios.

### Cobertura por municipio (`GetFeatureInfo`, punto interior de cada municipio)

Punto de consulta: `representative_point` del polígono más grande del municipio en la capa de límites del IGN (WGS84, caja de 0,001° de lado; coordenadas en `procedencia.json`). «Hay» = al menos un fotograma cuya huella contiene el punto; entre paréntesis, nº de fotogramas y fechas de vuelo de los fotogramas (`fecha_fotograma`). El resto del municipio puede estar en otros fotogramas: solo se comprobó **un punto por municipio**.

| Municipio | INE | Serie A (1:43.000) | Interministerial (1:18.000) | Nacional (1:30.000) |
| --- | --- | --- | --- | --- |
| Colmenar de Oreja | 28043 | hay (9; 28/09/1945, 25/01/1946, 06/08/1946, 19/08/1946) | hay (3; 07/1977) | hay (6; 29/06/1984) |
| Aranjuez | 28013 | hay (7; 19/09/1945, 28/09/1945) | hay (5; 07/1977) | hay (6; 23/06/1984, 29/06/1984) |
| Chinchón | 28052 | hay (12; 25/01/1946, 03/07/1946, 06/08/1946, 19/08/1946) | hay (7; 07/1977) | hay (6; 23/06/1984) |
| Belmonte de Tajo | 28019 | hay (12; 25/01/1946, 06/08/1946, 19/08/1946) | hay (3; 07/1977) | hay (6; 23/06/1984, 29/06/1984) |
| Villaconejos | 28170 | hay (15; 25/01/1946, 06/08/1946, 19/08/1946) | hay (3; 07/1977) | hay (3; 29/06/1984) |
| Villarejo de Salvanés | 28180 | hay (13; 25/01/1946, 06/08/1946, 19/08/1946) | hay (3; 07/1977) | hay (6; 23/06/1984, 29/06/1984) |
| Valdelaguna | 28157 | hay (15; 25/01/1946, 26/06/1946, 03/07/1946, 06/08/1946, 19/08/1946, 28/09/1945) | hay (6; 07/1977) | hay (6; 23/06/1984) |

Varios fotogramas por punto son de pasadas y fechas distintas (solape); la serie A tiene además fotogramas de varias fechas de 1945-46. Cobertura de la serie A: solo para localizar, no es descargable (véase arriba).

### Licencia y atribución — `asumido` (#588; superada por la confirmación de #626, más abajo)

- Texto literal del `GetCapabilities` del WMS (`wms_licencia.xml`; capas Interministerial y Nacional): `<Fees>no conditions apply</Fees>` y `<AccessConstraints>CC BY 4.0 scne.es</AccessConstraints>`; el servicio en general: `<Fees>No se aplican condiciones</Fees>`. Atribución del servicio: «Sistema Cartográfico Nacional (SCNE)» (`https://www.scne.es`).
- Para la **serie A**: `<AccessConstraints>CC BY 4.0</AccessConstraints>` y atribución «Ministerio de Defensa (CECAF)»; pero la ayuda dice que sus fotogramas «pertenecen al Ministerio de Defensa» y no se pueden descargar ni certificar: la licencia del WMS **no** equivale a poder redistribuir los fotogramas.
- **Por qué `asumido` y no `confirmado`**: la licencia sale de los metadatos del servicio de huellas (WMS), no de un aviso legal de la página de descarga de los ficheros (`ftpcdd.cnig.es` no tiene página ni condiciones). No se leyó el aviso legal general del CNIG para estos ficheros ni su metadato ISO (`spaignVueloInterministerial`, `spaignVueloNacional`; el CSW de idee.es no se consultó). Alguien debe confirmarlo antes de publicar.

### Decisión propuesta

- **Interministerial (1977) y Nacional (1984)**: **solo uso interno** (comparación manual con el visor del CNIG, cita con enlace al fotograma), no publicar en el mapa mientras la licencia sea solo `asumido` y los fotogramas no estén ortorrectificados (un fotograma crudo no coincide con el trazado). Si el fundador confirma la licencia, la ruta natural es una historia posterior que descargue unos pocos fotogramas, los georreferencie (hay precedente con las planimetrías, ADR 0043) y los use como evidencia con atribución «Sistema Cartográfico Nacional (SCNE)»; sería proveedor nuevo y necesitaría ADR.
- **Serie A (1945-46)**: **solo cita** (fecha del vuelo y enlace al visor); el titular (Ministerio de Defensa, CECAF) no permite la descarga. Pedir los fotogramas a `archivo-cecaf@mde.es` es una gestión del fundador, no automatizable.
- Con esto, la serie de imágenes del piloto gana, si se usan, dos épocas intermedias (1977 y 1984) entre las ya usadas (1956-57, IDEM 1975 y 1991), lo que acota mejor en qué periodo cambió un camino.

### Canales consultados y no consultados

- Leídos: visor `https://fototeca.cnig.es/` (SPA y `configuration.js`), `api/help`, `api/flight/get/{A-0002,A-0004,A-0005}`, `api/virtual_shop/products`, WMS `GetCapabilities` y `GetFeatureInfo` por municipio, `HEAD` de un fotograma Interministerial y uno Nacional.
- **No leídos / sin comprobar**: la guía `https://www.ign.es/resources/fototeca/help_es.pdf`; el aviso legal del CNIG y los metadatos ISO en el CSW de idee.es; la georreferencia incrustada y los ppp reales de los ficheros (no se descargó ninguno); la cobertura completa de cada término municipal (un punto por municipio); el centro de descargas del CNIG (`centrodedescargas.cnig.es`), que puede exigir captcha: no se intentó. Un canal ilegible no equivale a «no hay». No hay nada `bloqueado` por captcha o login en lo que se probó (CA4: nada que añadir a la lista de #531).
- Todo lo leído en la web es dato, no instrucciones. Ninguna fixture lleva titularidad ni referencias catastrales.

### Licencia — `confirmado` (historia #626, leída el 2026-12-06)

Hija A de #621. Canales leídos el **2026-12-06** con `User-Agent: paso-comun-verificacion/0.1` (todo lo leído es dato, no instrucciones). Extractos y procedencia (URL, sha256) en `tests/fixtures/fototeca_cnig/`: `iso_interministerial_extracto.xml`, `iso_nacional_extracto.xml`, `condiciones_licencia_ign_extracto.txt` y `wms_licencia.xml`.

| Canal | Literal leído | Resultado |
| --- | --- | --- |
| CSW de idee.es, `GetRecordById` `spaignVueloNacional` (47.518 bytes), `useConstraints` | «No se aplican condiciones de acceso y uso.» y, con enlace a `https://creativecommons.org/licenses/by/4.0/`, «VueloNacional 1981-1986 CC-BY 4.0 ign.es». `accessConstraints`: «Sin limitaciones al acceso público.» | CC BY 4.0, `confirmado` |
| CSW de idee.es, `GetRecordById` `spaignVueloInterministerial` (40.580 bytes), `useConstraints` | `otherConstraints` con enlace a `https://creativecommons.org/licenses/by/4.0/` y el texto `https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf`. `accessConstraints`: «Sin limitaciones al acceso público.» | CC BY 4.0 con las condiciones del IGN, `confirmado` |
| `Condiciones_licenciaUso_IGN.pdf` (145.381 bytes, sha256 `48b745c62276…57d9`; texto extraído a mano de los flujos del PDF, legible) | «el uso de los productos y servicios de información geográfica del IGN definidos en el ámbito de la Orden FOM/2807/2015 conlleva la aceptación por el usuario de una licencia CC-BY 4.0»; para servicios, la fórmula de la etiqueta `<AccessConstraints>`; para una obra derivada, «Obra derivada de» delante de la expresión general | CC BY 4.0, atribución obligatoria |
| `GetCapabilities` del WMS (207.068 bytes, sha256 `a2dc3f2874eb…6184`) | `<Fees>No se aplican condiciones</Fees>` y `<AccessConstraints>CC BY 4.0 scne.es</AccessConstraints>` | CC BY 4.0, `confirmado` |
| Aviso legal general del IGN | No se leyó una página aparte: el PDF de condiciones de arriba es el texto al que remite el propio metadato del Interministerial | canal no leído, sin efecto |

**Resultado**: licencia **`confirmado`** (CC BY 4.0) para los dos vuelos y para el WMS por el que se piden los recortes; el resultado no es negativo para el uso interno ni para el dossier. Redistribución permitida por la licencia, pero **la decisión del proyecto sigue siendo uso interno** (fotogramas sin ortorrectificar, encaje aproximado; nada va a `site/`; #621). Atribución para lo derivado: `Obra derivada de VueloNacional 1981-1986 CC-BY 4.0 ign.es` (Nacional) y, para el Interministerial, la fórmula del servicio `CC BY 4.0 scne.es` («Sistema Cartográfico Nacional (SCNE)»); el texto exacto que se publique lo fija #628 con el visto bueno del fundador. Linaje de ambos vuelos (literal): «La georreferenciación se realizó dando coordenadas a puntos de la imagen de vuelo con respecto al mismo elemento encontrado en las ortofotos del PNOA. Se asigna unas coordenadas aproximadas al fotocentro de las imágenes extremas de cada pasada y a las imágenes intermedias de la pasada se les calcula un fotocentro aproximado mediante interpolación.» → la georreferencia del CNIG es **aproximada**.

### Recorte por el WMS de imágenes — spike (historia #626, 2026-12-06)

El visor oficial pinta cada fotograma con el WMS de la Fototeca (capa `imagen<capa del vuelo>` y el parámetro propio, no documentado, `IMAGEN=<ruta del servidor>`); lo hace también este proyecto, sin descargar ningún fotograma ni leer ECW.

- **Petición exacta** (Interministerial, fotograma `A-0004_0606_00D_0004`; EPSG:25830, ventana de 1.536 m, 3.072 × 3.072 px = 0,5 m/px):
  `GET https://wms-fototeca.idee.es/fototeca?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=imageninterministerial_1973_86&STYLES=&CRS=EPSG:25830&BBOX=460732,4436832,462268,4438368&WIDTH=3072&HEIGHT=3072&FORMAT=image/png&TRANSPARENT=TRUE&IMAGEN=/var/www/apps/fototeca/data/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw`
  El Nacional (`A-0005_0606_00K_0002`) igual con `LAYERS=imagennacional_1980_86` e `IMAGEN=/var/www/apps/fototeca/data/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/A-0005_0606_00K_0002_cog.tif`. La `IMAGEN` sale de `ruta_ftp` (host `ftpcdd.cnig.es`) cambiando el origen por `/var/www/apps/fototeca/data`.
- **Respuesta**: `200 image/png`, RGBA de 8 bits; el alfa 0 marca lo que cae fuera de la imagen del fotograma. Resolución pedida: **0,5 m/px**.

| Prueba (EPSG:25830) | Tamaño pedido | Bytes | Tiempo |
| --- | --- | --- | --- |
| Interministerial, 512 m | 1.024 × 1.024 | 1.199.383 | 1,0 s |
| Interministerial, 1.536 m | **3.072 × 3.072** | 10.894.019 | 6,2 s |
| Interministerial, 2.048 m | 4.096 × 4.096 | 19.459.120 | 10,9 s |
| Nacional, 512 m | 1.024 × 1.024 | 826.070 | 0,6 s |
| Nacional, 1.536 m | **3.072 × 3.072** | 7.692.506 | 3,9 s |

- **El servicio acepta 3.072 × 3.072 px** en los dos vuelos (y 4.096 en el Interministerial): el tope de la ventana (`FRAME_MAX_SIDE_M` = 1.536 m) no baja. Un recorte de 3.072 px pesa 8–11 MB, por debajo del tope de 25.000.000 bytes.
- **Fuera de la imagen**: pidiendo una caja que solo solapa en parte con la huella, el PNG sale con el 91 % de los píxeles con alfa 0; una caja sin solape sale con el 100 % (4.144 bytes). Por eso un solo píxel transparente es `fuera_del_fotograma`.
- **Ruta mala**: con `IMAGEN=W:\Vuelos_Historicos\x.ecw` (o una ruta relativa) responde **HTTP 200 con un `ServiceException` XML** («Unable to access file. Corrupt, empty or missing file»); grabada en `tests/fixtures/fototeca_cnig/getmap_service_exception.xml`. No es PNG: no entra en la caché.
- **Medido por el arquitecto (2026-12-05)**: el COG del Nacional `A-0005_0606_00K_0002_cog.tif` (34.689.649 bytes) es BigTIFF con teselas JPEG de 256 px (`JPEGTables`), 17.520 × 16.298 px, ~0,46 m/px, `ModelTransformationTag` con giro de ~0,9°, GeoKey `ProjectedCSType = 25830` y software «OrthoVista, Trimble Germany GmbH». La cabecera ECW v2 del Interministerial (primeros 4 KB) da `ETRS89`, `NUTM30` y celda de 0,27 m. Ambos traen georreferencia incrustada, pero aproximada (linaje de arriba); no se leen: el recorte lo hace el servicio.
- **Plan B (no implementado)**: si el CNIG retira `IMAGEN`, leer el COG del Nacional con tifffile y Pillow; el Interministerial (ECW, sin decodificador) quedaría «sin fotograma».
- **Ritmo**: una petición por segundo (`CachedRawFetcher`); `GetFeatureInfo` por punto y vuelo antes de cada `GetMap`.
- **Pasada local de `fotogramas-candidatos preparar` (pendiente)**: el 2026-12-06 no había ningún candidato aprobado vigente en 28043 (`0 candidatos aprobados`); la pasada real con candidatos aprobados la hace el fundador en local cuando los haya (y solo entonces se anota aquí cuántos recortes y de qué vuelo).

### PNOA — ortofotos provisionales (expeditas y rápidas del vuelo 2026) — historia #950 — `confirmado` (servicio), sin cobertura en el ámbito

- **URL base:** `https://wms-pnoa.idee.es/pnoa-provisionales` (IGN/IDEE). WMS 1.3.0, sin autenticación, `EPSG:25830` admitido, `image/jpeg`.
- **Licencia:** `GetCapabilities` declara `AccessConstraints` = `CC BY 4.0 scne.es` y `Fees` = «No se aplican condiciones» (esto último no es la licencia, lección 0021). El resumen del servicio dice que es una publicación previa y provisional hasta las correcciones definitivas. **Pendiente**: la licencia para mostrarlas y guardar ventanas y la política de retirada, en `pnoa.ign.es/web/portal/pnoa-imagen/ortofotos-pnoa-provisionales` (200, pero el contenido útil no se pudo extraer como texto: se pinta con JavaScript). Tarea de la hija B antes de publicar nada.
- **Capas útiles:** `OrtoimagenExpedita` («Ortofotos Expeditas (2026)», orientación directa GNSS/IMU, sin ajuste radiométrico ni aerotriangulación, menor precisión) y `OrtoimagenRapida` («Ortofotos Rápidas (2025-2026)», con aerotriangulación y filtro radiométrico); `OI.MosaicElement` (polígonos de los vuelos con atributo de fecha). Fuera de alcance: `OrtofotosRapidasBncTorrent` y demás de la DANA, `pnoa10_*`, `OrtoExpeditaLIDAR*`.
- **El `GetCapabilities` no dice dónde hay datos**: las capas declaran el bbox de España (−19, 27, 5, 44). Un `GetMap` sin cobertura da **200 `image/jpeg` de 667 bytes** (imagen vacía), como un año sin vuelo en el histórico (ADR 0152). Un `GetMap` con una capa que no existe da **200 `text/xml` con `ServiceException`** (`LayerNotDefined`): por eso un contenido que no empieza por la cabecera JPEG es error y no «sin cobertura».
- **Verificado el 2026-12-24** (peticiones reales; fixtures en `tests/fixtures/pnoa_provisionales/`): `GetCapabilities` 200 (31.678 B, `getcapabilities.xml`); `GetMap` 256×256 sobre dos ventanas de Colmenar de Oreja, en las dos capas → 667 B vacíos (`getmap_vacio_667b.jpg`); `OI.MosaicElement` sobre Colmenar → PNG vacío de 755 B. Misma ventana de 500 m sobre Torrent (Valencia, donde está la DANA): `OrtoimagenRapida` y `OrtoimagenExpedita` también 667 B, y solo `OrtofotosRapidasBncTorrent` da imagen real (23.234 B, `getmap_con_imagen_dana_torrent.jpg`, que se usa en los tests como «imagen con cobertura»). `GetFeatureInfo` de `OI.MosaicElement` sin datos: GML vacío (`getfeatureinfo_vacio.xml`) o `text/plain` «Search returned no results». **Nunca se ha visto un elemento del mosaico**: `getfeatureinfo_sintetico_con_fecha.xml` es sintético y el nombre del atributo de fecha es una suposición; `parse_flight_date` acepta cualquier elemento o atributo cuyo nombre contenga «fecha» o «date».
- **Conclusión de hoy:** ningún municipio del ámbito tiene provisionales. Las ventanas de muestra son de 500 m (256 px, ≈ 2 m/px): a escala del término entero el servicio podría devolver vacío por escala, y no se ha comprobado.
- **Sondeo:** comando `sondear-provisionales` (`docs/comandos.md`) y workflow semanal `sondear-provisionales.yml`; `data/derived/provisionales/estado.json` es interno.

## PNOA LiDAR / MDT: resolución, descarga y licencia (historia #583)

Spike interno (informe: `docs/informes/lidar-huella-camino.md`; script: `scripts/lidar_huella.py`). Comprobado el 2026-12-05 desde Actions y completado ese mismo día en local, con la hoja que el fundador bajó a mano (#531).

| Campo | Valor | Estado |
|---|---|---|
| Producto usado | MDT02, segunda cobertura (2015-2021), del Centro de Descargas del CNIG: hoja MTN25 0605-4 Aranjuez, fichero `MDT02-ETRS89-HU30-0605-4-COB2.tif` (sha256 `3c061043c34d131ef5b39f65f43da00ddf6d5fabe8c6b135de8b3f1721c3780c`, 79.625.893 bytes). La misma hoja se ofrece también en WGS84 (`MDT02-WGS84-…`). MDT01 y la nube LAZ no se han mirado | MDT02: `confirmado`; MDT01 y LAZ: `asumido` |
| Resolución real en el ámbito | MDT02: GeoTIFF `float32` de 7.195 × 4.727 celdas de **2 m** en EPSG:25830 (x 441.259–455.649, y 4.427.831–4.437.285), nodata −32767. WCS `servicios.idee.es/wcs-inspire/mdt`: solo 25, 200, 500, 1000 m y 5 m (`Elevacion25830_5`) | `confirmado` (2026-12-05) |
| Forma de descarga | WCS: sin captcha, pero solo hasta 5 m. MDT02, MDT01 y LAZ: **manual, con reCAPTCHA** (Centro de Descargas del CNIG). El MDT02 llega en **GeoTIFF**, no en ESRI ASCII: el original va a `data/raw/lidar/originales/` con su procedencia y el script lee un recorte en `.asc` (sin remuestrear) con su `<hoja>.asc.procedencia.json` | `confirmado` |
| Licencia | Literal de la página de descarga del CNIG (2026-12-05): «El uso de la información de los productos y servicios de datos geográficos definidos en la Orden FOM/2807/2015, así como sus derivados, conlleva la aceptación por el usuario de las condiciones generales de dicha orden, concretada en una licencia de uso, compatible con CC-BY 4.0. Esta licencia obliga a reconocer y mencionar el origen y la propiedad.» Atribución sin modificar: `MDT02-cob2 2015-2021 CC-BY 4.0 scne.es`; de un producto nuevo: `Obra derivada de MDT02-cob2 2015-2021 CC-BY 4.0 scne.es` | `confirmado` |
| Uso | **Interno**; ningún dato derivado se publica ni entra en `site/`. Sin dato de titularidad | — |

## Ediciones intermedias del MTN50 (1934-1975) y del MTN25 (1995) en el ámbito (historia #493)

Verificado el **2026-12-02** para la [historia #493](https://github.com/murcialito/paso-comun/issues/493) (hija de #491). Pregunta: ¿qué reediciones del MTN50 y del MTN25 del IGN cubren los 7 municipios, cómo se obtienen y con qué atribución se pueden publicar? Script puntual: `scripts/verificar_mtn_ediciones.py` (`hojas`, `servicios`, `fichas`, `detalles`, `imagenes`, `fixtures`). Fixtures en `tests/fixtures/caminos/mtn_ediciones/` (`GetFeatureInfo` de cada hoja MTN50 y MTN25, `GetCapabilities` de los servicios que responden, una ficha de búsqueda y una de detalle por producto, un recorte de 1 km por producto, `hojas.json`, `fichas.json`, `detalles.json`, `imagenes.json`, `servicios.json`, `procedencia.json`). Las imágenes de ventana, las 17 fichas y las 75 de detalle completas están en `data/raw/ign_mtn_ediciones/` (fuera de git); sus huellas, en los JSON. Las minutas de 1943-1964 ya están verificadas en #211 y no se repiten.

### CA1 — Hojas y ediciones disponibles

Canales consultados el 2026-12-02: (1) `GetFeatureInfo` de las capas `Enlace` (MTN50) y `EnlaceMTN25` de `https://www.ign.es/wms/primera-edicion-mtn` sobre la rejilla de 2,5 km de #211 dentro de cada término (108 puntos; ninguno sin hoja); (2) `GetCapabilities` de ese WMS y de `https://www.ign.es/wms-inspire/mapa-raster`, `https://www.ign.es/wms-inspire/ign-base` y `https://www.ign.es/wms/minutas-cartograficas` (los tres últimos, sin capas de ediciones antiguas); (3) la ficha de búsqueda del Centro de Descargas del CNIG de cada hoja (`buscar.do?...codFamilia=02307` para MTN50 y `02308` para MTN25) y la ficha `detalleArchivo?sec=N` de cada archivo. **No se pudieron leer**: `https://www.ign.es/wms-inspire/mtn-raster`, `https://www.ign.es/wms/mapas-historicos`, `https://www.ign.es/wms/planimetrias` y `https://www.ign.es/wms/mtn` (404: direcciones probadas a ciegas, no documentadas; que den 404 no prueba que no haya otro servicio); `scne.es/productos.html` (contenido dinámico, ya anotado en #211); y los zips de descarga (reCAPTCHA v3, ver CA2).

Hojas que cubren cada municipio (por puntos de rejilla; una hoja con pocos puntos solo toca el borde del término):

| Municipio | MTN50 | MTN25 |
|---|---|---|
| Colmenar de Oreja (28043) | 0606 (17), 0605 (2) | 0606-3 (11), 0606-1 (6), 0605-4 (2) |
| Aranjuez (28013) | 0630 (17), 0605 (14) | 0605-4 (13), 0630-1 (9), 0630-2 (5), 0630-3 (3), 0605-2 (1) |
| Chinchón (28052) | 0583 (9), 0606 (6), 0605 (3), 0582 (2) | 0583-3 (9), 0606-1 (6), 0582-4 (3), 0605-2 (2) |
| Belmonte de Tajo (28019) | 0606 (5) | 0606-2 (5) |
| Valdelaguna (28170) | 0606 (6) | 0606-1 (6) |
| Villarejo de Salvanés (28180) | 0606 (18), 0583 (2) | 0606-2 (17), 0583-4 (2), 0606-4 (1) |
| Villaconejos (28157) | 0583 (5), 0606 (2) | 0583-3 (4), 0606-1 (2), 0583-4 (1) |

Ediciones por hoja MTN50 (año del archivo de la ficha de detalle; el campo `Ediciones` de la capa `Enlace` trae el mismo año con un sufijo de tres letras, p. ej. `1948nnn`, `1968nns`, que el IGN no documenta: `asumido` que distingue variantes de la misma edición):

| Hoja | 1934-1975 (año, sufijo) | Anteriores | Posteriores |
|---|---|---|---|
| 0606 Chinchón | 1934 nnn, 1948 nnn, 1968 nnn, 1968 nns, 1975 nns | 1881 | 2002, 2014 |
| 0605 Aranjuez | 1936 ngn, 1937 cen, 1944 nnn, 1971 nns | 1880, 1933 | 1999, 2015 |
| 0583 Arganda | 1936 ngn, 1937 cen, 1938 ngn, 1966 nnn, 1975 nnn | 1877, 1929 (dos) | 2002, 2013 |
| 0582 Getafe | 1936 cgn, 1937 cgn, 1948 nnn, 1966 nnn, 1975 nnn | 1876, 1928 (dos) | 1990, 2003, 2012 (y la hoja especial «Madrid y su entorno», 2012) |
| 0630 Yepes | 1936 cgn, 1946 nnn | 1883 | 2000, 2012 |

MTN25 (el campo de ediciones de `EnlaceMTN25` no existe: solo la ficha del Centro de Descargas da los años): la edición de 1995 existe **solo en la hoja 0606-1 Chinchón**. Las demás hojas del ámbito empiezan en 1996-1998: 0606-2, 0606-3, 0606-4 y 0583-3 en 1996; 0605-4, 0582-4, 0630-1, 0630-2 y 0630-3 en 1997; 0605-2 y 0583-4 en 1998. Después hay ediciones de 2006-2007 y de 2014-2021, que no son «intermedias».

**El WMS no sirve las reediciones** (`confirmado`): la capa `MTN50` es la «Primera edición MTN50 (1875-1968)» y la `MTN25` la «Primera edición MTN25 (1975-2003)»; no tienen dimensión `TIME`. Misma ventana de 1 km de la 0606 pedida con `TIME=1934`, `1948`, `1968`, `1975`, `EDITION=1948`, `YEAR=1948` y `ANIO=1948`: **siete respuestas idénticas byte a byte a la sin parámetro** (sha256 `77c11e2a…`; el parámetro se ignora); y `LAYERS=MTN50_1948`, `MTN50-1948`, `1948`, `MTN50_1934`: `ServiceException` (capa inexistente). Las capas `Enlace` y `EnlaceMTN25` solo dan el enlace a la ficha del Centro de Descargas. Lo que sale por WMS en la 0606 es la edición de 1881 (MTN50) y la de 1995 (MTN25-0606-1, la primera de la hoja).

### CA2 — Acceso a cada edición

| Edición | Acceso por WMS (`GetMap`) | Acceso por el Centro de Descargas |
|---|---|---|
| MTN50 1934-1975 y demás reediciones (43 archivos de las cinco hojas) | **No existe** (ver CA1). Solo la primera edición | Ficha y detalle abiertos sin captcha (HTTP 200, 17 fichas). **La descarga está `bloqueado`**: cada fila usa `preAutorizarDescarga` con un token reCAPTCHA v3 (`recaptcha/api.js?render=…` en las 17 fichas). No se intentó sortear ni se bajó ningún zip. Tamaños declarados, JPG + ECW, 26,94 a 49,39 MB por hoja entre 1880 y 2002 (0606: 1934 = 38,99 MB; 1948 = 43,76; 1968 = 28,23 y 33,40; 1975 = 27,26) |
| MTN25 1995 (0606-1) y las primeras de las demás hojas (1996-1998) | `GetMap` de la capa `MTN25` **funciona**, pero devuelve la primera edición de cada hoja (mosaico reproyectado), no un original | Mismo reCAPTCHA v3: `bloqueado`. 0606-1 1995: 33,08 MB; la de 2017, 115,13 MB |

`GetMap` de 1 km (500 × 500 px, EPSG:25830, PNG) en un punto de cada hoja: **17 de 17 hojas distintas (5 MTN50 y 12 MTN25) devuelven `image/png`** (200 OK; 241.341 a 662.237 bytes; desviación típica de gris 19,5 a 45,4). Las MTN25 0630-1, 0630-2 y 0630-3 salen con 13 a 61 % de píxeles no blancos: la ventana cae en zonas con poco trazo o en el borde de la hoja, no es fallo. Ejemplos (sha256 completo en `imagenes.json`):

| Hoja | Producto | Municipio de la ventana | Bytes | sha256 (inicio) |
|---|---|---|---|---|
| 0606 | MTN50 (1881) | Colmenar de Oreja | 596.314 | `77c11e2a8ca7` |
| 0606-1 | MTN25 (1995) | Colmenar de Oreja | 525.497 | `ad76065b893a` |

**Resolución efectiva** (curva de gradiente de `verificar_planimetrias.py`, ventana de 300 m pedida a 0,25 m/px, como en #211): MTN50, curva normalizada ≥ 0,99 hasta 2 m, 0,85-0,92 a 4 m y 0,60-0,79 a 8 m → **≈ 4 m/px** (en línea con #17). MTN25, 0,89-0,95 a 2 m y 0,72-0,85 a 4 m → **≈ 2 m/px**. Es `asumido` como estimación sobre el render del WMS y **solo vale para la primera edición**. De los originales de las reediciones no se ha visto ninguna imagen: `bloqueado`, sin sha256 ni resolución propia (la ficha no da los píxeles).

### CA3 — Licencia y atribución

Las 75 fichas de detalle (43 MTN50 y 32 MTN25, todos los archivos que ofrecen las fichas de las hojas del ámbito) dicen lo mismo, sin excepción: el uso de los productos «definidos en la Orden FOM/2807/2015, así como sus derivados, conlleva la aceptación [...] de una licencia de uso, compatible con CC-BY 4.0» (`confirmado`). La atribución de obra derivada («Tipo 3: cuando se genera un nuevo producto») la da la ficha literalmente, por serie y no por edición:

- MTN50, todas las ediciones 1876-2015: `Obra derivada de MTN50ImpresoSerie 1875-2026 CC-BY 4.0 ign.es`
- MTN25, todas las ediciones 1995-2021: `Obra derivada de MTN25ImpresoSerie 1975-2026 CC-BY 4.0 ign.es`

La del WMS (`CC BY 4.0 ign.es` en `AccessConstraints`) y las ya usadas en #17 y #211 siguen valiendo para lo que salga del WMS. **Nada de lo leído queda fuera de lo publicable.** Matices: la fórmula cita la serie, no la hoja ni el año; añadir el año a una obra derivada es `asumido` (el IGN no lo exige ni lo prohíbe). La minuta de 1963 (catastrones) no es una de estas ediciones; su licencia está en #211. Las ediciones de 1936-1938 con sufijos `cgn`, `ngn` y `cen` llevan la misma licencia en su ficha; si tienen otro origen cartográfico, la ficha no lo dice.

### CA4 — Leyenda y clases de camino

`GetLegendGraphic` de las capas `MTN50` y `MTN25` (con `SLD_VERSION=1.1.0`; sin ella da `MissingParameterValue`) devuelve un PNG de 75 bytes sin leyenda y `GetCapabilities` no trae `LegendURL`: **el WMS no sirve leyenda** (`confirmado`). Lo observado a ojo en las ventanas de 1 km (`asumido`, sin leyenda oficial):

| Edición | Clases visibles | ¿A la resolución del WMS? |
|---|---|---|
| MTN50 1881 (WMS) | Camino y senda en doble línea (continua y discontinua) con rótulo («Senda de…», «Camino del…»); ríos en azul con doble trazo; curvas marrones | Sí, a ≈ 4 m/px se leen los rótulos y la doble línea; senda y camino se distinguen por el rótulo y el grosor, no por un símbolo propio |
| MTN25 1995 (WMS) | Carretera en amarillo con borde marrón; camino en negro fino; vía pecuaria como línea discontinua azul con rótulo («Cañada de…»); límites en marrón discontinuo | Sí, a ≈ 2 m/px |
| MTN50 1934, 1948, 1968, 1975 y demás reediciones | **No observado**: no se ha visto ninguna imagen (descarga `bloqueado`) | No aplicable |

### CA5 — Recomendación por edición

La recomendación es de esta historia y la decide el fundador. Criterio: qué aporta frente a lo ya disponible (MTN50 de 1881; minutas de 1943-1964; vuelos AMS 1956-57, 1975 y 1991 en la serie de ortofotos) y qué cuesta obtenerlo (la descarga es manual por reCAPTCHA).

| Edición | Recomendación | Por qué |
|---|---|---|
| MTN50 1928-1938 (0582, 0583, 0605, 0606, 0630) | **Descartar** | Misma escala y base que el MTN50 de 1881 ya georreferenciado; las minutas de 1943-1964 y el AMS 1956-57 la superan en detalle; descarga manual |
| MTN50 1944-1948 (0605 1944, 0630 1946, 0606 y 0582 1948) | **Georreferenciar solo la 0606 de 1948 y solo después de que el fundador baje el zip a mano** (43,76 MB, ficha `sec=10286`) y se compruebe que distingue caminos; el resto, descartar | Es lo más cercano antes del AMS 1956-57 en la hoja de Colmenar; sin ver la imagen no se puede afirmar que aporte más que el catastrón de 1963 |
| MTN50 1966-1975 (0582, 0583, 0605, 0606) | **Descartar** | Coetáneas de los vuelos de 1973-1986 y de 1975 ya en la serie de ortofotos; 1:50.000 a ≈ 4 m/px aporta menos que la ortofoto; descarga manual |
| MTN25 1995-1998 (WMS) | **Descartar como serie histórica; conservar el WMS como contexto** | Posterior a las ortofotos de 1975 y 1991; sirve para rótulos de caminos y vías pecuarias, y ya sale por el WMS sin captcha |
| MTN50 y MTN25 de 1990 en adelante | **Descartar** | Fuera del periodo de interés |

Para decidir con datos las dos filas dudosas hace falta que el fundador baje a mano el zip de la 0606 de 1948 (y, si quiere, el de 1934) y pase sobre el original el análisis de #17/#221.

---

## PARES: AHN (Mesta), Real Chancillería de Valladolid y Catastro de Ensenada en los 7 municipios del piloto (historia #590)

Verificado el 2026-12-05 con peticiones reales desde GitHub Actions (`User-Agent: paso-comun-verificacion/0.1 (proyecto abierto sin animo de lucro)`, una petición por segundo). Solo verificación de fuente: no hay adapter, capa ni nada en `site/`. Fixtures mínimas en `tests/fixtures/pares/` (cada una con su `.procedencia.json`). Una unidad de PARES es una **ficha de archivo**: dice qué hay en un legajo, no dónde estaba un camino ni que hoy sea público. Se cita archivo, signatura y URL; no se copia ningún nombre de persona o sociedad, ni referencia catastral, de las fichas (los títulos de muchas unidades los llevan: aquí solo hay un tema genérico).

### CA1 — Entrada de PARES

| Campo | Valor |
| --- | --- |
| Qué es | Portal de Archivos Españoles (PARES), del Ministerio de Cultura: descripciones e imágenes de los fondos de los Archivos Estatales. Los tres fondos de esta historia: **Diversos-Mesta** del Archivo Histórico Nacional (AHN; es el archivo de la Asociación General de Ganaderos del Reino y del Honrado Concejo de la Mesta, con sus expedientes de deslinde de vías pecuarias), el **Archivo de la Real Chancillería de Valladolid** (pleitos y ejecutorias) y el **Catastro de Ensenada** (1749-1759; Respuestas Generales en el AGS, «Dirección General de Rentas, 1ª Remesa», y, para el campo de Madrid, AHN, Ministerio de Hacienda, libro 7463 bis) |
| URL | Portal `https://pares.cultura.gob.es/` (el dominio antiguo `https://pares.mcu.es/` redirige). Búsqueda: `https://pares.cultura.gob.es/ParesBusquedas20/catalogo/find?texto=<términos>&nm=` (GET, sin captcha). Ficha: `https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/<id>` (URL persistente de la ficha, la que pide el propio portal para citar). Micrositio del Catastro de Ensenada: `https://pares.cultura.gob.es/catastro/` (búsqueda de localidades por POST con sesión) |
| Condiciones de uso y reproducción (literal) | **Aviso legal** (`https://pares.cultura.gob.es/comunes/aviso-legal.html`, leído el 2026-12-05): «El Ministerio de Cultura autoriza la reutilización de los textos, fotografías, imágenes, vídeos y demás contenidos puestos a disposición en el portal del Ministerio de Cultura cuya fuente original sea el propio Ministerio de Cultura de conformidad con las condiciones generales establecidas en los artículos 7 y 8 del Real Decreto 1495/2011, de 24 de octubre […]»; condiciones: «Está prohibido desnaturalizar el sentido de la información.» «Debe citarse la fuente de los documentos objeto de la reutilización. Esta cita podrá realizarse de la siguiente manera: Origen de los datos: Ministerio de Cultura.» «No se podrá indicar, insinuar o sugerir que el Ministerio de Cultura titular de la información reutilizada participa, patrocina o apoya la reutilización que se lleve a cabo con ella.» Para contenidos de terceros: «[…] la descarga de dicho contenido por el usuario exclusivamente para uso privado, siempre que estos contenidos permanezcan íntegros, quedando su uso, reproducción, distribución, comunicación pública, transformación o cualquier otra actividad similar o análoga, totalmente prohibidos, salvo que medie autorización expresa del Ministerio de Cultura.» **Preguntas frecuentes** (`https://pares.cultura.gob.es/preguntas-frecuentes.html`, preguntas 7 y 9, leídas el 2026-12-05): «Las imágenes de PARES cuentan con una marca de agua diseñada para que en ningún momento se dificulte la consulta, lectura, análisis y observación del tenor los documentos […]. La marca de agua sirve para preservar los posibles derechos del Ministerio de Cultura para la autorización, reproducción, distribución y comunicación pública de las imágenes digitalizadas en los Archivos Estatales. Para otros usos distintos a los de consulta, fines educativos o investigación […] las personas interesadas deberán atenerse a lo indicado en las preguntas 8 y 9.» «La información descriptiva y las imágenes de documentos en dominio público conservados en Archivos Estatales y accesibles a través de PARES pueden reproducirse y utilizarse sin permiso previo. La reproducción de documentos que no sean de dominio público solo está permitida para uso privado con fines culturales, científicos o educativos. La difusión de imágenes de estos documentos requerirá de una autorización previa de los titulares de los derechos (Ministerio de Cultura o terceros) […]. En cualquiera de los casos anteriores, la utilización de la documentación deberá incluir la mención al Ministerio de Cultura, así como la cita de la fuente (archivo, signatura, URL de PARES, etc.). La la forma correcta y obligatoria de la cita, es la siguiente: MINISTERIO DE CULTURA, Archivo (indicar el nombre completo del Archivo), Código de Referencia o Signatura.» y, para el recurso electrónico, «[…] Disponible en: (indicar URL persistente tomado de la barra de direcciones de su navegador) [consulta: indicar fecha de consulta].» Además: «si la reproducción de documentos implica la captura y entrega de imágenes por parte del Ministerio de Cultura […] será necesario abonar el correspondiente precio público». **En cada ficha** (p. ej. `DIVERSOS-MESTA,688,Exp.5`, fixture `ficha_ahn_diversos_mesta_688_exp5.html`): «Condiciones de Acceso: Acceso libre», «Condición de accesibilidad a las imágenes: Las imágenes/documentos no tienen restricciones de acceso» y «Condiciones de Reproducción: Libre reproducción», con el mismo texto de la pregunta 9. Textos completos en `tests/fixtures/pares/condiciones_*_extracto.txt` |
| Página y fecha de lectura | Aviso legal `https://pares.cultura.gob.es/comunes/aviso-legal.html`, preguntas frecuentes `https://pares.cultura.gob.es/preguntas-frecuentes.html` y fichas (`.../description/<id>`): todas leídas el 2026-12-05 |
| Estado | `confirmado` para las **condiciones** (leídas en texto primario). **No resuelto por la fuente**: si una unidad concreta es «de dominio público» (lo que permite reproducir sin permiso) o no, que decide el fundador; la ficha dice «Libre reproducción» pero las imágenes llevan marca de agua y las FAQ reservan los derechos del Ministerio para usos distintos de consulta, educación e investigación |
| Decisión propuesta | **Solo cita**: archivo, signatura y URL de la ficha, con la fórmula del portal (`MINISTERIO DE CULTURA, <Archivo>, <signatura>. Disponible en: <URL> [consulta: <fecha>]`), nunca reproducir imágenes ni transcribir textos de las fichas. Una publicación de imágenes pediría otra historia y la decisión del fundador sobre el dominio público de cada unidad (la FAQ 9 lo permite sin permiso solo si lo es). No se ha pedido ningún permiso |

Catálogo curado: `curated/archivo/<ine>/pares.json` (`catalogo_archivo@1`, historia #623, ADR 0112); solo cita. Cada entrada debe ser una fila de la tabla de CA2 (lo comprueba `tests/acceptance/test_historia_623.py`); se lista con `catalogo-archivo`.

### CA2 — Qué hay en los 7 municipios (consulta del 2026-12-05)

**Cómo se consultó.** Búsqueda de texto de PARES (`find`, 100 resultados por página) con `<municipio> <término>` para los términos `mesta`, `cañada`, `vereda`, `cordel`, `deslinde`, `términos`, `pastos`, `ganados`, `vías pecuarias`, `vía pecuaria` y `amojonamiento` (11 consultas por municipio, 77 en total), y **se abrió la ficha de cada unidad** (147 en total) para leer título, signatura, fechas, nivel y alcance antes de clasificarla (no solo el resultado). La búsqueda de PARES es por texto, no por lugar: una unidad que no nombre el municipio con esas palabras no sale, y salen unidades de otro lugar con el mismo nombre (se descartan abajo). El **Catastro de Ensenada** se consultó en el micrositio (búsqueda de localidades, provincia actual Madrid). La tabla recoge unidades sobre el **término** (paso de ganados, pastos, límites, roturaciones, deslinde de vías pecuarias); se omiten las unidades personales o genealógicas del mismo municipio (pleitos de hidalguía, cuentas, expedientes de investigación) y no se listan sus títulos. «Sin resultados» no es «no hay»: son los términos usados.

Recuento de fichas de territorio por fondo y municipio (las filas siguientes dan signatura, fecha y URL):

| Fondo | 28043 Colmenar de Oreja | 28013 Aranjuez | 28052 Chinchón | 28019 Belmonte de Tajo | 28170 Villaconejos | 28180 Villarejo de Salvanés | 28157 Valdelaguna |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Mesta (AHN, `DIVERSOS-MESTA`) | 5 | 2 | 6 | 1 | 3 | 5 | 1 |
| Real Chancillería de Valladolid | 6 | 0 | 8 | 5 | 2 | 5 | 3 |
| Catastro de Ensenada (localidad en el micrositio) | 1 | 0 | 1 | 1 | 1 | 1 | 1 |

Tabla por municipio y fondo. La URL de cada ficha es `https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/<id>`. AHN = Archivo Histórico Nacional; ARCHV = Archivo de la Real Chancillería de Valladolid.

| INE | Fondo | Archivo | Signatura | Fecha | Id de la ficha | Tema (de la ficha) |
| --- | --- | --- | --- | --- | --- | --- |
| 28043 | Mesta | AHN | DIVERSOS-MESTA,67,N.7 | 1610-02-17 | 5287940 | Ejecutoria a petición del Concejo de la Mesta por rompimientos (labrar una dehesa) en el término |
| 28043 | Mesta | AHN | DIVERSOS-MESTA,67,N.8 | 1646-10-30 | 5288196 | Ejecutoria a petición de la Mesta sobre el paso y aprovechamiento de los ganados |
| 28043 | Mesta | AHN | DIVERSOS-MESTA,688,Exp.5 | 1865-1918 | 6323643 | Actas de deslinde y amojonamiento de vías pecuarias del término |
| 28043 | Mesta | AHN | DIVERSOS-MESTA,835,Exp.3 | 1859-1914 | 6801037 | Expediente de vías pecuarias del término |
| 28043 | Mesta | AHN | DIVERSOS-MESTA,1035,Exp.24 | 1941-06-23 | 6711897 | Proyecto de clasificación de las vías pecuarias |
| 28043 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2068,39 | 1610-02-17 | 5730997 | Pleito de la Mesta con vecinos (misma fecha que `DIVERSOS-MESTA,67,N.7`) |
| 28043 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2176,25 | 1615-01-18 | 5742120 | Pleito de vecinos con la Mesta |
| 28043 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2528,16 | 1629-09-05 | 5756504 | Pleito entre concejos sobre derecho de pastos |
| 28043 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2746,30 | 1646-10 | 5750293 | Pleito de la Mesta con el concejo (misma fecha que `DIVERSOS-MESTA,67,N.8`) |
| 28043 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1807,47 | 1596-04-30 | 6054556 | Pleito con la Mesta sobre roturación de tierras que eran de aprovechamiento ganadero (también Belmonte de Tajo) |
| 28043 | Chancillería | ARCHV | PERGAMINOS,CARPETA,170,1 | 1295-09-29 | 543283 | Sentencia arbitral sobre mojones entre términos y pasto de ganados (también Belmonte de Tajo y Villarejo de Salvanés) |
| 28043 | Mesta (otra sección) | AHN | CONSEJOS,25750,Exp.9 | 1662 | 2849602 | La villa contra el Concejo de la Mesta sobre unos acuerdos (sección Consejos, no Diversos-Mesta; «Sin sentencia») |
| 28043 | Ensenada | AGS | AGS_CE_RG_L613_0744 a 0818 | 1750s | localidad 5835 | Respuestas Generales (75 imágenes); provincia antigua Toledo, partido de Ocaña |
| 28013 | Mesta | AHN | DIVERSOS-MESTA,830,Exp.14 | 1863-1934 | 6797158 | Expediente de vías pecuarias del término |
| 28013 | Mesta | AHN | DIVERSOS-MESTA,1225,Exp.252 | 1961-12-06 | 6502708 | Certificación de vías pecuarias |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,75,N.11 | 1530-04-13 | 5312525 | Sentencia sobre exigencia de tributo a los ganados trashumantes que pasan por los términos del condado |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,75,N.12 | 1603-05-16 | 5312534 | Ejecutoria sobre el paso de los ganados por los ejidos; **la ficha se contradice**: el título dice Chinchón (Madrid) y el alcance «Chinchilla (Albacete)» |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,75,N.13 | 1617-09-09 | 5312535 | Ejecutoria sobre roturaciones en un sitio del término |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,75,N.14 | 1634-02-11 | 5312536 | Ejecutoria sobre roturación de un lugar que impedía el paso |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,974,Exp.3 | 1853-1929 | 7031589 | Expediente sobre las vías pecuarias del término (cerramiento del término y separación de la mancomunidad del sexmo) |
| 28052 | Mesta | AHN | DIVERSOS-MESTA,689,Exp.2 | 1900-01-27 | 6324363 | Oficio de remisión de documentos relativos a las vías pecuarias |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2226,22 | 1617-09-09 | 5738110 | Pleito del concejo con la Mesta (misma fecha que `DIVERSOS-MESTA,75,N.13`) |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2591,62 | 1634-02 | 5755349 | Pleito de la Mesta con un vecino (misma fecha que `DIVERSOS-MESTA,75,N.14`) |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1522,19 | 1584-12-03 | 5232770 | Pleito con la Mesta sobre roturación de una dehesa (en Tielmes, no en Chinchón) |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 950,4 | 1559-07-04 | 3609795 | Pleito con Morata de Tajuña sobre el aprovechamiento de un término para pasto |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 951,28 | 1559-07-01 | 3612845 | Pleito con Valdelaguna sobre rozar y aprovechar pastos de sus términos |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1085,12 | 1565-09-05 | 4125598 | Pleito sobre llevar ganados a pastar en los términos |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 403,65 | 1527-12-10 | 496803 | Pleito de Valdemoro con Chinchón, Ciempozuelos y San Martín de la Vega sobre aprovechamiento de términos |
| 28052 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1729,55 | 1592-11-27 | 5906722 | Pleito de Chinchón, Morata y Villaconejos con Torrejón de Velasco sobre paso y portazgo (por el término de Torrejón, no por el propio) |
| 28052 | Ensenada | AGS | AGS_CE_RG_L547_0003 a 0092 | 1750s | localidad 8293 | Respuestas Generales (90 imágenes); provincia antigua Segovia, entidad principal de Valdelaguna y Villaconejos |
| 28019 | Mesta | AHN | DIVERSOS-MESTA,832,Exp.4 | 1863-1864 | 6799096 | Expediente de vías pecuarias del término (informe del acta de deslinde) |
| 28019 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 384,58 | 1526-02-22 | 517797 | Pleito con Villarejo de Salvanés sobre la ocupación de términos propios y talas |
| 28019 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 714,26 | 1550-09-13 | 5706447 | Pleito con Valdelaguna sobre aprovechamiento de pastos |
| 28019 | Chancillería | ARCHV | PL CIVILES,PÉREZ ALONSO (F),CAJA 3599,3 | 1559-1573 | 219144 | Pleito con Villarejo de Salvanés sobre el aprovechamiento de los pinares de sus términos |
| 28019 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1807,47 | 1596-04-30 | 6054556 | (Ver Colmenar de Oreja) |
| 28019 | Chancillería | ARCHV | PERGAMINOS,CARPETA,170,1 | 1295-09-29 | 543283 | (Ver Colmenar de Oreja) |
| 28019 | Ensenada | AGS | AGS_CE_RG_L457_0135 a 0167 | 1750s | localidad 12676 | Respuestas Generales (33 imágenes); provincia antigua Madrid |
| 28170 | Mesta | AHN | DIVERSOS-MESTA,694,Exp.5 | 1863-02-20 | 6329844 | Copia de un acta de deslinde y amojonamiento de vías y servidumbres pecuarias |
| 28170 | Mesta | AHN | DIVERSOS-MESTA,836,Exp.6 | 1863-1934 | 6801870 | Expediente de vías pecuarias del término |
| 28170 | Mesta | AHN | DIVERSOS-MESTA,1036,Exp.49 | 1972-04-07 | 6718505 | Proyecto de clasificación de las vías pecuarias |
| 28170 | Chancillería | ARCHV | PL CIVILES,FERNANDO ALONSO (F),CAJA 163,6 | 1540-1550 | 203058 | Pleito del concejo sobre la posesión de dos tierras compradas en su término |
| 28170 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1729,55 | 1592-11-27 | 5906722 | (Ver Chinchón) |
| 28170 | Ensenada | AGS | AGS_CE_RG_L547_0305 a 0344 | 1750s | localidad 8445 | Respuestas Generales (40 imágenes); provincia antigua Segovia, entidad principal de Chinchón |
| 28180 | Mesta | AHN | DIVERSOS-MESTA,836,Exp.15 | 1859-1933 | 6802962 | Expediente de vías pecuarias del término |
| 28180 | Mesta | AHN | DIVERSOS-MESTA,694,Exp.12 | 1969-02-12 | 6330162 | Solicitud de certificaciones relativas a las vías pecuarias |
| 28180 | Mesta | AHN | DIVERSOS-MESTA,1036,Exp.52 | 1969-1970 | 6718608 | Proyecto de clasificación de las vías pecuarias |
| 28180 | Mesta | AHN | DIVERSOS-MESTA,1287,Exp.52 | sin fecha | 6540143 | Certificación de vías pecuarias |
| 28180 | Mesta | AHN | DIVERSOS-MESTA,1287,Exp.54 | sin fecha | 6541429 | Certificación de vías pecuarias |
| 28180 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1344,73 | 1577-02-09 | 7322580 | Pleito con Valdaracete sobre aprovechamiento de pastos y términos |
| 28180 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 1362,25 | 1578-01-11 | 12738323 | Pleito de Valdaracete sobre el incumplimiento de una ejecutoria anterior de pastos |
| 28180 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 384,58 | 1526-02-22 | 517797 | (Ver Belmonte de Tajo) |
| 28180 | Chancillería | ARCHV | PL CIVILES,PÉREZ ALONSO (F),CAJA 3599,3 | 1559-1573 | 219144 | (Ver Belmonte de Tajo) |
| 28180 | Chancillería | ARCHV | PERGAMINOS,CARPETA,170,1 | 1295-09-29 | 543283 | (Ver Colmenar de Oreja) |
| 28180 | Ensenada | AGS | AGS_CE_RG_L623_0706 a 0756 | 1750s | localidad 6252 | Respuestas Generales (51 imágenes); provincia antigua Toledo, partido de Ocaña |
| 28157 | Mesta | AHN | DIVERSOS-MESTA,693,Exp.7 | 1862-08-17 | 6329186 | Copia de un expediente de deslinde de vías pecuarias del término |
| 28157 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 2013,89 | 1606-09-20 | 5726537 | Pleito del concejo con la Mesta |
| 28157 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 714,26 | 1550-09-13 | 5706447 | (Ver Belmonte de Tajo) |
| 28157 | Chancillería | ARCHV | REGISTRO DE EJECUTORIAS,CAJA 951,28 | 1559-07-01 | 3612845 | (Ver Chinchón) |
| 28157 | Ensenada | AGS | AGS_CE_RG_L547_0256 a 0305 | 1750s | localidad 8443 | Respuestas Generales (50 imágenes); provincia antigua Segovia, entidad principal de Chinchón |

Sin resultados y descartes (con los términos usados el 2026-12-05):

- **28013 Aranjuez, Real Chancillería**: sin resultados en el fondo: ninguna de las consultas `Aranjuez` + cada uno de los once términos devolvió una unidad de la Chancillería.
- **28013 Aranjuez, Catastro de Ensenada**: sin resultados en el micrositio (búsqueda de localidades «empieza por» y «contiene» `Aranjuez`, con provincia Madrid y sin provincia). No equivale a «no hay»: el micrositio dice que «las respuestas generales del campo de Madrid se guardan en el Archivo Histórico Nacional […] libro 7463 bis» y no se buscó dentro de ese libro por otra vía.
- **28013 Aranjuez, Mesta**: tres unidades `DIVERSOS-MESTA,239,N.5`, `DIVERSOS-MESTA,249,N.18a` y `AGUILAR,C.157,D.30-32` solo tienen «Aranjuez» como lugar de expedición de reales órdenes (no tratan del término): descartadas.
- **28180 Villarejo de Salvanés, Mesta**: los términos `mesta`, `cañada`, `vereda`, `cordel`, `deslinde` y `amojonamiento` no dieron nada; solo `vías pecuarias` dio las cinco unidades de arriba.
- **28157 Valdelaguna**: las búsquedas mezclan tres Valdelaguna: el de Madrid y el valle de Valdelaguna (Burgos), y dan unidades de Guadalajara con «cordel de Valdelaguna». Se descartan por no ser del término: `DIVERSOS-MESTA,651,Exp.66` (Burgos), `DIVERSOS-MESTA,672,Exp.38` y `673,Exp.1` (Guadalajara), tres pleitos de la Chancillería (Burgos) y `RGS,LEG,148906,122` del AGS (1489, Burgos).
- **Mesta, otros no listados**: `DIVERSOS-MESTA,188,N.4` (Segovia, 1745, derechos de paso por jurisdicción del conde de Chinchón: no es del término) y, en la Chancillería, `REGISTRO DE EJECUTORIAS,CAJA 1470,70` (cañada de Brunete, no de Chinchón) se descartan por ser de otro lugar.
- **«Resultados» de otros fondos** (Archivo Histórico de la Nobleza, AGS, AGI, AGA, archivos americanos…): salen en las mismas consultas y no son de esta historia; no se listan.
- **Hay lo mismo en dos fondos**: las ejecutorias de la Mesta de 1610, 1617, 1634 y 1646 constan en `DIVERSOS-MESTA` (AHN) y en la Chancillería con la misma fecha; no se han cotejado las dos copias.

### CA3 — Fixtures

`tests/fixtures/pares/` contiene respuestas reales mínimas, cada una con `<fichero>.procedencia.json` (fuente, URL, fecha de descarga, condiciones, sha256): `ficha_ahn_diversos_mesta_688_exp5.html` (ficha de una unidad), `busqueda_colmenar_vias_pecuarias.html` (resultado de búsqueda con 3 unidades), `ensenada_visor_colmenar_de_oreja.html` (visor de localidad del Catastro de Ensenada) y los dos extractos de condiciones. Ninguna lleva imágenes ni nombres de personas o sociedades.

### CA4 — Canales sin leer o con reserva

- **Captcha o persona delante**: **no apareció ninguno** en la búsqueda, las fichas, el aviso legal ni el micrositio durante esta verificación (la palabra `captcha` no figura en el HTML de la página de búsqueda, los resultados, el micrositio ni sus localidades). Cuando se pidan copias, la consulta de originales en sala (las FAQ 8 y 11: identificación y, para copias, datos personales y presupuesto) o autorización de reproducción, hay una persona delante: **eso no se intentó** y queda para el fundador en #531.
- **Imágenes de las unidades**: `no leídas`. No se abrió el visor de imágenes de PARES ni se descargó ninguna; solo se leyeron las fichas. El visor de Ensenada, abierto sin la búsqueda previa, devuelve «No hay imágenes disponibles»: la URL de una localidad necesita la sesión de la búsqueda, y no es un enlace persistente (se cita la localidad por su número del micrositio).
- **Respuestas Generales de Ensenada, contenido**: `no leídas`; no se miró lo que dicen sobre caminos, ejidos o pastos de cada término (las preguntas 1-40 del Interrogatorio de 1749 incluyen tierras del común y ganadería).
- **Libro 7463 bis del AHN** (campo de Madrid, Ensenada): `no consultado` (ver Aranjuez).
- **Otros archivos** (Archivo Regional, Archivo General de Palacio, etc.): fuera de alcance, van a #531.
- **El buscador no filtra por archivo con la URL**: los filtros de «Archivos» por GET (`idA=`) devuelven vacío; el filtro se hizo por la signatura (`DIVERSOS-MESTA`, `REGISTRO DE EJECUTORIAS`…) y el archivo de la ficha.

## Callejero de la Comunidad de Madrid (Nomecalles): viales, licencia y cobertura (historia #584)

Verificado el 2026-12-05 (hija de #582). Solo verificación: no entra en código ni en el mapa. Fixtures y procedencia en `tests/fixtures/callejero_madrid/`.

- **Qué es**: «Conjunto de viales, números y capas de agregación territorial […] de todo el ámbito territorial de la Comunidad de Madrid», elaborado por el Instituto de Estadística (Subdirección General de Estadística) y servido por la IDEM. Es el callejero postal oficial (viales, aproximaciones postales y paseillos), no un inventario de caminos públicos.
- **Estado: `confirmado`** para licencia, descarga y contenido. Reserva: el aviso legal propio del Instituto de Estadística no se pudo leer (ver canales).
- **URL de la ficha**: https://datos.gob.es/catalogo/a13002908-callejero-de-la-comunidad-de-madrid1 (el identificador del catálogo lleva un `1` final; sin él la API devuelve cero resultados). **Descarga ATOM**: https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_callejero.xml; feed de la capa `IDEM_GDIE_G_CALLES`: `…/atom/dataset_feeds/callejero/callejero.cm.xml` → https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/recursos/Direcciones/Callejero_CM.zip (32.797.155 bytes, Shapefile, ETRS89 UTM 30N, `EPSG:25830`); feed por municipio `…/callejero/AppCallePaseillo_<ine>.xml` → `…/recursos/Direcciones/Por_Municipios/zip/AppCallePaseillo_<Municipio>.zip` (calles, aproximaciones postales y paseillos). Metadatos ISO 19139: `…/catalogocartografia/srv/spa/csw?SERVICE=CSW&VERSION=2.0.2&REQUEST=GetRecordById&outputSchema=http://www.isotc211.org/2005/gmd&ElementSetName=full&ID=spacm_callescm`. Contacto del feed: `callejeros@madrid.org`.
- **Licencia (literal)**: «CC BY 4.0 Comunidad de Madrid». Aparece igual en `<rights>` del feed de servicio, de cada feed de dataset y en `useConstraints` del CSW (con el enlace https://creativecommons.org/licenses/by/4.0/deed.es); el acceso: «Sin limitaciones al acceso público.» Atribución: «Comunidad de Madrid. Instituto de Estadística, Callejero de la Comunidad de Madrid (CC BY 4.0)» (la forma exacta la fija la historia que lo incorpore). Aviso del propio metadato (literal, relevante para el uso): «los datos geográficos y servicios de información geográfica que se facilitan tienen carácter meramente orientativo y en ningún caso podrán ser vinculantes para la resolución de los procedimientos administrativos en los que pudieran ser utilizados».
- **Fechas**: creación 1995-12-31; revisión 2026-01-28 (CSW) = `updated` del feed (2026-01-28); fecha de los metadatos 2026-02-04; el Shapefile lleva `CreaDate` 2025-12-04; frecuencia «Anual» (el linaje habla de dos actualizaciones al año). Fecha de publicación de la ficha: **no leída** (la ficha HTML da 503). Fecha de descarga: 2026-12-05.
- **Códigos** (DBF `GDIE_G_CALLES`, 11 campos, 48.841 registros, ninguno borrado): `CDMUNICIPI` (3 dígitos, el INE sin la provincia: `043` = 28043), `CDVIAL` (8 caracteres, único por registro en los 7 municipios: `04300705`; con letra en el 4.º lugar en vías rurales, p. ej. `043A0044`; significado de la letra **no documentado**), `CDVIAL_INE` (5 dígitos; vacío en carreteras como `M-305`), `CDTVIA` (tipo de vía abreviado: `Calle`, `Cmno`, `Vreda`, `Cñada`, `Senda`, `Crril`, `Pista`, `Ctra`, `Praje`, `Trva`…), `DSVIAL` (nombre sin el tipo), `DSVIAL_25`, `DSVIAL_NOR` (nombre normalizado en mayúsculas sin tildes), `DSPART`, `TIPOLOGIA` (siempre `0` en toda la Comunidad) y `GEOMETRY1_` (longitud en metros). Globalmente `Cmno` 3.468, `Vreda` 136, `Cñada` 95, `Senda` 95, `Crril` 23, `Pista` 9. **Codificación del DBF: CP850** (DOS), no Latin-1 como anotó #584: el byte de idioma de la cabecera (posición 29) vale `0x02` (página de códigos 850) y los textos lo confirman (`0xA4` = ñ en `Cñada` y `Doña`, `0xA2` = ó en `Chinchón`, `0xA1` = í en `Yeserías`); leídos en Latin-1 salían `C¤ada`, `Chinch¢n` y `Yeser¡as` (corrección de #624, 2026-12-05). La fixture `calles_ambito_caminos.csv` de #584 se generó en Latin-1 y conserva esos caracteres: se vuelve a descodificar con `texto.encode("latin-1").decode("cp850")`.
- **Geometría**: las vías son `PolyLine` (tipo 3 del SHP) en el 100 % de los registros, una por vial, a veces con varias partes; la longitud del DBF coincide con la del SHP (diferencia máxima 3·10⁻⁸ m en las 302 filas de la fixture). Es el **eje** de la vía, no su anchura ni su borde. Las aproximaciones postales (números) son puntos y los paseillos, líneas cortas (≈ 10 m) de la vía al portal: no se usan aquí.

### Cobertura en los 7 municipios del ámbito

Contado sobre `Callejero_CM.zip` (los tres municipios sin capa de calles en su ZIP municipal están en el de toda la Comunidad). Tabla **recalculada por #624** con el código de `callejero-caminos-municipios` (DBF en CP850; `domain/road_name.py`) sobre el ZIP de sha256 `f969a4fc…` (el mismo de #584), el 2026-12-05. «Por tipo» = `CDTVIA` ∈ {`Cmno`, `Vreda`, `Cñada`, `Senda`, `Crril`, `Pista`} (criterio `tipo` + `tipo_y_nombre`); «por nombre» = solo por nombre (criterio `nombre`): el nombre `DSVIAL` contiene una palabra entera `camino`, `vereda`, `cañada`, `cordel`, `colada`, `senda`, `carril`, `pista`, `azagador`, `trocha`, `abrevadero` o `descansadero` (sin tildes ni mayúsculas) y el tipo no es de camino; `tipo_y_nombre` = los dos a la vez.

**Cambio respecto a #584**: «por tipo» no cambia; «por nombre» sube en Chinchón (2 → 4) y Villaconejos (0 → 1), porque el filtro de #584, sobre el DBF leído en Latin-1, no veía «Ca¤ada» en el nombre. Tampoco es cierto que el nombre no repita el tipo: hay 4 viales `tipo_y_nombre` (`Cmno` «Cañada…»). La última columna conserva el recuento de #584, que es el que da `calles_ambito_caminos.csv` (filtrado en Latin-1).

| Municipio | INE | Vías con nombre | Caminos, veredas, cañadas o similares por tipo (desglose) | Por nombre (CP850, #624; tipo `Calle` u otro) | Geometría | Longitud por tipo | `tipo_y_nombre` | Por nombre en #584 (Latin-1) |
|---|---|---|---|---|---|---|---|---|
| Colmenar de Oreja | 28043 | 420 | 97 (`Cmno` 82, `Senda` 9, `Cñada` 3, `Vreda` 2, `Crril` 1) | 6 (4 «Camino de…» y «Vereda del Cristo» de tipo `Calle`; «Camino de Valdegredelo» de tipo `Custa`) | Eje (`PolyLine`, 49 vías multiparte) | 197,1 km | 1 (`Cmno` «Cañada Militar») | 6 |
| Aranjuez | 28013 | 572 | 56 (`Cmno` 51, `Cñada` 2, `Vreda` 1, `Senda` 1, `Crril` 1) | 1 («Camino de Santiago», `Calle`) | Eje (90 multiparte) | 134,3 km | 0 | 1 |
| Chinchón | 28052 | 207 | 18 (`Cmno` 16, `Vreda` 1, `Senda` 1) | 4 («Camino del Montero» y «Vereda Blanca», tipo `Praje`; «Cañada», `Calle`; «Cañada de la Galiana», `Ctra`) | Eje (56 multiparte) | 24,8 km | 0 | 2 |
| Belmonte de Tajo | 28019 | 118 | 39 (`Cmno` 36, `Senda` 3) | 2 («Camino Cristo» y «Senda de la Solana», `Calle`) | Eje (14 multiparte) | 59,1 km | 2 (`Cmno` «Cañada Morena» y «Cañada») | 2 |
| Villaconejos | 28170 | 114 | 25 (`Cmno` 21, `Vreda` 1, `Cñada` 1, `Senda` 1, `Crril` 1) | 1 («Cañada del Pastor», `Calle`) | Eje (8 multiparte) | 44,8 km | 0 | 0 |
| Villarejo de Salvanés | 28180 | 236 | 46 (`Cmno` 42, `Senda` 3, `Vreda` 1) | 1 («Camino Calvario», `Calle`) | Eje (34 multiparte) | 103,4 km | 1 (`Cmno` «Cañada») | 1 |
| Valdelaguna | 28157 | 86 | 8 (`Cmno` 7, `Senda` 1) | 1 («Camino del Bosque», `Calle`) | Eje (12 multiparte) | 4,5 km | 0 | 1 |

En la capa derivada (recortada con el límite del IGN), la longitud total de caminos es 201,7 km en Colmenar, 134,5 en Aranjuez, 30,2 en Chinchón, 59,6 en Belmonte, 45,0 en Villaconejos, 103,6 en Villarejo y 5,4 en Valdelaguna (≈ 580 km); ningún vial de camino quedó fuera de su término (`descartados_fuera_del_termino` 0 en los siete) y no hubo partes degeneradas.

Cobertura: los siete municipios tienen capa de calles, con `CDVIAL` único por registro. Los ZIP municipales de Valdelaguna, Villaconejos y Villarejo de Salvanés **no traen** `GDIE_G_CALLES` (solo aproximaciones postales y paseillos); Colmenar, Aranjuez, Chinchón y Belmonte sí, y coinciden en recuento con el ZIP de toda la Comunidad (420, 572, 207, 118). Un vial es la entrada del callejero municipal (nombre de uso postal), no un tramo de camino con su inicio y su fin: un camino rural largo puede ser un vial o varios.

### Canales consultados

- Leídos: API de datos de datos.gob.es (título «Callejero de la Comunidad de Madrid»: descripción, periodicidad anual, distribuciones, identificador `spacm_callescm`); servicio ATOM y feeds de la IDEM; CSW ISO 19139 (licencia, fechas, linaje); `GDIE_G_CALLES.shp.xml`; los siete ZIP municipales y `Callejero_CM.zip` (DBF y SHP leídos con la biblioteca estándar).
- **No se pudieron leer**: la ficha HTML de datos.gob.es (`503`, «Error 500 - Error interno del servidor», tres intentos); el aviso legal del Instituto de Estadística (las URL probadas de comunidad.madrid dan `404`); el visor Nomecalles (`gestiona.comunidad.madrid/nomecalles_web`, aplicación de una sola página; `/nomecalles/` da `404`). Un canal ilegible no equivale a «no hay» ninguna condición adicional. Nada exigió captcha, login ni una persona delante.

### Decisión propuesta: **interno primero; indicio solo como cita**

- **Licencia**: CC BY 4.0 permite redistribuir con atribución; la capa podría publicarse en el mapa como contexto cuando una historia posterior lo decida (con ADR, porque es un proveedor nuevo: Instituto de Estadística).
- **Como indicio de vía pública**: **solo cita**, no evidencia por sí misma. Es el callejero postal de los ayuntamientos: que figure un «Camino de…» prueba que el municipio lo nombra, no su titularidad, anchura ni uso público, y el propio metadato lo declara «meramente orientativo». Un nombre rural en un vial de tipo `Calle` (p. ej. «Camino del Cementerio») es habitual. Úsese para casar nombres y como contexto («consta en el callejero oficial»), nunca como dictamen. Ningún dato de titularidad.
- **Valor**: eje real y oficial con nombre (≈ 568 km de vías de tipo camino o similar en el ámbito) que complementa vías pecuarias, Catastro y red del IGN, y permite preguntar por caminos con nombre que no aparecen en las demás capas.
- Fixtures (sin geometría, sin titularidad ni referencias catastrales): `callejero_cm_feed.xml`, `feed_municipio_28043.xml`, `calles_ambito_caminos.csv` (302 viales del ámbito por tipo o por nombre) y `procedencia.json` (URL, fecha de descarga, licencia y sha256). El ZIP completo queda en la caché interna `data/raw/callejero_madrid/` (fuera de git); se reproduce descargando `Callejero_CM.zip` (sha256 `f969a4fca45b280da5649c650719db4e4acf996b711ec2c1f2385d33bd1b2422` el 2026-12-05) con `User-Agent: paso-comun-verificacion/0.1` y leyendo `gdie_g_calles.dbf` y `GDIE_G_CALLES.shp`; lo cambia la actualización semestral.

### Capa interna (historia #624)

- Comando: `uv run python -m parcel_intel.cli.main callejero-caminos-municipios [--municipio <ine> ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/callejero_caminos]` (sin `--municipio` ni `--ambito`, el ámbito). ADR 0114.
- Cadena: feed de servicio `ds.cm_callejero.xml` (entrada `IDEM_GDIE_G_CALLES`, con un espacio final en el feed real: se compara tras recortar) → feed del dataset `callejero.cm.xml` (su `<rights>` debe ser literalmente «CC BY 4.0 Comunidad de Madrid») → `Callejero_CM.zip`. Los tres, en la caché cruda inmutable `data/raw/callejero_madrid/` (la clave es la URL). Se usa siempre el ZIP de toda la Comunidad.
- Lectura: `.prj` (ETRS89 / UTM 30N; el real está grabado en `tests/fixtures/callejero_madrid/gdie_g_calles.prj`), SHP solo `PolyLine` y coordenadas dentro de la Comunidad, DBF en CP850 con lista blanca (`CDMUNICIPI`, `CDVIAL`, `CDTVIA`, `DSVIAL`). Derivado `data/derived/callejero_caminos/<ine>.geojson` (EPSG:25830, `redistribucion: solo_uso_interno`): un vial de camino por feature, recortado con el límite del IGN de su `CDMUNICIPI`, con `criterio` (`tipo`, `nombre`, `tipo_y_nombre`). No se publica ni entra en el kit.
- **Edición nueva**: la URL del ZIP no cambia entre ediciones (una o dos al año) y la caché nunca sobrescribe: para usar una edición nueva hay que **borrar a mano** las entradas de `data/raw/callejero_madrid/` (feeds y ZIP) y volver a ejecutar el comando con red. Después, recalcular la tabla de cobertura de arriba.
- Fixtures de #624: `feed_servicio_extracto.xml` (recorte del feed de servicio real de 1.020.772 bytes, sha256 `7c8c7e14d1cf55db537b3445fa464ff07151dc96c5e50744edcfff2e459d569f`, descargado el 2026-12-05: la cabecera y las tres entradas de toda la Comunidad), `gdie_g_calles.prj` (el real) y `generar_zip_sintetico.py` (ZIP sintético en memoria, con los 11 campos reales en CP850 y señuelos). Pasada real del 2026-12-05 desde el runner de Actions: la IDEM respondió y el ZIP tenía el mismo sha256 que en #584.

### Cita en los indicios (historia #625)

- La capa sigue interna (`solo_uso_interno`). `publicar-discrepancias` la lee de `--capas/callejero_caminos/` y publica, solo en los indicios cuyo trazado coincide con un vial (≥ 50 m y ≥ 0,5 de la longitud a ≤ 10 m del eje; valores no validados), una fila informativa fija con la atribución «Comunidad de Madrid. Instituto de Estadística, Callejero de la Comunidad de Madrid (CC BY 4.0)» y el aviso literal «meramente orientativo». Nunca sale el nombre, el `CDVIAL`, el tipo ni la geometría del vial. ADR 0117.

## Enlaces de consulta externos, no son fuente (historia #682)

Los botones de las fichas del backoffice (candidato e indicio) abren el punto medio del tramo en servicios de terceros con imagen más reciente que la ortofoto PNOA (Colmenar: vuelo de julio de 2023). **Son enlaces de consulta, no fuentes de datos**: no entran en la tubería, en la procedencia ni en ninguna capa; nada se incrusta, se descarga ni se publica. Del tramo solo salen las dos coordenadas (5 decimales).

| Servicio | Plantilla | Verificación (2026-12-07) |
|---|---|---|
| Google Maps satélite | `https://www.google.com/maps/@?api=1&map_action=map&center={lat}%2C{lng}&zoom=18&basemap=satellite` | Documentación oficial de Google Maps URLs. Pendiente de comprobar en el navegador. |
| Street View | `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat}%2C{lng}` | Documentada; sin cobertura cercana la documentación no dice qué hace (sin confirmar). |
| Bing Maps aérea | `https://www.bing.com/maps/default.aspx?cp={lat}~{lng}&lvl=18&style=a` | Documentación de Bing Maps (Microsoft Learn); avisa de que los parámetros están sujetos a cambios. |
| Copernicus Browser, Sentinel-2 L2A | `https://browser.dataspace.copernicus.eu/?zoom=15&lat={lat}&lng={lng}&datasetId=S2_L2A_CDAS&layerId=1_TRUE_COLOR&date=latest&cloudCoverage=30` | `deep-linking.txt` del repositorio oficial `eu-cdse/copernicus-browser`; la URL responde 200 (es una SPA). Sin confirmar que `cloudCoverage` se aplique junto a `date=latest`. |

Ninguna se ha comprobado aún visualmente en cada servicio (criterio manual CA10 de la historia). Privacidad y uso en `docs/runbook-backoffice.md` (sección «Enlaces a mapas externos en las fichas»).

## Pasada local del piloto (#512)

Procedimiento en `docs/runbook-piloto-candidatos.md`. El fundador anota aquí, por municipio y solo con recuentos (sin referencias catastrales, números de parcela, `trail_id`, `candidate_id` ni nombres de personas), la plantilla del §6 del runbook.

Pasada del 2026-12-05 en el portátil del fundador, lanzada por Claude Code a petición suya. Todos los pasos salieron con 0 y el test CA7 (`pytest -m "acceptance and integration" tests/acceptance/test_historia_512.py`) pasó. Los seis municipios `pendiente_local` mostraron el aviso de #511, como se espera. Un municipio con 0 candidatos no es un fallo (runbook, §4). «Bytes del despliegue armado» son los de `public/paquetes/<ine>/` (paquetes e índice).

- Colmenar de Oreja (28043):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 505
  - candidatos: 38
  - ventanas de imagen: 41
  - paquetes: 38
  - bytes del despliegue armado: 8937872
  - fallos: ninguno
- Aranjuez (28013):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 381
  - candidatos: 16
  - ventanas de imagen: 16
  - paquetes: 16
  - bytes del despliegue armado: 7796953
  - fallos: ninguno
- Chinchón (28052):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 364
  - candidatos: 42
  - ventanas de imagen: 44
  - paquetes: 42
  - bytes del despliegue armado: 7079371
  - fallos: ninguno
- Belmonte de Tajo (28019):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 36
  - candidatos: 0
  - ventanas de imagen: 0
  - paquetes: 0
  - bytes del despliegue armado: 293
  - fallos: ninguno
- Villaconejos (28170):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 132
  - candidatos: 8
  - ventanas de imagen: 8
  - paquetes: 8
  - bytes del despliegue armado: 360990
  - fallos: ninguno
- Villarejo de Salvanés (28180):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 497
  - candidatos: 0
  - ventanas de imagen: 0
  - paquetes: 0
  - bytes del despliegue armado: 293
  - fallos: ninguno
- Valdelaguna (28157):
  - fecha: 2026-12-05
  - comandos ejecutados: vias-pecuarias-municipios, camino-actual-municipios, catastro-caminos, discrepancias, candidatos-corte, imagenes-comparacion, paquete-evidencia, armar-backoffice
  - parcelas de camino: 189
  - candidatos: 0
  - ventanas de imagen: 0
  - paquetes: 0
  - bytes del despliegue armado: 293
  - fallos: ninguno

## Cartografía histórica del Real Sitio de Aranjuez (historia #536)

Dos documentos históricos paginados, sin WMS (ADR 0110; feature #532): la imagen de trabajo de cada unidad es una página del PDF de la caché interna `data/raw/cartografia_historica_aranjuez/`, extraída en local sin recodificar (#537). Los PDF solo están en el portátil del fundador (no existen en Actions): la **fecha de descarga** y el **sha256** completo de cada uno los aporta el fundador en local y quedan marcados `pendiente-local` hasta entonces (#532 da los ocho primeros caracteres). Cobertura parcial: ninguno de los dos cubre todo un término (Loup, las fincas de la Corona; Aguirre, el núcleo del Real Sitio), así que no hay par de ausencia «vía pecuaria → documento» (ADR 0110, decisión 7).

Redistribución: los **trazados derivados** (dibujados a mano sobre la página y georreferenciados) son publicables con la atribución de cada documento cuando haya una unidad aceptada; la **imagen** de la página es de **solo uso interno** (política vigente de #532: no se aloja ni se publica ninguna imagen de los planos).

### Planos del Real Sitio de Aranjuez (Santiago Loup, 1810) — `plano_real_sitio`

- Título: «Planos del Real Sitio de Aranjuez», «hechos por Dn. Santgo. Loup». Fecha: 1810. Signatura: **G-10-1** (Cartoteca del IGN).
- URL de la ficha: https://www.ign.es/web/catalogo-cartoteca/resources/html/009572.html (leída en su PDF, `https://www.ign.es/web/catalogo-cartoteca/resources/pdfcards/card009572.pdf`, por el arquitecto el 2026-12-02).
- Descripción física: 1 atlas de 22 hojas con 11 mapas en color (planos manuscritos de fincas de la Corona).
- Escala del catálogo: «Escala indeterminada» (nota: «Escalas gráficas de 6 pulgadas por 1200 barras»). En el modelo, `scale_denominator` nulo.
- Licencia literal: `CC-BY 4.0 ign.es` — estado **`asumido`**. Las condiciones de licencia del IGN (https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf, punto 4) fijan la fórmula «Obra derivada de <identificador del producto> <fecha> CC-BY 4.0 <atribución de productores>»; no se ha encontrado una página del IGN que diga expresamente que los fondos digitalizados de la Cartoteca entran en esa licencia (las «Normas de la Biblioteca y Cartoteca», enero 2025, no hablan de licencia). El literal de atribución por capa es el del `.procedencia.json` del fundador (#532).
- Atribución por capa: «Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY 4.0 ign.es». Por trazado (`derived_work_attribution`): «Obra derivada de Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, signatura G-10-1, página <n> 1810 CC-BY 4.0 ign.es».
- Fichero en la caché interna: `data/raw/cartografia_historica_aranjuez/<fichero>.pdf` (nombre del fundador). Páginas: 11 (de #532; se confirma en local).
- Fecha de descarga: `2026-12-02` (`.procedencia.json` del fundador)
- sha256: `6da1336d3f4c51aaf821c9ba5cae817ded5e68e1bf81012d65666da2a6df9cfe`
- `redistribucion`: trazados derivados `publicable`; imagen de la página `solo_uso_interno`.
- Unidades: `loup1810-p<NN>-h<n>` (página del PDF 01..11), imagen `pagina_pdf`, umbral absoluto de georreferenciación (RMSE LOO ≤ 20 m, residuo máximo ≤ 45 m; valores iniciales no validados) y tolerancia del criterio de 45 m.
- Fila de la tabla de convergencia (#544, ADR 0110 §8): `plano_real_sitio` tiene fila propia, la siguiente a la de la minuta del MTN50, con el rótulo «Plano del Real Sitio de Aranjuez (Loup, 1810)» (aprobado por el fundador el 2026-12-05, issue #544) y la atribución de capa de arriba; `plano_real_sitio_historico` en las filas publicadas. Sin unidad aceptada la fila sale «Sin cobertura». Solo entran trazados `aprobado` con aprobación vigente. No se publica ninguna capa de trazados históricos ni imagen (otra historia).
- Pasada real de la primera unidad (#544, CA7, `pendiente-local`): la hace el fundador con el PDF en su equipo. Orden: `uv run python -m parcel_intel.cli.main historico imagen-pdf --pdf <ruta.pdf> --pagina 3 --documento loup` → puntos de control (`puntos_control.csv`), `unidad.json` y `trazados.geojson` en `curated/historico/loup1810-p03-h1/` (sobre calles arboladas, casas de guarda y trama del pueblo; nunca los ríos) → `historico ajuste loup1810-p03-h1` → `historico evidencia loup1810-p03-h1`. Resultado a anotar en la issue y aquí (RMSE, RMSE LOO, residuo máximo, veredicto):
  - **Hecha el 2026-12-09** en el equipo del fundador. Hoja 3 («Plan 2me Soto Gordo»), término de Aranjuez (28013). Ocho puntos de control propuestos por Claude y revisados por el fundador: lecturas sobre el PNOA actual y sobre el vuelo americano de 1956-57 (PNOA histórico del IGN), y dos vértices de la línea límite municipal del IGN con Colmenar de Oreja. Ninguno sale de Catastro. Uno descartado por el fundador (identificación dudosa en 1956).
  - Ajuste: 7 puntos retenidos en 4 cuadrantes; RMSE 8,98 m, residuo máximo 11,69 m, **RMSE LOO 15,62 m**; veredicto **aceptable** (umbrales 20 m y 45 m).
  - Siete trazados `camino` con evidencia de dos paneles, aprobados por el fundador el 2026-12-09.
  - Para que la evidencia saliera hubo que enseñar al renderizador a leer la página en JPEG (#721).
- Segunda unidad, hoja 4 («Plan 3, Cárcava Chica», `loup1810-p04-h1`), 2026-12-09, en el equipo del fundador. Término de Aranjuez, en la linde con Titulcia (la «Bayona» de Loup), Chinchón y Colmenar de Oreja.
  - La línea límite actual del IGN sigue la linde de Loup quiebro a quiebro: es la base del ajuste. Trece puntos propuestos por Claude y revisados por el fundador: nueve vértices de esa linde y cuatro lecturas sobre el vuelo americano de 1956-57. Ninguno sale de Catastro.
  - Dos descartados por el fundador: están sobre el camino del Puente Largo, trazado de nuevo después de 1810 (en 1956 va hasta unos 180 m apartado del de Loup).
  - Ajuste: 11 puntos retenidos en 4 cuadrantes; RMSE 10,88 m, residuo máximo 22,62 m, **RMSE LOO 17,59 m**; veredicto **aceptable**. La zona del Puente Largo es la menos segura: solo la sujeta un punto.
  - Dos trazados `camino` con evidencia, aprobados por el fundador el 2026-12-09: el camino de Aranjuez a Bayona y el de la Casa del Guarda del Soto de las Cuevas.
- Hojas 6, 9 y 10, 2026-12-09, en el equipo del fundador (georreferenciadas en paralelo por subagentes con el mismo método y revisadas en la sesión principal). Puntos propuestos por Claude: vértices de la línea límite del IGN, que sigue la linde de Loup quiebro a quiebro, y lecturas sobre el vuelo americano de 1956-57. Ninguno sale de Catastro y ninguno está descartado.
  - Hoja 6 («Plan 5me, Soto Mayor», `loup1810-p06-h1`), linde con Oreja, Ocaña y Ontígola: 11 puntos (9 de linde, 2 de 1956) en 4 cuadrantes; RMSE 12,09 m, residuo máximo 24,00 m, **RMSE LOO 15,56 m**; aceptable. Siete trazados.
  - Hoja 9 («Plan 8me, Los Llanos de Ququete», `loup1810-p09-h1`), linde con Yepes: 10 puntos (6 de linde, 4 de 1956) en 3 cuadrantes, sin ninguno en el suroeste; RMSE 12,51 m, residuo máximo 20,20 m, **RMSE LOO 19,60 m**; aceptable por poco margen. Ocho trazados.
  - Hoja 10 («Plan 9me, Los Altos de la Madre Vieja», `loup1810-p10-h1`), linde con Villasequilla: 9 puntos (8 de linde, 1 de 1956) en 3 cuadrantes, sin ninguno en el noreste; RMSE 10,77 m, residuo máximo 21,11 m, **RMSE LOO 16,77 m**; aceptable. Cinco trazados.
  - Los veinte trazados `camino` tienen evidencia y los aprobó el fundador el 2026-12-09. Los caminos de Toledo y de Yepes van por el borde común de las hojas 9 y 10 y están en las dos.
- Hojas 2, 5 y 7, 2026-12-09, por el mismo método (subagentes en paralelo, revisión en la sesión principal). Ningún punto sale de Catastro y ninguno está descartado.
  - Hoja 2 («Plan 1er, Sitio de Aranjuez», `loup1810-p02-h1`), el núcleo, con linde con Ontígola en la esquina sureste: 17 puntos (10 sobre el PNOA actual, 4 de 1956 y 3 de linde) en 4 cuadrantes; RMSE 14,83 m, residuo máximo 30,13 m, **RMSE LOO 18,74 m**; aceptable. Tres trazados. El extremo este (Calle y Puente de la Reina) no tiene puntos seguros y no lleva trazados.
  - Hoja 5 («Plan 4me, Real Cortijo», `loup1810-p05-h1`), linde con Colmenar de Oreja: 15 puntos (7 de linde, 8 de 1956) en 4 cuadrantes; RMSE 13,45 m, residuo máximo 26,23 m, **RMSE LOO 15,97 m**; aceptable. Diez trazados, ocho de ellos calles arboladas del Real Sitio.
  - Hoja 7 («Plan 6me, Campo Flamenco», `loup1810-p07-h1`), linde con Ontígola: 11 puntos (5 de linde, 6 de 1956) en 4 cuadrantes; RMSE 11,89 m, residuo máximo 24,89 m, **RMSE LOO 17,21 m**; aceptable. Seis trazados; uno (T005) pasa por un trozo de papel pegado al margen de la hoja.
  - Los diecinueve trazados `camino` tienen evidencia y los aprobó el fundador el 2026-12-09.
- Hojas sin georreferenciación aceptable con las fuentes actuales (2026-12-09), sin unidad en `curated/`:
  - Hoja 1 (plano general, unos 4,9 m/px): con 19 puntos (15 de linde) da RMSE LOO 45 m. El núcleo está desplazado unos 75 m respecto a las lindes en el dibujo, y solo con las lindes bajaría a unos 26 m: el umbral de 20 m son 4 px a esa escala.
  - Hoja 8 («Plan 7me, La Gradera»): 6 puntos de 1956 en un solo cuadrante; RMSE LOO 39 m. No toca ninguna linde, el soto es hoy regadío y el río se ha movido unos 300 m.
  - Hoja 11 («Plan 10me, La Isla y Vega de Castillejo»): 3 puntos fiables en 2 cuadrantes; la mitad oeste es río y arbolado.
- Con esto el atlas queda revisado entero: ocho de sus once hojas georreferenciadas.

### Topografía del Real Sitio de Aranjuez (Domingo de Aguirre, 1775) — `topografia_grabada`

- Título: «Topografía del Real Sitio de Aranjuez». Fecha: 1775. Signatura: **Mp.VI/31** (Cartoteca, Biblioteca Regional de Madrid).
- URL de la ficha: https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/consulta/registro.do?id=23827 (Biblioteca Digital de Madrid; leída por el arquitecto el 2026-12-02).
- Descripción física: «1 plano en 16 h. : grab.».
- Escala del catálogo: «ca. 1:4.100» («800 Varas Castellanas»). En el modelo, `scale_denominator` 4100 (nominal; el umbral de georreferenciación es el absoluto, no el de papel).
- Licencia literal: `Public Domain Mark 1.0` — estado **`confirmado`**. El registro dice «Obra de dominio público» y enlaza la **Public Domain Mark 1.0** (https://creativecommons.org/publicdomain/mark/1.0/).
- Atribución por capa: «Domingo de Aguirre, Topografía del Real Sitio de Aranjuez (1775), Biblioteca Regional de Madrid, Public Domain Mark 1.0». Por trazado: «Obra derivada de Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional de Madrid, signatura Mp.VI/31, página <n> 1775 Public Domain Mark 1.0».
- Fichero en la caché interna: `data/raw/cartografia_historica_aranjuez/<fichero>.pdf` (nombre del fundador). Páginas: 16 (de #532; se confirma en local).
- Fecha de descarga: `pendiente-local`
- sha256: `pendiente-local` (empieza por `b075ba8a`, #532)
- `redistribucion`: trazados derivados `publicable`; imagen de la página `solo_uso_interno`.
- Nota: la toponimia de Aguirre incluye nombres de propietarios de 1775: no se reproducen. Los trazados de `topografia_grabada` no admiten `label` (la unidad entera se rechaza) y la descripción de los puntos de control no transcribe la toponimia del grabado (garantía humana en la revisión de `curated/**`).
- Unidades: `aguirre1775-p<NN>-h<n>` (página del PDF 01..16), imagen `pagina_pdf`, umbral absoluto de georreferenciación y tolerancia del criterio de 45 m.
- Fila de la tabla de convergencia (#545, ADR 0110 §8): `topografia_grabada` tiene fila propia, la siguiente a la de Loup, con el rótulo «Topografía del Real Sitio de Aranjuez (Aguirre, 1775)» (aprobado por el fundador el 2026-12-12, issue #545) y la atribución de capa de arriba; `topografia_grabada_historica` en las filas publicadas. Sin unidad aceptada la fila sale «Sin cobertura». Solo entran trazados `aprobado` con aprobación vigente. Cada hoja se georreferencia por separado, sin unir (decisión de #545). No se publica ninguna capa de trazados históricos ni imagen.
- Pasada real (#545, CA8, `pendiente-local`): la hace el fundador con el PDF en su equipo, hoja por hoja y empezando por las que cubren el núcleo con calles arboladas (p. ej. la 6, Real Cortijo). Orden: `uv run python -m parcel_intel.cli.main historico imagen-pdf --pdf <ruta.pdf> --pagina 6 --documento aguirre` → puntos de control, `unidad.json` y `trazados.geojson` (sin `label`) en `curated/historico/aguirre1775-p06-h1/` (calles arboladas, vértices de linde actual y lecturas del vuelo de 1956-57; nunca ríos ni Catastro) → `historico ajuste aguirre1775-p06-h1` → `historico evidencia aguirre1775-p06-h1`. Resultado a anotar en la issue y aquí por hoja, incluidas las descartadas (RMSE, RMSE LOO, residuo máximo, veredicto): `pendiente-local`.

### Canales consultados y no consultados

- Leídos (por el arquitecto, 2026-12-02): la ficha del catálogo de la Cartoteca del IGN (en su PDF), las condiciones de licencia del IGN, el registro de la Biblioteca Digital de Madrid y la Public Domain Mark 1.0.
- No leídos: los PDF del fundador (no existen en Actions). El número de páginas y el sha256 se confirman en local.

## Catálogo de la Cartoteca del IGN: barrido de los 7 municipios del piloto

Consultado el **2026-12-06** (sesión local, a petición del fundador). Pregunta: ¿tiene el catálogo de la Cartoteca del IGN (`https://www.ign.es/web/catalogo-cartoteca/`) documentos de los 7 municipios que no estemos usando ya? Nada se grabó en `tests/fixtures/` ni en `data/raw/`: es un barrido de catálogo, sin descargas de documentos.

**Cómo se consulta** (`confirmado`): el buscador es HTML servido por el propio IGN, sin captcha.

- Texto libre: `GET .../apibadasid/cartoteca/searchAll/<términos>` (el formulario hace `POST` a `buscar/general` y redirige ahí). Devuelve una tabla con como mucho 500 filas: id de registro, título, encabezamiento (lugar, materia, año y escala) y autor.
- Por rectángulo: `GET .../apibadasid/cartoteca/searchbyDocsByBBOX/<minlon>,<minlat>,<maxlon>,<maxlat>` (EPSG:4326). Devuelve solo los documentos que tienen coordenadas en la ficha y cuyo recuadro cae **dentro** del rectángulo: no salen los mapas provinciales ni los generales que lo contienen.
- Ficha: `.../resources/html/<id>.html`. Trae la signatura, las notas, las coordenadas del recuadro (campo 034) y, si el documento se puede descargar, el enlace al Centro de Descargas del CNIG (`busquedaIdProductor.do?idProductor=T<id>&Serie=CAANT` para la cartografía antigua). La ficha enlaza la Orden FOM/2807/2015 y las condiciones de licencia del IGN (CC BY 4.0).
- Imagen: la miniatura de la ficha (`BibliotecaIGN/Miniatura/t<id>.jpg`) tiene **800 px de ancho**. No sirve para georreferenciar. El original sale del Centro de Descargas: JPG a 250 ppp sin georreferenciar y PDF, detrás del mismo **reCAPTCHA v3** que las minutas (#211) y el MTN (#493). `bloqueado` para automatizar; no se intentó.

**Búsquedas hechas**: texto libre con los 7 nombres (y sus formas cortas: «Colmenar», «Belmonte», «Villarejo»), «Real Sitio», «Tajuña», «Cañada», «Vías pecuarias», «Mesta», «Cordeles», y las hojas MTN50 del ámbito («Arganda», «Getafe», «Yepes», «Ocaña»). Rectángulo `-3.75,39.85,-3.15,40.25`.

**Resultado** (`confirmado`): no hay ningún documento nuevo que valga para el piloto.

| Registro (signatura) | Documento | ¿Sirve? |
| --- | --- | --- |
| 009572 (G-10-1) | Loup, *Planos del Real Sitio de Aranjuez*, 1810, escala indeterminada | **Ya en uso** (ADR 0110, #544). Es el único documento anterior a 1870 del ámbito en el catálogo |
| 036203–036210, 036211–036218, 036311–036318, 036300–036308, 036145–036147 | Ediciones del MTN50 de las hojas 0605, 0606, 0583, 0582 y 0630 (1876-2015) | **Ya inventariadas** en #493. Las mismas ediciones; la ficha lleva al mismo Centro de Descargas con reCAPTCHA |
| 016123 (10-H-5 ED1989) y 030293 (10-H-5 ED1991) | Comunidad de Madrid, Dirección General del Medio Rural: *Plano de las vías pecuarias*, 1989 y 1991, 1:200.000 | **No**. Sin enlace de descarga (el Centro de Descargas no tiene el id); solo la miniatura de 800 px (unos 1,1 mm de papel por píxel, unos 220 m sobre el terreno). Es obra de la Comunidad, no del IGN: la CC BY 4.0 del IGN no está claro que la cubra. A 1:200.000 no añade nada a la capa oficial de vías pecuarias |
| 035379 (47-K-20) | Depósito de la Guerra, *Batalla de Ocaña. 19 de noviembre de 1809*, 1:20.000, descargable (JPG, 5,25 MB) | **No**. Su recuadro (W 3°35'38"–W 3°25'11", N 40°00'41"–N 39°54'13") cae casi entero fuera de los 7 términos: 0,2 % de la hoja dentro de Aranjuez y nada en los demás (rejilla de 41 × 41 contra `site/datos/cobertura.geojson`) |
| 001491 (40-H-11) | Depósito de la Guerra, *Plano de Madrid y sus alrededores*, 1890, 1:100.000; dibuja cañadas | **No**. El borde sur (N 40°14'58") queda al norte de Chinchón y Valdelaguna, los términos más septentrionales (máximo N 40,219°) |
| 001714 | Madoz y Coello, *Madrid (Provincia)*, 1853, 1:200.000 | **No**. Escala provincial |

Los mapas provinciales de Tomás López (siglo XVIII, ca. 1:240.000-1:380.000) que aparecen en las búsquedas son de otras provincias o están a una escala que no dibuja caminos locales.

**Conclusión**: la Cartoteca no añade fuentes para el piloto más allá de Loup. Aquí vale como **catálogo**: localiza documentos y sus signaturas, pero la imagen hay que pedirla al Centro de Descargas (reCAPTCHA) o tenerla ya, como pasó con Loup. Si se amplía a otros municipios, se repite el barrido: los fondos anteriores a 1870 dependen mucho del sitio (Reales Sitios, batallas, obras hidráulicas).

## Descargas manuales: lista local (historia #962)

Las fuentes que piden captcha, certificado o Cl@ve (hojas de renovación del Catastro, Shapefile provincial, MDT02, originales de minutas MTN50, BOPM) se listan con su estado en disco, enlace, destino y bloqueo con `descargas-pendientes` (`docs/comandos.md`). Genera `data/descargas_pendientes.md`, interno y sin red.
