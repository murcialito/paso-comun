# Comandos del CLI

Referencia completa de cada comando (antes en `CLAUDE.md`; se movió aquí el 2026-12-06 para no cargarla en cada sesión). **No se lee entera**: busca el comando que necesites con `grep -n "<comando>" docs/comandos.md` y lee solo su bloque. Cuando una historia añade o cambia un comando, se documenta aquí, con el estilo de las demás entradas.

## Ámbito por tandas: `--ambito`, `--tanda` y qué comandos las admiten (#963, ADR 0166)

El ámbito es la tabla de `src/parcel_intel/domain/scope.py`: tandas (`piloto` publicada; las nuevas, en `preparacion` o `revision`; la guarda de publicar y curar las rechaza con «no publicada») y sus municipios. `--ambito` son los municipios de las tandas **publicadas** (hoy los 7 del piloto). `--tanda <id>` (repetible) añade los municipios de esa tanda, también en preparación; una tanda que no existe sale con 2 y lista las válidas. Orden: `--ambito`, `--tanda`, `--municipio`, sin repetir.

- Tienen `--tanda` los subcomandos **internos** con `--ambito`, más `vias-pecuarias-municipios` y `camino-actual-municipios` (sin `--tanda` hacen lo de siempre; con ella, solo esa tanda). Son los de `INTERNAL_COMMANDS` en `cli/main.py`: solo escriben en `data/derived/` o imprimen.
- **No** tienen `--tanda` los que publican o curan (`PUBLISHING_COMMANDS`: `publicar-*`, `republicar-decisiones`, `cuerpo-pr-*`, `importar-*`, `trasladar-revisiones`, `congelar-validacion`, `datos-privados *`, `avisos *` y los que leen `curated/`). Con `--municipio <INE de una tanda en preparación>` salen con 2 antes de leer o escribir nada, con «municipio X de la tanda Y en preparación: este comando publica o cura y no lo admite (ADR 0166)».
- **Tercera clase (#988, ADR 0168)**: `REVIEW_DEPLOYMENT_COMMANDS` (`armar-backoffice`, el de preparar el despliegue, `revision-tanda`, `datos-privados subir-paquetes-revision` y, desde #1043, `trasladar-tanda`) llevan los paquetes de indicios de una tanda en `revision` al despliegue del backoffice. Tienen `--tanda`, pero solo admite tandas en `revision` (una en `preparacion` o `publicada` sale con 2 y «tanda X en <estado>: solo una tanda en revisión entra en el despliegue del backoffice (ADR 0168)»), y mantienen la guarda de `--municipio*`: un INE de una tanda en `preparacion` o en `revision` pasado por `--municipio*` sale con 2. Excepción (#1043): en `trasladar-tanda`, `--municipio` acota la tanda en `revision`; su guarda solo rechaza los de una tanda en `preparacion` y el comando rechaza (2) los que no son de la tanda pedida. **Cuarta clase (#1081, ADR 0179)**: `REVIEW_CLOSURE_COMMANDS` (`cerrar-tanda`) lleva a `curated/` lo decidido en una tanda en `revision`; sin `--municipio`, `--tanda` solo admite tandas en `revision` (2 sin leer nada) y corre solo en local o en el workflow del repo privado. La fase `revision` solo cambia eso: `unpublished_codes` sigue devolviendo todo lo que no es `publicada`, así que `PUBLISHING_COMMANDS` rechaza con 2 también una tanda en revisión.
- Un subcomando nuevo se añade a una de las tres listas (el test `tests/cli/test_scope_options.py` falla si no); en la duda, `PUBLISHING_COMMANDS`.

```bash
uv sync --extra dev     # instalar deps (incluye pytest, mypy, ruff, import-linter)
uv run pytest           # tests
uv run mypy             # tipado estricto
uv run ruff check .     # lint
uv run lint-imports     # verificar capas hexagonales
uv run pytest -m acceptance   # tests de aceptación (uno por criterio de cada historia)

docker compose -f infra/docker-compose.yml up -d    # levantar PostGIS local
uv run python -m parcel_intel.adapters.postgis.migrate up      # aplicar migraciones
uv run python -m parcel_intel.adapters.postgis.migrate down    # revertir la última
uv run python -m parcel_intel.adapters.postgis.migrate status  # ver estado
uv run pytest -m integration    # tests que requieren PostGIS local levantado

# Autoría de reglas asistida por LLM (historia 0019) -- requiere DEEPSEEK_API_KEY en el entorno
uv run python -m parcel_intel.cli.main author --layer dph_cauce --text ruta/articulo.txt
uv run python -m parcel_intel.cli.main review list
uv run python -m parcel_intel.cli.main review approve <identifier>
uv run python -m parcel_intel.cli.main review reject <identifier>

# Capa de vías pecuarias por municipio del ámbito (historias #36, #83): recorte con los límites del IGN, en data/derived/vias_pecuarias/<ine>.geojson
# Cada pieza lleva `codigo_via` (CD_VP), `nombre`, `tipo` y, desde #399 (ADR 0088), `municipio_tramo` (CD_MUNI del tramo); regenerar no cambia los `id`.
# Desde #792 (ADR 0083, enmienda 2026-12-12) cada pieza lleva también `anchura_media_via_m` (2·área/perímetro del elemento completo de la IDEM antes del
# recorte, EPSG:25830, 2 decimales): es la que usa `discrepancias` para no tomar como sujeto las astillas del límite. Regenerar con `--sin-red` (sin red) para añadirla; el resto del fichero no cambia.
uv run python -m parcel_intel.cli.main vias-pecuarias-municipios             # descarga y cachea en data/raw
uv run python -m parcel_intel.cli.main vias-pecuarias-municipios --tanda lote-1   # solo los municipios de esa tanda (ADR 0166)
uv run python -m parcel_intel.cli.main vias-pecuarias-municipios --sin-red   # solo desde la caché
# Un municipio que falla (recorte, límite, caché) no impide escribir los demás (historia #997): se anota `FALLO <ine>: <motivo>` en stderr y sale con 1 al final. Un recorte con huecos se parte en polígonos sin huecos que conservan el área (`ShapelyHolePartitioningClipper`); sin huecos el resultado no cambia.

# Anchura legal de las vías pecuarias (historia #283, ADR 0073): lee curated/vias_pecuarias/<ine>/anchuras.json (transcripción de las órdenes
# de clasificación del BOE; entrada humana bajo la guardia de curated/**) y la asocia, por nombre normalizado y tramo EXACTOS, con los tramos de la
# IDEM de la capa de #36 (misma caché cruda). Solo imprime: por municipio, cabecera, `orden curada: sí/no`, recuento casada/ambigua/sin_casar/huerfana/
# otros_municipios, una línea por tramo (CD_VP, tipo, nombre, tramo, resultado y la anchura con su estado y su orden, el motivo o las candidatas) y las
# huérfanas. No escribe nada (ni site/ ni data/derived/); sin LLM. Sin fichero = «sin orden localizada» (no es fallo). Un fichero no válido, un código
# fuera del ámbito o un DS_TIPO desconocido en un municipio con orden fallan ese municipio (el lote sigue) y salen con 1. Sin --municipio ni --ambito sale con 1.
# Clasificación anulada por sentencia (historia #794, ADR 0139): una orden puede ser `"tipo": "cumplimiento_de_sentencia"` con `"anula": "<id de otra orden
# del fichero, de fecha anterior>"` y `frase_deslinde: false`; nunca es la `orden` de una vía. Las vías cuya clasificación anula llevan en todos sus tramos
# `{"estado": "clasificacion_anulada", "anulada_por": "<id>"}`, sin cifra, y conservan su `orden`. Línea interna: «clasificación anulada por sentencia (orden …);
# la orden … que la clasificaba no rige para esta vía; sin anchura vigente». Hoy: 28180, orden BOE-A-1978-27728 (la vía anulada no tiene tramo en la IDEM: sale huérfana).
uv run python -m parcel_intel.cli.main anchuras-legales --municipio 28052 [--municipio ...] [--ambito] [--curated curated/vias_pecuarias] [--cache data/raw] [--sin-red]

# Estado jurídico de las vías pecuarias (historia #390, ADR 0082): lee curated/vias_pecuarias/<ine>/estado_juridico.json (entrada humana bajo la guardia
# de curated/**: disposiciones BOE/BOCM/BOPM con URL canónica, fecha de descarga y licencia literal; por vía, actos cerrados —clasificacion, deslinde_inicio,
# deslinde_informacion_publica, deslinde_aprobado, amojonamiento, antecedente_acuerdo_municipal— con fecha del acto y alcance via_completa | [tramos] |
# sin_tramo_asignado; único texto libre `tramo_descrito`) y lo asocia con los tramos de la IDEM como `anchuras-legales` (nombre normalizado y tramo exactos).
# Una `clasificacion` cita una orden de anchuras.json por id (no lleva fecha); sin esa orden o sin anchuras.json, el municipio falla. Estado por tramo, con
# prioridad: deslindada, deslinde_sin_tramo_asignado, deslinde_en_tramitacion, clasificada_sin_deslinde_localizado, antecedente_sin_deslinde_aprobado, sin_datos
# (textos internos de `describe_legal_status`: «no localizado», nunca una ausencia afirmada). Solo imprime: `fichero: sí/no`, recuento por estado, casada/ambigua/
# sin_casar/huerfana/otros_municipios, una línea por tramo y sus actos citados. No escribe nada; sin LLM. Sin fichero = todo `sin_datos` (no se lee anchuras.json).
# Un fichero no válido falla ese municipio (el lote sigue) y sale con 1; sin --municipio ni --ambito sale con 1. Este comando es interno; desde #399
# el estado se publica, con textos propios aprobados, en la ficha de los indicios (ver `publicar-discrepancias`).
# Inventario de la Comunidad (historia #618, ADR 0113): una disposición puede ser `{"id": "INVENTARIO-VP-CM-AAAA-MM", "origen": "inventario_comunidad", "url", "fecha_extraccion",
# "licencia"}` (hoja «Datos a …» del Portal de Transparencia; URL de sus descargas, licencia literal del aviso legal; sin boletín). Solo la citan `clasificacion` (con `fecha`),
# `deslinde_aprobado` y `amojonamiento`, con fecha de día no posterior a la extracción; pesan como uno de boletín. Cita interna «inventario de la Comunidad de Madrid, datos a
# mayo de 2026». anchuras.json solo se lee si alguna clasificación cita una orden del BOE. Hoy curados: 28043, 28052 y 28170 (con la orden del BOE de anchuras.json), 28180.
# Anulación (historia #794, ADR 0139): acto `clasificacion_anulada_sentencia` que cita, sin `fecha`, la orden `cumplimiento_de_sentencia` de anchuras.json y
# exige en la misma vía una `clasificacion` de la orden anulada que alcance todos sus tramos. Una clasificación anulada no cuenta: la unidad queda
# `sin_clasificacion_vigente_localizada` (prioridad entre clasificada_sin_deslinde_localizado y antecedente_sin_deslinde_aprobado; un deslinde aprobado sigue
# mandando). Ese estado no tiene aún texto público aprobado: su publicación falla con un motivo fijo.
uv run python -m parcel_intel.cli.main estado-juridico-vias --municipio 28180 [--municipio ...] [--ambito] [--curated curated/vias_pecuarias] [--cache data/raw] [--sin-red]

# Sondeo de las ortofotos provisionales del PNOA (historia #950, hija A de #948). Interno: no publica nada. Por municipio y por capa (`OrtoimagenExpedita`, `OrtoimagenRapida`) de
# `https://wms-pnoa.idee.es/pnoa-provisionales` pide 9 `GetMap` de 256 px (ventanas de 500 m en el centro de una rejilla 3×3 sobre el bbox del término en EPSG:25830; pausa de 1 s) y mira
# si alguno trae imagen; una imagen vacía (667 bytes) es `sin_cobertura`. Con imagen, `con_cobertura` y la fecha del vuelo sale del `GetFeatureInfo` de `OI.MosaicElement` o es `null`.
# Un error HTTP, un contenido que no es JPEG (`ServiceException`) o un fallo de red deja el municipio en `error` (nunca en blanco) y el comando sale con 1, tras escribir el resto.
# Escribe `estado.json` (estado, capa, ventanas con imagen por capa, fecha, fecha de comprobación, URL base; sin coordenadas) y, solo si algún municipio pasa a `con_cobertura`
# respecto de `--anterior`, `aviso.md` con la tabla. La caché cruda de las ventanas va en `<cache>/provisionales/<fecha>/`: misma caché y mismo día, mismo resultado; otro día, pregunta de nuevo.
# Sin LLM. Lo lanza el workflow semanal `sondear-provisionales.yml` (también a mano), que abre una sola issue de aviso.
uv run python -m parcel_intel.cli.main sondear-provisionales [--municipio 28013 ...] [--ambito] [--sin-red] [--cache data/raw] [--anterior estado_anterior.json] [--salida data/derived/provisionales]

# Capa de montes de utilidad pública por municipio (historia #220): IDEM `Zonas:IDEM_MA_MONTES_UP`, recorte con los límites del IGN, en
# data/derived/montes_utilidad_publica/<ine>.geojson con procedencia. Nunca lee ni escribe los campos de titularidad (lista blanca). Un municipio sin montes
# (Colmenar de Oreja) sale «sin montes» y no es fallo. Sin --municipio ni --ambito, el ámbito. Todo o nada: sale con 1 si falta algo en la caché o un límite.
uv run python -m parcel_intel.cli.main montes-utilidad-publica-municipios [--municipio 28013 ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/montes_utilidad_publica]

# Capa de planeamiento (clasificación del suelo) por municipio (historia #398): IDEM `UsoDelSuelo:VPLA_V_CLASIFICACION` (la capa base elegida en #388; `REF_25` no devuelve
# Colmenar), todo el municipio con `CQL_FILTER=CD_MUNICIPIO='<3 dígitos>'`, recorte con el límite del IGN, en data/derived/planeamiento/<ine>.geojson (EPSG:25830) con procedencia.
# Capa de contexto, no indicio. Por feature, lista blanca: `categoria` (cerrada: urbano, urbanizable, no_urbanizable, parcelacion_catalogada —detalle «Catálogo de parcelaciones
# ilegales»—; un valor de clasificación desconocido falla en vez de adivinarse), `clasificacion_general`, `clasificacion_detalle`, `instrumento`, `fecha_aprobacion`, `fecha_bocm`
# y `procedencia`; id = CDID de IDEM. Sin titularidad ni otros campos de la capa. La fecha es la del instrumento de la capa, no su vigencia actual. Solo se anota
# `redistribucion: publicable` si la licencia leída es «CC BY 4.0 Comunidad de Madrid» (REGISTRY.md, #388); con otra queda `solo_uso_interno`. Los anillos interiores del GML se
# conservan (#494, ADR 0116): cada `gml:Polygon` es una parte con sus huecos, la colección lleva `formato: "planeamiento@2"` y el resumen añade `con huecos: N`. Un municipio sin polígonos sale «sin planeamiento» (no es fallo). Todo o nada: sale con 1 y no escribe si falta la caché, un límite o la respuesta
# no es coherente (municipio distinto, id repetido, `numberMatched` distinto). Se publica con `publicar-capas --capa planeamiento` (#401). Sin --municipio ni --ambito, el ámbito.
uv run python -m parcel_intel.cli.main planeamiento-municipios [--municipio 28043 ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/planeamiento]

# Capa INTERNA de caminos del Callejero de la Comunidad de Madrid por municipio (historia #624, ADR 0114; proveedor: Instituto de Estadística). Feed de servicio
# `ds.cm_callejero.xml` (entrada `IDEM_GDIE_G_CALLES`, comparada tras recortar) → feed del dataset (su `<rights>` debe ser literal «CC BY 4.0 Comunidad de Madrid») →
# `Callejero_CM.zip` (siempre el de toda la Comunidad), los tres en la caché cruda data/raw/callejero_madrid/ (la URL no cambia entre ediciones: para una nueva, borrar a mano sus
# entradas). DBF en **CP850** con lista blanca (CDMUNICIPI, CDVIAL, CDTVIA, DSVIAL); solo PolyLine, `.prj` ETRS89/UTM 30N y coordenadas dentro de la Comunidad. Es camino un vial por
# tipo (`Cmno`, `Vreda`, `Cñada`, `Senda`, `Crril`, `Pista`) o por palabra entera del nombre sin tildes (camino, vereda, cañada, cordel, colada, senda, carril, pista, azagador, trocha,
# abrevadero, descansadero; `domain/road_name.py`, valores NO validados): `criterio` tipo | nombre | tipo_y_nombre. Manda CDMUNICIPI: cada vial se recorta parte a parte con el límite
# del IGN de su municipio; lo de fuera no pasa al vecino (descartados y partes < 0,01 m se cuentan). Escribe data/derived/callejero_caminos/<ine>.geojson (EPSG:25830, siempre
# MultiLineString, id `<ine>-<cdvial>`, propiedades exactas cdvial, tipo_via, nombre, municipio, criterio; procedencia con sha256, fecha del dato, atribución y aviso «meramente
# orientativo»; `redistribucion: solo_uso_interno`; reproducible byte a byte). NUNCA se publica: no está en publicar-capas, en el kit ni en site/. Un municipio sin caminos escribe una capa
# vacía («sin caminos en el callejero»). Todo o nada: un municipio fuera de los 7 (antes de pedir nada), un feed o ZIP incoherente, un CDVIAL repetido o un municipio sin ningún vial
# salen con 1 sin escribir nada; los mensajes no repiten valores del DBF. Sin --municipio ni --ambito, el ámbito. Solo recuentos por stdout.
# La capa NUNCA se publica; de ella solo sale la cita fija de #625 en los indicios (ver `publicar-discrepancias`).
uv run python -m parcel_intel.cli.main callejero-caminos-municipios [--municipio 28043 ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/callejero_caminos]
# Un registro con CDVIAL de forma inesperada se omite (historia #997): la línea del municipio dice `registros_omitidos: N (motivo: CDVIAL sin la forma esperada)`, sin el valor, y el fichero no cambia.

# Capa INTERNA de recintos SIGPAC por municipio (historia #239, ADR 0069): feed ATOM de servicio → feed del municipio → ZIP Shapefile (los tres en la caché
# cruda data/raw; la URL del ZIP sale siempre del feed y debe ser de https://idem.comunidad.madrid/), reproyectado de EPSG:4258 a 25830, en
# data/derived/sigpac/<ine>.geojson. NUNCA se publica (licencia `asumido`, `redistribucion: solo_uso_interno`; `sigpac` no está en publicar-capas ni en el kit).
# Lista blanca: geometría (con huecos y multipolígonos) y `uso_sigpac`, más `reparado`; ningún otro campo del DBF. El resumen cuenta reparados, con huecos,
# usos vacíos o desconocidos y descartes por motivo (geometria_vacia, geometria_invalida_no_reparable, registro_borrado). Un municipio que falla no frena el lote
# y sale con 1 (`FALLO <ine>: …`; con --sin-red dice qué falta: feed de servicio, feed del municipio o ZIP, con su URL); uno sin recintos es «sin recintos».
# Sin --municipio ni --ambito sale con 1. Para una campaña nueva, borrar a mano sus entradas de la caché (REGISTRY.md).
uv run python -m parcel_intel.cli.main sigpac-municipios --municipio 28043 [--municipio ...] [--sin-red] [--cache data/raw] [--salida data/derived/sigpac]
uv run python -m parcel_intel.cli.main sigpac-municipios --ambito

# Zona de servidumbre aproximada de los cauces por municipio (historia #250): colección `watercourse` de IDEE (descarga paginada y cacheada de #257), franja
# «eje + semianchura + 5 m» (semianchura de `ancho_max`, o `ancho_min`, o 0; se anota en `anchura_usada`), recortada con el límite del IGN, en
# data/derived/servidumbre_cauces/<ine>.geojson con procedencia (licencia CC BY 4.0, marca «Obra derivada de», método «no es deslinde»). Capa de contexto, no indicio;
# Se publica con `publicar-capas --capa servidumbre_cauces` (#354, ADR 0072). Propiedades: solo `nombre`, `anchura_usada`, `ancho_m`. Un municipio sin cauces sale «sin cauces» y escribe una capa vacía
# (cero features y la procedencia del límite del IGN; no es fallo). Todo o nada (también las vacías): sale con 1 y no escribe si falta la caché, un límite o la licencia de los cauces. Sin --municipio ni --ambito, el ámbito.
uv run python -m parcel_intel.cli.main servidumbre-cauces-municipios [--municipio 28013 ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/servidumbre_cauces]

# Capa de contexto del NGBE por municipio (historia #631, hija A de #619, ADR 0115): fuentes, manantiales, pozos y puentes con nombre del Nomenclátor Geográfico Básico del IGN
# (API Features `namedplace`, paginada por `rel=next` y cacheada en data/raw) a <= 200 m de una pieza derivada de vías pecuarias o de camino actual; en data/derived/nomenclator_ngbe/<ine>.geojson
# (EPSG:25830, método `nomenclator_ngbe_cercania@1`). Orden: `vias-pecuarias-municipios` y `camino-actual-municipios` → `nomenclator-ngbe-municipios`. Filtro cerrado en `domain/named_place.py`, por este
# orden: dentro del término (límite del IGN); clase `5.5` o `2.2.1` (pareja código–tipo exacta); palabra inicial EXACTA de la etiqueta, sin normalizar (5.5: Fuente, Manantial, Pozo; 2.2.1: Puente, Pontón,
# Puentecillo); distancia <= 200 m (`PROXIMITY_THRESHOLD_M`, valor inicial NO validado: el derivado lleva `umbral_validado: false`; 0 = dentro de la franja). Cada descarte se cuenta por motivo
# (`fuera_del_termino`, `clase_no_admitida`, `etiqueta_fuera_de_lista`, `lejos_de_trazados`, siempre las cuatro). SIN NOMBRES: la `etiqueta` solo vive en memoria para clasificar y no entra en el
# derivado, en stdout/stderr ni en ningún mensaje (puede ser el nombre de una persona); el derivado guarda solo `subtipo`, `codigo_ngbe`, `fuente_ngbe`, `fecha_dato` y `distancia_m` por punto, y en la
# colección umbral, procedencia del NGBE y de los dos trazados, `devueltas`, `number_matched` (se anota, no se compara) y `descartes`. Un `codigo_ngbe` mal formado, un `tipo` vacío o una pareja
# incoherente hacen fallar el municipio; una clase bien formada distinta es `clase_no_admitida`. Una capa de trazados ausente sale con 1 con la pista del comando que la genera (una presente sin piezas
# vale: todo `lejos_de_trazados`). Un municipio sin puntos escribe una colección vacía explícita. Todo o nada (sale con 1 y no escribe si falla uno); `--sin-red` con la caché completa da el mismo fichero
# byte a byte. No se publica en `site/` (es #632) ni entra en el kit de campo. Sin --municipio ni --ambito, el ámbito.
uv run python -m parcel_intel.cli.main nomenclator-ngbe-municipios [--municipio 28043 ...] [--ambito] [--sin-red] [--cache data/raw] [--capas data/derived] [--salida data/derived/nomenclator_ngbe]

# Descarga local de barreras y accesos cerrados de OpenStreetMap por municipio (historia #643, hija A de #622, ADR 0121): cancelas (`barrier=gate`), vallas (`barrier=fence`),
# `access=private` y `access=no`, solo geometría. Solo local: con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) y sin `--sin-red` sale con 1 sin pedir nada («la descarga de OSM es solo local;
# usa --sin-red»). Por municipio, 4 GET a https://overpass-api.de/api/interpreter (uno por tipo; `User-Agent` `paso-comun/0.1`; >= 10 s entre peticiones; 3 intentos con 60 s de pausa ante
# 429/502/503/504, error de red o respuesta no válida) con la caja del límite del IGN + 100 m, en EPSG:4326 redondeada hacia fuera a 5 decimales, y `out skel geom` (ninguna etiqueta de OSM se descarga).
# Una respuesta se valida por su contenido antes de cachearla (JSON con `elements` y `osm3s.timestamp_osm_base`, sin `remark`, sin `tags`, nodos con lat/lon finitos y vías con >= 2 puntos); lo que
# no valida no se cachea. Caché cruda inmutable en data/raw/osm/ (sidecar con URL canónica, fecha y sha256; licencia ODbL 1.0, uso interno). Imprime `<ine> <nombre>: gate=N fence=N access_private=N
# access_no=N (base OSM <timestamp>)`; un tipo que falla sale `FALLO <ine>: <tipo>: <motivo>` en stderr y el comando sale con 1 (los demás tipos y municipios siguen). Con `--sin-red` y un tipo
# ausente de la caché: `sin caché de OSM; ejecuta osm-barreras-municipios en local`. Un municipio fuera de los 7 sale con 1 antes de pedir nada. Sin --municipio ni --ambito, el ámbito. Sin derivado:
# la señal de #644 lee la caché con el mismo adapter sin red. No se publica nada de OSM.
uv run python -m parcel_intel.cli.main osm-barreras-municipios [--municipio 28043 ...] [--ambito] [--sin-red] [--cache data/raw]

# Descarga local de los viales motorizables de OpenStreetMap por término y clase (historia #1028, hija H1 de #1019, ADR 0171). INTERNO: nada de OSM se publica. Solo local: con `CI` o `GITHUB_ACTIONS`
# definidas (aunque vacías) y sin `--sin-red` sale con 1 sin pedir nada («la descarga de OSM es solo local; usa --sin-red»). Admite cualquier municipio de `SCOPE_MUNICIPALITY_CODES` (`--municipio`, `--ambito`
# o `--tanda`; sin nada, los 7 del piloto). Por municipio, 9 GET a https://overpass-api.de/api/interpreter (uno por clase: motorway, trunk, primary, secondary, tertiary con sus `_link`, unclassified,
# residential, service y track; `User-Agent` `paso-comun/0.1`; >= 10 s entre peticiones; 3 intentos con 60 s de pausa ante 429/502/503/504, error de red o respuesta no válida) con la caja del límite del IGN
# + 100 m (la misma que `osm-barreras-municipios`) y `out skel geom` (ninguna etiqueta se descarga). El límite sale de la caché del IGN. Se valida por contenido antes de cachear (sin `tags`, sin `remark`,
# con `osm3s.timestamp_osm_base`, solo `way` con >= 2 puntos: un `node` la invalida); lo que no valida no se cachea. Caché cruda inmutable en data/raw/osm_viales/ (sidecar con URL canónica, fecha y sha256;
# ODbL 1.0, uso interno), separada de la de barreras (data/raw/osm/, que no se lee ni se toca). Imprime `<ine> <nombre>: motorway=N trunk=N primary=N secondary=N tertiary=N unclassified=N residential=N
# service=N track=N (base OSM <timestamp>)`; una clase que falla sale `FALLO <ine>: <clase>: <motivo>` en stderr y el comando sale con 1 (las demás clases y municipios siguen; nunca un cero). Con `--sin-red`
# y una clase ausente de la caché: `sin caché de viales de OSM; ejecuta osm-viales-municipios en local`. Un municipio fuera del ámbito sale con 1 antes de pedir nada. Lo lee la señal `vial_osm@1` (#1029).
uv run python -m parcel_intel.cli.main osm-viales-municipios [--municipio 28043 ...] [--ambito] [--tanda lote-1 ...] [--sin-red] [--cache data/raw]

# Señal interna `vial_osm@1` por tramo publicado (historia #1029, hija H2 de #1019, ADR 0171): para cada feature de la colección revisable (`tramo_id` público), los metros del eje (todas sus partes) a <= 15 m
# de la UNIÓN de los viales de OSM de las nueve clases (lo solapado cuenta una vez; `LineProximityCoverPort` con un objetivo por clase presente). `vial` si esos metros son al menos 0,5 de la longitud Y al
# menos 30 m (inclusivos); si no, `no`, con fracción y metros; la `clase` dominante es la de más metros (empate: la primera de `OSM_ROAD_CLASSES`). Un cruce perpendicular (~30 m) o a 45° (~42 m) no llega a
# 30 m (con la fracción de 0,5 tampoco marcan). Umbrales validados por el fundador el 2026-12-26 (15 m, 0,5, 30 m; `validados: true`, nota «umbrales validados por el fundador el 2026-12-26»; antes 10 m y 50 m iniciales). `sin_datos` con motivo cerrado: `sin_cache` (falta cualquiera
# de las 9 descargas: nunca `no` con datos parciales; imprime `AVISO` y sale con 0), `sin_limite` (sin límite del IGN en la caché), `sin_linea` (feature sin líneas medibles) y `fuera_de_caja` (la caja del tramo
# ampliada 10 m no cabe en la descargada). SIEMPRE sin red ni LLM: lee el límite del IGN y `osm_viales/` de la caché cruda (los dejó `osm-viales-municipios`) con los adapters en modo sin red. Escribe
# `<salida>/<ine>.json` (`viales_osm_interno@1`, método `vial_osm@1`, interno, fuera de git, bytes reproducibles, todo o nada entre municipios) con lista cerrada de claves: `umbrales`, `osm` (base, licencia,
# atribución, `solo_uso_interno` y las descargas con clase, sha256, URL y fecha) o `null`, `huella_indicios` (`publication_fingerprint`), `calculado_en`, `recuento` (vial, vial_alta, no, sin_datos, por_clase,
# por_motivo) y por tramo `tramo_id`, `huella` (`huella_indicio@1`), estado, motivo, `longitud_m`, `metros_cerca`, `fraccion` y `clase`; sin geometría, ids de OSM, ids `ti-…`, datos de parcela ni nombres.
# Una `--salida` bajo `site/` o `curated/` sale con 1 sin escribir (ODbL, ADR 0121). Un municipio sin indicios publicados no escribe fichero y no falla. No toca `confidence`, `huella_indicio@1` ni `site/`.
# Salida por municipio: `<ine>: vial=N (alta=K) no=N sin_datos=N; por clase: track=N … -> <ruta>` (`alta` = tramos `vial` con confianza publicada alta). Para una tanda en revisión:
# `--publicado data/derived/revision/datos`.
uv run python -m parcel_intel.cli.main viales-osm --municipio 28043 [--municipio ...] [--ambito] [--tanda lote-1] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--cache data/raw] [--salida data/derived/viales_osm/interno]
# Interno: admite `--tanda`. Lo lee H3 (`viales.json` del backoffice) con `OsmRoadOverlapSource`.

# Descarga local de Sentinel-2 L2A por municipio y campaña agrícola (historia #953, hija A de #949, ADR 0165). SOLO local: con `CI` o `GITHUB_ACTIONS` definidas se niega (sale con 1) antes de pedir
# nada. Por municipio: lee el límite del IGN de la caché cruda (sin red; si falta, error con el comando que lo descarga), amplía su caja 200 m y la redondea hacia fuera a múltiplos de 20 m
# (ventana en EPSG:25830), busca en STAC Earth Search las escenas de la campaña (`--campana 2026` = 2025-10-01..2026-09-30; `limit` 100 y paginación `next` por cuerpo; se omiten las escenas con
# > 90 % de nubes), valida cada item (L2A, línea base >= 04.00, huso 30, rejillas alineadas, `raster:bands` con nodata/scale/offset y `boa_offset_applied` verdadero), elige la tesela de `grid:code`
# menor que cubre la ventana entera (sin tesela: «sin tesela que cubra el municipio», no baja nada) y, por fecha, el reprocesado de línea base mayor. Lee SCL primero; con < 2 % de píxeles 4/5 en
# la ventana cachea solo SCL (`sin_pixeles_validos`); si no, `red` y `nir`. 3 intentos por banda con 10 s de pausa; una escena que no valida o falla no se cachea y cuenta como fallo, nunca como cero.
# Caché cruda inmutable en `<cache>/sentinel2/`: `busquedas/<ine>/<campaña>/<AAAA-MM-DD>.json` (peticiones y páginas tal cual) y `escenas/<scene_id>/<ine>/{scl,red,nir}.npz` + `escena.json`
# (sidecar con href, transform, origen, forma, nodata/scale/offset, sha256, fecha de descarga, licencia y atribución; se escribe el último). Repetir el comando no pide ninguna banda de una escena ya
# cacheada ni cambia ningún fichero (la búsqueda del mismo día se reutiliza); una escena sin `escena.json` se rehace. Tope de disco `--tope-gb` (10): por encima no empieza escenas nuevas, informa del
# tamaño y sale con 1. Salida: una línea por municipio (buscadas, descargadas, solo SCL, ya cacheadas, fallos, omitidas por el tope); los fallos van a stderr. Sale con 1 si hay fallos de escena o
# item, tope alcanzado, o ningún municipio descargable. Reflectancia = DN/10 000 sin aplicar el `offset` del item (ver REGISTRY.md «Sentinel-2 L2A»). Nada se publica ni se lee desde `site/`.
# Peso estimado del ámbito: ~2,5-4 GB de caché y ~5-7 GB de descarga por campaña.
uv run python -m parcel_intel.cli.main sentinel-ndvi-municipios [--municipio 28043 ...] [--ambito] [--campana 2026] [--cache data/raw] [--tope-gb 10]

# Señal interna de NDVI de Sentinel-2 por tramo de indicio (historia #954, hija B de #949, ADR 0165). SIEMPRE sin red y sin guarda (solo lee cachés): el fichero de tramos (`tramos-indicio`, solo los
# indicios con `via`; un tramo en varios indicios sale una vez con sus indicios ordenados), las franjas de las vías pecuarias (cachés crudas del IGN y de IDEM, `--cache`), las teselas de Catastro de la
# caché y las escenas de `sentinel-ndvi-municipios` (`<cache>/sentinel2/`). Por tramo (`ti-…`): franja = franja de su vía ∩ pasillo plano de 50 m alrededor del tramo; colindantes = parcelas rústicas no
# camino (`ordinaria`) que tocan la franja a <= 1 m, dentro de 110 m de ella y fuera de la franja de CUALQUIER vía pecuaria del municipio ampliada 10 m; píxel puro = su cuadrado de 10 m entero dentro de
# la región. Una escena cuenta para el tramo solo si >= 50 % de los píxeles puros de cada grupo son válidos (SCL 4/5, sin nodata); se pide `scene_values` una vez por escena (unión de los píxeles de
# todos los tramos dentro de la ventana) y nunca dos escenas a la vez. Estados `firma_como_colindantes`, `firma_distinta`, `no_concluyente`, `sin_datos` (motivos: `sin_capa_vias`, `tramo_sin_via`,
# `sin_cache_sentinel`, `sin_tesela`, `sin_catastro`, `franja_estrecha`, `pocos_pixeles_puros`, `sin_parcelas_colindantes`, `pocos_pixeles_colindantes`, `pocas_escenas`); umbrales NO validados
# (`umbral_validado: false`, cada cambio sube `sentinel_ndvi@N`). `--campana 2026` = 2025-10-01..2026-09-30. Escribe `<salida>/<ine>.json` (`sentinel_ndvi@1`, `solo_uso_interno`, bytes reproducibles) con
# solo los campos de la lista blanca: sin geometría, sin referencias catastrales ni nombres. Sin fichero de tramos: «sin tramos», no escribe, no es fallo. Un fichero roto de la caché de Sentinel-2
# (sha256 distinto): `FALLO <ine>: …`, el lote sigue y sale con 1. Consola: por municipio solo recuentos por estado y por motivo. No toca `confidence`, `CUT_METHOD` ni la huella de revisión; nada va a `site/`,
# `curated/`, el kit, QField, los paquetes ni el backoffice. Sin --municipio ni --ambito sale con 1. Sin LLM.
uv run python -m parcel_intel.cli.main sentinel-ndvi-indicios --municipio 28043 [--municipio ...] [--ambito] [--campana 2026] [--tramos data/derived/tramos_indicio/interno] [--cache data/raw] [--salida data/derived/sentinel_ndvi/interno]
# Acepta `--tanda` como `sentinel-ndvi-municipios` (historia #997). Los huecos del recorte de la capa de vías se parten, como en `vias-pecuarias-municipios`.

# Señal interna `cruce_cauce@2` por tramo publicado (historias #1009 y #1021, ADR 0169 y 0170): marca «cruce de cauce» un tramo cuyo eje va en su mayor parte dentro de la zona de servidumbre de un cauce
# (una vía pecuaria que cruza un río por donde no hay ni puede haber camino). Unidad: cada feature de la colección revisable (lo publicado más lo retirado por revisión, `--revisables`), por `tramo_id`
# público; lee la capa PUBLICADA `<publicado>/servidumbre_cauces/<ine>.geojson` (EPSG:4326, lector estricto) y mide en EPSG:25830. `cruce_cauce` si lo de dentro de la unión de las zonas es >= 0,5 de la
# longitud Y >= 50 m (valores iniciales NO validados; lo solapado cuenta una vez); si no, `no`; `sin_datos` con motivo `sin_capa` (el municipio no tiene capa: `AVISO` y sale con 0) o `sin_linea`.
# Desde `@2` hay un segundo tipo, `transversal` (ADR 0170): el eje tiene metros dentro, empieza y acaba fuera de la unión (ni en el borde), con al menos dos trozos fuera, mide de 100 a 1000 m y >= 0,9 de su
# longitud cae en la banda de 150 m alrededor de la unión (validado el 2026-12-25); si cumple también «a lo largo», gana este. Cada registro lleva `tipo` y `metros_banda`; `umbrales` añade `banda_m`,
# `fraccion_banda_minima`, `longitud_minima_m` y `longitud_maxima_m`. `cauces.json` es `@2` si hay algún `transversal` (#1023).
# El cauce dominante es el de más metros (empate: nombre menor; sin nombre después). Escribe `<salida>/<ine>.json` (`cruce_cauce@2`, interno, fuera de git, bytes reproducibles) con lista cerrada de
# claves: umbrales, procedencia y sha256 de la capa, `huella_indicios`, `calculado_en`, `recuento` y por tramo estado, motivo, `longitud_m`, `metros_dentro`, `fraccion` y `cauce`; sin geometría ni ids `ti-…`.
# Todo o nada: una capa publicada que no vale (otra clave, otro municipio, ids con hueco, huecos en un polígono, no redistribuible) hace `FALLO <ine>` con la pista de regenerarla, sale con 1 y no
# escribe nada; una `--salida` bajo `site/` sale con 1. Un municipio sin indicios publicados no escribe fichero y no falla. No toca `confidence`, `huella_indicio@1` ni `site/`. Sin red ni LLM.
# Salida por municipio: `<ine>: cruces de cauce: N cruce_cauce, M no, S sin_datos -> <ruta>`.
uv run python -m parcel_intel.cli.main cruces-cauce --municipio 28043 [--municipio ...] [--ambito] [--tanda lote-1] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--salida data/derived/cruces_cauce/interno]
# Interno: admite `--tanda`. Para probar a mano antes de que `revision-tanda` publique la capa: `publicar-capas --capa servidumbre_cauces` con `--salida` en un directorio temporal (nunca `site/`) y `--publicado` ahí.

# Señal interna `barrera_osm` por candidato a corte (historia #644, hija B1 de #622, ADR 0121): para cada candidato del fichero interno de candidatos, las cancelas (`gate`), vallas (`fence`),
# `access=private` y `access=no` de OSM a <= 25 m del tramo (a <= 10 m «cerca»; la distancia descuenta la semianchura h de una franja, `max |área|/perímetro`; 0 en líneas) y una `confianza_revision`
# interna. Peso = el MAYOR de las barreras cercanas (no se suman): `gate`/`fence` 0,30 cerca y 0,15 en banda; `access_*` 0,10 cerca y 0 en banda. `confianza_revision` = min(d, d·(1 − (1 − c/d)·(1 − w))),
# con c = `confidence`, d = `confianza_base`; sin peso, igual a c. Umbrales y pesos iniciales NO validados (`umbral_validado: false`). SIEMPRE sin red: lee el límite del IGN y la caché de
# `osm-barreras-municipios` (data/raw/osm/); no hay `--sin-red`. Lee el informe interno de discrepancias (--discrepancias) solo para la semianchura. Escribe data/derived/barreras_osm/interno/<ine>.json
# (`barreras_osm@1`, reproducible byte a byte; solo `candidate_id`, estado, motivo, confianzas, peso y [{tipo, distancia_m}]; sin geometría, ids ni etiquetas de OSM; procedencia ODbL de las 4 descargas).
# Estados: `con_barrera` (peso > 0), `sin_barrera` (las 4 descargas y el tramo + 25 m + h dentro de su caja) y `sin_datos` con motivo (sin caché de un tipo: «sin caché de OSM de <tipo>; ejecuta
# osm-barreras-municipios en local»; sin límite; tramo fuera de la caja; registro base ausente); nunca «sin barrera» sin datos. Con `sin_datos` imprime `AVISO <ine>: …` en stderr y sale con 0.
# NO toca el fichero de candidatos, `confidence`, `candidate_fingerprint` ni crea candidatos. OSM es ODbL: nada va a site/, al kit, a QField, a los paquetes ni al dossier (ninguno lo lee).
# Sin fichero de candidatos: «sin candidatos», no escribe, no es fallo. Un fichero roto: `FALLO <ine>: …`, el lote sigue y sale con 1. Sin --municipio ni --ambito sale con 1. Sin LLM.
uv run python -m parcel_intel.cli.main barreras-osm-candidatos --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/candidatos/interno] [--discrepancias data/derived/discrepancias/interno] [--cache data/raw] [--salida data/derived/barreras_osm/interno]

# Capa de camino actual (red del IGN sin asfaltar) por municipio, en data/derived/camino_actual/<ine>.geojson (historia #27), y red
# asfaltada en data/derived/camino_asfaltado/<ine>.geojson (historia #183, ADR 0050; solo contraparte de `discrepancias`, NUNCA se publica).
# Dos consultas por municipio (unpaved y paved); todo o nada por municipio: si falla una, no escribe ninguno de sus dos ficheros, informa
# `FALLO <ine> <nombre>: <superficie>: <motivo>` y sale con 1. La primera vez tras #183 necesita red (la caché no tiene las consultas paved).
uv run python -m parcel_intel.cli.main camino-actual-municipios              # descarga y cachea en data/raw
uv run python -m parcel_intel.cli.main camino-actual-municipios --tanda lote-1   # solo los de esa tanda (ADR 0166)
uv run python -m parcel_intel.cli.main camino-actual-municipios --sin-red    # solo desde la caché
uv run python -m parcel_intel.cli.main camino-actual-municipios --salida data/derived/camino_actual --salida-asfaltado data/derived/camino_asfaltado

# Capa interna de caminos de Catastro de un municipio (historia #37): parcelas >= 9000 de clase VT, por teselas de 900 m.
# Capa de uso interno: NUNCA se publica (licencia INSPIRE). Sin fichero derivado: imprime el resumen. Caché inmutable en data/raw/catastro.
# --codigo es el INE del ámbito (historia #511): el código de Catastro (filtro de referencias) y el nombre de Catastro sale de `CADASTRE_MUNICIPALITIES`
# (domain/cadastre_codes.py); límite del IGN, fichero <ine>.geojson y `municipio` van por el INE. --provincia (por defecto MADRID) y --municipio (por defecto el
# nombre de Catastro de la tabla) son opcionales y, si se pasan, mandan en Consulta_DNPPP. Un municipio fuera de la tabla o `desconocido` sale con 1 sin pedir
# nada; uno `pendiente_local` avisa en stderr y sigue. --bbox, el del término en EPSG:25830 con ejes E,N.
uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "COLMENAR DE OREJA" --codigo 28043 --bbox 449341,4431623,470702,4442906
uv run python -m parcel_intel.cli.main catastro-caminos ... --sin-red        # solo desde la caché

# Informe agregado de la descarga Shapefile de Catastro (historia #299, ADR 0075): uso interno, solo stdout, sin red. Lo pasa el fundador en
# local sobre su descarga (data/raw/catastro_shapefile/, fuera de git; carpeta o .zip, con ZIP anidados) y pega el informe en la issue. Sin
# --municipio: unidades y capas con recuento, CRS del .prj, fecha y codificación. Con --municipio (código de Catastro, repetible): PARCELA
# (serie 9000 vigente, artificio 09000, bajas, expedientes abiertos, huecos, multipartes, superficies), ELEMLIN por TTGGSS y ELEMTEX con hasta
# 20 rótulos de lista blanca. --comparar (caché de #37; exige --municipio) casa la serie 9000 con INSPIRE, sin red; si falta una tesela, el
# límite del IGN (--cache) o PARCELA no está en EPSG:25830, «no comparable». Lista blanca de campos: nunca imprime referencias, números de
# parcela ni titularidad; los problemas van a stderr. Sale con 1 si hay problemas, comparación no disponible o la entrada no existe.
uv run python -m parcel_intel.cli.main catastro-shapefile-informe --entrada data/raw/catastro_shapefile/28 [--municipio 28043 ...] [--comparar data/raw/catastro] [--cache data/raw]

# Discrepancias entre capas de trazados por municipio (historia #32): lee data/derived/{vias_pecuarias,camino_actual,camino_asfaltado,catastro_caminos}/<ine>.geojson
# y escribe data/derived/discrepancias/{interno,publicable}/<ine>.geojson (el interno NUNCA se publica). Sin red. Sale con 1 si algún municipio falla.
# La red del IGN es camino_actual ∪ camino_asfaltado (#183, ADR 0050): los asfaltados cuentan como contraparte, nunca como sujeto. Si falta uno
# de los dos ficheros (capas anteriores a #183), ese municipio falla y pide regenerar con camino-actual-municipios; sin ninguno, la fuente consta ausente.
# Criterio @3 (historia #703, ADR 0126, sobre el @2 de #542 y el ADR 0102): un camino del IGN que recorre por dentro la franja de una vía pecuaria la cubre en
# ese tramo aunque vaya lejos del pseudo-eje (secciones de borde a borde ≤ 150 m, margen = tolerancia de la fuente B, 5 m; toque alineado ≤ 30° y ≥ 25 m por racha,
# que pueden formar a la vez carreteras y caminos; valores NO validados). En una vía pecuaria cubren las carreteras ASFALTADAS y, desde @3, también los caminos de
# tierra (decisión del fundador, 2026-12-08); en una parcela VT de Catastro solo las asfaltadas, y un camino de tierra dentro se cuenta aparte. Cada registro lleva
# `predecesor` (id público base @2 del mismo indicio o null) y `predecesores_anteriores` (el id @1, si es otro; lista) y cada informe el bloque agregado
# `cambio_criterio` (sin ids); el resumen añade la línea `cambio de criterio discrepancia_trazados@2 → discrepancia_trazados@3: N sin cambios, C cambian,
# D desaparecen (X m), A aparecen (Y m); K con camino sin asfaltar dentro de la franja (Z m, se mantienen)`.
# Astillas del límite (historia #792, ADR 0083 enmienda): una pieza de vía pecuaria con anchura media < 1,0 m, o < 8,0 m y < 0,35 × `anchura_media_via_m` (la del
# elemento completo, de la capa de `vias-pecuarias-municipios`), nunca es sujeto; sigue siendo contraparte y NO cambia el criterio ni su versión (los ids que quedan no cambian).
# La línea de cada municipio añade `astillas del límite no evaluadas: N`; el resumen de la capa `via_pecuaria_oficial` del informe lleva `ids_astilla_limite` y `sin_anchura_via`.
# Con una capa derivada anterior (sin la anchura) solo se aplica la absoluta y sale por stderr `aviso <ine>: N piezas de vía pecuaria sin anchura de la vía completa; regenera con
# vias-pecuarias-municipios --sin-red` (código de salida igual). Orden de regeneración: `vias-pecuarias-municipios --sin-red` → `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` → `publicar-discrepancias`.
# Un informe @2 ya no se lee: regenerar `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` → `publicar-discrepancias` (y `candidatos-corte` →
# `medir-candidatos` → `revision-candidatos`). `ids_anteriores` de los tramos publicados lleva también el predecesor @2 y el @1, para que los enlaces antiguos sigan resolviendo.
# Criterio @4 (historia #846, ADR 0147): el @3 con el pseudo-eje de franja con holgura al borde opuesto (`domain/strip_pseudo_axis.py`): donde la sección de la franja
# mide menos de h + 1 m (puntas, cabeceras recortadas) el punto se queda a 1 m del borde opuesto, y un extremo en un vértice agudo no sale más de 1 m de la franja.
# `predecesor` es el id @3 calculado con el pseudo-eje anterior (el publicado) y `predecesores_anteriores` los @2 y @1, también con el anterior; `cambio_criterio`
# y la línea del resumen comparan @3 con @4 (`cambio de criterio discrepancia_trazados@3 → discrepancia_trazados@4: …`). Un informe @3 ya no se lee: regenerar
# la cadena entera en el mismo orden (también `candidatos-corte` → `prioridad-red` → `medir-candidatos` → `revision-candidatos`).
# Regla del ángulo del @5 (historia #1039, ADR 0177): en los sujetos vía pecuaria, una muestra del eje solo cuenta como cubierta si el segmento más cercano del IGN o de Catastro
# forma como mucho 60° con la dirección local del eje (`COVER_MAX_ANGLE_DEG`); solo en el criterio actual y en la convergencia, no en el @4 ni en los antecesores. Mismo orden de regeneración que el @4.
# Con una contraparte poligonal (los caminos de Catastro) se compara su dirección de paso junto a la muestra (historia #1074, ADR 0178: tensor de orientación de las aristas en un disco de 25 m)
# con la del eje (la del sujeto en el mismo punto si es una franja); en un cruce, una esquina o una punta sin dirección clara la muestra no se descarta.
# Cobertura de un tercero (historia #845, ADR 0151, dentro del mismo @4): en el par vía pecuaria → Catastro `VT`, una carretera ASFALTADA del IGN (`camino_asfaltado`) que recorre la
# franja por dentro la cubre con la regla de franja de #542 y el margen del IGN (5 m desde el borde); los caminos de tierra no. Nunca convierte una ausencia o un desplazamiento en
# `SOLAPE` (solo los quita si cubre todo) y `fraccion_solapada` cuenta solo Catastro. El registro afectado lleva `margen_borde_red_ign_m`, `longitud_cubierta_por_red_ign_m` y
# `trazados_cobertura` (tramos del IGN con procedencia; interno, no se publica); `cambio_criterio` lleva `cubierto_por_red_ign` (por par y tipo sin la carretera) e
# `ids_anteriores_cubiertos_por_red_ign` (ids públicos base anteriores), los dos solo si no están vacíos. El resumen termina en `; N indicios cubiertos por la red asfaltada del IGN
# frente a Catastro (M m)`. Las cabeceras de una franja (½·anchura cada una) nunca las cubre la carretera.
# Criterio @5 (historia #1033, ADR 0176): el @4 con el paso 11. Un DESPLAZAMIENTO cuyo `longitud_sujeto_m` es menor que 50 m no es indicio (umbral inclusivo) y el resto
# multiplica su confianza por min(1, L / 100 m), la escala de SOLAPE; todo lo que no es DESPLAZAMIENTO es el @4 con otra etiqueta. Con `kinds_kept`, ningún DESPLAZAMIENTO
# conservado tiene sujeto de vía pecuaria (son los «sin eje»). La convergencia (`appears`) no aplica la regla: un tramo corto desplazado sigue siendo «No aparece».
# `predecesor` es el id @4 (el publicado) y `predecesores_anteriores` los @3, @2 y @1; `cambio_criterio` y la línea del resumen comparan @4 con @5
# (`cambio de criterio discrepancia_trazados@4 → discrepancia_trazados@5: …`). Un informe @4 ya no se lee: regenerar la cadena entera en el mismo orden que con @4
# (también `candidatos-corte` → `prioridad-red` → `medir-candidatos` → `revision-candidatos`); la regeneración, el traslado y la republicación son de #1034.
uv run python -m parcel_intel.cli.main discrepancias --municipio 28043 [--municipio ...]
uv run python -m parcel_intel.cli.main discrepancias --ambito                # las tandas publicadas del ámbito (hoy el piloto, 7 municipios)
uv run python -m parcel_intel.cli.main discrepancias --tanda lote-1 [--tanda ...]   # municipios de una tanda del ámbito (ADR 0166)

# Publicar vías pecuarias y camino actual en site/datos/<capa>/<ine>.geojson (historia #84, ADR 0036): EPSG:4326, cada fichero
# con su .procedencia.json, e índice site/datos/indice.json. Sin red. Todo o nada: sale con 1 y no escribe si una capa falta o no es publicable.
uv run python -m parcel_intel.cli.main publicar-capas --municipio 28043 [--municipio ...] [--capa vias_pecuarias|camino_actual]
uv run python -m parcel_intel.cli.main publicar-capas --ambito
# Montes de utilidad pública (historia #224, ADR 0067): `--capa montes_utilidad_publica` (sin --capa siguen siendo solo las dos de trazados) lee
# data/derived/montes_utilidad_publica/<ine>.geojson (#220) y publica site/datos/montes_utilidad_publica/<ine>.geojson con solo codigo_monte, nombre,
# fecha_dato y procedencia (lista blanca en el lector y en el sink; sin área ni titularidad). Un polígono que el redondeo invalida se repara de forma
# determinista (`reparados tras redondear: <ids>` y `transformacion.poligonos_reparados`); si no se puede, sale con 1 nombrando capa, municipio e id.
# Un municipio sin montes sale «capa vacía, no se publica». Capa ausente, corrupta o no redistribuible: sale con 1 con la pista
# `regenera la capa con montes-utilidad-publica-municipios --sin-red` y no escribe nada.
uv run python -m parcel_intel.cli.main publicar-capas --capa montes_utilidad_publica --ambito
# Zona de servidumbre aproximada de los cauces (historia #354, ADR 0072): `--capa servidumbre_cauces` (sin --capa NO se publica) lee
# data/derived/servidumbre_cauces/<ine>.geojson (#250) y publica site/datos/servidumbre_cauces/<ine>.geojson (EPSG:4326, polígonos válidos) con solo
# `nombre`, `anchura_usada`, `ancho_m` y `ficha` (el texto aprobado en #196, constante WATERCOURSE_EASEMENT_CARD) por feature; la colección lleva `metodo` y el
# .procedencia.json `metodo`, `ficha` y `metadatos_licencia` (resumen, linaje y restricciones con la atribución «Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es»).
# Lector estricto (lista blanca; ids `<ine>-<k>`; sin huecos). Un municipio sin cauces (colección vacía) sale «capa vacía, no se publica». Derivado ausente, corrupto, con una clave
# fuera de la lista o no redistribuible: sale con 1 con la pista `regenera la capa con servidumbre-cauces-municipios --sin-red` y no escribe nada. No entra en el kit de campo.
uv run python -m parcel_intel.cli.main publicar-capas --capa servidumbre_cauces --ambito
# Planeamiento (historia #401, ADR 0119): `--capa planeamiento` (sin --capa NO se publica) lee data/derived/planeamiento/<ine>.geojson (#398, con huecos desde #494; un derivado sin
# `formato: "planeamiento@2"` es corrupto) y publica site/datos/planeamiento/<ine>.geojson (EPSG:4326, 6 decimales, polígonos válidos CON sus huecos; id = CDID de IDEM) con solo `categoria`,
# `texto_oficial` (literal de IDEM: DS_CLASIF_DET o, si está vacío, DS_CLASIF_GEN; sin corregir), `instrumento` (DS_DOCU), `fecha_instrumento` (FC_AC) y `fecha_consulta`; el .procedencia.json
# añade la regla `texto_oficial` y `transformacion.poligonos_reparados` (la reparación conserva los huecos y descarta los anillos que el redondeo deja sin área). Licencia comprobada dos veces
# (marca `publicable` Y licencia «CC BY 4.0 Comunidad de Madrid»). Un polígono sin instrumento o sin su fecha falla el municipio. Capa vacía: «capa vacía, no se publica». Derivado ausente,
# corrupto (clave fuera de la lista blanca, categoría que no casa, id repetido, procedencia de feature distinta), anterior a #494 o no redistribuible: sale con 1 con la pista
# `regenera la capa con planeamiento-municipios --sin-red` y no escribe nada. No entra en el kit de campo ni en QField; el visor la pinta con #402. Orden: `planeamiento-municipios --ambito` → esto.
uv run python -m parcel_intel.cli.main publicar-capas --capa planeamiento --ambito
# Puntos del NGBE (historia #632, hija B de #619): `--capa nomenclator_ngbe` (sin --capa NO se publica) lee data/derived/nomenclator_ngbe/<ine>.geojson (#631) y publica
# site/datos/nomenclator_ngbe/<ine>.geojson (EPSG:4326, `Point`, 6 decimales, id = id del NGBE) con solo `subtipo`, `fecha_dato` y `ficha` (= NAMED_PLACE_CARD, texto aprobado por
# el fundador con la marca por huella NAMED_PLACE_TEXT_VALIDATION; sin marca vigente sale con 1 ANTES de leer ningún derivado y da la huella calculada). La colección lleva `capa`,
# `municipio`, `nombre_municipio`, `atribucion` («Obra derivada de NGBE Continua CC-BY 4.0 ign.es»), `aviso`, `metodo` y `procedencia`; el .procedencia.json añade `ficha` y `filtro`
# (método, clases, palabras, umbral_m, `umbral_validado: false`, capas). Lector estricto (lista blanca en colección y feature; método, licencia y redistribución exactos). NUNCA la
# etiqueta del NGBE (puede ser el nombre de una persona). Derivado vacío: «capa vacía, no se publica». Ausente, corrupto, de otro municipio/método o no redistribuible: sale con 1
# con la pista `regenera la capa con nomenclator-ngbe-municipios --sin-red` y no escribe nada. Un fichero que pasa de 3.000.000 bytes falla (los puntos no se simplifican).
# No entra en el kit de campo ni en QField.
uv run python -m parcel_intel.cli.main publicar-capas --capa nomenclator_ngbe --ambito

# Vías pecuarias unidas por CD_VP (historia #404, ADR 0083): une los trozos municipales de cada vía por `CD_VP` exacto (nunca por nombre) y escribe
# site/datos/vias.json con su .procedencia.json (sin geometría; fuera del índice). Id `vp-<CD_VP>` con «,» → «-» (`vp-2805203-2`). Un trozo es `astilla`
# si su anchura media (2 × área / perímetro, EPSG:25830) es < 1,0 m (umbral a revisar con el fundador) y no cuenta en `municipios`. Siempre los 7 municipios
# y siempre sin red (lee la caché cruda de #36 con offline fijo: no hay --municipio, --ambito ni --sin-red). Orden: `vias-pecuarias-municipios` →
# `publicar-capas --ambito` → `publicar-vias`. Antes de escribir comprueba que cada (municipio, id, nombre, tipo) coincide con site/datos/vias_pecuarias/.
# Todo o nada (sale con 1 y no escribe): falta la caché (pide `vias-pecuarias-municipios`), un CD_VP sin forma (da la posición), datos de la IDEM distintos
# para un mismo CD_VP, capa publicada que no corresponde o ausente (`ERROR <ine>: …; vuelve a publicar con publicar-capas --ambito`), fichero publicado no
# válido o trozo no redistribuible. Informa los grupos `mismo nombre, código distinto: «…»`, que no se funden. Reproducible byte a byte, sin fecha de generación.
# Anchura legal en vias.json (historia #469, ADR 0093): cada vía lleva `anchura_legal` = {resultado, texto, anchuras}; `resultado` cerrado
# (con_cifra, variable_con_minimo, sin_anchura_en_orden, ambigua, sin_dato), `texto` aprobado por el fundador (PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION; sin marca
# o con otra huella no se publica) y cada anchura con tramo_orden, estado, metros, minimo_m y la cita de su orden del BOE. Asociación exacta con
# --curated-vias/<ine>/anchuras.json por el CD_MUNI del tramo de la IDEM; sin orden, sin casar, anejo o fuera del ámbito: «Anchura legal: sin dato.» (nunca el
# art. 4). El .procedencia.json gana el bloque `anchura_legal` con las órdenes citadas. Lee los 7 ficheros curados: uno no válido o un DS_TIPO desconocido en
# un tramo del ámbito con orden salen con 1 (`ERROR <ine>: anchura legal: …; no se ha publicado nada`) y no escribe. `metodo` sigue en via_por_cd_vp@1.
# Estado jurídico en vias.json (historia #523, ADR 0103): cada vía lleva `estado_juridico` = lista de UN elemento {via, estado, texto, actos: [{tipo, fecha, cita, url}]}
# (forma y textos aprobados de #399, LEGAL_STATUS_TEXT_VALIDATION) por el CD_MUNI de su tramo con --curated-vias/<ine>/estado_juridico.json (y anchuras.json si hay
# clasificación); sin fichero, sin pareja exacta, anejo o fuera del ámbito: «Sin datos de estado jurídico», sin actos. Lee los 7 ficheros (después de la anchura): uno no
# válido, un estado sin texto aprobado, un DS_TIPO desconocido en un tramo del ámbito con fichero (sin fichero sale «sin datos») o la huella de los textos distinta salen con 1 (`ERROR <ine>: estado jurídico: …;
# no se ha publicado nada`, o `ERROR: estado jurídico: …` sin municipio) y no escribe. El .procedencia.json gana el bloque `estado_juridico` (metodo
# estado_juridico_por_tramo_idem@1, textos, uso, municipios_con_fichero, disposiciones citadas con boletín, cita, origen, URL, fecha de descarga y licencia literal; solo
# datos de cita). El resumen añade `estado jurídico: deslindada=N … sin_datos=N (municipios con fichero: …)`.
# Actos del inventario de la Comunidad (historia #618, ADR 0113): textos propios (`LEGAL_STATUS_INVENTORY_TEXTS`, «según el inventario de la Comunidad de Madrid») con su marca
# `LEGAL_STATUS_INVENTORY_TEXT_VALIDATION` (None hasta el visto bueno del fundador), que solo se exige si hay un acto de inventario que publicar: sin ella, `ERROR <ine>: estado
# jurídico: la huella de los textos del estado jurídico del inventario no es la aprobada…` y no escribe (también en `publicar-discrepancias`). Si hay acto de boletín del tipo que
# decide el estado, manda el de boletín con el texto de #399. Con inventario, el bloque gana `textos_inventario` y cada disposición de inventario lleva origen, cita, fuente, url,
# fecha_extraccion, licencia, mencion y aviso; sin inventario, el bloque es el de antes byte a byte.
# Divulgación del tipo en vias.json (historia #522, ADR 0100): cada vía lleva `divulgacion_tipo` = {tipo, texto, fuente: {norma, articulo, url}} con el texto
# aprobado de su clase (canada, cordel, vereda, colada, colada_abrevadero, lugar_asociado —los cuatro anejos— o sin_dato; PUBLISHED_TYPE_TEXT_VALIDATION, sin marca o
# con otra huella no se publica) y la cita `ley-3-1995-art-04` de --curated-normativa/catalogo.json. Tipo ausente o desconocido: «Tipo de vía: sin dato.», tipo y fuente
# null, sin inferir y sin fallar. Las cifras (75, 37,5 y 20 m) se atan a la línea literal de LAW_PHRASES, que debe estar entera en el catálogo; sin varas (opción A).
# Todo o nada: catálogo ausente o no válido, sin la cita, sin la línea o textos sin aprobar salen con 1 (`ERROR: divulgación del tipo: …; no se ha publicado nada`).
# El .procedencia.json gana el bloque `divulgacion_tipo` (metodo divulgacion_tipo_via@1, marca de los textos y la cita completa). El resumen añade los recuentos por clase.
# Longitud del eje en vias.json (historia #865, ADR 0159): cada vía lleva `longitud_eje_m` (metros, 2 decimales) tal cual del bloque `ejes` del fichero interno de
# `tramos-indicio` (ADR 0091) de cada municipio en --tramos-indicio, sin recalcular; `null` si la vía no tiene eje (sin indicios con tramo, o eje no ordenable). Un
# municipio sin fichero no es error (sus vías salen con null; el resumen lo dice en `longitud del eje: N de M vías; municipios sin fichero de tramos-indicio: …`);
# un fichero ilegible, de otro `metodo_eje` o con dos longitudes distintas para una vía sale con 1 y no escribe. El .procedencia.json gana `longitud_eje` {metodo, origen}.
# Orden: `tramos-indicio` → `publicar-vias`. Los tests que llaman al comando pasan un --tramos-indicio inexistente para no leer data/.
# Desde #906 (ADR 0160 §12) una vía con ejes secundarios (ramales y partes separadas del fichero interno `@4`) lleva además `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]` (por número, 2 decimales, sin recalcular); las demás vías no cambian de bytes. `longitud_eje_m` sigue siendo la del eje principal. El resumen añade cuántas vías tienen ejes secundarios.
# Eje publicado (historia #1148, ADR 0184; enmienda lo anterior de #865 y #906): `publicar-vias` calcula el eje de cada vía no anejo desde el elemento completo de la IDEM de la
# caché, con el mismo `element_axis` que `tramos-indicio` (Voronoi de GEOS: unos 220 s de CPU para las 80 vías del ámbito, 7 min con `nice -n 19`), tenga o no indicios.
# `longitud_eje_m` y `ejes_secundarios` salen de ese cálculo; el fichero interno de --tramos-indicio solo se compara (a 0,01 m): si da para una vía otra longitud u otros
# ejes secundarios, `ERROR <ine>: el eje calculado no coincide con el de tramos-indicio; vuelve a ejecutar tramos-indicio; no se ha publicado nada` (sale con 1). Ejecuta
# `tramos-indicio` y `publicar-vias` en el MISMO equipo (los bytes del Voronoi pueden variar entre sistemas). Escribe además site/datos/ejes.json (`ejes@1`, una LineString
# por eje en EPSG:4326 con `via, n, tipo, sale_de, km_empalme_m, longitud_eje_m, km` por vértice y `huecos` como intervalos de km; simplificado a 5 m, km sobre el eje de
# 0,5 m) y su .procedencia.json (fuente, fechas de descarga, método, transformación, aviso con marca y recuento `sin_eje` por motivo); fuera de indice.json; tope de 300 KB
# sin comprimir (por encima no escribe). Cada vía y cada eje secundario de vias.json llevan `fuera_ambito_km_m`, los km del eje fuera de los términos del ámbito (#1156). Escritura en dos fases (#1156): los cuatro ficheros (ejes.json, vias.json y sus procedencias) se serializan, validan y escriben en temporales antes de colocar ninguno; si falla uno, no cambia nada publicado. El resumen cambia la línea del eje por `eje publicado: N de M vías (S con ejes
# secundarios, H con huecos); sin eje: anejo=…, tipo_desconocido=…, bucle=…, sin_geometria=…, esqueleto_no_disponible=…; comprobadas con tramos-indicio: K (municipios sin
# fichero: …)` y añade `fichero: …/ejes.json (<bytes> bytes)`. En los tests, `tests/conftest.py` sustituye `route_axis_skeleton` por un doble rápido. Después de
# `publicar-vias`: `publicar-relatos` → `publicar-pagina-vias` → `publicar-metadatos-sitio`.
# Contactos entre vías (historia #1151, ADR 0185): tras el eje, `publicar-vias` calcula en Python puro (sin GEOS, 1,4 s para el ámbito) dónde se tocan las franjas completas de la IDEM
# de dos vías con eje (solapadas o a 5 m o menos; anejos y vías sin eje fuera) y escribe en ejes.json la clave `contactos`: una entrada por contacto con sus dos lados
# `{"a": {"via", "n", "km": [desde, hasta]}, "b": {…}}` (`a.via < b.via`, km en metros sobre la línea publicada de cada vía, 0,1 m; intervalo si ocupa más de 200 m de eje, si no el km
# central; puntos agrupados a 200 m de eje en las dos vías, por los empalmes si van en ramales). Las `features` no cambian. La procedencia gana el bloque `contactos` (método
# `contacto_franjas@1`, tolerancias y recuentos: parejas comprobadas, parejas en contacto, contactos y puntos descartados por quedar a más de 100 m de todo eje de su vía).
# El resumen añade `contactos entre vías: N (M parejas; puntos descartados: D)`. Un contacto que apunte a un eje que no está en el fichero, desordenado, repetido o con km fuera
# de su eje no se escribe (sale con 1).
uv run python -m parcel_intel.cli.main publicar-vias [--cache data/raw] [--publicado site/datos] [--salida site/datos] [--curated-vias curated/vias_pecuarias] [--curated-normativa curated/normativa] [--tramos-indicio data/derived/tramos_indicio/interno]

# Publicar la cobertura del visor (historia #185, ADR 0051): contornos de los municipios con datos en site/datos/cobertura.geojson
# (EPSG:4326, solo ine y nombre, simplificados a 15 m) con su .procedencia.json, desde la caché cruda de límites del IGN. Volver a
# ejecutarlo cuando el índice gane un municipio. Todo o nada: sale con 1 y no escribe si falta un límite o la caché.
uv run python -m parcel_intel.cli.main publicar-cobertura --ambito --sin-red
uv run python -m parcel_intel.cli.main publicar-cobertura --municipio 28043 [--municipio ...] [--cache data/raw] [--salida site/datos]

# Publicar el estado del inventario de caminos por municipio (historia #238, ADR 0144): lee curated/inventario/estado.json (formato
# inventario_caminos@1, claves cerradas; estados sin_localizar, publicado —con enlace https— y solicitado) y escribe site/datos/inventario.json
# con su .procedencia.json (fichero global sin geometría; indice.json no cambia). Sin red. Exige la marca vigente de los textos
# (INVENTORY_TEXT_VALIDATION) y el ámbito completo. Todo o nada: sale con 1 (`ERROR: <ubicación>: <motivo>`, con campo y posición, sin valores
# del fichero) y no escribe. Cambiar un estado es una PR sobre curated/ (la fusiona el fundador) y volver a ejecutarlo.
uv run python -m parcel_intel.cli.main publicar-inventario --ambito
uv run python -m parcel_intel.cli.main publicar-inventario --municipio 28043 [--municipio ...] [--curated curated/inventario/estado.json] [--salida site/datos]

# Modelo de solicitud del inventario de caminos (historia #249): genera site/modelo-solicitud-inventario.html (autosuficiente, sin red, sin formulario)
# solo si curated/inventario/solicitud/revision_juridica.json (`revisado`, `fecha`, `huella_texto`; ver LEEME.md) trae `revisado: true` y la huella sha256 del
# texto vigente (`inventory_request_template.text_hash()`). Sin fichero o con `revisado: false`: no genera nada y retira la página si existía (sale con 0). Con
# otra huella: `ERROR: … texto modificado tras la revisión` (sale con 1). Quien la publique pone `solicitudInventario.publicado: true` en site/config.js (un test lo ata
# a la existencia de la página) y el visor enlaza la página desde la ficha del inventario.
uv run python -m parcel_intel.cli.main publicar-solicitud-inventario [--revision curated/inventario/solicitud/revision_juridica.json] [--salida site]

# Publicar los indicios de discrepancia en site/datos/discrepancias/<ine>.geojson con la ficha de #16 (historia #94, ADR 0044): lee
# data/derived/discrepancias/publicable/<ine>.geojson (regenerarlo con `discrepancias` si es anterior a #94), EPSG:4326, cada fichero con su
# .procedencia.json, y el índice. Sin red. Todo o nada: sale con 1 y no escribe si un municipio falta o no es publicable; uno sin indicios publicables se informa como vacío.
# Tabla de convergencia (historia #316, ADR 0057): cada indicio lleva `convergencia` y el .procedencia.json su bloque `convergencia`. Orden:
# `discrepancias` → `imagenes-comparacion-indicios` → `publicar-discrepancias`. Lee el informe INTERNO casado (--interno; nunca se publica), el
# manifiesto de indicios (--comparacion), las capas derivadas (--capas) y --curated-historico con --cache-historico, sin red; solo si el publicable
# pasa las reglas de #94 y tiene algún indicio publicable (un municipio vacío no lee nada más). Un interno ausente, redactado o que no casa, sin
# manifiesto, un indicio ausente o incoherente, una franja `fallo`, una capa ilegible, una unidad histórica no utilizable o una fila inválida salen
# con 1 (`ERROR <ine>: [indicio <public_id>: ]tabla de convergencia: <motivo>` o el motivo del municipio; nunca un record_id). Un indicio demasiado
# largo sale con la tabla sin filas de ortofoto («Imagen no disponible»). Por encima de 3.000.000 bytes falla sin escribir. --umbral-aparece como en
# `publicar-candidatos`; las unidades con veredicto negativo se omiten y se informan (`unidad histórica omitida <id>: …`).
# Estado jurídico de la vía pecuaria (historia #399, ADR 0088): cada indicio cuyo sujeto o contraparte es una pieza de vías pecuarias lleva `estado_juridico`
# (un elemento por vía y estado: `via`, `estado`, `texto` aprobado por el fundador con su marca LEGAL_STATUS_TEXT_VALIDATION y `actos` con solo tipo, fecha,
# cita y url) y el .procedencia.json un bloque `estado_juridico` (marca de los textos, aviso de uso y cada disposición con boletín, URL, fecha de descarga y
# licencia literal). No cambia `confianza` ni `convergencia`. Lee las piezas de --capas/vias_pecuarias/<ine>.geojson (con `municipio_tramo`) y, por pieza, el
# dato curado del municipio de SU tramo en --curated-vias (estado_juridico.json y anchuras.json); fuera del ámbito o sin pareja exacta, «Sin datos de estado
# jurídico»; un anejo no aporta elemento. Sin indicios sobre vías no lee nada y no cambia nada. Falla el municipio entero (`ERROR <ine>: estado jurídico: <motivo>`,
# sin record_id, trail_id ni valores curados): capa ausente, no válida, que no casa con el informe o anterior a #399 (`regenera con vias-pecuarias-municipios
# --sin-red`), un dato curado no válido (también el de un vecino), un conflicto de tramo, un DS_TIPO desconocido o un estado sin texto aprobado. Orden:
# `vias-pecuarias-municipios --sin-red` → `discrepancias` → `imagenes-comparacion-indicios` → `publicar-discrepancias`. Los actos del inventario de la Comunidad
# (#618, ADR 0113) siguen las reglas de `publicar-vias`: marca `LEGAL_STATUS_INVENTORY_TEXT_VALIDATION` solo si hay alguno, y `textos_inventario` en el bloque.
# Imágenes «antes y ahora» (historia #456, ADR 0092): del MISMO manifiesto de indicios, cada indicio lleva `imagenes_comparacion` = {aviso, ventanas, no_disponible}:
# UNA ventana (la de mayor longitud del trazo recortado a ella, prefiriendo las que tienen las dos épocas; empate, la primera del manifiesto) con DOS épocas
# (franjas 1956-1957 y reciente, enlaces al WMS con la forma de los candidatos; la que falte, «sin cobertura de ese vuelo») y el aviso aprobado INDICIO_IMAGES_WARNING
# (huella INDICIO_IMAGES_TEXT_VALIDATION; sin visto bueno no se publica). Un tramo demasiado largo sale sin ventana y con «Imagen no disponible». La colección lleva
# `comparacion` y el .procedencia.json el bloque `imagenes_comparacion` y una fuente por vuelo; ninguna imagen se aloja en site/. Cualquier imagen mala en cualquier
# ventana del indicio falla el municipio (`ERROR <ine>: indicio <public_id>: imágenes de comparación: <motivo>`). La línea de resumen añade `N con imágenes, M sin
# imágenes (tramo demasiado largo)`. El kit, QField y site/gpx.js admiten el bloque y no lo exportan.
# Indicios por tramos (historia #459, ADR 0097): un indicio con eje (#458) sale como UNA FEATURE POR TRAMO del fichero INTERNO de `tramos-indicio` (--tramos;
# nunca se publica): geometría = la línea del tramo, id público de tramo (16 hex de `tramo_publico@1|<id del indicio>|<vp-…>|<ini m>|<fin m>`; el `ti-…` NUNCA
# sale), `indicio`, `ids_anteriores: [<id del indicio>]` y `tramo` = {estado con_eje, via, km_inicio, km_fin (km, 3 decimales), longitud_m, muy_corto, rotulo
# «km 3,2–3,9 · Cobertura parcial entre fuentes · Colmenar de Oreja», aviso de km} con textos aprobados (STRETCH_TEXT_VALIDATION; sin visto bueno no se publica). Sin eje: como
# antes, con `tramo` = {estado sin_eje, via, motivo, detalle} e `ids_anteriores: []`. Ficha, tabla y estado jurídico se heredan del indicio; las imágenes se eligen
# por tramo (`ventana_antes_ahora@2`). Orden: tramos por (vía, km, id) y luego los sin eje. Colección `formato: indicios_por_tramo@1`; .procedencia.json gana el
# bloque `tramos` (recuentos, sin ids). Un fichero de tramos ausente, ilegible, de otro método o que no casa con el informe falla el municipio sin escribir
# (`ERROR <ine>: tramos de indicio: <motivo>`, que manda a `tramos-indicio`); un municipio sin indicios publicables no lo lee. El visor resuelve un enlace con el
# id antiguo (también `-N`) al primer tramo que lo lleva en `ids_anteriores`. Orden completo: `vias-pecuarias-municipios` → `discrepancias` → `tramos-indicio` →
# `imagenes-comparacion-indicios` → `publicar-discrepancias`. La línea de resumen añade `N indicios en T tramos (K muy cortos); S sin tramos (…); F fuera del municipio`. Desde #793 un indicio `sin_tramos_en_municipio` del fichero de tramos no se publica (ni tabla, ni imágenes, ni cuenta como retirado por #416) y se cuenta en `tramos.fuera_del_municipio` del `.procedencia.json` (recuento, sin ids); un fichero @2 falla con `fichero de tramos de otro método`. Desde #843 (ADR 0149) un indicio `sin_tramos_significativos` tampoco se publica: se cuenta en `tramos.sin_tramos_significativos` del `.procedencia.json` (recuento, sin ids) y la línea de resumen termina en `; N sin tramos significativos`; un fichero de tramos @3 falla con `fichero de tramos de otro método`.
# Cita del callejero oficial (historia #625, ADR 0117): lee --capas/callejero_caminos/<ine>.geojson (#624; solo si hay indicios publicables, después del estado jurídico) y, por
# feature (la línea de cada tramo o, sin eje, el pseudo-eje del indicio), mide con shapely (`LineProximityCoverPort`, conserva los huecos de un vial en anillo) los metros a <= 10 m
# del eje de cada vial y de su unión: cita si la unión cubre >= 50 m y >= 0,5 de la longitud (valores iniciales NO validados, método `cita_callejero@1`). La cita es una FILA
# INFORMATIVA al final de `convergencia.filas` (fuente `callejero_oficial`, tipo_evidencia `informativa`, valor `consta`, rótulo «Callejero oficial del municipio», texto aprobado,
# año del dato, fecha de consulta, atribución del callejero y aviso literal «meramente orientativo»); no cambia confianza, veredicto, ficha ni orden; nunca el nombre, cdvial, tipo
# ni geometría del vial. Sin coincidencia no hay fila (nunca «no consta»). Textos con marca por huella STREET_CITATION_TEXT_VALIDATION (sin marca vigente sale con 1 antes de leer
# la capa). El literal aprobado contiene «titularidad»: es la ÚNICA excepción a las palabras vetadas, por literal exacto y con la marca vigente (`without_approved_street_citation`,
# en el sink, en `paquete-indicios` y en el barrido de #96). `huella_indicio@1` omite las filas `informativa` (las aprobaciones no caducan). El .procedencia.json lleva siempre el
# bloque `callejero` (método, umbrales con `validados: false`, procedencia de la capa con sha256 y fecha del dato, aviso, marca, recuento tramos_con_cita/tramos_sin_cita; sin
# nombres ni ids); con alguna cita, la colección añade la atribución y la fuente. Capa ausente, no válida o de otro municipio: `ERROR <ine>: callejero oficial: … regenera con
# callejero-caminos-municipios`, sin valores. Capa vacía: sin cita. Orden de los fallos: #94 → interno → tramos → tabla → imágenes → estado jurídico → callejero. La línea de
# resumen añade `<ine>: callejero: N tramos con cita, M sin cita`.
# Contexto de planeamiento (historia #403, ADR 0124): después del callejero lee la capa derivada de planeamiento (`--capas`/planeamiento/<ine>.geojson, #398/#494, con el lector
# de #401: huecos y doble comprobación de licencia) y mide con shapely los metros de cada feature (tramo o pseudo-eje) dentro de la UNIÓN de los polígonos
# `parcelacion_catalogada` (los huecos no cuentan; la frontera común, una vez). Con >= 10 m (valor inicial NO validado) y solo si el indicio es de vía pecuaria (criterio de #399),
# la feature lleva `planeamiento` = {categoria, metros_dentro (entero), texto, instrumentos [{instrumento, fecha_instrumento}], fecha_consulta}; nunca geometría, id ni
# `texto_oficial` de la zona. El texto es la plantilla aprobada con marca por huella PLANNING_CONTEXT_TEXT_VALIDATION: sin la marca vigente NO lee la capa, no sale ningún bloque,
# sale con 0 y el resumen dice `<ine>: planeamiento: textos sin la marca del fundador (huella <sha256>); no se publica la línea`. Capa ausente: `<ine>: planeamiento: sin capa;
# ejecuta planeamiento-municipios`; no redistribuible: `… no redistribuible; no se publica la línea` (ninguna de las dos falla). Capa corrupta, anterior a #494 o de otro municipio:
# `ERROR fichero corrupto <ruta> (capa planeamiento): …; regenera la capa con planeamiento-municipios --sin-red; no se ha publicado nada` y sale con 1. Si no, el resumen añade
# `<ine>: planeamiento: N tramos con línea, B por debajo de 10 m, S sin vía pecuaria`. El .procedencia.json lleva siempre el bloque `planeamiento` (método
# `planeamiento_indicio@1`, estado, umbral_m, umbral_validado: false, textos (marca o null), fuente (o null) y recuento); con algún bloque, la colección añade la atribución
# «CC BY 4.0 Comunidad de Madrid». El kit, `site/gpx.js` y `paquete-indicios` admiten la clave sin exportarla; `huella_indicio@1` no cambia. Orden de los fallos: #94 → interno →
# tramos → tabla → imágenes → estado jurídico → callejero → planeamiento. Orden completo: `planeamiento-municipios --ambito` → `vias-pecuarias-municipios` →
# `callejero-caminos-municipios` → `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` → `publicar-discrepancias`.
# Retirada de trozos (historia #416, ADR 0128): justo después de los tramos lee los ficheros INTERNOS de `zona-edificada` (--zona-edificada) y `planeamiento-trozos`
# (--planeamiento-trozos) y el sha256 de `--capas`/planeamiento/<ine>.geojson. Un trozo con zona edificada `si` o con predominante parcelación catalogada, suelo urbano o
# urbanizable sectorizado o sin precisar NO se publica: un tramo con eje que toca lo retirado se parte (ids nuevos; el id del tramo original va a `ids_anteriores`; partes de
# menos de 25 m junto a lo retirado se descartan como residuo), un indicio sin eje publica la MultiLineString de los trozos que quedan, un indicio sin nada que quede no sale y,
# si no queda ninguno en el municipio, se publica una colección VACÍA con su .procedencia.json (sustituye a la anterior; sin entrada en el índice). `sin_datos` en una señal no
# retira por esa señal: se cuenta y sale `AVISO <ine>: N señales de trozo sin datos; …` en stderr. Tabla, imágenes, callejero y planeamiento, sobre lo que queda; un indicio
# sin trozos retirados sale igual que antes. El .procedencia.json lleva el bloque `retirada` (método `retirada_trozos@1`, `@2` desde #706, política, umbrales con su nota, métodos de las
# señales, capa de planeamiento con sha256, origen/licencia/fechas de las construcciones sin URLs, recuentos). Fichero ausente, ilegible, de otro método, municipio o criterio,
# sin algún indicio, con otros trozos o longitudes (0,01 m) o, el de planeamiento, con otro sha256 de capa: `ERROR <ine>: retirada de trozos: … ejecuta zona-edificada` (o
# `planeamiento-trozos`), sin ids, y no escribe nada. Orden de los fallos: #94 → interno → tramos → zona edificada → planeamiento por trozo → tabla → imágenes → estado jurídico →
# callejero → planeamiento. La línea de resumen añade `<ine>: retirada: N indicios enteros, M recortados, T tramos recortados, W tramos retirados, R residuos, P partes de menos de 10 m; trozos: …; sin
# datos: zona edificada x, planeamiento y`. Orden completo: … → `discrepancias` → `zona-edificada` → `planeamiento-trozos` → `tramos-indicio` → `imagenes-comparacion-indicios` →
# `publicar-discrepancias` → `publicar-kit-campo`.
# Cruces con suelo de infraestructuras (historia #706, ADR 0130): en los trozos que se publican, una racha de 25 m o más seguidos (valor inicial NO validado)
# dentro de «Suelo No Urbanizable Protegido. Infraestructuras» (lista cerrada; los intervalos los escribe `planeamiento-trozos` @2) se recorta: con eje, por
# sus km proyectados sobre los tramos (que se suman a lo retirado por #416); sin eje, partiendo el trozo. Un cruce con eje que no proyecta no se retira y se
# cuenta. El bloque `retirada` (método `retirada_trozos@2`) añade `infraestructura` (regla, `clases_planeamiento`, categoría, comparación; nunca la nota interna) y los recuentos
# `cruces_infraestructura`, `metros_infraestructura` y `cruces_infraestructura_sin_proyeccion`. Un fichero de planeamiento por trozo @1 falla con «de otro
# método» y uno @2 sin la señal, con «no válido». La línea de resumen añade `infraestructura: N cruces, M m, K sin proyección`.
# Marca de revisión y de campo de cada tramo (historia #735, ADR 0129): al final (orden: … → planeamiento → revisión → campo) pide al sink la colección que escribiría
# (`render`), calcula la huella `huella_indicio@1` de cada tramo sobre ella y cruza `--revisiones-indicios` (con el régimen de `--revisoras`) y `--campo` (solo la
# colección `indicios`; solo lectura). `aprobado` vigente → `revision = {estado: revisado, texto}`; `rechazado` con todas sus decisiones sobre la huella actual (o la de su origen unido) → **no se publica**
# (historia #871, ADR 0153: queda solo en la colección revisable interna de `--revisables`; ni id, motivo, nota, revisora ni modalidad salen; los agregados de la colección y de la
# procedencia —`procedencia`, `atribucion`, `fuentes`, `imagenes_comparacion` y los bloques de método— cuentan también los retirados y no cambian; si se retiran todos, colección vacía
# sin entrada en el índice); `comprobado_en_campo` vigente → `campo = {valor, mes, texto}`. Un tramo con `revision` lleva el aviso de imágenes de revisado. `confianza`, `convergencia` e `indicio_fingerprint` no cambian. Sin una marca de
# revisión que dar no mira `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` (ni `FIELD_CHECK_TEXT_VALIDATION` sin marca de campo); con ella y sin la huella vigente sale con 1 sin
# escribir. Un fichero no válido falla el municipio; las aprobaciones caducadas y las revisiones o comprobaciones huérfanas no: el tramo sale sin marca y se imprime
# `<ine>: revisión no vigente: caducadas=C huérfanas=H; campo no vigente: caducadas=C2 huérfanas=H2; ejecuta revision-indicios y revision-campo` (salida 0). Resumen por
# municipio: `<ine>: revisión: revisados=N retirados_por_revision=M marcas_campo=F`. El `.procedencia.json` gana `revision_indicios` {metodo (`marca_revision_indicio@2`),
# criterio, textos (`null` sin ningún `revisado`), recuento {revisados, retirados_por_revision, sin_marca, comprobados_en_campo}}. Sin revisiones ni comprobaciones, el
# fichero y su `.procedencia.json` no cambian.
# Capa informativa (historia #825, ADR 0145): un tramo `revisado` cuya aprobación vigente lleva calificativos informativos de #820 (`desplazado_transitable`,
# `acceso_dificil_sin_ocupacion`, `desdibujado_sin_ocupacion`) gana la clave opcional `informativo = {textos: [...]}` con el texto aprobado de cada uno, en el orden
# de `INDICIO_QUALIFIERS`; nunca el identificador del calificativo ni `estrechamiento_requiere_deslinde`. Caducada, en disputa, sin resolver o rechazada: sin clave.
# Fuera de la huella `huella_indicio@1` y del paquete del backoffice (`REVIEW_OUTPUT_KEYS`); el kit, QField y el GPX la admiten y no la exportan. Con algún tramo
# informativo, el `.procedencia.json` gana `indicios_informativos` {metodo: `capa_informativa_indicio@1`, textos: {validado_por_fundador, url, huella}, recuento} (sin
# ids) y el resumen imprime `<ine>: N tramos informativos`; sin la huella vigente de `INDICIO_INFORMATIVE_TEXT_VALIDATION` el municipio falla con un mensaje fijo sin
# escribir. Sin tramos informativos no se mira la marca y nada cambia. El visor los pinta en la capa derivada `discrepancias_informativas` (apagada por defecto).
# Cruces con infraestructura en un fichero interno (historia #745, ADR 0131): después de publicar y solo si no falla ningún municipio, escribe por municipio publicado
# `--cruces` (por defecto data/derived/cruces_infraestructura/interno)`/<ine>.json` (`cruces_infraestructura@1`, INTERNO, nunca a site/): `metodo_retirada`,
# `huella_publicacion` (sha256 de la lista canónica `[tramo_id, huella_indicio@1]` de la colección escrita, calculada tras la marca de #735), `sin_proyeccion` y un
# elemento por cruce aplicado de #706 (también de un indicio retirado entero): `indicio` (id público), `via` (`vp-…` o null), `km` (m sobre el eje, 2 decimales; [] sin eje),
# `metros` y `punto` (EPSG:25830, 2 decimales; el medio del intervalo más largo). Ni record_id, ni `ti-…`, ni referencias catastrales, ni geometría de planeamiento. Sin cruces,
# `cruces: []` y lo publicado no cambia. Si la publicación se escribe y el fichero no, sale con 1 y un mensaje fijo sin rutas ni valores. Resumen: `<ine>: cruces con infraestructura:
# N en el fichero interno, K sin proyección`. Lo lee `InfrastructureCrossingSource` (#746); lo sube al repo privado `datos-privados subir-cruces` (#748) en la misma pasada de publicación.
# Trozos retirados en un fichero interno (historia #772, ADR 0136): en el mismo momento que los cruces, escribe por municipio publicado `--retirados` (por defecto
# data/derived/retirada/interno)`/<ine>.json` (`trozos_retirados@1`, INTERNO, nunca a site/): `metodo` (`retirada_trozos@2`), `huella_publicacion` (la misma de los cruces) y un registro por trozo con
# motivo de #416 (los cruces con infraestructura de #706 no entran): `via` (`vp-…` o null), `motivo`, `longitud_m`, `km` y `linea` (EPSG:25830, 0,01 m), ordenados por vía, km y línea. Sin record_id, ni `ti-…`.
# Un municipio sin trozos retirados escribe `trozos: []`. Si la publicación se escribe y el fichero no, sale con 1 y un mensaje fijo. Resumen: `<ine>: trozos retirados en el fichero interno: N`.
# Lo lee `publicar-franja` para recortar las piezas aprobadas.
# Contexto retirado de la ficha de la vía (historia #730): con trozos retirados por #416 sobre una vía pecuaria (`WithdrawalNotes.by_route`), la colección gana el miembro
# `contexto_retirado` = {formato `contexto_retirado@2`, encabezado, vias: [{via, textos: [{motivo, texto}]}]}: un texto por motivo en el orden fijo (parcelación catalogada, zona edificada,
# suelo urbano o urbanizable en una sola línea y, desde #751, `infraestructura` al final: vía con un cruce con suelo de infraestructuras que recorta algo, señal binaria, ADR 0132), vías por id, **sin km, metros, recuentos ni ids de indicio o tramo**; los indicios sin vía pecuaria no tienen ficha de vía y solo
# se cuentan. El visor lo cruza por `via` en la ficha de la vía. Los textos llevan marca por huella (`WITHDRAWN_CONTEXT_TEXT_VALIDATION`, leída del módulo en cada llamada):
# sin ella, o con otra huella, no sale el miembro, el comando no falla y el resumen dice `<ine>: contexto retirado: N vías con trozos retirados o recortados por infraestructura; textos sin la marca del
# fundador (huella <sha256>); no se publica`. El `.procedencia.json` gana `contexto_retirado` {formato, textos: {validado_por_fundador, url, huella} | null, vias: n}.
# El kit de campo, QField, `site/gpx.js`, `paquete-indicios` y el lector de lo publicado ignoran el miembro (es propiedad de la colección, no de un tramo).
# Unión por fuente de contraste (historia #759, ADR 0133): dos tramos `AUSENTE_EN_FUENTE` o `SOLAPE` con el mismo criterio, geometría, tramo y sujeto que solo difieren en la contraparte
# (`catastro_vt`, `ign_red_transporte`) salen como UNA feature con el id del primero en ese orden, los ids del otro en `ids_anteriores`, la evidencia de las dos fuentes, la confianza mayor y
# `union` {metodo, fuentes, origenes: [{tramo, indicio, huella_sha256}]} (fuera de `huella_indicio@1`; el kit, QField, el GPX y `paquete-indicios` lo admiten sin exportarlo; el índice lleva
# `origenes`). No se unen si difieren estado jurídico, cita del callejero, planeamiento, rótulo o filas de capa de la convergencia (sí las imágenes), ni los `DESPLAZAMIENTO`: se cuentan como
# no unidos. El texto de la ficha unida de `AUSENTE_EN_FUENTE` y de `SOLAPE` (plantilla propia desde #819) lleva marca (`UNION_TEXT_VALIDATION`): sin ella esos pares no se unen y sale `AVISO <texto fijo> (huella <sha256>)` en stderr
# Desde #819 la etiqueta de `SOLAPE` es «Cobertura parcial entre fuentes» (antes «Solape parcial») y la ficha dice que la otra fuente no muestra el trazado en el tramo marcado; el cambio no altera `huella_indicio@1` (no incluye etiqueta, plantilla ni rótulo) ni caduca decisiones importadas.
# (no es fallo). Resumen: `<ine>: tramos unidos: N (absorbidos M, no unidos K)`. El `.procedencia.json` gana `union_fuentes_contraste` {metodo, regla, textos | null, recuento} sin ids,
# solo si hubo pares. Un municipio sin pares no cambia ni un byte.
# Casi igualdad (historia #804, ADR 0140): dos de esos tramos de línea con la misma vía conocida y distinta contraparte, sin la misma geometría ni los mismos km, son candidatos si su
# solape mutuo a 10 m es >= 0,8 (EPSG:25830) y se unen si además su Hausdorff es <= 100 m y coinciden los campos de arriba; la feature unida toma geometría, km e id del primer origen y su
# `union.metodo` es `union_casi_igual@1`. Un grupo de candidatos (componente conexa) solo se une si todos sus pares cumplen y no repite contraparte; si no, se cuenta. Con algún candidato en
# el municipio, `union_fuentes_contraste` pasa a `union_contraste@2` con recuento {tramos_unidos, tramos_unidos_casi_iguales, tramos_absorbidos, pares_no_unidos,
# pares_casi_iguales_no_unidos} y el resumen a `<ine>: tramos unidos: N (casi iguales C, absorbidos M, no unidos K, casi iguales no unidos J)`. Sin candidatos, todo sigue como arriba.
# Resto de una unión casi igual (historia #930, ADR 0163): con tramos sobre eje, el trozo de km de un origen absorbido que sobresale de la feature unida y queda a más de 10 m de lo
# publicado sale como tramo propio si mide >= 50 m (ficha, confianza, convergencia y estado jurídico de su origen; imágenes, recorrido, callejero y planeamiento sobre su línea; id
# `tramo_resto@1`; bloque `resto_union` = {metodo, origen: {tramo, indicio, huella_sha256}}); si mide menos, se cuenta. Sin eje, un grupo cuyo origen absorbido deja >= 50 m fuera no se une.
# Con alguna unión casi igual en el municipio, `union_fuentes_contraste` pasa a `union_contraste@3` (recuento de @2 más restos_publicados y restos_no_publicados); con candidatos y
# ninguna unión sigue @2. El visor, el GPX, el kit y el paquete del backoffice admiten `resto_union` sin exportarlo (el índice lleva `origenes`).
# Colección revisable interna (historia #870, ADR 0153): con `--revisables DIR` (por defecto data/derived/discrepancias/revisables; interna, fuera de git, nunca bajo `site/`: bajo `site/` sale con 1 sin escribir nada) deja
# `<DIR>/<ine>.geojson` con el texto exacto que se publicaría ANTES de las marcas de revisión y de campo (las mismas features, sin `revision`, `campo` ni `informativo`, con el aviso de imágenes de siempre y las mismas barreras). Sin revisiones ni
# comprobaciones es igual byte a byte a `site/datos/discrepancias/<ine>.geojson`. Un municipio que no publica borra su fichero revisable. Se escribe después de publicar y de los cruces; si falla, `ERROR colección interna de indicios revisables: no se
# ha podido escribir; la publicación sí se ha escrito` y sale con 1 (sin rutas ni valores). Viaja al repo privado como miembro opcional `discrepancias/revisables/<ine>.geojson` de la entrada de publicación (`subir-entrada-publicacion`, ADR 0146).
# Recorrido (historia #880, ADR 0155 §3 y §4): lee también el manifiesto v3 de `imagenes-serie-indicios` (--serie, por defecto data/derived/comparacion_serie_indicios). La colección lleva `recorrido`
# (la tabla de vuelos de #879, con `texto_alternativo` «Ortofoto de {periodo} con el indicio marcado») y cada feature `recorrido` = 0 o 1 ventana {encuadre, vuelos}, alineada con `imagenes_comparacion.ventanas`
# y elegida con `indicio_window_choice`, la MISMA función que «antes y ahora» (la ventana del recorrido es la de «antes y ahora»; sin ventana, `[]`); en una feature unida (#759) sigue a las imágenes. Vale
# para indicios revisados y sin revisar. `imagenes_comparacion` (`ventana_antes_ahora v2`) no cambia salvo el aviso: sin revisar «Este indicio no ha sido revisado por una persona. Las imágenes muestran el
# terreno en cada vuelo disponible; no prueban por sí solas un corte del camino.»; revisado (#736) «Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas un corte del camino.»
# (aprobados el 2026-12-21, #861; `site/config.js` lleva los mismos). Sin v3, o uno de otro municipio, otra política, otros huecos o incoherente con el v2, falla el municipio entero, sin escribir, con motivo
# fijo que nombra `imagenes-serie-indicios`. La entrada de `republicar-decisiones` gana el miembro OBLIGATORIO `comparacion_serie_indicios/<ine>.json`; el `.procedencia.json` gana el bloque `recorrido`.
# PASO LOCAL DE REGENERACIÓN (lo lanza la sesión principal con el fundador; NO forma parte de la PR #880), en este orden: (1) lote real, ≈ 1.900 peticiones nuevas al IGN (≈ 35 min):
# `imagenes-serie --ambito` e `imagenes-serie-indicios --ambito` (un fallo de red falla el municipio: nunca cuenta como serie vacía); (2) `publicar-candidatos` y `publicar-discrepancias` de los municipios publicados
# (con los mismos `--municipio`/`--ambito` de siempre; escribe `site/datos`); (3) `trasladar-revisiones` de #847, cuando exista, para llevar las revisiones al nuevo criterio; (4) `publicar-discrepancias`
# otra vez si el traslado cambió revisiones; (5) `subir-entrada-publicacion` de cada municipio (la entrada ya incluye `comparacion_serie/` y `comparacion_serie_indicios/`); (6) medir con
# `du -b site/datos/discrepancias/*.geojson site/datos/candidatos/*.geojson` antes y después: `recorrido` debe añadir como mucho 150 kB entre candidatos e indicios y ningún fichero pasar de 3 MB, y
# pasar `scripts/comprobar_peso_sitio.py`. MEDIDA DE PESO PENDIENTE: se anota en la PR del paso local, con los números reales.
# Retirada por la red del IGN (historia #851, hija B de #844, ADR 0150, método `retirada_trozos@4` desde #1007, enmienda al ADR 0149: además de los residuos de 25 m, descarta toda parte de menos de 10 m, `recuento.partes_no_significativas`): lee también el fichero INTERNO de `red-ign-trozos` (--red-ign-trozos, por defecto data/derived/red_ign_trozos/interno) y el sha256 de
# la capa `<capas>/camino_asfaltado`; sin fichero, de otro método, de otro municipio o criterio, con trozos que no casan o con la capa cambiada, el municipio falla entero con un motivo fijo que manda a `red-ign-trozos`. En cada trozo
# que se publica, las rachas `glorieta` (5 m o más seguidos) y el trozo entero `cruce_corto` se suman a lo retirado. Sin eje parten el trozo (`line_between`, sin residuos de menos de 25 m); con eje solo se aplican si dejan un tramo vacío (un
# cruce parcial no cambia el tramo y cuenta en `cruces_red_ign_parciales`). Se descuentan antes los km de planeamiento solapados. El `.procedencia.json` gana el bloque `red_ign` y los recuentos `cruces_red_ign`, `metros_red_ign`,
# `cruces_red_ign_parciales` y `cruces_red_ign_sin_km`; el texto público de `infraestructura` y el `contexto_retirado` no cambian. El resumen añade `red IGN: N cruces, M m, P parciales, Q sin km`. El fichero interno de cruces pasa a
# `cruces_infraestructura@2` (cada cruce lleva `origen` e `ids_anteriores`; el fichero, `red_ign_parciales`): uno `@1` se rechaza («de otro formato») y se regenera con este comando. La entrada de `republicar-decisiones` gana el miembro
# OBLIGATORIO `red_ign_trozos/interno/<ine>.json`. El backoffice sigue sin pintar los cruces de la red del IGN hasta la hija C.
# Desde #905 (ADR 0160 §6) publica también los tramos de los ejes secundarios (ramales y partes separadas): una feature propia por tramo, con `tramo.eje = {n, tipo, sale_de, km_empalme_m}` (solo en ellos; los tramos del eje principal salen con los mismos bytes y la misma huella `indicio_fingerprint` que antes), su etiqueta de ramal o de parte y el aviso de km propio, id público con la clave `vp-…~n` y orden `(vía, eje, km)`; la unión de ADR 0140 no junta tramos de ejes distintos. Los textos nuevos llevan marca propia del fundador (`SECONDARY_STRETCH_TEXT_VALIDATION`): sin ella, un municipio con algún tramo de eje secundario falla con `tramos de indicio: el rótulo y el aviso de los tramos de ejes secundarios no tienen el visto bueno del fundador`. El `.procedencia.json` añade `tramos.tramos_ejes_secundarios` solo si hay alguno. Ya no imprime la línea de tramos sin publicar de #904.
uv run python -m parcel_intel.cli.main publicar-discrepancias --municipio 28043 [--municipio ...] [--entrada data/derived/discrepancias/publicable] [--interno data/derived/discrepancias/interno] [--tramos data/derived/tramos_indicio/interno] [--zona-edificada data/derived/zona_edificada/interno] [--planeamiento-trozos data/derived/planeamiento_trozos/interno] [--red-ign-trozos data/derived/red_ign_trozos/interno] [--comparacion data/derived/comparacion_indicios] [--serie data/derived/comparacion_serie_indicios] [--capas data/derived] [--curated-historico curated/historico] [--cache-historico data/raw/ign_planimetrias] [--curated-vias curated/vias_pecuarias] [--revisiones-indicios curated/indicios] [--revisoras curated/candidatos/revisoras.json] [--campo curated/campo] [--cruces data/derived/cruces_infraestructura/interno] [--retirados data/derived/retirada/interno] [--umbral-aparece 0.5] [--salida site/datos] [--revisables data/derived/discrepancias/revisables]
uv run python -m parcel_intel.cli.main publicar-discrepancias --ambito

# Kit de campo (historia #213): exporta lo ya publicado en site/datos/<capa>/<ine>.geojson (vias_pecuarias, camino_actual, discrepancias y, si existe,
# candidatos; con su .procedencia.json) a site/datos/kit/<ine>/tramos.gpx y tramos.kml (GPX 1.1 y KML 2.2, EPSG:4326) con su .procedencia.json y el índice
# site/datos/kit/indice.json. Solo lee lo publicado (nunca Catastro ni nada interno). El aviso de cada tramo y la fuente, licencia y atribución de cada capa
# van en la descripción y en los metadatos. Lista blanca de propiedades por capa. Sin red. Todo o nada: sale con 1 y no escribe si un elemento no lleva aviso,
# trae una propiedad fuera de la lista blanca o de titularidad/referencia catastral, no hay ninguna capa publicada o un fichero pasa de 3.000.000 bytes.
# El resumen dice qué capas incluyó y cuáles faltaban. Reproducible byte a byte (la fecha de generación es la del día).
uv run python -m parcel_intel.cli.main publicar-kit-campo --municipio 28043 [--municipio ...] [--entrada site/datos] [--salida site/datos]
uv run python -m parcel_intel.cli.main publicar-kit-campo --ambito

# Estrechamiento de vías pecuarias (historia #243): compara la anchura oficial de cada pieza (`2 · area_m2 / perímetro` del tramo de IDEM; `NM_LONG` es el perímetro, #535, método `estrechamiento_via_pecuaria@2`) con la anchura CATASTRAL
# de las parcelas de camino de Catastro (#37, clase VT) recortadas a la franja, y escribe el fichero INTERNO data/derived/estrechamiento/interno/<ine>.geojson
# (EPSG:25830; deriva de Catastro: NUNCA se publica; nada va a site/). Una feature por pieza: indicio, sin_indicio, sin_parcela_camino o sin_datos (con motivo). Sin
# referencias catastrales ni titularidad. Umbrales (razón 0,5, anchura mínima 3 m, pieza mínima 50 m) = valores iniciales NO validados. Anchura media por pieza: un
# estrechamiento local queda diluido. Un municipio sin vías sale «sin vías» y no es fallo; uno que falla no frena el lote y sale con 1. Sin --municipio ni --ambito sale con 1.
# --sin-red: solo la caché; una tesela que falta deja las piezas afectadas en sin_datos.
uv run python -m parcel_intel.cli.main estrechamiento-via-pecuaria --municipio 28043 [--municipio ...] [--sin-red] [--cache data/raw] [--salida data/derived/estrechamiento/interno]
uv run python -m parcel_intel.cli.main estrechamiento-via-pecuaria --ambito

# Ocupación de la franja de las vías pecuarias por recintos SIGPAC agrícolas (historia #241, ADR 0071): por pieza `via` de #36, fracción EXACTA (shapely tras
# `EnclosureCoverPort`) de su franja bajo recintos de uso agrícola de SIGPAC (#239, caché cruda; sin leer el GeoJSON derivado). Denominador = área de la pieza; lo
# solapado cuenta para el primer recinto por registro; las cuatro fracciones (agrícola, no agrícola, sin clasificar —vacío o `FF`, nunca agrícola—, sin recinto) suman 1.
# Umbrales (indicio 0,50; confianza media 0,65 y alta 0,80; pieza mínima 500 m², por debajo `no_evaluable`) = valores iniciales NO validados, a revisar con el fundador.
# Escribe el fichero INTERNO data/derived/ocupacion/interno/<ine>.geojson (EPSG:25830, `solo_uso_interno`: NUNCA se publica; nada va a site/): una feature por pieza
# con indicio (lista blanca, sin identificador de recinto ni titularidad) y en la colección umbrales, procedencias (SIGPAC con versión y sha256 del ZIP), resumen e
# histograma; también con cero indicios. Reproducible byte a byte. Sin vías: «sin vías», no escribe. Sin SIGPAC en caché (con --sin-red): «sin datos SIGPAC: <motivo>»,
# no escribe; sale con 1 solo si ese municipio se pidió con --municipio. Cualquier otro error: `FALLO <ine>: …`, el lote sigue y sale con 1. Sin --municipio ni --ambito sale con 1.
uv run python -m parcel_intel.cli.main ocupacion-franja --municipio 28043 [--municipio ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/ocupacion/interno]

# Parcela en la franja de las vías pecuarias (historia #443, ADR 0087): por pieza `via` de la capa de vías pecuarias, qué fracción de su franja (superficie de la
# IDEM, no deslinde) cae en parcelas de Catastro de camino (rústica >= 9000), que no son camino (rústica < 9000), «otra» (referencia no rústica) y sin parcela
# (suman 1; lo solapado, por prioridad camino > no camino > otra), y el **núcleo**: la región no camino (unida antes de erosionar) erosionada 3 m y recortada a la
# franja. Indicio si el núcleo >= 0,15 (confianza media 0,30, alta 0,50; pieza mínima 500 m², por debajo `no_evaluable` sin pedir teselas) = valores iniciales NO
# validados (se calibran en #444). Shapely tras `ParcelStripCoverPort`; las referencias no cruzan el port. Parcelas por las teselas de la rejilla de Catastro
# (misma caché data/raw/catastro) que tocan la pieza ampliada 3 m; una tesela que falla o falta (--sin-red) deja la pieza `sin_datos` (nunca «sin indicio»), con
# `AVISO <ine>: N piezas sin datos de Catastro` en stderr, sin salir con 1. Escribe el fichero INTERNO data/derived/parcela_franja/interno/<ine>.geojson (EPSG:25830,
# `solo_uso_interno`: NUNCA se publica; ni en site/, ni en publicar-capas, ni en el kit): una feature por pieza con cualquier resultado, solo la geometría de la
# pieza de la IDEM y la lista blanca (cuatro fracciones, núcleo, mayor mancha del núcleo en m², parcelas no camino; nunca referencias, números ni geometrías de
# Catastro); reproducible byte a byte. Sin vías: «sin vías pecuarias; no se escribe fichero», no es fallo. Un fallo: `FALLO <ine>: …`, el lote sigue y sale con 1.
# Sin --municipio ni --ambito sale con 1. La primera pasada real (con red) es local (Catastro rechaza a Actions).
uv run python -m parcel_intel.cli.main parcela-en-franja --municipio 28043 [--municipio ...] [--ambito] [--sin-red] [--cache data/raw] [--salida data/derived/parcela_franja/interno]

# Proyecto de campo para QField (historia #222): lee lo ya publicado (como publicar-kit-campo, mismas comprobaciones: aviso, lista blanca, sin
# titularidad ni referencia catastral) y escribe site/datos/kit/<ine>/qfield/paso_comun_<ine>.{gpkg,qgs,zip}, LEEME.txt y <zip>.procedencia.json:
# GeoPackage (sqlite3) con una tabla por capa publicada y la capa editable vacía `incidencias` (tipo, estado, fecha, nota corta, foto opcional),
# .qgs con los ValueMap y la advertencia aprobada (constante QFIELD_WARNING). Sin red, sin QGIS, sin QFieldCloud; reproducible byte a byte.
# NO toca kit/indice.json ni se enlaza en el sitio hasta anotar en REGISTRY.md que alguien lo abrió en QField (--incluir-en-indice lo añade entonces).
# Todo o nada: sale con 1 y no escribe si falla un municipio, no hay ninguna capa o un fichero pasa de 3.000.000 bytes.
uv run python -m parcel_intel.cli.main publicar-kit-campo-qfield --municipio 28043 [--municipio ...] [--entrada site/datos] [--salida site/datos] [--incluir-en-indice]
uv run python -m parcel_intel.cli.main publicar-kit-campo-qfield --ambito

# Candidatos a corte por municipio (historia #128, ADR 0039): lee data/derived/discrepancias/interno/<ine>.geojson (#94) y las parcelas de Catastro
# (#37, caché en data/raw/catastro) y escribe el fichero INTERNO data/derived/candidatos/interno/<ine>.geojson (EPSG:25830; deriva de Catastro: NUNCA se publica).
# Un municipio sin informe de discrepancias se registra como «sin capas» (no escribe, no es fallo); uno que falla no frena el lote y hace salir con 1.
# --sin-red: solo la caché; una tesela que falta deja la señal parcela_no_camino en sin_datos con su motivo. Sin --municipio ni --ambito sale con 1.
# Corroboración (historia #218, ADR 0062, método candidato_corte@2): lee también los polígonos de `catastro-poligonos` (misma caché y rejilla) y la señal
# `limite_poligono_catastral` (existencia_previa) sube la confianza, nunca crea un candidato; sin ellos sale `sin_datos` y los candidatos son los mismos.
# El candidate_id sigue en candidato_corte@1 (congelado); las huellas de revisión caducan: renovarlas con `revision-candidatos` y volver a `medir-candidatos`.
uv run python -m parcel_intel.cli.main candidatos-corte --municipio 28043 [--municipio ...] [--sin-red]
uv run python -m parcel_intel.cli.main candidatos-corte --ambito

# Prioridad de red de los candidatos a corte (historia #212, ADR 0065): orden INTERNO para revisar, no gravedad ni dictamen; no toca `confidence`,
# el fichero de candidatos ni la huella de revisión. Lee data/derived/candidatos/interno/<ine>.geojson (#128), vias_pecuarias y la red del IGN
# (camino_actual ∪ camino_asfaltado, ADR 0050) de --capas y el límite del IGN de la caché cruda, y escribe data/derived/prioridad_red/interno/<ine>.json
# (lleva candidate_id: NUNCA se publica; nada va a site/). Grafo de piezas de 5 m: se bloquea el tramo y, si la red se parte, `une_partes` (+2) y +1 por
# trozo aislado sin salida (`fondo_de_saco`; llegar al límite del término es salida); si no, `alternativa` o `sin_conexion` (0). Sin una capa o sin límite
# (también un límite que falta en la caché con --sin-red) el municipio sale «sin datos» con su motivo (nunca 0) y se escribe igual; una capa vacía sí vale.
# Sin fichero de candidatos: «sin candidatos», no escribe, no es fallo. Camino actual sin su fichero asfaltado (capa anterior a #183) o un fichero roto:
# `FALLO <ine>: …`, el lote sigue y sale con 1. Sin --municipio ni --ambito sale con 1. No imprime trail_id ni procedencias. Sin LLM; sin red con --sin-red.
# Método `prioridad_red@2` (historia #846, ADR 0147): las piezas salen del pseudo-eje con holgura de `trail_samples`; un informe `prioridad_red@1` ya no se lee
# (`informe de prioridad de otro método; regenera con `prioridad-red``), y un fichero de candidatos con otro `criterio_discrepancias` tampoco (`regenera con `candidatos-corte``).
uv run python -m parcel_intel.cli.main prioridad-red --municipio 28043 [--municipio ...] [--entrada data/derived/candidatos/interno] [--capas data/derived] [--salida data/derived/prioridad_red/interno] [--cache data/raw] [--sin-red]
uv run python -m parcel_intel.cli.main prioridad-red --ambito --sin-red

# Zona edificada por trozo de indicio (historia #414, ADR 0084): marca INTERNA `si`/`no`/`sin_datos` por trozo (`indicio_pieces` = líneas de `image_axis`)
# de cada indicio publicable del informe INTERNO de discrepancias (--entrada). `si` = un tramo CONTINUO de >= 100 m a <= 25 m de alguna construcción
# de Catastro (`bu:Building`, `bu:OtherConstruction` y las `bu:BuildingPart` con plantas sobre rasante —no las de solo sótano— de wfsBU.aspx, por las
# teselas de la rejilla de #37 que tocan algún trozo ampliado 25 m, misma caché data/raw/catastro; wfsBU no trae numberMatched/numberReturned: una
# respuesta válida sin ellos se da por completa, el límite es de área); umbrales = valores iniciales NO validados. Trozos encadenados (último punto = primero) y franjas (pseudo-eje de cada anillo)
# se miden como una racha seguida. Una tesela que falla o falta en la caché (--sin-red) o un límite del IGN que falta dejan `sin_datos` con su motivo
# (nunca `no`); se avisa en stderr y no hace salir con 1. Escribe data/derived/zona_edificada/interno/<ine>.json (deriva de Catastro: NUNCA se publica;
# sin geometría, referencias ni ids de construcción; reproducible byte a byte). No toca `discrepancias` ni sus ficheros. Orden: `discrepancias` → `zona-edificada`.
# Sin informe: «sin informe de discrepancias», no escribe, no es fallo; un informe publicable en --entrada o un fichero roto: `FALLO <ine>: …`, el lote
# sigue y sale con 1; sin indicios publicables: fichero con cero trozos. Sin --municipio ni --ambito sale con 1. La primera pasada real (con red) es local (Catastro rechaza a Actions).
uv run python -m parcel_intel.cli.main zona-edificada --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/discrepancias/interno] [--salida data/derived/zona_edificada/interno] [--cache data/raw] [--sin-red]

# Planeamiento por trozo de indicio (historia #415, ADR 0096): por trozo (`indicio_pieces`, ADR 0084 §2) de cada indicio publicable del informe INTERNO de
# discrepancias (--entrada), metros dentro de cada categoría de contexto de la capa derivada de planeamiento de #398 (--capa): parcelacion_catalogada,
# suelo_urbano, suelo_urbanizable_sectorizado («Programado», «Apto para urbanizar»), suelo_urbanizable_sin_precisar («Suelo Urbanizable» sin más, o general y
# detalle que discrepan), suelo_urbanizable_no_sectorizado («No Programado»), no_urbanizable y sin_clasificar (resto); suman la longitud (0,05 m) y llevan la
# predominante (empate por ese orden). Shapely tras `LineZoneCoverPort`; lo solapado cuenta para el polígono de MENOR ÁREA (empate: id), así la isla que la capa
# sin huecos cubre dos veces gana. Escribe el fichero INTERNO data/derived/planeamiento_trozos/interno/<ine>.json (lleva record_id: NUNCA se publica; sin geometría
# ni textos de clasificación o instrumento; con el sha256 y la procedencia de la capa; reproducible byte a byte). No toca `discrepancias`. Sin capa o con cero
# polígonos: trozos `sin_datos` con motivo, `AVISO <ine>: …` en stderr, no es fallo. Sin informe: «sin informe de discrepancias», no escribe. Una capa no válida
# (otro municipio, id repetido, hueco, clave fuera de la lista blanca, categoría que no casa con sus textos) o un texto de clasificación fuera de la tabla:
# `FALLO <ine>: …` (sin repetir el valor), el lote sigue y sale con 1. Sin --municipio ni --ambito sale con 1. Sin red ni LLM. Orden: `planeamiento-municipios`
# → `discrepancias` → `planeamiento-trozos`.
# Desde #706 (ADR 0130, método `planeamiento_trozo@2`) cada trozo calculado lleva `infraestructura`: [[desde_m, hasta_m], ...] a lo largo del trozo dentro de
# polígonos «Suelo No Urbanizable Protegido. Infraestructuras» (mismo reparto «menor área primero»; siguen contando como no_urbanizable); `reglas.infraestructura`
# lleva la lista cerrada y la nota INTERNA de revisión. El resumen añade `infraestructura: N trozos con cruce, M m`. Un fichero @1 se regenera con este comando.
uv run python -m parcel_intel.cli.main planeamiento-trozos --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/discrepancias/interno] [--capa data/derived/planeamiento] [--salida data/derived/planeamiento_trozos/interno]
# Una clasificación urbanizable fuera de la tabla no aborta el municipio (historia #997): el polígono es «no clasificable» (motivo fijo, sin el valor), nunca se asigna a una clase existente, sus metros quedan en `sin_clasificar` y stderr avisa con la cuenta (`AVISO <ine>: N polígonos no clasificables`). El fichero no cambia de forma.

# Isletas de glorieta y cruces cortos con la red asfaltada del IGN por trozo de indicio (historia #850, ADR 0150, método `red_ign_trozo@1`): para cada trozo de cada indicio
# publicable del informe INTERNO (--entrada) marca `glorieta` (intervalos a lo largo del trozo dentro de una isleta: cara cerrada de la red asfaltada de `--capa`, con los
# tramos `fictitious` incluidos, de radio equivalente <= 60 m y compacidad >= 0,6) y `cruce_corto` (trozo de 40 m o menos, todo a 10 m o menos de la red, cuerda a 45° o más del
# tramo más cercano a su punto medio). Escribe el fichero INTERNO data/derived/red_ign_trozos/interno/<ine>.json (lleva record_id: NUNCA se publica; con el sha256, la procedencia
# y la atribución de la capa, los umbrales «valores iniciales no validados» y un resumen sin ids: trozos, con glorieta, cruce_corto, sin_datos, isletas y reparto por radio 0-20,
# 20-40 y 40-60 m; reproducible byte a byte). Sin capa `camino_asfaltado`: todos los trozos `sin_datos` con motivo fijo y el fichero se escribe. Un informe de discrepancias
# publicable (redactado): `FALLO <ine>: …` (InternalReportRequiredError). Sin informe: «sin informe de discrepancias», no escribe. Sin red ni LLM; solo lee la caché derivada.
# Orden: `camino-actual-municipios`, `discrepancias` → `planeamiento-trozos` → `red-ign-trozos` → `publicar-discrepancias`.
uv run python -m parcel_intel.cli.main red-ign-trozos --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/discrepancias/interno] [--capa data/derived/camino_asfaltado] [--salida data/derived/red_ign_trozos/interno]

# Tramos de indicio sobre el eje de la vía (historia #458, ADR 0091): cada indicio publicable del informe INTERNO (--entrada) cuyo sujeto es una vía pecuaria
# se calcula como tramos continuos y ordenados sobre el eje de su vía (`vp-<CD_VP>`): `km_inicio` < `km_fin` (metros, EPSG:25830), id `ti-<16 hex>` y la tabla
# (`record_id`, k de `indicio_pieces`) → tramo (o sin tramo con motivo). Eje = camino del esqueleto de Voronoi podado del elemento COMPLETO de la IDEM (caché cruda de
# #36; `ShapelyStripSkeleton` tras `StripSkeletonPort`, poda y encadenado de partes en `domain/strip_axis.py`), km 0 al oeste; los km son de la vía, no del ámbito.
# Sin eje no se fuerza: el indicio conserva sus trozos con motivo (`sin_eje_via_no_pecuaria`, `sin_eje_anejo`, `sin_eje_tipo_desconocido`, `sin_eje_sin_geometria`,
# `sin_eje_no_ordenable` con detalle `ramificado`/`bucle`/`partes_no_encadenables`/`esqueleto_no_disponible`, `sin_tramos_sobre_eje`). Umbrales (fusión 25 m, `muy_corto`
# < 50 m, distancia al eje, salto, poda, hueco entre partes 250 m) = valores iniciales NO validados. Siempre sin red (no hay --sin-red). Escribe el fichero INTERNO
# data/derived/tramos_indicio/interno/<ine>.json (lleva record_id: NUNCA se publica; nada va a site/), con la geometría de cada tramo tomada del eje (IDEM), sin Catastro
# ni titularidad; reproducible byte a byte. Desde #729 (método `tramos_indicio@2`) cada trozo lleva `intervalos_km` ([inicio, fin] en m del eje, 0,01 m; `[]` con motivo); un fichero @1 se regenera con este comando. Desde #793 (método `tramos_indicio@3`, ADR 0091) cada tramo lleva `parte_en_municipio` (0–1, 3 decimales: longitud del tramo dentro del límite del IGN del municipio / longitud); un tramo con parte 0 no se escribe, sus trozos llevan `tramo_fuera_del_municipio` y un indicio sin tramos queda `sin_tramos_en_municipio`; un fichero @2 se regenera con este comando. Por municipio imprime indicios con y sin eje por motivo, tramos, `muy_corto`, trozos sin tramo, `fuera del municipio (indicios, trozos)` y el histograma de longitudes. Desde #843 (método `tramos_indicio@4`, ADR 0149) un grupo de km dentro del municipio que mide menos de 10 m (`longitud_descarte_m`, estricto, valor inicial no validado; tras fundir huecos de 25 m) no se escribe: sus km van a `tramos_descartados_km` del indicio (rastro interno, nunca se publica), sus trozos llevan `tramo_no_significativo` y un indicio sin otro tramo queda `sin_tramos_significativos` (si además algún grupo cae fuera, prevalece `sin_tramos_en_municipio`); `resumen` añade `tramos_descartados` y la línea por municipio `no significativos (indicios, tramos, trozos)`. Un fichero @3 se regenera con este comando. Desde #904 (ADR 0160, método del eje `eje_franja_voronoi@2`, plegado en `tramos_indicio@4`) una vía con ramales o con partes que no se encadenan ya no es `ramificado`/`partes_no_encadenables`: tiene un eje principal (el de siempre, número 0) y ejes secundarios numerados 1…n (`ramal`, con km 0 en su empalme, `sale_de` y `km_empalme_m`; `parte`, con km 0 al oeste). Cada entrada de `ejes` lleva `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]`, cada tramo su `eje` (0 en el principal) y `intervalos_km` y `tramos_descartados_km` son ternas `[eje, inicio, fin]`; cada pieza va al eje más cercano (zona de empalme del ADR 0160 §3) y todo se funde y se descarta dentro de cada eje; el id de un tramo de eje secundario usa la clave `vp-<CD_VP>~<n>` (en el principal, los ids de siempre). `resumen` añade `vias_con_ejes_secundarios`, `ejes_secundarios` y `tramos_en_ejes_secundarios`, y se imprime una tercera línea por municipio `ejes secundarios (#904): vias, ejes (ramal, parte), tramos, indicios (con tramos)`. Un fichero con `eje_franja_voronoi@1` se rechaza (`fichero de tramos de otro método`) y se regenera con este comando. Siguen sin eje `bucle`, `esqueleto_no_disponible` y `sin_geometria`.
# Sin informe: «sin informe de discrepancias», no escribe, no es fallo; sin indicios sobre vías no lee la caché de vías. Un informe publicable, un fichero roto, una caché de
# vías que falta o que no corresponde al informe (`vuelve a ejecutar vias-pecuarias-municipios y discrepancias`): `FALLO <ine>: …`, el lote sigue y sale con 1. Sin --municipio
# ni --ambito sale con 1. Orden: `vias-pecuarias-municipios` → `discrepancias` → `tramos-indicio`.
uv run python -m parcel_intel.cli.main tramos-indicio --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/discrepancias/interno] [--cache data/raw] [--salida data/derived/tramos_indicio/interno]

# Imágenes de comparación de los tramos de un municipio (historia #122, ADR 0042): descarga y comprueba las ortofotos en la caché cruda
# data/raw y escribe el manifiesto INTERNO data/derived/comparacion/<ine>.json (URL canónica, sha256, atribución, píxeles del trazo). Entrada:
# GeoJSON de tramos en EPSG:25830 con properties.id de 16 hexadecimales. Nada va a site/. Todo o nada: sale con 1 y no escribe si una franja
# falla, si hay más de 400 ventanas (antes de pedir nada) o si el manifiesto pasa de 3.000.000 bytes. --sin-red: solo desde la caché.
# Serie v2 (historia #208, ADR 0052): siete franjas; las de 1975 y 1991 se piden al WMS de la IDEM (vuelos de la Comunidad de Madrid), con la
# misma caché data/raw y la misma pausa que el IGN. Un manifiesto de la política v1 ya no se publica: volver a ejecutar este comando.
uv run python -m parcel_intel.cli.main imagenes-comparacion --municipio 28043 --tramos ruta/tramos.geojson [--sin-red] [--cache data/raw]
# El fichero interno de candidatos (#128) entra tal cual como --tramos (el id de la feature vale si falta properties.id; historia #168):
# así los tramos[].id del manifiesto son los candidate_id.
uv run python -m parcel_intel.cli.main imagenes-comparacion --municipio 28043 --tramos data/derived/candidatos/interno/28043.geojson

# Imágenes de comparación de los INDICIOS de discrepancia (historia #314, ADR 0055): lo mismo que `imagenes-comparacion`, pero con los indicios publicables del
# informe INTERNO (`data/derived/discrepancias/interno/<ine>.geojson`, con las zonas de Catastro; NUNCA se publica). Un tramo por indicio publicable
# (`is_publishable_indicio`), de id `record_id` y con el trazo `image_axis(zona)` (la multilínea tal cual o el pseudo-eje de una franja). Escribe el manifiesto
# INTERNO data/derived/comparacion_indicios/<ine>.json sin tocar el de los candidatos; nada va a site/. Misma caché (--cache), mismo enrutado IGN/IDEM y misma pausa.
# Un indicio demasiado largo queda como `tramo_demasiado_largo` (no es fallo); un municipio sin indicios publicables escribe un manifiesto con cero tramos. Por
# municipio, todo o nada: más de 400 ventanas, un informe publicable (redactado) en --entrada, una franja con fallo o --sin-red con un hueco en la caché no escriben
# nada de ese municipio; el fallo de uno no frena los demás y el comando sale con 1. Sin --municipio ni --ambito sale con 2. Una línea por municipio: `<ine>: N indicios -> <ruta>`.
uv run python -m parcel_intel.cli.main imagenes-comparacion-indicios --municipio 28043 [--municipio ...] [--entrada data/derived/discrepancias/interno] [--salida data/derived/comparacion_indicios] [--cache data/raw] [--sin-red]
uv run python -m parcel_intel.cli.main imagenes-comparacion-indicios --ambito

# Serie completa de vuelos de los tramos de un municipio (`imagenes-serie`, historia #860, ADR 0152; política `imagenes_comparacion` v3): pide CADA vuelo de
# `SERIES_CANDIDATES` (los 17 de `FLIGHTS`: AMS 1956-57, IDEM 1975 y 1991, OLISTAT, SIGPAC y PNOA 2006, 2009, 2011, 2012, 2014, 2015, 2017, 2018, 2020, 2021, 2023
# y 2024) en cada ventana, y escribe el manifiesto INTERNO data/derived/comparacion_serie/<ine>.json, aparte del v2 (que no cambia ni lo lee nadie más). Misma
# entrada que `imagenes-comparacion` (--tramos), mismas ventanas, ids y trazo. La serie se calcula en el lote: entra un vuelo con imagen en al menos una ventana del
# municipio; los demás van una sola vez a `serie.excluidos` (`sin_imagen_en_el_municipio` con `ventanas_probadas`, o `sin_ventanas`). En cada ventana, una entrada por
# vuelo de la serie: con imagen (sha256, bytes, procedencia) o `estado: "sin_cobertura"` con `imagen: null`. Todo o nada: un fallo de petición (red, ServiceException,
# hueco en la caché con --sin-red) nunca es blanco; sale `FALLO <id> vuelo <vuelo>: <tipo>`, no escribe y sale con 1. Antes de pedir nada sale con 1 con más de 400
# ventanas o con ventanas × 17 > 7.000 peticiones; también con un manifiesto de más de 3.000.000 bytes. Línea final: `<ine>: N tramos, V ventanas; serie de K vuelos;
# excluidos: … -> <ruta>`. Coste: ventanas × 17 peticiones por municipio, por el mismo CachedRawFetcher que `imagenes-comparacion` (misma caché data/raw, pausa de 1 s,
# User-Agent del proyecto y `Accept-Encoding: identity`): las ya cacheadas por v2 no se repiten. Estimación del ámbito (2026-12-21): 87 ventanas de candidatos y 102 de
# indicios, ≈ 3.230 peticiones, ≈ 1.900 nuevas (≈ 35 min); las blancas pesan 1,5 kB. Nada va a site/. Orden: `candidatos-corte` → `imagenes-serie`.
uv run python -m parcel_intel.cli.main imagenes-serie --municipio 28043 --tramos data/derived/candidatos/interno/28043.geojson [--salida data/derived/comparacion_serie] [--cache data/raw] [--sin-red]

# Serie completa de vuelos de los INDICIOS (`imagenes-serie-indicios`, historia #860, ADR 0152): los mismos tramos que `imagenes-comparacion-indicios` (id `record_id`,
# trazo `image_axis`, del informe INTERNO) con la serie de `imagenes-serie`. Escribe data/derived/comparacion_serie_indicios/<ine>.json. Por municipio todo o nada,
# el lote sigue con los demás y sale con 1 si alguno falla; sin --municipio ni --ambito sale con 2; un informe publicable (redactado) en --entrada falla. Mismo coste
# y misma caché que `imagenes-serie`. La serie de un municipio puede diferir de la de sus candidatos (salen de ventanas distintas). Orden: `discrepancias` →
# `imagenes-serie-indicios`. Es independiente del manifiesto v2.
uv run python -m parcel_intel.cli.main imagenes-serie-indicios --municipio 28043 [--municipio ...] [--entrada data/derived/discrepancias/interno] [--salida data/derived/comparacion_serie_indicios] [--cache data/raw] [--sin-red]
uv run python -m parcel_intel.cli.main imagenes-serie-indicios --ambito

# Fotogramas históricos de los candidatos aprobados (historia #626, hija A de #621, ADR 0120 «el ADR de #621»): uso INTERNO, solo en local. Por candidato APROBADO
# vigente (`reconcile(...).approved()` con la doble revisión; propuestos, en disputa, caducados y rechazados no se piden) y por vuelo (Interministerial A-0004 y Nacional A-0005 de
# la Fototeca Digital del CNIG), elige el fotograma cuya huella (`GetFeatureInfo` del WMS `https://wms-fototeca.idee.es/fototeca`, por lista blanca `cod_fotograma_a`, `fecha_fotograma`,
# `cod_vuelo`, `ruta_ftp` y `gml:boundedBy`) recortada un 12 % por lado contiene la ventana del tramo (caja + 200 m, cuadrada, lado de 512 a 1.536 m en múltiplos de 64, 0,5 m/px,
# EPSG:25830) con el centro más cercano (empate: `cod_fotograma_a` menor) y pide su recorte por `GetMap` con la capa `imagen<capa>` y el parámetro propio `IMAGEN=/var/www/apps/fototeca/data<ruta del
# ruta_ftp>` (host `ftpcdd.cnig.es`, prefijo del vuelo y nombre `<cod>.ecw` o `<cod>_cog.tif`; fuera de lista falla el municipio sin repetir el valor). Ningún fotograma entero se descarga.
# Recorte PNG cacheado inmutable en data/raw/fototeca_cnig/ (URL canónica, fecha, sha256; un cuerpo que no es PNG no entra, más de 25.000.000 bytes falla el municipio) y, derivados internos
# (fuera de git, nunca `site/` ni `curated/`; el comando se niega a escribir ahí): data/derived/fotogramas/<ine>/manifiesto.json (`fotogramas_candidatos@2`, por candidato y vuelo
# `con_recorte` con fotograma, fecha, procedencia —licencia «CC BY 4.0 scne.es»— y sha256, o `sin_fotograma` con motivo cerrado: `sin_huella_que_contenga_el_tramo`, `tramo_demasiado_largo`,
# `fuera_del_fotograma` —algún píxel transparente—, `servicio_no_sirve_el_fotograma` —el WMS responde con un `ServiceException` XML y 200—; ninguno es fallo; tope 3.000.000 bytes) y
# trabajo/<candidate_id>-<vuelo>.png. Sin referencias catastrales ni titularidad. Todo o nada por municipio (un fallo no escribe nada y el lote sigue; sale con 1); `--sin-red` con la caché
# completa da los mismos bytes y un hueco falla el municipio. Un municipio sin fichero de candidatos dice «sin candidatos». Con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) sale con 1
# sin leer nada. Sin --municipio ni --ambito sale con 1. El encaje por puntos de control es #627 y el dossier #628.
uv run python -m parcel_intel.cli.main fotogramas-candidatos preparar --municipio 28043 [--municipio ...] [--ambito] [--sin-red] [--cache data/raw] [--entrada data/derived/candidatos/interno] [--curated curated/candidatos] [--salida data/derived/fotogramas]
# Encaje de los fotogramas históricos por puntos de control sobre PNOA (historia #627, hija B de #621, ADR 0120): uso INTERNO, solo en local; no usa red. Por unidad (candidato aprobado vigente × vuelo con
# recorte en data/derived/fotogramas/<ine>/manifiesto.json, de `preparar`) lee la entrada humana `curated/fotogramas/<ine>/<candidate_id>/<vuelo>/` (solo lectura: ningún agente escribe ahí):
# `fotograma.json` (`fotograma_puntos@1`: municipio_ine, candidato, vuelo, fotograma, imagen_sha256, encajado_por, encajado_en con zona), `puntos_control.csv` (cabecera de ADR 0079:
# punto_id,col,row,x_25830,y_25830,fuente_coordenada,detalle,estado,motivo_descarte; píxeles del recorte de trabajo, coordenadas leídas sobre PNOA), `comprobacion.csv` (K01…, ≥ 3, obligatoria; a menos
# de 5 m de un punto de control no es independiente) y `aprobacion.json` opcional (`aprobacion_encaje_fotograma@1`: estado aprobado|rechazado, huella_sha256, revisado_por, revisado_en, nota que nunca sale).
# Una afín única píxel → EPSG:25830 con los retenidos (sin descarte automático) y veredicto con el perfil `fotograma_aproximada@1` (valores iniciales NO validados): ≥ 8 retenidos, ≥ 3 cuadrantes,
# reparto ≥ 0,20, ≤ 25 % descartados, RMSE LOO ≤ 10 m, residuo máximo ≤ 15 m, comprobación RMSE ≤ 10 m y máximo ≤ 15 m, sin reflejo; si no, negativo con todos sus motivos. La huella
# `huella_encaje_fotograma@1` (método, perfil, municipio, candidato y su `candidate_fingerprint`, vuelo, fotograma, imagen_sha256, ventana, puntos y comprobación; no quién, cuándo ni la nota) es la que
# se copia en `huella_sha256` al aprobar; con otra, la aprobación está `caducada`. Estados por unidad: `escrita` (aceptable y aprobada: escribe `<ine>/encajes/<candidate_id>-<vuelo>.encaje.json`
# —`encaje_fotograma@1`: afín, clase aproximada, perfil, RMSE, LOO, banda ± ceil(LOO) m, comprobación, huella, sha256 de la evidencia y `tramo_fuera_de_envolvente`— y `.evidencia.jpg`: el recorte en gris,
# el trazado llevado a píxeles por la inversa de la afín con una banda de ± LOO, lado máx. 1.600 px, JPEG sin EXIF), `rechazada` (veredicto negativo o aprobación rechazada), `pendiente` (aceptable sin
# aprobación), `pendiente_puntos` (unidad del manifiesto sin directorio curado; no es fallo), `caducada` y `fallo` (entrada no válida, fotograma o sha256 distintos del manifiesto, píxel fuera del recorte,
# comprobación no independiente, huérfana, tope roto: 200.000 B el encaje, 2.000.000 B la evidencia). Solo las `escrita` dejan ficheros. Imprime por unidad candidato, vuelo, fotograma, retenidos, cuadrantes,
# RMSE, LOO, comprobación, umbrales, veredicto y motivos, una línea por punto, la huella y la aprobación; y `resumen <ine>: escritas= rechazadas= pendientes= caducadas= fallos=`. Sale con 1 si hay caducadas
# o fallos (huérfanas incluidas), o un municipio falla (fichero de candidatos ilegible, sin manifiesto: ejecuta `preparar`). Con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) sale con 1 sin leer nada;
# `--derivado` se niega bajo `site/` o `curated/`. Reproducible byte a byte. Sin --municipio ni --ambito sale con 1. El dossier con estos fotogramas es #628.
uv run python -m parcel_intel.cli.main fotogramas-candidatos encaje --municipio 28043 [--municipio ...] [--ambito] [--curated-fotogramas curated/fotogramas] [--derivado data/derived/fotogramas] [--entrada data/derived/candidatos/interno] [--curated curated/candidatos]

# Revisión humana de los candidatos a corte (historia #168, ADR 0047): lista, por candidate_id, el estado (propuesto, aprobado, rechazado,
# caducado), la huella actual (la que se copia en candidate_sha256 al aprobar) y la disponibilidad de imágenes; luego las huérfanas y un resumen.
# Lee el fichero interno de candidatos, curated/candidatos/<ine>/revision.json (entrada humana en git, bajo la guardia de curated/**: se revisa
# editándolo en una PR; ningún agente marca aprobado ni rechazado) y el manifiesto de imagenes-comparacion. Sin red, sin base, no escribe nada.
# Sale con 1 si hay aprobaciones caducadas, revisiones huérfanas o un municipio falla (fichero de revisión o manifiesto no válidos, código no
# válido); un municipio sin fichero de candidatos sale «sin candidatos» y no es fallo. Sin --municipio ni --ambito sale con 1.
uv run python -m parcel_intel.cli.main revision-candidatos --municipio 28043 [--municipio ...] [--curated curated/candidatos] [--entrada data/derived/candidatos/interno] [--comparacion data/derived/comparacion] [--prioridad data/derived/prioridad_red/interno] [--barreras data/derived/barreras_osm/interno]
# Señal de barreras de OSM (historia #645, ADR 0121 §10): `--barreras` solo se lee si el interruptor `BARRIER_SIGNAL_ACTIVE` de `domain/barrier_signal.py` está encendido (apagado por defecto: no se lee nada de ese directorio y la salida es idéntica byte a byte, aunque falte o esté roto). Encendido, cada candidato añade una línea `  barreras_osm=<estado> confianza_revision=<x> barreras=<tipo>@<m>,…` (o `motivo=…` si es `sin_datos` o no hay fichero) y la cola se ordena con `review_queue_key(score, confianza_revision, candidate_id)`; sin lectura se usa `confidence`. Un fichero roto falla el municipio (exit 1). Estados, huellas y caducidad no cambian; `paquete-evidencia` y el backoffice no la leen nunca. Encenderlo es una línea en una PR del fundador, tras `medir-barreras-osm` con `mejora: true`.
# Orden por prioridad de red (historia #215, ADR 0065): lee data/derived/prioridad_red/interno/<ine>.json (`prioridad-red`, #212; --prioridad) y lista los candidatos por `score` desc, luego `confidence` desc y `candidate_id` asc; cada línea añade `prioridad=<score> resultado=… pesos=…` y debajo la descripción y la evidencia (sin trail_id, nodos ni procedencias). Sin prioridad calculable (sin fichero, informe o candidato `sin_datos`, candidato ausente) va al final como `prioridad=sin prioridad (motivo)`; un score 0 es prioridad calculada. Un fichero roto falla ese municipio (exit 1). Solo cambia el orden de impresión: estados, huellas, caducidad y `confidence` no cambian; nada se escribe ni se publica. El resumen añade `sin_prioridad=N`.
uv run python -m parcel_intel.cli.main revision-candidatos --ambito
# Calificativos del rechazo (historia #839, ADR 0156): `--calificativo desplazado_transitable|acceso_dificil_sin_ocupacion|desdibujado_sin_ocupacion` imprime solo, por municipio, `municipio <ine>: N con calificativo <id>` y debajo los `candidate_id` rechazados con ese calificativo en las revisiones que fijan el estado. Sin la opción, si algún candidato lleva calificativos, tras el resumen sale `calificativos <ine>: desplazado_transitable=N acceso_dificil_sin_ocupacion=N desdibujado_sin_ocupacion=N`; sin calificativos la salida no cambia. No escribe nada.
uv run python -m parcel_intel.cli.main revision-candidatos --municipio 28043 --calificativo desplazado_transitable
# Doble revisión (historia #237, ADR 0068): además de revision.json (que sigue valiendo como «revisión simple»), se leen curated/candidatos/<ine>/revisiones/<usuario>.json (una por revisora: solo aprobado/rechazado, reviewed_by = nombre del fichero) y curated/candidatos/revisoras.json (`{"revisoras": [...], "vigente_desde": "AAAA-MM-DD"}`; con dos o más, la doble es obligatoria; sin él, transición). Dos aprobaciones vigentes → aprobado; dos rechazos → rechazado; una y una → `en_disputa` (no publica, no caduca, no hace fallar el listado) hasta el desempate de `CANDIDATE_TIEBREAKERS`. Un fichero no válido falla el municipio sin repetir valores.
# Concordancia entre revisoras (historia #242): solo en el listado interno, nunca en el sitio ni en `publicar-*`. Tras cada candidato aprobado/rechazado añade `revision=simple|doble|desempate` (`revision=-` si `en_disputa`) y una línea `  <usuario> <aprobado|rechazado> <reviewed_at>` por revisión decisiva (sin notas); el resumen añade `en_disputa=N` (las disputas se informan y NO hacen salir con 1). Por municipio imprime `concordancia <ine>: pares=N coinciden=K acuerdo=<%>` (o `no calculable (sin pares)`) y, por pareja de revisoras (orden alfabético), `kappa <A>+<B>: pares=… kappa=<valor|no calculable (sin variación)> a_aprobado=… a_rechazado=… b_aprobado=… b_rechazado=…`. Un candidato aporta un par con dos revisiones decisivas de dos personas (las dos primeras de `used`; el desempate no cuenta; las caducadas sí; las huérfanas no). Con pocos pares el kappa es poco fiable: mira los recuentos.
# Código de inventario (historia #288, nota del ADR 0047): `revision-candidatos` también lee curated/candidatos/<ine>/inventario.json (código `COL-001` o
# `COL-001-<nombre>` por candidate_id, asignado a mano; prefijo por municipio en `MUNICIPALITY_PREFIXES`) e imprime por tramo aprobado su código o «sin código»
# y un resumen (asignados, sin_código, sobre_no_aprobados, huérfanos). Sale con 1 con códigos sobre tramos no aprobados, huérfanos o un fichero no válido; «sin código» no falla.

# Revisión humana de los indicios de franja (historia #534, ADR 0101): lista, por municipio y en orden (señal, pieza), el estado de cada pieza `via` con resultado
# `indicio` en una señal de franja (`estrechamiento_via_pecuaria` de #243 y `ocupacion_franja_sigpac` de #241; `parcela_en_franja` de #443, conectada en #446 con `--parcela-franja`, por defecto data/derived/parcela_franja/interno): estado, huella
# actual (la que se copia en `huella_sha256` al aprobar), confianza en palabras, fracción con 3 decimales y modalidad (`revision=simple|doble|desempate|-`); debajo, una línea
# por revisión decisiva (usuario, decisión, instante; nunca la nota); después las huérfanas y el resumen. Lee la capa de vías pecuarias (--capas), los ficheros internos
# de las señales (--estrechamiento, --ocupacion; SIGPAC es interno y esta salida es local) y las revisiones humanas de curated/franjas/<ine>/revisiones/<usuario>.json
# (entrada humana bajo la guardia de curated/**; ningún agente aprueba ni rechaza; formato cerrado {"municipio", "revisiones": [{senal, pieza, review aprobado|rechazado,
# reviewed_by = nombre del fichero, reviewed_at con zona, huella_sha256 (obligatoria al aprobar), review_note (obligatoria al rechazar)}]}, una entrada por (senal, pieza)).
# El régimen sale de curated/candidatos/revisoras.json (el de los candidatos) y la tabla de resolución es la misma (`domain/review_resolution.py`). La huella (`strip_fingerprint`)
# cubre señal, método, municipio, pieza, código, nombre, tipo, banda de confianza, fracción a 3 decimales y geometría a 0,01 m; no las procedencias. Un fichero de señal
# ausente sale «sin fichero de <señal>» (no es fallo); uno no válido, de otro municipio o método, o que no casa con la capa falla el municipio con «regenera con <comando>»
# (sin ids, nombres ni rutas). Sale con 1 si hay aprobaciones caducadas, huérfanas o un municipio falla; `en_disputa` no hace salir con 1. No escribe nada, sin red ni LLM.
# Sin --municipio ni --ambito sale con 1. No publica nada (es la hermana de #245).
uv run python -m parcel_intel.cli.main revision-franja --municipio 28043 [--municipio ...] [--ambito] [--curated curated/franjas] [--revisoras curated/candidatos/revisoras.json] [--capas data/derived] [--estrechamiento data/derived/estrechamiento/interno] [--ocupacion data/derived/ocupacion/interno]

# Revisión humana de los indicios publicados (historia #565, ADR de #513): lista, por municipio y en el ORDEN del fichero publicado `site/datos/discrepancias/<ine>.geojson` (`--publicado`;
# formato `indicios_por_tramo@1`, de #563), el estado de cada tramo (`propuesto`, `aprobado`, `rechazado`, `caducado`, `en_disputa`), `revision=simple|doble|desempate|-`, la huella actual
# (`indicio_fingerprint`, `huella_indicio@1`: la que se copia en `huella_sha256` al aprobar) y el rótulo del tramo (o `sin eje: <motivo>`); debajo, una línea por revisión (alias, decisión,
# instante; nunca la nota); después las huérfanas y el resumen. Lee las revisiones humanas de curated/indicios/<ine>/revisiones/<alias>.json (entrada humana bajo la guardia de curated/**;
# ningún agente aprueba ni rechaza; formato cerrado {"municipio", "revisiones": [{tramo, indicio, review aprobado|rechazado, reviewed_by = nombre del fichero, reviewed_at con zona,
# huella_sha256 (obligatoria al aprobar), review_note (obligatoria al rechazar)}]}, una entrada por `tramo`; un fichero por revisora, sin distinguir mayúsculas) y el régimen de
# curated/candidatos/revisoras.json (lo ÚNICO que lee de candidatos; la tabla de resolución es `resolve_reviews`, la misma que candidatos y franjas). Una aprobación con otra huella sale
# `caducado` y el comando sale con 1; una revisión de un `tramo` que ya no está es huérfana (sale con 1) con motivo cerrado: `id_anterior` (su `tramo` figura en `ids_anteriores` de un tramo
# actual, que se nombra), `tramo_sustituido` (su `indicio` sigue publicado: lista los tramos actuales) o `indicio_retirado`; nunca se traslada a otro tramo. `en_disputa` no hace salir con 1.
# Un `indicio` que no es el del tramo publicado falla el municipio. Sin fichero publicado: «sin indicios publicados» (no es fallo; con revisiones, todas huérfanas); en formato anterior:
# `FALLO <ine>: …; vuelve a publicar con publicar-discrepancias`. Un fichero no válido falla el municipio sin repetir valores. Sin --municipio ni --ambito sale con 1. No escribe nada, sin red ni LLM.
# Tramo unido (#759, ADR 0133): un rechazo sobre un tramo de `union.origenes` con su huella de origen cuenta para el tramo unido (`heredada de <tramo>`); una aprobación de otro origen sale
# huérfana `id_anterior`, el tramo resuelve con la tabla común, se avisa del conflicto y sale con 1.
# Calificativo (historia #760, ADR 0134 §7): el resumen añade `  estrechamiento de la franja: <n>` y, desde #820, `  trazado desplazado, transitable: <n>` , `  acceso difícil, sin ocupación: <n>` y `  camino desdibujado, sin ocupación: <n>` (tramos aprobados con ese calificativo en una aprobación vigente que fija el estado; una caducada no cuenta). Con `--calificativo <valor>` (`estrechamiento_requiere_deslinde`, `desplazado_transitable` o `acceso_dificil_sin_ocupacion` o `desdibujado_sin_ocupacion`) imprime solo `<ine>: estrechamiento de la franja: <n>` y una línea por tramo (`  <id> via=<vía> km=<ini>–<fin> <rótulo>`), sin notas. Los tres informativos (#820) son de prioridad baja: sus tramos salen al final del listado, sin cambiar el orden relativo del resto. Es interno: `publicar-discrepancias` no lo publica.
# `--revisables DIR` (historia #870, ADR 0153; lo comparten `revision-indicios`, `revision-campo`, `importar-decisiones-indicios`, `importar-campo`, `paquete-indicios` y la preparación del despliegue del backoffice): lee lo publicado MÁS las features de
# `<DIR>/<ine>.geojson` (colección revisable que deja `publicar-discrepancias`) que no están publicadas, al final y como retiradas por revisión (hija B de #868). Lo verifica con `huella_indicio@1` y con `revision_indicios.recuento.retirados_por_revision`
# del `.procedencia.json` publicado (ausente = 0): cada feature publicada debe estar en la revisable con la misma huella y las de más deben ser exactamente ese recuento; si no, FALLO `indicios revisables de otra publicación; vuelve a publicar con
# publicar-discrepancias y sube la entrada de publicación`; con recuento > 0 y sin fichero, `faltan los indicios revisables; sube la entrada de publicación` (sin ids ni valores). Sin fichero revisable y con recuento 0 lee solo lo publicado, como
# antes. La casación del fichero de cruces de `paquete-indicios` solo cuenta las features publicadas. En el repo privado, `exportar-decisiones` y `desplegar-backoffice` copian el miembro de la entrada de publicación a ese directorio antes de importar o preparar.
# Huérfanas listadas (historia #935, enmienda del ADR 0148): una revisión huérfana cuyo `tramo` figura como `origen` en el `sin_traslado` de un traslado de `curated/indicios/<ine>/traslados/` no hace salir con 1; sale en una línea aparte `<ine>: revisiones huérfanas listadas en sin_traslado, sin publicar (<motivo> <n>, …)` (recuento por motivo, sin ids ni revisoras) y el `resumen` separa `huerfanas` (bloqueantes, con su línea `huérfana …`) de `listadas`. Una huérfana que ningún `sin_traslado` lista, o una aprobación caducada, siguen haciendo salir con 1. Igual en `revision-candidatos` (traslados de candidatos; `resumen` con `huérfanas=` y `listadas=`) y en `revision-campo` (`sin_traslado` de su colección; línea `comprobaciones huérfanas listadas …`, `resumen` con `huerfanos=` y `listados=`). `importar-decisiones-indicios` no cambia.
uv run python -m parcel_intel.cli.main revision-indicios --municipio 28043 [--municipio ...] [--ambito] [--curated curated/indicios] [--revisoras curated/candidatos/revisoras.json] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables]
# Huérfanas listadas por cadena (#1090): una revisión sobre un id trasladado A→B (en cualquier fichero) cuyo eslabón B, o uno posterior, está en un `sin_traslado` cuenta como listada, no bloqueante.

# Traslado de revisiones tras un cambio de criterio (historia #847, ADR 0148; SOLO LOCAL, lo lanza el fundador en la pasada de un criterio nuevo). Las revisiones y comprobaciones de
# campo VIGENTES (rechazo siempre; aprobación o comprobación con la huella del elemento viejo) de un tramo o candidato cuyo id ya no existe pasan al ÚNICO elemento nuevo equivalente:
# indicios, tramo con el indicio viejo en `ids_anteriores` (o el mismo indicio), mismo tipo, misma vía (o los dos sin eje) y solape de km >= 0,5 sobre la mayor longitud; candidatos, mismo
# trazado y fuente y solape mutuo >= 0,5 a 2 m. Solo 1->1. Los demás van a `sin_traslado` con motivo cerrado (`ambiguo_varios_destinos`, `ambiguo_varios_origenes`, `sin_pareja`,
# `solape_insuficiente`, `tipo_distinto`, `via_distinta`, `no_vigente` y, desde #843 (ADR 0149), `tramo_no_significativo`: un tramo viejo de menos de 10 m que quedaría
# `sin_pareja` o `solape_insuficiente`; y, desde #845 (ADR 0151), `cubierto_por_red_ign`: un indicio sin pareja cuyo id está en `ids_anteriores_cubiertos_por_red_ign` del informe interno
# nuevo (--discrepancias, por defecto data/derived/discrepancias/interno; sin informe del municipio, FALLO con mensaje fijo); `tramo_no_significativo` gana) y, desde #852 (ADR 0150 §6), `retirado_por_cruce`: un tramo que quedaría `sin_pareja` o `solape_insuficiente` y que un cruce con infraestructura (de cualquier origen) retiró: con eje, si al menos la mitad de sus km cae en los km de cruces de su vía de un indicio nuevo que lo lleva en `ids_anteriores` (o es el mismo); sin eje, si ese indicio tiene algún cruce y no se publica (`--cruces`, por defecto data/derived/cruces_infraestructura/interno; sin el fichero del municipio sale `AVISO <ine>: …` por stderr y el motivo es el de antes; va después de `tramo_no_significativo` y antes de `cubierto_por_red_ign`) y siguen huérfanos.
# El lado anterior de los indicios es lo publicado MÁS la colección revisable (#870): así viajan
# también los rechazos de los tramos retirados. Escribe SOLO `curated/<indicios|candidatos>/<ine>/traslados/<AAAA-MM-DD>-<criterio_destino>.json` (`traslado_revision@1`: método,
# criterios, umbral, procedencia con el commit de --anterior-indicios y la ruta relativa de --anterior-candidatos, traslados con huellas de origen y destino y solape, y `sin_traslado`);
# nunca edita uno existente (FALLO) ni toca `revisiones/`. Lo leen los lectores de revisiones de indicios y candidatos y de `curated/campo` (que mira `../indicios` y `../candidatos`): la
# revisión original, entera, se resuelve sobre el destino. `publicar-discrepancias` y `publicar-candidatos` fallan el municipio con un mensaje fijo si un traslado tiene origen sin
# revisión ni comprobación, destino no publicado (salvo cadena), indicio de destino distinto o destino repetido. Salida: `<ine> <colección>: N trasladados, M sin traslado (<motivo> n, …)`
# y, salvo --sin-lista, `  sin traslado <id>: <motivo>[ -> <ids>]`; `<ine>: nada que trasladar`; `FALLO <ine>: <motivo>` (sale con 1). Pasada (orden obligatorio): 1) exportar e importar
# las decisiones pendientes del backoffice (fusiona el fundador); 2) copiar data/derived/candidatos/interno/ aparte; 3) regenerar con el criterio nuevo; 4) `publicar-discrepancias
# --salida <tmp> --revisables <tmp>/revisables`; 5) `trasladar-revisiones`; 6) `publicar-discrepancias` y `publicar-candidatos` sobre site/datos; 7) subir la entrada de publicación.
# `curated/…/traslados/` y `site/datos/` van en una PR que fusiona el fundador. Ningún workflow lo ejecuta.
# Desde #905 (ADR 0160 §7) la clave de vía de un indicio incluye el eje (`vp-…` o `vp-…~n`): un tramo de ramal y uno del principal en los mismos km no heredan uno del otro (`via_distinta`). Una revisión del indicio viejo sin eje
# (una unidad) se empareja con los tramos nuevos de la misma vía con solape 1 y se aplica la regla 1→1: con un único tramo se traslada; con varios, `ambiguo_varios_destinos` (se lista para el fundador).
uv run python -m parcel_intel.cli.main trasladar-revisiones --municipio 28043 [--municipio ...] [--ambito] --nuevo-indicios <tmp> --nuevo-revisables <tmp>/revisables [--anterior-indicios site/datos] [--anterior-revisables data/derived/discrepancias/revisables] [--anterior-candidatos <copia>] [--nuevo-candidatos data/derived/candidatos/interno] [--curated curated] [--fecha AAAA-MM-DD] [--commit-anterior <hash>] [--discrepancias data/derived/discrepancias/interno] [--cruces data/derived/cruces_infraestructura/interno] [--sin-lista]
# `--anterior-candidatos` admite ficheros de otro criterio de discrepancia (el anterior, p. ej. @3); `--nuevo-candidatos` exige el actual.
# Candidatos con el mismo id y otra huella (p. ej. @3→@4: cambia `longitud_base_m`) se trasladan como 1→1 con origen = destino si siguen pasando la prueba de correspondencia; con la misma huella no se traslada nada (enmienda del ADR 0148, 2026-12-23).

# Historia #1043 (hija A de #1037, ADR 0175): traslado de las decisiones de una TANDA EN REVISIÓN al regenerarla con un criterio nuevo (p. ej. `discrepancia_trazados@5`). Interno y local; sin red ni LLM; no lee decisiones (están
# en R2) ni `curated/`. Clase `REVIEW_DEPLOYMENT_COMMANDS`: `--tanda` solo admite una tanda en `revision` (otra sale con 2 y `REVIEW_SCOPE_REFUSED`). Por municipio compara los paquetes de indicios DESPLEGADOS (`--anterior`, por
# defecto `data/derived/backoffice/paquetes_indicios_revision`, lo que deja la sincronización de datos privados) con los NUEVOS (`--paquetes`, por defecto `data/derived/revision/paquetes_indicios`, lo que deja `revision-tanda`), con la
# regla de `trasladar-revisiones` (`match_elements`, ADR 0148 §1 y §4) y escribe `<--paquetes>/<ine>/traslados_tanda.json` (`traslados_tanda@1`: tanda, criterios, método, umbral, `pares` {destino, origenes[1], solape} y
# `sin_traslado` {tramo_id, motivo}; sin personas, decisiones ni texto libre; lista blanca, tope de 2.000.000 bytes y coherencia con `indice.json` comprobadas ANTES de escribir). Como no conoce las decisiones, todo tramo anterior cuyo
# (id, huella) cambia cuenta como revisado: un n→1 sale siempre `ambiguo_varios_origenes` aunque en R2 solo uno tenga decisión. Mismo id con otra huella es un par con origen = destino. Los motivos son los de ADR 0148 sin
# `no_vigente`; `retirado_por_cruce` sale con `--cruces` (por defecto `data/derived/revision/cruces`, la salida de `revision-tanda`; sin fichero del municipio, un AVISO) y `cubierto_por_red_ign` con `--discrepancias` (opcional; con él,
# un municipio sin informe falla). `--municipio` (repetible; sin él, los de la tanda): uno de fuera de la tanda sale con 2 sin leer nada. `--ensayo` no escribe nada y da solo los recuentos. Guardas: `--anterior` y `--paquetes` iguales,
# o cualquiera bajo `site/`, `curated/` o `infra/`, salen con 1 sin escribir. Por municipio: `sin_anterior` (sin paquetes desplegados; nada que hacer), FALLO si no hay paquetes nuevos o si el desplegado lleva un `traslados_tanda.json` que no pasa la barrera contra su índice. Con mapa desplegado (#1046) lo COMPONE: `origenes` = [B, A, …] (hasta 8; más hace fallar el municipio), los pares de tramos sin cambios y los `sin_traslado` anteriores se conservan, y un B sin pareja lleva a `sin_traslado` a sus orígenes anteriores; sin cambios escribe igualmente el mapa conservado. Salida: `<ine>: N pares, M sin traslado (<motivo> n, …)` y `-> <ine>/traslados_tanda.json` o `[ensayo: nada escrito]`; sin ids. 0 bien, 1 algún fallo o uso, 2 tanda o municipio fuera de ámbito.
# `subir-paquetes-revision --anterior` (#1046): si los paquetes desplegados llevan `traslados_tanda.json` y los nuevos no, ese municipio falla sin subir nada («pasa trasladar-tanda»); sin directorio desplegado local avisa y sigue. Orden en docs/runbook-backoffice.md, «Tanda en revisión».
uv run python -m parcel_intel.cli.main trasladar-tanda --tanda <id> [--municipio <INE> ...] [--anterior data/derived/backoffice/paquetes_indicios_revision] [--paquetes data/derived/revision/paquetes_indicios] [--cruces data/derived/revision/cruces] [--discrepancias <dir>] [--ensayo]

# `cerrar-tanda` (historia #1081, hija 4 de #1077, ADR 0179 §5; cuarta clase `REVIEW_CLOSURE_COMMANDS`): lleva a `curated/` lo decidido en una tanda en `revision`. Sin `--municipio`: la unidad es la tanda (los municipios son los de `batch_codes`). Una tanda que no está en `revision` sale con 2 sin leer nada. Lee, por municipio, los paquetes DESPLEGADOS (`--paquetes`: `<ine>/indice.json` y `traslados_tanda.json`, el índice da la huella vigente), los índices de despliegues anteriores (`--anteriores`: `<ine>/<entrada>/indice.json`, los que baja `datos-privados sincronizar --fuente … --sustituidas`, solo para el `indicio` de los ids de origen) y las exportaciones de `--exportaciones`: `exportacion_indicios_<ine>.json` y `exportacion_campo_<ine>.json`, pedidas con `?raices_tanda=1` (#1078; las raíces de campo no traen `indicio`). Con la cola abierta en algún municipio (`dudoso`, `una_sola_decision`, `disputa_sin_desempate` o `inconsistente` en `resumen.no_exportados`; con el régimen `transicion` una decisión basta) no escribe nada en ninguno y sale con 1 con los recuentos por municipio y motivo (`COLA ABIERTA <ine>: …`), sin ids. Con la cola cerrada clasifica cada decisión (directa, raíz u otra), construye los pasos `traslado_revision@1` del mapa desde el origen más profundo con raíz, comprueba la modalidad por destino (`check_export_mode` con las raíces como `carried`), `transfer_problem` con el índice desplegado como `present` y `reconcile_indicios`/`reconcile_field_checks` sobre sus tramos (una aprobación caducada falla), y solo entonces escribe, por municipio, `<curated>/indicios/<ine>/traslados/<AAAA-MM-DD>-<criterio_destino>.json`, `<curated>/indicios/<ine>/revisiones/<alias>.json` y `<curated>/campo/<ine>/<alias>.json` (la fecha es la del reloj). Todo o nada por tanda; un fichero de traslado que ya existe con otro contenido hace fallar la tanda y nunca se edita. Idempotente: con los mismos pasos ya en `curated/`, una segunda pasada no escribe nada. `--ensayo` no escribe y da por municipio directas, raíces, pasos, `sin_traslado` del mapa por motivo, `fuera_del_indice` y `huella_caducada`. Guarda de los importadores (ADR 0127): en un workflow (`CI` o `GITHUB_ACTIONS`) solo con `GITHUB_REPOSITORY` exactamente `murcialito/paso-comun-datos`. Salidas: 0 bien o ensayo, 1 fallo, cola abierta o guarda, 2 tanda que no está en `revision`. Orden en docs/runbook-backoffice.md, «Cerrar una tanda en revisión». Desde #1082 lo lanza también el workflow `exportar-decisiones` del privado con la entrada `cerrar_tanda=<id>` (plantilla en `docs/plantillas/paso-comun-datos/`; `comprobar-rutas-decisiones.sh --cierre <ine>…` admite además los traslados nuevos de esos municipios).
uv run python -m parcel_intel.cli.main cerrar-tanda --tanda <id> --exportaciones <dir> [--paquetes data/derived/backoffice/paquetes_indicios_revision] [--anteriores data/derived/backoffice/paquetes_indicios_revision_sustituidas] [--curated curated] [--revisoras curated/candidatos/revisoras.json] [--ensayo]

# Comprobaciones de campo de indicios y candidatos (historia #655, ADR 0123): dato APARTE de la revisión (`comprobado_en_campo` | `no_comprobable`; sin registro = «sin comprobar»); no cambia
# `confianza`, el estado de revisión, su huella ni `revisiones/<alias>.json`. Lee curated/campo/<ine>/<alias>.json (formato `campo@1`, entrada humana bajo la guardia de curated/**: la escribe
# `importar-campo` (#658) en una PR del fundador; ningún agente escribe registros reales; un fichero por revisora; solo resultado, MES `AAAA-MM`, huella, alias = nombre del fichero,
# `registrado_en` con zona y `registro_id`: nunca notas, fotos ni el día) y cruza cada comprobación con la huella actual del elemento: tramo publicado (`--publicado`, discrepancias/<ine>.geojson,
# `indicio_fingerprint`; solo se lee si hay comprobaciones de indicios) o candidato (`--entrada-candidatos`, `candidate_fingerprint`; solo si las hay de candidatos). Salida por municipio: los
# elementos con comprobaciones (indicios en el orden publicado, luego candidatos por `candidate_id`) como `<coleccion> <id> huella=<actual> marca=<texto|-|textos sin aprobar>` y debajo
# `  <alias> <resultado> <mes> vigente|caducado`; después `huérfana <coleccion> <id> <alias>: <motivo>[ -> <ids>]` y `resumen <ine>: comprobados=N no_comprobables=M caducados=C huerfanos=H
# marcas=K` (N y M cuentan comprobaciones vigentes; K, elementos con marca). La marca es la de `public_field_mark`: «Comprobado sobre el terreno, <mes> de <año>» con el ÚLTIMO mes de las
# comprobaciones vigentes `comprobado_en_campo`; `textos sin aprobar` mientras `FIELD_CHECK_TEXT_VALIDATION` (`domain/field_check_texts.py`, la da el fundador) sea `None`. Una comprobación con
# otra huella sale `caducado`; una de un elemento que ya no está es huérfana con motivo cerrado (indicios: `id_anterior`, `tramo_sustituido`, `indicio_retirado`, como `revision-indicios`;
# candidatos: `candidato_retirado`, `sin_fichero_de_candidatos`); nunca se borran ni se trasladan, y el comando sale con 1 (también con un municipio en fallo). Un fichero no válido falla el
# municipio entero (`FALLO <ine>: …`, sin repetir valores ni nombrar claves desconocidas): clave de más, valor fuera de lista, mes sin forma, instante sin zona, alias distinto del fichero,
# entrada repetida, o una forma de referencia catastral, localizador, DNI/NIE/NIF, correo o sociedad en cualquier cadena. Se listan igual los elementos rechazados, en disputa o sin revisión
# (qué se publica es #515). Sin --municipio ni --ambito sale con 1; un municipio que falla no frena el lote. No escribe nada, sin red, LLM ni reloj; determinista.
uv run python -m parcel_intel.cli.main revision-campo --municipio 28043 [--municipio ...] [--ambito] [--curated curated/campo] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--entrada-candidatos data/derived/candidatos/interno | --paquetes-candidatos data/derived/backoffice/paquetes]  # los dos a la vez: sale con 1 sin leer

# Casos de campo para medir la PRECISIÓN (historia #547, ADR 0125): deriva curated/validacion/campo/<ine>.json (formato `casos_campo@1`, derivado versionado bajo la guardia de curated/**:
# lo genera el fundador en su equipo y llega en su PR; se niega con CI o GITHUB_ACTIONS definidas) de las comprobaciones (--campo), las revisiones de indicios (--revisiones-indicios, con
# --revisoras) y de candidatos (--revisiones-candidatos), lo publicado (--publicado) y el informe interno de candidatos (--entrada-candidatos). Son CIRCULARES (salen de tramos que señaló el
# propio sistema): miden la precisión, no la cobertura, y NO se mezclan con docs/validacion/casos.json (congelado, no se lee). Caso = estado efectivo `approved` (`positivo`) o `rejected`
# (`negativo`) de `resolve_reviews` con alguna comprobación vigente `comprobado_en_campo` (manda sobre `no_comprobable`); lleva solo colección, id, `etiqueta`, `resultado`, `mes` (el último
# vigente comprobado), `rol` (`revisora` | `desempate`, nunca alias), `huella_sha256` y la geometría `MultiLineString` en EPSG:25830 a 0,1 m (indicio: la feature publicada; candidato: su
# tramo solo si el trazado A es redistribuible y el municipio publica candidatos). Lo demás sale fuera con UN motivo, por prioridad: en_disputa, revision_caducada,
# pendiente_segunda_revision, sin_revision, sin_geometria_lineal, geometria_no_publicable, no_comprobable, sin_campo, sin_comprobar; y por comprobación campo_caducado y campo_huerfano. Al fichero
# solo van los recuentos; los ids de los excluidos solo en consola. Salida: la cabecera de circularidad; por municipio `<ine>: escrito|retirado|sin_comprobaciones|coincide|difiere`, por colección
# `positivos=N negativos=M` y una línea por motivo; `  <etiqueta> <coleccion> <id> <mes> <rol>` y, en los positivos, la frase aprobada (`FIELD_CASE_TEXT_VALIDATION`; sin marca no sale);
# `  fuera <coleccion> <id>: <motivo>`. Sin comprobaciones en un municipio no lee nada más y no hay fichero (borra el que hubiera). --comprobar no escribe y sale con 1 si un fichero difiere byte
# a byte (o existe sin comprobaciones). Se niega si --salida es o está dentro de --campo, --revisiones-indicios o --revisiones-candidatos. Sin red, LLM ni reloj; byte a byte reproducible.
uv run python -m parcel_intel.cli.main casos-campo --municipio 28043 [--municipio ...] [--ambito] [--comprobar] [--salida curated/validacion/campo] [--campo curated/campo] [--revisiones-indicios curated/indicios] [--revisiones-candidatos curated/candidatos] [--revisoras curated/candidatos/revisoras.json] [--publicado site/datos] [--entrada-candidatos data/derived/candidatos/interno | --paquetes-candidatos data/derived/backoffice/paquetes]  # los dos a la vez: sale con 1 sin leer

# Publicar los indicios de franja aprobados (historia #538, ADR 0104): capa `franjas` en site/datos/franjas/<ine>.geojson (EPSG:4326) con su .procedencia.json
# y el índice. Una feature por PIEZA de vía pecuaria con alguna señal publicable `aprobada` y vigente (#534); geometría = la pieza de la IDEM, la misma de
# `vias_pecuarias` (misma serialización); id público = 16 hex de sha256(`franja_publica@1|<ine>|<pieza>`). Propiedades cerradas: via (vp-<CD_VP>), nombre, tipo,
# etiqueta, texto, aviso, aviso_medida y senales [{senal, confianza en palabras, evidencia «… cubren el N % …» (half-up; «menos del 1 %»), cita «Dirección General del
# Catastro, dd/mm/aaaa» (fecha de descarga más antigua del fichero), atribucion CATASTRO_ATTRIBUTION, revision simple|doble|desempate}]; sin anchuras, parcelas, recintos
# ni usos. Textos aprobados con la marca STRIP_INDICIO_TEXT_VALIDATION (`domain/published_strip_texts.py`): sin ella o con otra huella sale con 1 sin leer nada.
# Puerta por señal (`StripSignalSpec.publication_gate`): Catastro = lectura transformada; SIGPAC = SIGPAC_REDISTRIBUTION_CONFIRMATION (hoy None: no se lee su fichero,
# sus revisiones solo se cuentan, `ocupacion_franja_sigpac: no se publica (licencia de SIGPAC sin confirmar en REGISTRY.md); N revisiones sin usar`); `parcela_en_franja`
# (#446) se publica también por lectura transformada, con evidencia sin porcentaje (PARCEL_STRIP_EVIDENCE_TEMPLATE, decisión del fundador del 2026-12-05) y, en su feature, la
# propiedad `fuentes_parcelas` con la sección de #467 (texto y marca propios); solo si esa señal está aprobada. La capa derivada se lee en modo estricto (lista blanca, sin referencias). Propuestos, rechazados, en disputa y pendientes no salen ni fallan;
# caducados o huérfanos fallan el municipio nombrando `<senal>/<pieza>`. Todo o nada por ejecución: si un municipio falla (`FALLO <ine>: …`) no se escribe nada y sale con 1.
# Un municipio sin aprobados dice «sin indicios aprobados» y retira su fichero anterior (`; retirado`). Tope 3.000.000 bytes; reproducible byte a byte. El kit y QField
# no la leen; el visor no la pinta todavía. Orden: `vias-pecuarias-municipios` → `publicar-capas --ambito` → `estrechamiento-via-pecuaria` (local) → revisión en
# curated/franjas/ (PR del fundador) → `revision-franja` → `publicar-discrepancias` → `publicar-franja` (local).
# Recorte por los trozos retirados de #416 (historia #772, ADR 0136): a cada pieza aprobada se le resta la unión de los pasillos de 40 m a cada lado (extremos planos) de cada trozo del fichero interno
# `--retirados` (por defecto data/derived/retirada/interno; lo deja `publicar-discrepancias`); no sale la parte con hueco ni el resto menor que `WITHDRAWAL_SLIVER_M` × anchura media (2·área/perímetro) de la pieza. Una
# pieza sin resto no se publica, pero su aprobación sigue vigente (ni huérfana ni caducada) y el recuento sale en `<ine>: recorte por trozos retirados: N piezas recortadas, M sin resto, K partes con hueco
# descartadas` y en el bloque `retirada` del `.procedencia.json` (método `recorte_franja@1`, `semiancho_pasillo_m`, `residuo_m`, método y huella del fichero, recuentos; sin km, ids ni geometrías). El fichero se casa
# con `--publicado` (por defecto site/datos): su `huella_publicacion` debe ser la de `discrepancias/<ine>.geojson`; sin fichero, de otro método o de otra publicación falla el municipio pidiendo volver a ejecutar
# `publicar-discrepancias` (todo o nada). La huella de revisión no cambia. Sin trozos retirados cerca, `franjas/<ine>.geojson` sale byte a byte igual que antes.
uv run python -m parcel_intel.cli.main publicar-franja --municipio 28043 [--municipio ...] [--ambito] [--capas data/derived] [--estrechamiento data/derived/estrechamiento/interno] [--ocupacion data/derived/ocupacion/interno] [--curated curated/franjas] [--revisoras curated/candidatos/revisoras.json] [--retirados data/derived/retirada/interno] [--publicado site/datos] [--salida site/datos]

# Observaciones por vuelo e intervalo de desaparición (historia #252, ADR 0063): lista, por candidato, su estado de revisión, cada vuelo de su serie
# (los vuelos con imagen en el manifiesto de `imagenes-comparacion`, ordenados por el periodo de `FLIGHTS`) con franja, periodo, **huella actual** (la que se copia en
# `imagen_sha256`) y lo observado o «sin observar», y el resultado: intervalo («visible en A, no visible en B»), sin cambio o no concluyente con su motivo
# (`una_sola_observacion`, `sin_observaciones_concluyentes`, `ano_sin_observar`, `reaparece`, `periodos_solapados`); después las observaciones caducadas y huérfanas.
# Lee el fichero interno de candidatos, curated/candidatos/<ine>/revision.json y observaciones.json (entrada humana en git bajo la guardia de curated/**: ningún agente
# escribe observaciones reales) y el manifiesto de `imagenes-comparacion`. Sin red, sin base, sin LLM; no escribe nada. Sale con 1 con observaciones caducadas (huella
# distinta de la actual) o huérfanas (candidato o vuelo que ya no está en la serie) o un municipio en fallo (fichero o manifiesto no válidos, sin manifiesto, código no válido,
# sin repetir el valor); un municipio sin fichero de candidatos sale «sin candidatos» y no es fallo. No publica nada (el bloque público es #253). Sin --municipio ni --ambito sale con 1.
# Formato de observaciones.json (cerrado; se rechaza entero ante cualquier desviación y ningún mensaje repite el valor rechazado):
#   {"municipio": "28043", "observaciones": [{"candidate_id": "<16 hex>", "vuelo": "2006", "estado": "visible|no_visible|no_concluyente",
#     "reviewed_by": "<usuario de GitHub>", "reviewed_at": "2026-11-28T10:00:00+01:00", "imagen_sha256": "<64 hex: la huella del listado>", "nota": "opcional"}]}
# `vuelo` es la etiqueta de una clave de FLIGHTS ("2006", "OLISTAT", "AMS_1956-1957", "CM_1975"...); un par (candidate_id, vuelo) no se repite; `no_concluyente` cuenta como sin observar.
uv run python -m parcel_intel.cli.main observaciones-candidatos --municipio 28043 [--municipio ...] [--curated curated/candidatos] [--entrada data/derived/candidatos/interno] [--comparacion data/derived/comparacion]
uv run python -m parcel_intel.cli.main observaciones-candidatos --ambito

# Medir los candidatos a corte (historia #111): ejecuta el arnés de #110 con MATCH_CRITERION_V1 sobre el conjunto de validación (casos.json,
# con sus CONGELADO*.md en el mismo directorio) y los ficheros internos de candidatos (#128). Escribe el informe agregado en JSON (cobertura y
# precisión —cota inferior— con sus recuentos, no evaluables con motivo, etiqueta, huella, fecha y versiones) y un resumen por stdout. Sin red.
# Lee los ficheros de candidatos de los municipios de los casos y de los 7 del ámbito (#170): los de un municipio sin casos cuentan como
# candidatos no evaluables y su método entra en metodo_candidatos. Un municipio con casos y sin fichero de candidatos deja sus casos en sin_capas. Sale con 1, sin escribir, si casos.json no valida o un fichero de candidatos
# es ilegible; con la huella distinta de la congelada no falla: avisa en stderr y marca el informe como «conjunto no congelado». Es un fichero de datos, no se publica.
uv run python -m parcel_intel.cli.main medir-candidatos [--casos docs/validacion/casos.json] [--entrada data/derived/candidatos/interno] [--salida data/derived/validacion/medicion.json]

# Cifras de cierre del piloto (historia #960; interno, solo lectura, sin red ni LLM). Imprime en Markdown, por municipio (los 7 del primer hito si no se pasa --municipio) y por
# colección (tramos de indicios y candidatos): total, propuestos, aprobados, rechazados, caducados, en disputa y precisión revisada (aprobados / (aprobados + rechazados); `n/d` sin revisados),
# con los mismos lectores y el mismo recuento (`review_counts`) que las líneas `resumen` de `revision-indicios` y `revision-candidatos`; más el bloque del conjunto de validación vigente leído
# del informe de `medir-candidatos` (--medicion; avisa si no existe, no se lee o es de otra etiqueta que el último CONGELADO*.md de --casos). Solo agregados: ni ids, ni huellas, ni revisoras,
# ni vías. Un fichero ilegible o una revisión no vigente (la condición de fallo de los comandos de origen) sale con 1 con un mensaje fijo y sin imprimir la tabla. --salida escribe además el Markdown.
# La precisión revisada es circular (sale de lo que señaló el propio sistema): no es precisión contra una verdad independiente. Documento: docs/validacion/cierre-piloto.md.
uv run python -m parcel_intel.cli.main cierre-piloto [--municipio <INE>]... [--ambito] [--curated-indicios curated/indicios] [--curated-candidatos curated/candidatos] [--revisoras curated/candidatos/revisoras.json] [--publicado site/datos] [--entrada data/derived/candidatos/interno] [--medicion data/derived/validacion/medicion.json] [--casos docs/validacion/casos.json] [--salida <fichero.md>]

# Resumen interno de una tanda del ámbito (historia #965, ADR 0166): por municipio de `--tanda` (obligatoria, una sola; también `piloto`) dice qué fuentes la cubren y cuánta revisión pide.
# Sin red ni LLM: solo lee lo que dejó la tubería (--entrada: vias_pecuarias/, discrepancias/{interno,publicable}/, tramos_indicio/interno/, candidatos/interno/, comparacion_serie_indicios/) y la caché de
# Sentinel-2 de --cache. Fuentes: vías de la IDEM (vías propias y, aparte, las de la capa recortada), cada vuelo de la serie v3 (`N de M ventanas con imagen`) y Sentinel-2 de --campana. Estado `cubre`,
# `no_cubre` o `no_legible` con fecha y URL del servicio; un canal ausente o ilegible es `no_legible`, nunca `no_cubre`, y un fichero ausente es «sin dato», nunca 0. Un fichero ilegible sale con 1
# (stderr lo dice) y el resto sigue. Carga: discrepancias (informe interno), indicios (los que entrarían en la colección revisable, del informe publicable), tramos de indicio y candidatos. Horas: con
# --minutos-por-tramo (exige --fuente-ritmo; sale con 2 sin ella) tramos × minutos / 60, y con --indicios-por-hora (ritmo declarado por el fundador, no medido) indicios / ritmo, ambas a la media hora.
# Escribe <salida>/<tanda>/resumen.json y resumen.md (bytes estables) e imprime el .md. Interno: nada va a site/ ni a curated/; sin ids, referencias ni coordenadas.
uv run python -m parcel_intel.cli.main resumen-tanda --tanda <id> [--entrada data/derived] [--cache data/raw] [--campana 2026] [--minutos-por-tramo N --fuente-ritmo "<cita>"] [--indicios-por-hora N] [--salida data/derived/tandas]

# Calibrar y medir la señal «parcela en la franja» (historia #444, ADR 0087): lee los ficheros internos de `parcela-en-franja` (--entrada; sin red) y, por
# municipio, imprime recuentos (indicio, sin_indicio, no_evaluable, sin_datos) y los histogramas por décimas de las fracciones núcleo, no camino, camino, parcela
# «otra» y sin parcela; después mide con el arnés de #110 (`MATCH_CRITERION_V1`, mismo conjunto y misma congelación que `medir-candidatos`; no congelado = aviso en stderr
# y `congelado: false`, sin fallar) el pseudo-eje de cada pieza con indicio como candidato, con método propio `parcela_en_franja@1`. Una pieza sin_datos o no_evaluable no
# es candidata ni cuenta en la precisión (cota inferior). Escribe el informe agregado INTERNO en --salida (por defecto data/derived/validacion/parcela_franja.json; nunca
# pisa medicion.json, que lee `publicar-candidatos`), con `umbrales` (`validados: false`) y `calibracion`; solo agregados, sin ids de pieza ni de candidato. Un fichero no
# válido sale con 1 sin escribir; sin fichero = «sin fichero de la señal». Sin --municipio ni --ambito sale con 1. Los números reales (Catastro de Colmenar) se pasan en local.
uv run python -m parcel_intel.cli.main medir-barreras-osm [--casos docs/validacion/casos.json] [--geometrias curated/validacion/geometrias] [--cache data/raw] [--sin-red] [--entrada data/derived/candidatos/interno] [--barreras data/derived/barreras_osm/interno] [--salida data/derived/validacion/barreras_osm.json]
# Medición de la señal `barrera_osm` (historia #645, ADR 0121 §11; sin red ni LLM; interno). Llama dos veces al arnés de #110 (`MATCH_CRITERION_V1`, mismo conjunto, congelación y geometrías curadas que `medir-candidatos`): con todos los candidatos y con los `con_barrera` de `barreras-osm-candidatos`. Escribe un informe propio con solo agregados (ningún candidate_id ni id de caso): `metodo` barrera_osm@1, `umbrales` (`validados: false`), `etiqueta`/`congelado`, bloques `todos` y `con_barrera` (evaluables, aciertos, `precision` cota inferior o null), `estados` (con_barrera/sin_barrera/sin_datos) y `mejora` (con_barrera evaluables >= 1 y precisión mayor que la total). Un municipio sin fichero de la señal cuenta como `sin_datos` y avisa en stderr; un fichero cuyo conjunto de candidatos no es el de los candidatos, o ilegible, sale con 1 sin escribir («regenera con barreras-osm-candidatos»). Nunca toca `medicion.json`. Si `mejora` es false, la señal sigue apagada.
uv run python -m parcel_intel.cli.main calibrar-parcela-franja --municipio 28043 [--municipio ...] [--ambito] [--casos docs/validacion/casos.json] [--entrada data/derived/parcela_franja/interno] [--salida data/derived/validacion/parcela_franja.json]
# Precisión con casos de campo (historia #548, ADR 0142): `medir-candidatos` y `calibrar-parcela-franja` aceptan `--campo` (curated/validacion/campo, `casos_campo@1`),
# `--publicado` (site/datos; huella de los casos de indicios) y `--referencia-candidatos` (data/derived/candidatos/interno; huella de los casos de candidatos) y añaden al informe
# un bloque `campo` aparte (cobertura y precision siguen saliendo solo de casos.json): `aviso` (FIELD_CASE_CIRCULARITY), `minimo_evaluables` (10), `criterio_casamiento`,
# `municipios_sin_fichero` y `colecciones.indicios` / `colecciones.candidatos` por separado (`total` y `municipios.<ine>`: casos, positivos, negativos, caso_caducado,
# ya_no_senalado, evaluables, verdaderos/falsos positivos, precision o null con «no hay casos suficientes para cifrar», y `fuera` con los 9 motivos del fichero).
# Caducado = huella distinta en la referencia; señalado = algún elemento del método medido (candidatos de --entrada, o ejes de las piezas con indicio) cubre >= 50 % del caso
# a <= 30 m (`MATCH_CRITERION_V1`). Sin ficheros de campo no lee nada más: ceros y «no hay casos de campo». Un fichero de campo o de referencia no válido: FALLO <ine> sin
# valores, no escribe y sale con 1. Sin ids en el informe ni en consola.
# Geometrías curadas de los casos de validación (historia #540): `medir-candidatos` y `calibrar-parcela-franja` aceptan `--geometrias` (por defecto
# curated/validacion/geometrias), `--cache` (data/raw) y `--sin-red`. Lee `<ine>.json` (`geometrias_validacion@1`; entrada humana bajo la guardia de curated/**: una persona
# digitaliza a mano sobre la ortofoto PNOA una polilínea aproximada de un caso sin `tramo_linea`; ningún agente la escribe) y la combina en memoria con el caso; `casos.json` y
# su congelación no se tocan. Formato cerrado por caso: caso_id, linea (EPSG:25830, >= 2 puntos, abierta, <= 1.000 m, dentro del término según el límite del IGN de la caché),
# metodo (`digitalizada_sobre_ortofoto_pnoa`), fuente_descripcion, reviewed_by, reviewed_at (con zona) y huella_caso (SHA-256 del caso en JSON canónico; `huella_caso` de
# geometrias_curadas.py). Una desviación del formato (clave de más, caso inexistente o repetido, línea inválida, campo con forma de referencia catastral, DNI/NIF, correo o sociedad)
# falla el conjunto entero con campo y motivo, sin repetir el valor (sale con 1). Sin aprobar (sin reviewed_by/reviewed_at válidos), caducada (huella distinta) o sin límite en la
# caché (--sin-red): no se aplica y se avisa en stderr (sin ids de caso), sin salir con 1. Con alguna aplicada el informe sale `congelado: false`, sin etiqueta, con el aviso «conjunto
# no congelado: incluye geometrías de curated/validacion aún no congeladas» y `geometrias_casos` = {casos_json, curated_validacion} (solo agregados). Formato y procedimiento: docs/validacion/README.md.
# Desde la historia #549 (ADR 0143), con una versión vigente con partes (`validacion-v2` en adelante) esa regla cambia: el informe de `medir-candidatos` y
# `calibrar-parcela-franja` está congelado si coinciden las huellas de `casos.json`, `geometrias` (--geometrias) y `campo` (--campo) con las de la vigente y se aplican
# tantas geometrías como `geometrias_total`; si no, avisa «conjunto no congelado: cambió <partes> desde validacion-vN» (o «geometrias aplicadas X de Y congeladas»), sin ids,
# y añade `partes_no_congeladas` (nombres de parte). `medir-barreras-osm` no lee casos de campo: solo compara `casos.json` y geometrías. Con la vigente v1 rige la regla de arriba.

# Congelar la versión siguiente del conjunto de validación con sus tres partes (historia #549, ADR 0143). Solo en local: se niega con CI o GITHUB_ACTIONS antes de
# leer nada. Escribe docs/validacion/CONGELADO-v<N>.md (N = vigente + 1; nunca sobrescribe) con fecha, motivo (obligatorio), las huellas de casos.json, geometrias y
# campo, la del conjunto, `geometrias_total` y `campo_casos`. Se niega sin escribir si alguna geometría curada no se aplica (recuentos por motivo: sin aprobar,
# caducada por huella_caso, sin el límite del IGN en la caché) o si un fichero de campo no valida `casos_campo@1`, no se llama <ine>.json o tiene casos caducados
# frente a --publicado / --referencia-candidatos («regenera con casos-campo»). Parte sin ficheros = huella del texto vacío. Sin ids ni coordenadas en la salida.
uv run python -m parcel_intel.cli.main congelar-validacion --motivo "<motivo>" [--fecha AAAA-MM-DD] [--casos docs/validacion/casos.json] [--geometrias curated/validacion/geometrias] [--campo curated/validacion/campo] [--publicado site/datos] [--referencia-candidatos data/derived/candidatos/interno] [--cache data/raw] [--sin-red]
# Comprobar qué parte cambió desde la versión vigente (historia #549, CA7): sin red ni caché, solo hashes de ficheros; corre en cualquier sitio (también CI). Imprime por
# parte `igual`, `cambió` o `no congelada en validacion-v1`; sale con 0 si todo es igual y con 1 si alguna parte cambió o el CONGELADO*.md no es válido.
uv run python -m parcel_intel.cli.main comprobar-validacion [--casos docs/validacion/casos.json] [--geometrias curated/validacion/geometrias] [--campo curated/validacion/campo]

# Publicar los tramos a verificar aprobados (historia #170, ADR 0048) en site/datos/candidatos/<ine>.geojson: EPSG:4326, ficha de #169, id
# público propio, resumen de la medición («no calculable» si no hay evaluables) y «revisado a mano»; con su .procedencia.json y el índice.
# Lee el informe de medir-candidatos (debe ser de un conjunto congelado y medir exactamente el método de los candidatos), el fichero interno
# de candidatos (#128) y curated/candidatos/<ine>/revision.json (#168). Solo publica los aprobados vigentes. Sin red. Todo o nada: sale con 1 y
# no escribe si falta o no vale el informe, si no hay aprobados, si hay aprobaciones caducadas o huérfanas, o si un aprobado no es publicable.
# Imágenes de comparación (historia #172, ADR 0049): cada tramo lleva enlaces al WMS del IGN con año, atribución y trazo en píxeles, sacados del
# manifiesto de imagenes-comparacion (--comparacion; generado con el mismo fichero interno de candidatos como --tramos). Falla si falta el
# manifiesto o no casa con los aprobados (ausente, demasiado largo, sin imágenes, otro trazado, URL o atribución fuera de la lista blanca), o si
# el fichero pasa de 3.000.000 bytes. Ninguna imagen se aloja en site/.
# Tabla de convergencia (historia #315, ADR 0057): cada tramo lleva `convergencia` (qué fuentes muestran el trazado, sin el candidate_id) y el
# .procedencia.json su bloque `convergencia` (método, criterio, umbral_aparece, red del IGN y fuentes). Lee las capas derivadas de --capas
# (vias_pecuarias, camino_actual ∪ camino_asfaltado, catastro_caminos; una ausente sale «Sin cobertura») y las unidades de --curated-historico
# con sus imágenes de --cache-historico, sin red (una unidad con veredicto negativo se omite y se informa: `unidad histórica omitida <id>: …`).
# Los fallos de #170/#172 se informan antes y sin leer capas; una capa no válida, una unidad no utilizable o un aprobado sin tabla salen con 1
# (`ERROR <ine>: [el candidato <id>: ]tabla de convergencia: <motivo>`). --umbral-aparece (0,5 por defecto) fuera de (0, 1] sale con 1.
# Intervalo de desaparición (historia #253, ADR 0063): lee también curated/candidatos/<ine>/observaciones.json (de #252, entrada humana; sin fichero no
# cambia nada) y, si un aprobado vigente tiene intervalo («visible en A, no visible en B»), su feature lleva `desaparicion` (política, desde_ano, hasta_ano,
# texto fijo validado, y por extremo periodo, franja, atribución y las URLs de sus imágenes) y el .procedencia.json su bloque `desaparicion`. Sin intervalo
# (sin observaciones, sin cambio o no concluyente) no hay bloque. Una observación caducada o huérfana (de cualquier candidato del fichero) o un fichero no
# válido hacen fallar el municipio sin escribir nada, nombrando candidate_id y vuelo. Imprime cuántos tramos publicados llevan intervalo. Ni el usuario ni
# la nota salen publicados; `publicar-kit-campo` admite el bloque y no lo exporta.
# Modalidad de revisión (historia #244, ADR 0048 y 0068): solo sale lo que la doble revisión resuelve (con `revisoras.json` de dos o más, dos aprobaciones o desempate; sin él, transición). Cada tramo lleva
# `revision` = `simple` | `doble` | `desempate` (valor cerrado, con su frase fija en el visor; nunca quién revisó) y la colección y el .procedencia.json el recuento `revision`
# (`revision_simple`, `doble_revision`, `revision_desempate`). La línea de salida cuenta aprobados por modalidad, propuestos, pendientes de segunda revisión, en disputa y rechazados;
# pendientes y en disputa no salen ni hacen fallar el municipio. El visor no pinta un tramo sin modalidad conocida.
# Solo municipios `verificado` en CADASTRE_MUNICIPALITIES (historia #511; hoy, 28043; uno `pendiente_local` sale con 1 diciendo que falta verificar su código de
# Catastro; pasarlo a `verificado` es una línea en una PR del fundador tras la comprobación local de REGISTRY.md); sin --municipio sale con 1; no hay --ambito. Se ejecuta en local.
# Recorrido (historia #879, ADR 0155): lee también el manifiesto v3 de `imagenes-serie` (--serie) y publica la serie completa de vuelos del municipio en forma compacta: la colección lleva
# `recorrido` = {politica: `imagenes_comparacion v3`, vuelos: [{periodo, resolucion_m, atribucion, texto_alternativo, plantilla_url[, aviso_fuente]}]} y cada tramo `recorrido` = una ventana
# {encuadre, vuelos: [índices]} por cada una de `imagenes_comparacion` (la k es la k), con los vuelos que tienen imagen en ella (un `sin_cobertura` no figura). El visor compone la URL sustituyendo
# {encuadre}, {ancho} y {alto} en la plantilla; el sink comprueba que sale exactamente la URL canónica y que el servidor es el del IGN histórico o la IDEM. Sin estado por vuelo ni lectura de
# `observaciones.json`. El `.procedencia.json` gana el bloque `recorrido` (politica, servidores, alojadas_en_el_sitio, vuelos, excluidos {periodo, motivo, ventanas_probadas}, atribucion);
# `imagenes_comparacion` sigue en v2 y `fuentes` lleva una fuente por vuelo publicado. Sin manifiesto v3, o con uno de otro municipio, otra política, otros huecos o incoherente con el v2 falla el
# municipio entero, sin escribir, con motivo fijo que nombra `imagenes-serie`. Orden de la tubería: `imagenes-comparacion` → `imagenes-serie` → `publicar-candidatos`. La entrada de `republicar-decisiones`
# gana el miembro opcional `comparacion_serie/<ine>.json`.
uv run python -m parcel_intel.cli.main publicar-candidatos --municipio 28043 [--medicion data/derived/validacion/medicion.json] [--entrada data/derived/candidatos/interno] [--curated curated/candidatos] [--comparacion data/derived/comparacion] [--serie data/derived/comparacion_serie] [--salida site/datos] [--capas data/derived] [--curated-historico curated/historico] [--cache-historico data/raw/ign_planimetrias] [--umbral-aparece 0.5]

# Paquete de evidencia por candidato para el backoffice (historia #393, ADR 0080, que desarrolla el §10 del ADR 0078): en LOCAL y por lotes, un fichero
# `paquete@2` por candidate_id y un `indice.json` (`indice_paquetes@1`, orden de la cola de `revision-candidatos` con `review_queue_key`) en <salida>/<ine>/ (INTERNO:
# fuera de git y nunca bajo site/; `--salida` en site/ o dentro sale con 1 sin leer ni escribir nada). Compone lo ya calculado: tramo, condiciones,
# señales y huella `candidate_sha256` (= `candidate_fingerprint`, ADR 0047), discrepancias del informe INTERNO (zona omitida si el sujeto es de Catastro),
# vías pecuarias (con su anchura legal curada), camino actual y camino asfaltado recortados a la ventana del tramo ± 200 m, imágenes del IGN/IDEM como
# enlaces, enlaces al WMS de Catastro actual y con fecha (`TIME`), medición, convergencia, prioridad de red, intervalo de desaparición y conexiones
# (lee --publicado). Geometría en EPSG:4326 (6 decimales), medidas en EPSG:25830. Una fuente ausente sale `{"estado": "sin_datos", "motivo": …}`;
# la historia de las parcelas de camino y las hojas de renovación, siempre «sin datos» en `paquete@2`. Revisión ciega: NUNCA lee revision.json,
# revisiones/, revisoras.json ni inventario.json (de --curated solo observaciones.json). Lo que deriva de Catastro lleva la cita «Dirección General del
# Catastro, dd/mm/aaaa» y su aviso; nunca la geometría de una parcela ni ningún trail_id. Última barrera antes de escribir (lista blanca de claves y tipos,
# referencias, localizadores, DNI/NIE/NIF, palabras vetadas, tope de 2.000.000 bytes por paquete); los mensajes nunca repiten el valor. Todo o nada por
# municipio (sustituye el directorio entero; si falla, el anterior queda intacto) y reproducible byte a byte; sin red, sin LLM, sin reloj. Una línea
# `<ine>: N paquetes -> <salida>/<ine>/ (<bytes> bytes)`, `<ine>: sin candidatos` o `FALLO <ine>: <motivo>` (stderr, sale con 1). Sin --municipio ni --ambito sale con 1.
# Parcelas en la franja (historia #468, enmienda del ADR 0080 y ADR 0090): `paquete@2` añade el bloque `parcelas_franja`, justo después de `convergencia`. Por pieza `via` de
# la vía pecuaria de los registros base del candidato (la pieza ENTERA en el municipio, no solo el tramo): nombre y CD_VP (nunca el id de pieza), lectura de Catastro (#443,
# `--parcela-franja`) y de SIGPAC (#241, `--ocupacion`) con valor, confianza, fracción y motivo, y la coincidencia de #467 (`convergente`, `solo_catastro`, `solo_sigpac`, `ninguna`,
# `no_comparable`); `coincidencia` del tramo `convergente` | `no_convergente`. Sin geometría, usos SIGPAC, ids de recinto o de parcela, referencias ni número de parcelas. Interno:
# SIGPAC nunca se publica. No cambia la confianza del candidato ni la cola. Sin piezas `via`: `sin_datos` con «el tramo no toca ninguna pieza de vía pecuaria»; sin informe
# de discrepancias, el mismo motivo que `discrepancias`. Un fichero de #443 o #241 no válido o que no casa con la capa falla el municipio (`FALLO <ine>: parcelas en la franja: <motivo>`,
# sin ids, nombres ni rutas; el directorio anterior queda intacto, el lote sigue y sale con 1). Un paquete `paquete@1` ya no vale: regenerar y volver a desplegar la ficha.
# Centro (historia #760, ADR 0134 §2): cada entrada de `indice_paquetes@1` lleva `centro = [lon, lat]` (WGS84, 5 decimales; punto a mitad de longitud del tramo, medido en EPSG:25830). Fuera de toda huella; los ids y `candidate_sha256` no cambian; un índice sin la clave sigue valiendo.
# Texto de nota propuesto (historia #840, ADR 0158): cada paquete lleva la clave OPCIONAL de primer nivel `nota_propuesta = {metodo: "nota_propuesta@1", aprobado, rechazado, dudoso}`, calculada con plantillas fijas por `propose_notes` (`domain/review_note_proposal.py`, sin LLM, sin fechas ni azar):
# rechazo por la primera regla que aplica (`va_por_carretera`: >= 50 % del tramo a <= 10 m de la capa `camino_asfaltado` del paquete; `cruce_o_glorieta`: conexión con la red del IGN y tramo <= 60 m; `artefacto_geometria`: tramo < 40 m) o un texto genérico;
# aprobado con las condiciones y la fracción de apoyo de cada señal; dudoso genérico. Fuera de la huella: `candidate_sha256` y el índice no cambian. La ficha del backoffice ofrece dos botones «Texto propuesto» que rellenan la nota sin enviar.
# Los paquetes ya subidos no llevan la clave (la ficha funciona igual, sin los botones): aparece al regenerar con `paquete-evidencia` y volver a subir con `datos-privados subir-paquetes`, DESPUÉS de fusionar el front que la admite (docs/runbook-backoffice.md §11).
uv run python -m parcel_intel.cli.main paquete-evidencia --municipio 28043 [--municipio ...] [--ambito] [--entrada data/derived/candidatos/interno] [--discrepancias data/derived/discrepancias/interno] [--capas data/derived] [--comparacion data/derived/comparacion] [--medicion data/derived/validacion/medicion.json] [--prioridad data/derived/prioridad_red/interno] [--curated curated/candidatos] [--curated-anchuras curated/vias_pecuarias] [--curated-historico curated/historico] [--cache-historico data/raw/ign_planimetrias] [--cache data/raw] [--publicado site/datos] [--parcela-franja data/derived/parcela_franja/interno] [--ocupacion data/derived/ocupacion/interno] [--salida data/derived/backoffice/paquetes]

# Dossier de un tramo (historia #192, ADR 0061 y 0048): genera en LOCAL el HTML de un tramo a verificar ya aprobado a mano, en
# <salida>/<ine>/<candidate_id>.html (por defecto data/derived/dossier, fuera de git; nada va a site/). --tramo es un candidate_id (16 hexadecimales)
# y se repite para un lote; --municipio (código INE/Catastro verificado, por defecto 28043) acota dónde se busca. Lee el fichero interno de candidatos
# (#128, --entrada) y curated/candidatos/<ine>/revision.json (#168, --curated); sin red, sin base, sin LLM. Por tramo, todo o nada: aprobación vigente
# (huella igual a la actual) → ficha → HTML de #190 → `check_dossier` de #191 (las reglas incumplidas se nombran, nunca el texto) → escritura atómica;
# el lote continúa si uno falla y el comando sale con 1 (resumen «N generados, M fallidos»). Se NIEGA a generar un tramo cuya `review_note` lleve la marca
# de revisión de prueba («de prueba» o «provisional», sin distinguir mayúsculas): sale con 1 y no escribe; no hay opción para saltársela. Propuestos,
# rechazados, caducados, huérfanos e inexistentes también salen con 1 con su motivo y el candidate_id. La fecha de generación es la del día (reloj solo en
# cli/). Imprime siempre en stderr el recordatorio de que el dossier no es un dictamen y solo debe entregarse tras revisión humana real. Sin --tramo sale con 1.
# Serie de imágenes y mapa (historia #193): la sección «Serie de imágenes» incrusta como data URI las ortofotos del manifiesto INTERNO de `imagenes-comparacion`
# (--comparacion, `<ine>.json`) leídas de la caché cruda (--cache) comprobando su sha256 y su tamaño; el comando NUNCA descarga ni llama a red. Cada vista lleva el
# trazo en píxeles y cada imagen su atribución literal; las franjas sin cobertura y los huecos se declaran con los textos de #172. El mapa estático es un SVG
# solo con el trazado (sin ortofoto de fondo) con barra de escala. Por tramo, todo o nada: manifiesto ausente o que no casa con el tramo, sin imágenes, imagen
# ausente o con otro sha256 (el mensaje nombra la franja) o HTML de más de 8.000.000 bytes fallan sin escribir y el lote continúa. Nada va a `site/`.
# Fotogramas históricos (historia #628, hija C de #621, ADR 0120): `--fotogramas` (por defecto data/derived/fotogramas, solo lectura, INTERNO) añade tras «Serie de imágenes» la sección «Fotogramas históricos (1977, 1984)» con
# la evidencia JPEG de `fotogramas-candidatos encaje` (#627) de cada vuelo (Interministerial y Nacional, en ese orden), incrustada como data URI tras comprobar su sha256 contra el `encaje.json`, con pie, aviso «sin ortorrectificar,
# encaje aproximado» y margen en metros, atribución (SCNE), licencia, URL de descarga y fecha de descarga. Un vuelo sin encaje, o un municipio sin `<fotogramas>/<ine>/`, sale «sin dato en las fuentes consultadas» (no es fallo).
# Todo o nada por tramo: encaje de otro `candidato_sha256` (caducado), evidencia ausente o con otro sha256, o encaje que no es `encaje_fotograma@1` fallan sin escribir, nombran el vuelo y piden `fotogramas-candidatos encaje`.
# Los textos de la sección llevan marca de visto bueno del fundador (`HISTORIC_FRAMES_TEXT_VALIDATION`, hoy `None`): sin marca vigente el dossier sale SIN la sección y stderr dice `aviso <id>: fotogramas históricos sin textos
# aprobados; sección omitida`. El manifiesto de `preparar` pasa a `fotogramas_candidatos@2` (redistribución `solo_uso_interno`): un manifiesto @1 se rechaza pidiendo regenerar con `preparar`. Nada va a `site/`, al kit ni al paquete del backoffice.
uv run python -m parcel_intel.cli.main dossier --tramo <candidate_id> [--tramo ...] [--municipio 28043] [--salida data/derived/dossier] [--entrada data/derived/candidatos/interno] [--curated curated/candidatos] [--comparacion data/derived/comparacion] [--cache data/raw] [--publicado site/datos] [--curated-anchuras curated/vias_pecuarias] [--curated-normativa curated/normativa] [--fotogramas data/derived/fotogramas]
# Ficha de inventario en el dossier (historia #381, ADR 0070 §8, ADR 0076 §9 y ADR 0085): cada dossier lleva la sección «Ficha de inventario» con el trazado del candidato,
# su código (`curated/candidatos/<ine>/inventario.json`; sin código, «sin dato en las fuentes consultadas»), las conexiones (ADR 0076: lee solo `--publicado`, `vias_pecuarias` y
# `camino_actual`) y la anchura oficial (ADR 0085: `--curated-anchuras` y el catálogo de `--curated-normativa`). Sin red ni LLM; solo escribe en --salida. Una capa publicada que falta
# no frena el tramo: stderr dice `aviso <id>: capas no publicadas: …` y cuántos `nombres de vía retirados` (nunca los nombres). Sin ninguna de las dos capas, una capa o un fichero
# curado no válido, un inventario no válido o un catálogo sin la cita del art. 4, ese tramo falla con campo y motivo (nunca el valor), no se escribe y el lote sigue.
# Informe por destinatario (historia #571, ADR 0162; agregación de #570, carta de #569, destinatarios de #568): genera en LOCAL, por (destinatario, municipio), el HTML
# autocontenido <salida>/<destinatario>/<ine>.html con portada, carta aprobada (sin firma: la pone quien presenta), índice de tramos, resumen y una sección por tramo en orden de
# revisión (identificación con mapa, ficha de evidencia, nota de Catastro si la ficha la trae, evidencia: área competente, estado jurídico, mapas antiguos, orden de revisión y
# comprobación sobre el terreno, que dice «No consta en este informe» porque `curated/campo/` aún no se conecta; ficha de inventario). El aviso general y la línea fija salen una vez.
# SIN fotos: la serie de imágenes de cada tramo va en su anexo <ine>-anexos/NN-<candidate_id>.html, que es el dossier completo del tramo (`GenerateDossierUseCase.prepare`, sin
# escribir en data/derived/dossier). El cuerpo cita cada anexo como texto, sin enlace; el único href es el del sitio. Con más de un --municipio, además <salida>/<destinatario>/indice.html,
# solo si se escribieron todos los informes de ese destinatario (si no, stderr `indice no escrito <destinatario>: …`). Por defecto, todos los destinatarios; --destinatario (repetible) filtra.
# Se NIEGA sin leer nada (sale con 1) si la carta (`REPORT_LETTER_TEXT_VALIDATION`) o los textos del informe (`REPORT_TEXT_VALIDATION`, domain/report_document.py) no tienen marca vigente
# del fundador; hoy las dos son `None`. Todo o nada por informe: cuerpo y cada anexo pasan `check_dossier` enteros (se nombra la regla, nunca el texto) y el tope de 8.000.000 bytes;
# un tramo sin dossier, una revisión de prueba («de prueba»/«provisional») o un municipio fuera de los verificados fallan ese informe o municipio; el lote sigue y sale con 1. Escritura
# atómica por informe (cuerpo y anexos, o lo anterior). Salida: stdout `escrito <destinatario> <ine>: <ruta>` e `indice <destinatario>: <ruta>`; stderr `fallido <ine>[ <destinatario>]: <motivo>`,
# `sin tramos aprobados <ine>` (no es fallo), `fallido destinatario <id>: <motivo>`, `aviso <ine> <candidate_id>: <nota>`, resumen y el recordatorio de que el informe no es un dictamen.
# Sin --municipio sale con 1. --salida se niega bajo site/ o curated/. Fecha del día (reloj solo en cli/); reproducible byte a byte. Sin red, sin LLM, sin base de datos. Interno: nunca a site/.
uv run python -m parcel_intel.cli.main informe --municipio 28043 [--municipio ...] [--destinatario <id> ...] [--salida data/derived/informes] [--entrada data/derived/candidatos/interno] [--curated curated/candidatos] [--comparacion data/derived/comparacion] [--cache data/raw] [--publicado site/datos] [--curated-anchuras curated/vias_pecuarias] [--curated-normativa curated/normativa] [--fotogramas data/derived/fotogramas] [--derivado data/derived] [--curated-historico curated/historico] [--cache-historico data/raw/ign_planimetrias] [--curated-destinatarios curated/informes] [--curated-vias curated/vias_pecuarias] [--prioridad data/derived/prioridad_red/interno]
# Parcelas dentro de la franja por tramo (historia #467, ADR 0090): el caso de uso `ReadStripParcelSourcesUseCase` no tiene comando propio ni publica nada; lee los ficheros internos de `parcela-en-franja` (#443) y `ocupacion-franja` (#241) con `GeoJsonParcelStripReader` y `GeoJsonStripOccupationReader` y, por tramo, devuelve la lectura por pieza `via` (coincidencia interna `convergente`/`solo_catastro`/…). La sección pública `PublicStripParcelSection` sale solo de Catastro, con texto aprobado por el fundador (`STRIP_PARCELS_TEXT_VALIDATION`, 2026-12-01); cambiar un texto cambia la huella y exige un visto bueno nuevo. Sus consumidores son #468 (paquete de evidencia) y #446 (publicación).
# Conexiones de la ficha de inventario (historia #292, ADR 0076): el caso de uso `ComputeInventoryConnectionsUseCase` no tiene comando propio; lee solo site/datos/{vias_pecuarias,camino_actual} y lo consume `dossier` (#192); sus textos (`CONNECTION_TEXTS`) tienen el visto bueno del fundador (`CONNECTION_TEXT_VALIDATION`, 2026-11-29); cambiar uno cambia la huella y exige uno nuevo.
# Anchura oficial de la ficha de inventario (historia #290, ADR 0085): el caso de uso `ComputeInventoryOfficialWidthUseCase` no tiene comando propio (lo conecta #381); recibe `livestock_matches` de #292 y lee curated/vias_pecuarias/<ine>/anchuras.json y curated/normativa/catalogo.json (versión 3, con `ley-3-1995-art-04`). Una fuente por vía: orden > art. 4 > «sin dato». Sus textos (`OFFICIAL_WIDTH_TEXTS`) tienen el visto bueno del fundador (`OFFICIAL_WIDTH_TEXT_VALIDATION`, 2026-11-30); cambiar uno cambia la huella, exige uno nuevo y, sin él, el caso de uso falla.
# Catálogo de citas de archivo de PARES (historia #623, ADR 0112): solo cita (archivo, signatura, URL persistente de la ficha y fecha de consulta con la fórmula del portal:
# `MINISTERIO DE CULTURA, <archivo>, <signatura>. Disponible en: <URL> [consulta: dd/mm/aaaa]`); nunca títulos, textos ni imágenes. Lee curated/archivo/<ine>/pares.json
# (`catalogo_archivo@1`, entrada humana bajo la guardia de curated/**; ningún agente la escribe): claves exactas formato, municipio (= carpeta), licencia (= PARES_LICENCE) y fichas
# [{fondo mesta|chancilleria|ensenada, archivo AHN|ARCHV|AGS (el de su fondo), signatura (forma cerrada por fondo, SIGNATURE_PATTERNS), id_ficha (url = …/ParesBusquedas20/catalogo/description/<id>)
# o, en ensenada, localidad (url = https://pares.cultura.gob.es/catastro/), fecha_documento (AAAA, AAAA-MM, AAAA-MM-DD, AAAA-AAAA o sin_fecha), tema (lista cerrada de ocho;
# respuestas_generales ⇔ ensenada), municipios (ordenados, del ámbito, con el propio), observaciones (ficha_contradictoria, misma_unidad_en_otro_fondo, sin_cotejar), consultado}].
# Todo o nada; mensajes con posición y campo, nunca valores ni nombres de claves desconocidas; barrera de referencia catastral, localizador, DNI/NIE/NIF, correo y sociedad en toda cadena.
# Imprime por municipio el recuento por fondo y una línea por ficha con la cita (`sin catálogo` sin fichero, no es fallo); `FALLO <ine>: …` en stderr si un fichero no valida (el lote sigue)
# e `INCOHERENCIA <ine> ficha <k> ↔ <ine2>: <campo>|falta` si una ficha compartida difiere entre los ficheros presentes pedidos; sale con 1 en ambos casos. Sin --municipio ni --ambito, 1.
# No escribe nada, sin red ni LLM. Un test de datos ata cada ficha a la tabla de REGISTRY.md «PARES», CA2. Sin consumidor público todavía (#527, #530).
uv run python -m parcel_intel.cli.main catalogo-archivo --municipio 28043 [--municipio ...] [--ambito] [--curated curated/archivo]
# Destinatarios de los informes (historia #568, ADR 0105): sin comando propio. `domain/report_recipient.py` resuelve la competencia de un tramo solo por la fuente de su trazado
# (`resolve_competence`: tabla cerrada `SOURCE_COMPETENCE`, prioridad vias_pecuarias > dominio_publico_hidraulico > montes_utilidad_publica > caminos_municipales; la red del IGN no decide;
# una fuente fuera de la tabla falla) y elige destinatario con `assign_recipients` (cero → `sin_destinatario`, varios → `destinatario_ambiguo`; vías pecuarias, DPH y montes llevan copia
# al ayuntamiento). El catálogo es curated/informes/destinatarios.json (`destinatarios@1`, entrada humana bajo la guardia de curated/**, lo lee `CuratedRecipientCatalog`): lista blanca de claves,
# sin correos, teléfonos, direcciones, personas, titularidad ni referencias; un fichero no válido falla entero sin repetir valores. Lo consumen #570 (caso de uso) y #571 (comando).

# Georreferenciación histórica por unidad (historia #139, ADR 0043/0044): entrada humana en curated/historico/<unit_id>/ (unidad.json,
# puntos_control.csv, trazados.geojson) e imagen de trabajo en data/raw/ign_planimetrias/<unit_id>.png (+ .provenance.json). Opciones, con
# sus valores por defecto: --curated curated/historico, --cache data/raw/ign_planimetrias, --sin-red (solo desde la caché).
# Tipos de documento (historia #221, ADR 0066): `planimetria`, `mtn50` y `minuta_mtn50` (catastrones, 1:25.000). El `unit_id` de una minuta lleva
# prefijo `c` (`c0606-w1`; el MTN50 de la misma hoja es `0606-w1`), escala 25000 y, si es render del WMS, `LAYERS=catastrones`.
# Documentos paginados sin WMS (historia #536, ADR 0110): `plano_real_sitio` (Loup 1810, escala indeterminada: `scale_denominator` null) y `topografia_grabada`
# (Aguirre 1775, 4100). `unit_id` = `<document_id>-h<n>` con `document_id` = `<slug>-p<NN>` (página del PDF: `loup1810-p03-h1`, `aguirre1775-p07-h1`); imagen `pagina_pdf`
# (página del PDF extraída en local, #537; nunca se descarga ni se publica); `image_url`, procedencia, año y escala fijos en `PAGED_DOCUMENTS`. Umbral absoluto
# (RMSE LOO ≤ 20 m, residuo ≤ 45 m; no validado) en vez del de papel. Un trazado de `topografia_grabada` no admite `label` (nombres de personas de 1775): la unidad entera se rechaza.
# Sin fila de convergencia ni par «vía pecuaria → documento» (cobertura parcial). Migración 0008.
# `ajuste` no usa la base: imprime candidatos, retenidos, cuadrantes, RMSE, residuo máximo, RMSE LOO, umbrales, veredicto y una línea por punto
# (puntos_sha256 es lo que se copia en control_points_sha256 al aprobar); sale con 1 si el veredicto es negativo.
# `cargar` (requiere PostGIS) hace lo mismo y, si todo es válido, sincroniza en una transacción solo los trazados aprobados (insertados,
# actualizados, sin_cambios, retirados, propuestos, rechazados, extrapolado <trail_id>, atribucion). Sale con 1 sin escribir nada si algo falla.
# Ejemplos sobre la fixture sintética (la imagen debe estar en la caché; los tests la copian de tests/fixtures/caminos/planimetrias/):
uv run python -m parcel_intel.cli.main historico ajuste 280075-w1 --curated tests/fixtures/caminos/planimetrias/historico --cache data/raw/ign_planimetrias --sin-red
uv run python -m parcel_intel.cli.main historico cargar 280075-w1 --curated tests/fixtures/caminos/planimetrias/historico --cache data/raw/ign_planimetrias --sin-red

# Evidencia de los trazados históricos propuestos de una unidad (historia #140, ADR 0043): un PNG de dos paneles por trazado `propuesto`
# (la planimetría con el trazado; PNOA en PNG con el trazado transformado y su banda de ± 2 × LOO) y su .procedencia.json, en
# <curated>/<unit_id>/evidencia/. Los aprobados y rechazados no se tocan. Sin base de datos. Sale con 1, sin escribir, si la unidad no es
# aceptable o tiene aprobaciones caducadas. La imagen de trabajo sale de --cache (`<unit_id>.png`, o `<unit_id>.jpg` si es página de PDF,
# ADR 0110) y PNOA de --cache-pnoa; --sin-red: solo desde las cachés.
uv run python -m parcel_intel.cli.main historico evidencia <unit_id> [--curated curated/historico] [--cache data/raw/ign_planimetrias] [--cache-pnoa data/raw/pnoa_ma] [--sin-red]

# Imagen de trabajo de una página de PDF (historia #537, ADR 0110, patrón de #307): coloca en la caché `data/raw/ign_planimetrias/` la imagen de la página N (base 1) del PDF de Loup
# (`--documento loup`, 11 páginas) o de Aguirre (`aguirre`, 16) como `<slug>-p<NN>-h<hoja>.jpg` (flujo JPEG tal cual, sin recodificar) y su `.provenance.json` (claves exactas del ADR 0110 §3:
# fuente, url, fecha_descarga —la del PDF—, licencia, atribucion, sha256, formato, ancho_px, alto_px, pdf_sha256, pagina; fuente, url, licencia y atribución salen de `PAGED_DOCUMENTS`,
# no del PDF). Sin red ni LLM. Lee `<pdf>.procedencia.json` (sha256 y fecha_descarga) y exige que el sha256 del PDF coincida. Solo admite una página con exactamente una imagen `DCTDecode`
# (sin `/Decode`, cifrado, filtros encadenados, ni XObject de formulario; los `/ObjStm` solo con `/FlateDecode` sin `/DecodeParms`); si no, falla con motivo y sin escribir. Cuerpo antes que sidecar; misma imagen = «ya estaba», otra = falla
# sin sobrescribir. Imprime solo unidad, página, sha256 del PDF y de la imagen y píxeles (nunca texto del PDF ni rutas); nada va a `site/` ni `curated/`. `--hoja` (por defecto 1) es la `h<n>` de la
# unidad. `IgnHistoricImageAdapter` lee después esa imagen de la caché para `historico ajuste|evidencia|cargar`. La pasada real sobre los PDF es local (CA8, `pendiente-local`).
uv run python -m parcel_intel.cli.main historico imagen-pdf --pdf <ruta.pdf> --pagina N --documento <loup|aguirre> [--hoja 1] [--cache data/raw/ign_planimetrias]

# Hojas de renovación del Catastro de rústica, solo uso interno (historia #307, ADR 0074): `extraer` saca del PDF de una hoja (2.ª o 3.ª renovación) el flujo JPEG
# tal cual, sin recodificar, a <salida>/<ine>/trabajo/<imagen_sha256>.jpg (escritura atómica; una segunda ejecución da los mismos bytes y la misma salida) e imprime
# pdf_sha256, imagen_sha256, ancho x alto, el /Rotate de la página y los ppp del JPEG si los declara. Se trabaja siempre en los píxeles de ese JPEG. Solo admite un PDF
# con exactamente una imagen DCTDecode (sin filtros encadenados, sin /Decode, sin cifrar, EXIF 1, hasta 200 Mpx); si no, sale con 1 nombrando el motivo y sin escribir
# nada. La salida nunca lleva bytes de imagen ni referencias catastrales; nada va a site/. El encaje por la cuadrícula impresa (`encaje`) llega con #308.
uv run python -m parcel_intel.cli.main catastro-historico extraer --pdf <ruta.pdf> --ine 28043 [--salida data/derived/catastro_historico]
# Encaje por la cuadrícula UTM impresa (historia #308, ADR 0074 y su enmienda): lee la entrada humana de curated/catastro_historico/<unit_id>/ (hoja.json,
# cruces.csv con DOS anclas y controles opcionales, comprobacion.csv y aprobacion.json opcionales; ningún agente escribe ahí) y los PDF de --datos. Localiza las
# anclas, propaga la rejilla por anillos y la numera, descarta por LOO, ajusta las DOS hipótesis de datum (declarada y alternativa, EPSG:1632) con los mismos
# cruces y mide los puntos de comprobación (PNOA) con las dos. Veredicto negativo con todos sus motivos (< 4 retenidos —«sin ajuste»—, < 3 cuadrantes, LOO > 0,6 mm
# y residuo > 1,4 mm de papel, > 25 % descartes, ancla inconsistente, la comprobación prefiere la alternativa). Sin `crs_declarado` admitido no asume ninguno.
# Huella `huella_encaje_hoja@1` (declaración + cruces medidos + datum; no la comprobación ni encajado_por/en): `aprobacion.json` con otra huella = caducada.
# Escribe data/derived/catastro_historico/<ine>/<unit_id>.encaje.json (interno, < 200 000 bytes) solo si el veredicto es aceptable y la aprobación no está
# caducada; la `nota` nunca sale. Una unidad que falla no frena el lote. Resumen `escritas/rechazadas/caducadas/fallos`; sale con 1 si alguna no se escribe.
# Sin unidades ni --todas (o con las dos) sale con 1. Las hojas reales se encajan en local (CA8, `pendiente-local`).
# Método por puntos de control sobre PNOA (historia #384, ADR 0079), para las hojas sin cuadrícula (la 2.ª renovación): mismo comando, unidad y aprobación;
# lo elige el `formato` de hoja.json (`hoja_renovacion@1` = cuadrícula; `hoja_renovacion_puntos@1` = puntos, sin paso_rejilla_m ni deteccion). Lleva
# puntos_control.csv (punto_id P01.., col, row, x_25830, y_25830 leídos sobre PNOA, fuente_coordenada, detalle y motivo_descarte cerrados, estado), comprobacion.csv
# (≥ 3 obligatorios, a ≥ 1 mm de papel de todo punto de control o la unidad falla) y margen.csv opcional (lectura_id M01.., eje E/N, col, row del borde, valor en el CRS
# declarado). Una sola afín directa a EPSG:25830 (`fit_affine_pairs`, sin descarte automático; el ajuste pide ≥ 6 retenidos), ≥ 3 cuadrantes, reparto ≥ 0,20, LOO,
# residuo y comprobación (rmse y máximo) con los umbrales de «encaje aproximado», ≤ 25 % descartes, no reflejada. El margen nunca entra en el ajuste: confirma (o contradice/es incompatible:
# veredicto negativo) la hipótesis de datum con tolerancia 10 mm de papel; sin lecturas o sin una por eje, `no_comprobada`. Huella `huella_encaje_hoja_puntos@2`
# (incluye comprobación, margen, clase y perfil). Salida `encaje_hoja_puntos@2` con las claves comunes y `envolvente_px`. Ficheros del otro método en la unidad = fallo.
# Clase de exactitud (historia #437, enmienda del ADR 0074): la fija el método, no el producto: cuadrícula = `precisa` (umbrales de arriba, huella `huella_encaje_hoja@1`
# sin cambios), puntos = `aproximada` («encaje aproximado»: LOO ≤ 6 m, residuo ≤ 9 m, comprobación rmse ≤ 6,5 m y máximo ≤ 9 m, ≥ 8 retenidos en ≥ 3 cuadrantes; absolutos,
# perfil `aproximada@1` en la huella). El `encaje.json` es `encaje_hoja_renovacion@2` / `encaje_hoja_puntos@2` con el bloque obligatorio `exactitud` (clase, perfil, rmse_loo_m);
# los `@1` se regeneran con `--todas`. La salida imprime `exactitud: …` con los umbrales y el resumen añade `escritas por exactitud: precisa P, aproximada A`. El lector
# para #306 es `FittedSheetFiles` (`FittedSheetSourcePort`): rechaza los `@1`, una clase ausente, fuera de `precisa`/`aproximada` o que no corresponde al método, sin repetir el valor.
uv run python -m parcel_intel.cli.main catastro-historico encaje <unit_id> [<unit_id> ...] [--todas] [--curated curated/catastro_historico] [--datos data/raw/catastro_historico] [--salida data/derived/catastro_historico]

# Anotaciones «consta / no consta» de los candidatos en las hojas de renovación (historia #306, ADR 0074): uso INTERNO, sin red, sin LLM, sin base. Lee los candidatos
# (--entrada, #128), los `encaje.json` aceptables (--derivado, `FittedSheetSourcePort` de #437; solo `@2`), `hoja.json` de cada unidad (--curated, para la imagen de trabajo
# `<derivado>/<ine>/trabajo/<imagen_sha256>.jpg` de #307) y curated/catastro_historico/<ine>/anotaciones.json (entrada humana bajo la guardia de curated/**; el agente NO anota).
# Formato cerrado: {"municipio", "procedencia": «Dirección General del Catastro, cartografía histórica, Sede Electrónica», "anotaciones": [{candidate_id, hoja (= unit_id), resultado
# consta|no_consta|no_concluyente, fecha_hoja AAAA[-MM[-DD]] dentro del periodo del producto, fecha_acceso, reviewed_by, reviewed_at con zona, huella_hoja (la del encaje),
# huella_candidato (`candidate_fingerprint`), separacion_confirmada (obligatoria en un encaje `aproximada` salvo no_concluyente), nota opcional}]}. Por municipio imprime pares
# candidato-hoja (producto, polígono, hoja, clase de exactitud y ±LOO, aviso si el tramo sale de la envolvente de los puntos de control, huellas a copiar), «sin hoja», el extremo
# documental («consta en AAAA (2R); no consta en AAAA (3R)», nunca fecha de corte ni causa) y el resumen (con hoja, sin hoja, anotados, pendientes, caducadas). Escribe SOLO en
# <derivado>/<ine>/evidencia_anotaciones/ un PNG por par (recorte con el trazado y, si es aproximada, un halo de ± LOO) y manifiesto.json (sha256, producto, hoja, escala; sin
# geometría); la salida no puede estar bajo site/ ni curated/. Sale con 1 con anotaciones caducadas, un candidato u hoja inexistente, un par que no se cruza o un fichero no
# válido; «sin hojas» y «sin candidatos» no son fallo. Sin --municipio sale con 1. La pasada real sobre Colmenar (CA7) es local (`pendiente-local`).
uv run python -m parcel_intel.cli.main anotaciones-catastro-historico --municipio 28043 [--municipio ...] [--sin-evidencia] [--curated curated/catastro_historico] [--entrada data/derived/candidatos/interno] [--derivado data/derived/catastro_historico] [--datos data/raw/catastro_historico]

# Sincronización de bajada de los datos privados (historia #295, ADR 0055 y 0059). La lanza el fundador desde su terminal o, en local, Claude Code solo
# si el fundador se lo pide en esa sesión; ningún workflow ni agente autónomo (ni en Actions ni por iniciativa propia) la ejecuta. Lee con el `gh` del usuario (>= 2.28, sesión de `gh auth login`; el comando no lee ni pasa credenciales)
# todos los catálogos del repo privado, los valida enteros antes de descargar nada (lista blanca de claves, rutas bajo raw/ o derived/, sin titularidad ni
# referencias catastrales; los mensajes nombran fichero, posición y campo, nunca el valor) y baja cada fichero a data/<destino>, comprobando tamaño y sha256 en
# una zona de preparación (data/privados/.preparacion, se borra siempre) antes de colocarlo. Nunca sobrescribe: no sobrescribe un fichero ni un registro
# distintos del catálogo (fallo de esa entrada); uno idéntico que ya estaba cuenta «ya estaba» y solo se baja su procedencia. La procedencia y la entrada
# quedan en data/privados/<id>.json (sin fecha: repetir da los mismos bytes). Una línea `<id>: descargado|ya estaba|saltado|fallo (motivo)` por entrada y
# `resumen: ...`; un fallo no frena las demás y sale con 1. Saltadas: sustituidas y fuentes no pedidas con --fuente.
# Historia #320: `formato: tar` se baja a la zona de preparación, se comprueba su sha256, se rechaza todo miembro que salga de `destino` (`..`, absoluto), sea un enlace simbólico o físico, un
# dispositivo o esté repetido (fallo de la entrada, sin escribir nada), y cada fichero queda bajo data/<destino>/ (todo o nada: un miembro local con otros bytes falla la entrada sin
# escribir ninguno; uno con los mismos bytes no es conflicto); el registro lista los `miembros` (ruta, sha256, tamaño, por ruta) y repetir comprueba cada uno sin descargar. Una entrada con
# `partes` baja y comprueba cada trozo, los concatena en orden y comprueba el fichero entero antes de colocarlo; si falla uno, no queda nada en data/.
# Sin acceso (sin gh, sin sesión, sin permisos): imprime solo «sin acceso al repo de datos privados; nada que hacer» y sale con 0. Si `CI` o `GITHUB_ACTIONS`
# están definidas (aunque vacías), se niega y sale con 1 sin llamar a gh: ningún workflow lo lanza. En local lo lanza el fundador o, si él lo pide en la sesión,
# Claude Code; ningún agente lo lanza por iniciativa propia. El test real (tests/adapters/private_data/test_gh_store_integration.py, `integration` + `fuera_de_ci`)
# se pasa a mano en local con PASO_COMUN_DATOS_PRIVADOS=1.
# Excepción (historia #651, ADR de #649): con `CI` o `GITHUB_ACTIONS` definidas y `GITHUB_REPOSITORY` exactamente `murcialito/paso-comun-datos` (el workflow del propio repo privado) sigue;
# con cualquier otro valor (ausente, otro repo, mayúsculas o espacios) se niega como arriba. Los tres importadores de decisiones (`importar-decisiones`, `importar-decisiones-indicios`, `importar-campo`) usan la misma guarda desde #708 (ADR 0127); `datos-privados subir-paquetes` y `avisos` siguen cerrados con `CI` aunque sea ese repo.
# `--sustituidas <dir>` (historia #1079, hija 2 de #1077; ruta relativa a `--datos`, sin `..`): además de las vigentes, baja las entradas con `sustituido_por` de las fuentes de `--fuente` a `<dir>/<municipio_ine>/<id_entrada>/` con las mismas comprobaciones (sha256, procedencia, registro local); segunda pasada: «ya estaba». Sin `--fuente` sale con 2 sin llamar a `gh`; una sustituida sin `municipio_ine` falla esa entrada. Guardas de `CI` sin cambios.
uv run python -m parcel_intel.cli.main datos-privados sincronizar [--datos data] [--fuente catastro_historico ...] [--sustituidas raw/sustituidas]

# Subir los paquetes de evidencia de los candidatos al repo privado (historia #652, hija B de #649; ADR 0122): por municipio valida los paquetes con la misma barrera que `armar-backoffice`
# (`package_document_problems`, `index_package_problems`, tope de bytes), arma `<id>.tar.gz` reproducible (miembros en la raíz y ordenados, mtime 0, uid/gid 0, modo 0644, gzip sin nombre ni fecha)
# con `id = backoffice-paquetes-<ine>-<AAAAMMDD>-<sha8>` y lo sube. Orden de escritura: release en borrador, adjunto, publicar, `procedencia/backoffice_paquetes/<id>.procedencia.json` y por último
# `catalogo/backoffice_paquetes.json` (su `push` dispara el workflow del repo privado, hija C). La entrada vigente anterior del municipio pasa a `sustituido_por` la nueva. Si el sha256 del tar es el de la
# entrada vigente, imprime `<ine>: sin cambios` y no escribe nada. Una etiqueta que ya existe, un blob del catálogo que cambió entre la lectura y la escritura o cualquier fallo de `gh` es un fallo del
# municipio (texto fijo, sin nombrar el repo ni volcar el `stderr` de `gh`); nunca se sobrescribe ni se borra. Salida: `<ine>: subido <id> (<N> paquetes, <bytes> bytes)`; fallos `FALLO <ine>: …`
# en stderr con solo recuentos (sin nombres de fichero ni `candidate_id`) y sale con 1; el lote sigue con el resto. Solo local: lo lanza el fundador o, si él lo pide en la sesión, Claude Code (ADR 0055 §5,
# enmienda del 2026-11-28); con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) se niega y sale con 1 SIN excepción por `GITHUB_REPOSITORY` y sin llamar a `gh`. Sin acceso (sin `gh`, sin sesión)
# imprime «sin acceso al repo de datos privados» y sale con 1. La fecha sale del reloj de `cli/` y el commit de `git rev-parse HEAD`. La subida real se pasa a mano (`pendiente-local`, CA8 de #652).
uv run python -m parcel_intel.cli.main datos-privados subir-paquetes --municipio 28043 [--municipio ...] [--paquetes data/derived/backoffice/paquetes] [--fuente candidatos|franjas] [--paquetes-franjas data/derived/backoffice/paquetes_franjas]  # con --fuente franjas (#776) sube los paquetes de franjas: valida con la barrera de #774, catálogo backoffice_franjas, destino derived/backoffice/paquetes_franjas/<ine>/; salida `<ine>: subido <id> (<N> paquetes, <bytes> bytes)` o `<ine>: sin cambios`

# Subir al repo privado los paquetes de indicios de una tanda en revisión (historia #989, ADR 0168): `--tanda <id>` (repetible, obligatoria) solo admite tandas en `revision` (otra sale con 2 sin llamar a `gh`); no tiene `--municipio` (los municipios son los de la tanda). Por municipio lee `<--paquetes-indicios-revision>/<ine>/` (por defecto `data/derived/revision/paquetes_indicios`, lo que deja `revision-tanda`), lo valida con la misma barrera que `armar-backoffice` aplica a los indicios y, si su sha256 no es el de la entrada vigente de `catalogo/backoffice_paquetes_revision.json`, publica la release con el adjunto, la procedencia (`procedencia/backoffice_paquetes_revision/<id>.procedencia.json`) y el catálogo, con destino `derived/backoffice/paquetes_indicios_revision/<ine>`. Restricciones: «solo uso interno» y «solo para desplegar el backoffice (ADR 0078)». Misma pieza y misma guarda local que `subir-paquetes` (se niega con `CI` o `GITHUB_ACTIONS`); salida `<ine>: subido <id> (<N> paquetes, <bytes> bytes)`, `<ine>: sin cambios` o `FALLO <ine>: …`, y 1 si algún municipio falla. Solo en una sesión local que pida el fundador. Orden en docs/runbook-backoffice.md, «Tanda en revisión».
uv run python -m parcel_intel.cli.main datos-privados subir-paquetes-revision --tanda <id> [--tanda ...] [--paquetes-indicios-revision data/derived/revision/paquetes_indicios] [--anterior data/derived/backoffice/paquetes_indicios_revision]

# Subir los cruces con infraestructura al repo privado (historia #748, ADR 0131 §4): por municipio lee `<--cruces>/<ine>.json` (el fichero interno de `publicar-discrepancias`, #745) con el mismo lector
# validado y, si su sha256 no es el de la entrada vigente de `catalogo/backoffice_cruces.json`, publica la release `backoffice-cruces-<ine>-<AAAAMMDD>-<sha8>` con el fichero como adjunto (`fichero`, sin tar,
# destino `derived/backoffice/cruces_infraestructura/<ine>.json`), escribe la procedencia y, el último, el catálogo; con el mismo sha256 imprime `<ine>: sin cambios` y no escribe nada. Misma pieza que
# `subir-paquetes`, parametrizada por fuente. Salida: `<ine>: subido <id> (<N> cruces, <bytes> bytes)`; sin fichero o no válido, `FALLO <ine>: …` (texto fijo, sin ids ni km ni rutas) y sale con 1; el lote sigue.
# PASO OBLIGATORIO de la pasada de publicación: lo ejecuta la sesión local de Claude Code, cuando el fundador le pide publicar o republicar, tras `publicar-discrepancias` de un municipio con cruces; no es una
# acción aparte del fundador (ADR 0055 §5, enmienda del 2026-11-28; runbook-backoffice «Subir los cruces con infraestructura»). Con `CI` o `GITHUB_ACTIONS` definidas se niega y sale con 1 sin excepción.
uv run python -m parcel_intel.cli.main datos-privados subir-cruces --municipio 28043 [--municipio ...] [--cruces data/derived/cruces_infraestructura/interno]

# Subir la entrada de publicación de un municipio al repo privado (historia #830, hija A de #823; ADR 0146): arma `publicacion-entrada-<ine>-<AAAAMMDD>-<sha8>.tar.gz` reproducible (misma pieza que
# `subir-paquetes`: miembros ordenados, mtime 0, uid/gid 0, modo 0644, gzip sin nombre ni fecha) cuyo árbol es un espejo de `data/derived/` con los miembros de `PUBLICATION_INPUT_MEMBERS(<ine>)` presentes
# (lista cerrada en `domain/republication.py`; los obligatorios son los de `required_input_members`, los opcionales solo si existen: `candidatos/interno`, `comparacion` y `validacion/medicion.json`) y un
# `manifiesto.json` (`entrada_publicacion@1`: municipio, commit, fecha, miembros con sha256 y bytes, `huella_publicado`). `huella_publicado` (`huella_publicado@2` desde #871; antes `@1`) es el sha256 de lo publicado en
# `--publicado` (`candidatos/<ine>.geojson[.procedencia.json]`, `discrepancias/<ine>.geojson[.procedencia.json]` y la entrada del municipio en `indice.json`) sin lo que depende de las decisiones
# (`revision`, `campo`, `informativo`, el aviso de imágenes entre sus dos textos aprobados, los bloques `revision_indicios`/`indicios_informativos`, la lista de tramos de candidatos y su recuento
# `revision`, las features de `discrepancias/<ine>.geojson` (solo `@2`: un tramo retirado por revisión depende de las decisiones, ADR 0153), las capas `candidatos`/`discrepancias` de la entrada del índice y los otros municipios). Orden de escritura y reglas como `subir-paquetes`: release en borrador, adjunto, publicar,
# procedencia y por último `catalogo/publicacion_entradas.json` (destino `derived/publicacion_entrada/<ine>`); la entrada vigente anterior pasa a `sustituido_por`; mismo sha256 imprime
# `<ine>: sin cambios` y no escribe (el manifiesto lleva commit y fecha, así que otro commit o día es otra entrada). Falta un miembro obligatorio: `FALLO <ine>: entrada incompleta` (texto fijo, sin
# rutas) y no sube nada. Con `--historico` sube también `data/raw/ign_planimetrias` como `publicacion-historico-<AAAAMMDD>-<sha8>.tar.gz` (catálogo `publicacion_historico`, destino
# `raw/ign_planimetrias`, sin `municipio_ine`; salida `histórico: subido <id> (<N> ficheros, <bytes> bytes)`). PASO OBLIGATORIO de la pasada de publicación: lo ejecuta la sesión local de Claude Code,
# cuando el fundador le pide publicar o republicar, tras `publicar-candidatos`/`publicar-discrepancias` del municipio (junto a `subir-cruces`) y con `--historico` cuando cambia la caché; no es una acción
# aparte del fundador ni de ningún workflow (ADR 0146, ADR 0055 §4 y §5). Con `CI` o `GITHUB_ACTIONS` definidas se niega y sale con 1 sin excepción por `GITHUB_REPOSITORY` y sin llamar a `gh`; sin acceso:
# «sin acceso al repo de datos privados». Ninguna salida lleva ids de candidato, referencias catastrales ni rutas. La subida real es de la sesión local cuando el fundador lo pida (`pendiente-local`).
uv run python -m parcel_intel.cli.main datos-privados subir-entrada-publicacion --municipio 28043 [--municipio ...] [--historico] [--derivados data/derived] [--publicado site/datos] [--cache-historico data/raw/ign_planimetrias]

# La pasada de publicación en un solo comando (historia #1096, solo local y solo cuando el fundador la pida): guardas (rama `main`, `HEAD` = `origin/main`, sin cambios en src/, site/ ni curated/), `publicar-discrepancias` y `publicar-candidatos`; si `site/datos` cambia sale con 3 sin subir nada (PR y repetir). Si no, `paquete-evidencia`, armado del despliegue del backoffice (con los indicios del ámbito, en un temporal) y ensayo de `republicar-decisiones` (`sin cambios`); después `subir-paquetes`, `subir-cruces`, `subir-entrada-publicacion` y `--historico`, y `gh workflow run republicar-decisiones.yml -f forzar=true`. Sin `--municipio`, todos los publicados. Un municipio sin `site/datos/discrepancias/<ine>.geojson` ni `curated/indicios/<ine>/` no se ensaya ni sube entrada (`<ine>: sin indicios publicados, no se sube entrada`). Las subidas se pueden repetir: una release ya publicada o en borrador con el mismo adjunto (nombre, tamaño y sha256) se retoma y solo se escribe lo que falte; con otro contenido falla. Un conflicto al escribir el catálogo lo vuelve a leer y reintenta (3 intentos) (historia #1106). Salidas: 0 bien, 1 fallo (con `CI` o `GITHUB_ACTIONS` se niega), 2 tanda no publicada, 3 `site/datos` cambia. No regenera la tubería de detección ni abre PR.
uv run python -m parcel_intel.cli.main pasada-publicacion [--municipio 28043 ...]

# Comprobar sin red que un lote de descarga manual es apto para copiarlo al repo privado (historia #981, hija A de #967, ADR 0167): solo lee `--crudos` (no usa red,
# `gh` ni el repo privado: funciona igual con `CI` definida). `--fuente` es `catastro_shapefile` (lote = cada subdirectorio de `data/raw/catastro_shapefile/`) o
# `lidar_mdt02` (lote único `data/raw/lidar/originales/`, sin `--lote`); sin `--lote` revisa todos, ordenados por nombre. Lista blanca todo o nada: extensiones
# (`.csv`, `.cat`, `.xlsx` fuera, también dentro de un ZIP), enlaces simbólicos, capas y campos de cada `.dbf` a cualquier profundidad (solo cabeceras, nunca valores),
# juegos de volúmenes `.z01` cubiertos por un ZIP unido (nombre, CRC-32 y tamaño del directorio central), procedencia con `url` y `fecha_descarga`, y tar por debajo de
# 4 GiB (FAT32). Los ficheros ocultos se excluyen y se cuentan. Salida: `<fuente>/<lote>: apto (N ficheros, B bytes, K tablas DBF revisadas, V juegos de volúmenes
# cubiertos, H ocultos excluidos)` o líneas `NO APTO <fuente>/<lote>: <ruta>: <motivo>` (rutas, capas y nombres de campo; una ruta con forma de referencia catastral sale
# como `<ruta>`); sale con 1 si algún lote no es apto o no hay lotes, con 2 si `--lote` no es válido.
uv run python -m parcel_intel.cli.main datos-privados comprobar-fuente --fuente catastro_shapefile [--lote 28_14082026 ...] [--crudos data/raw]

# Importar las decisiones del backoffice (historia #418, ADR 0094, que desarrolla el §5 del ADR 0078): lee ficheros `exportacion@1` (ADR 0089 §5) que el
# fundador descarga de /api/exportar a data/raw/backoffice/ y escribe SOLO curated/candidatos/<ine>/revisiones/<alias>.json (formato de la doble revisión, que
# leen `revision-candidatos` y `publicar-candidatos` sin cambios); el fundador abre después la PR de curated/. Lo lanza el fundador en local o, si él lo pide en
# esa sesión, Claude Code; ningún workflow ni agente autónomo lo ejecuta: con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) se niega y sale con 1. Sin red,
# sin LLM, sin reloj. `--municipio` y `--entrada` son obligatorios y repetibles; el municipio del fichero debe casar. Validación entera antes de nada (sin repetir
# valores): tope de 2.000.000 bytes, UTF-8, ningún `@` ni forma de referencia catastral o localizador, claves sin duplicar y en lista cerrada (una `nota` se
# rechaza), solo `aprobado`/`rechazado`, instantes `AAAA-MM-DDTHH:MM:SSZ`, `modalidad` coherente y `resumen` que cuadra. Las huellas deben ser las del fichero
# interno de candidatos de hoy, o las de `<paquetes>/<ine>/indice.json` con `--paquetes-candidatos` (si no, falla el municipio con los candidate_id; sin fichero o sin índice: «sin huellas de candidatos»; ilegible o con el esquema, el municipio, un id o una huella mal: «huellas de candidatos no válidas: <ruta de claves>», nunca el valor; tope de 2.000.000 bytes). Con `CI` o `GITHUB_ACTIONS` definidas solo corre si `GITHUB_REPOSITORY` es exactamente `murcialito/paso-comun-datos` (#708, ADR 0127). `reviewed_at` = `decidido_en` con `+00:00`; `review_note` = «Motivo en el
# registro privado del backoffice (decisión <decision_id>).» en rechazos y desempates. Reimportar fusiona por (alias, candidato): nueva, sin cambios,
# actualizada (la existente es anterior) o conservada (posterior; `aviso`); mismo instante y distinta, fallo. Falla el municipio sin escribir: una revisión
# heredada de revision.json de la misma persona (se retira a mano), un alias que solo cambia en mayúsculas, lo existente no válido o un conjunto que `reconcile`
# rechaza; un régimen o un estado que no casa con la modalidad solo avisa. Todo o nada por municipio (sustitución del directorio revisiones/ con vuelta atrás;
# la zona .revisiones-importando/ se borra siempre). Salida: `<ine>: N decisiones, M ficheros -> <curated>/<ine>/revisiones/` y `  nuevas=… actualizadas=…
# sin_cambios=… conservadas=…`; fallos `FALLO entrada <k>: …` y `FALLO <ine>: …` en stderr y sale con 1. Reimportar el mismo fichero da los mismos bytes.
uv run python -m parcel_intel.cli.main importar-decisiones --municipio 28043 [--municipio ...] --entrada data/raw/backoffice/<fichero>.json [--entrada ...] [--curated curated/candidatos] [--entrada-candidatos data/derived/candidatos/interno | --paquetes-candidatos data/derived/backoffice/paquetes] [--caducadas fallar|informar] [--resumen FICHERO]  # los dos a la vez: sale con 1 sin leer
# Decisiones trasladadas (historia #944, ADR 0164): una exportación con una `modalidad` mayor que su grupo (`doble` con una decisión, `desempate` con dos) solo vale si las copias vigentes que `curated/` traslada a ese elemento (ADR 0148) lo completan, con la misma tabla de coherencia; por persona gana la exportada y la copia no se reescribe (ya está en `curated/`). Si no lo completan, el municipio falla con el mismo mensaje de siempre (`<id>: doble sin exactamente dos decisiones`, sin valores) y no se escribe nada. Igual en `importar-decisiones-indicios`; `importar-campo` no cambia.
# Calificativos (historia #839, ADR 0156): una decisión `rechazado` de la exportación puede traer `calificativos` (clave opcional de `exportacion@1`); se escriben como última clave de la entrada de `revisiones/<alias>.json` y la salida añade `  N con calificativo <id>` por cada calificativo que aparece (sin calificativos, la salida de siempre). No cambian la resolución, la puerta de doble revisión ni la huella.

# Importar las decisiones de indicios del backoffice (historia #566, ADR de #513 §6 y §9; patrón del ADR 0094): lee ficheros `exportacion_indicios@1` que el fundador descarga de
# /api/indicios/exportar (#564) a data/raw/backoffice/ y escribe SOLO curated/indicios/<ine>/revisiones/<alias>.json (formato de #565, que lee `revision-indicios`); el fundador abre después
# la PR de curated/. Lo lanza el fundador en local o, si él lo pide en esa sesión, Claude Code; ningún workflow ni agente autónomo lo ejecuta: con `CI` o `GITHUB_ACTIONS` definidas (aunque
# vacías) se niega con texto fijo y sale con 1 sin leer nada. Sin red, sin LLM, sin reloj. `--municipio` y `--entrada` son obligatorios y repetibles; el municipio del fichero debe casar.
# Validación entera antes de nada (sin repetir valores): tope de 2.000.000 bytes, UTF-8, ningún `@` ni forma de referencia catastral o localizador, claves sin duplicar y en lista cerrada
# (una `nota` se rechaza), solo `aprobado`/`rechazado` (sin `dudoso`), instantes `AAAA-MM-DDTHH:MM:SSZ`, `tramo_id` con `TRAMO_ID_RE`, `modalidad` coherente y `resumen` que cuadra.
# Las huellas (`tramo_sha256`) deben ser `indicio_fingerprint` del fichero publicado de hoy (`--publicado`, por defecto site/datos; formato `indicios_por_tramo@1`): si no, o si un `tramo_id`
# ya no está publicado (o no hay fichero), falla el municipio nombrando los `tramo_id` ordenados, sin huellas, y pide «vuelve a armar el backoffice, decidir y exportar». Conversión:
# `reviewed_at` = `decidido_en` con `+00:00`, `huella_sha256` = `tramo_sha256`, `indicio` = el de la feature publicada actual, `review_note` = el texto fijo con el `decision_id` en
# rechazos y desempates. Reimportar fusiona por (alias, tramo): nueva, sin cambios, actualizada, conservada (con `aviso`) o fallo con el mismo instante y distinta. Todo o nada por
# municipio (sustitución del directorio `revisiones/` con vuelta atrás; `.revisiones-importando/` se borra siempre; un `.revisiones-anterior/` sin `revisiones/` es fallo que pide
# devolverlo a mano). Se niega si `--curated` es un directorio `candidatos` o está dentro de uno; nunca toca `curated/candidatos/`. El régimen sale de --revisoras (el de los candidatos).
# `importar-decisiones` rechaza un `exportacion_indicios@1` por su esquema y a la inversa. Lo común con los candidatos vive en `domain/review_import.py`. Salida como la de `importar-decisiones`.
# Tramo unido (#759, ADR 0133): un `rechazado` cuyo (tramo, huella) es un origen de `union.origenes` se importa (también con --caducadas informar) con el `tramo` y el `indicio` de origen, sin
# reescribirlo; una aprobación sobre un origen sigue caducada o ausente. El Worker lo exporta igual con el `origenes` del índice.
# Calificativo (historia #760, ADR 0134 §7): una aprobación exportada con `calificativos` (lista cerrada: `estrechamiento_requiere_deslinde`, `desplazado_transitable`, `acceso_dificil_sin_ocupacion`, `desdibujado_sin_ocupacion`) llega a la entrada de `revisiones/<alias>.json` con esa clave opcional; con `rechazado` o un valor fuera de la lista, la entrada falla. Añadirlo a una aprobación ya importada cuenta como `actualizadas`. Por municipio imprime `  <n> con calificativo <valor>` si hay alguno.
# Motivo de rechazo (historia #1047, patrón del ADR 0156): un `rechazado` exportado puede traer `motivo`, clave opcional de `exportacion_indicios@1` (sin versión nueva) con un valor de la lista cerrada (`cruce_de_cauce`, `via_o_carretera`, `camino_desplazado`, `tramos_solapados`, `trozo_corto_o_artefacto`, `zona_edificada_o_urbana`, `trazado_no_coincide`, `otro`); con `aprobado`, texto libre o un valor fuera de la lista, el lector rechaza el fichero entero con un motivo fijo que no repite el valor. Llega a la entrada de `revisiones/<alias>.json` como `motivo`, junto al texto fijo de `review_note`; un fichero sin la clave se lee igual y los rechazos de antes se quedan sin motivo (no se reescriben). Añadirlo a un rechazo ya importado cuenta como `actualizadas`. Por municipio imprime `  <n> con motivo de rechazo <valor>` solo por los valores que aparecen (sin motivos, la salida es la de siempre). Interno: ninguna capa publicada lo lleva.
uv run python -m parcel_intel.cli.main importar-decisiones-indicios --municipio 28043 [--municipio ...] --entrada data/raw/backoffice/<fichero>.json [--entrada ...] [--curated curated/indicios] [--revisoras curated/candidatos/revisoras.json] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--caducadas fallar|informar] [--resumen FICHERO]

# Importar las decisiones de franjas del backoffice (historia #775, ADR 0135 §6): lee una `exportacion_franjas@1` (la de `GET /api/franjas/exportar`, #773; esquema cerrado, tope 2.000.000 bytes, UTF-8, sin claves
# repetidas, sin `@`, referencia catastral ni localizador, sin `nota`) y escribe SOLO `<curated>/<ine>/revisiones/<alias>.json` en el formato de #534 (`senal`, `pieza`, `review`, `reviewed_by`, `reviewed_at` = el
# exportado con `+00:00`, `huella_sha256` = `franja_sha256`, `review_note` = el texto fijo con el `decision_id` en rechazos y desempates). Valida antes de escribir, sin repetir valores. Las huellas vienen del
# `indice.json` de los paquetes (`--paquetes-franjas`, ADR 0127, repo privado) o de los ficheros internos de hoy (`--capas`, `--estrechamiento`, `--ocupacion`, `--parcela-franja`, como `revision-franja`); las dos
# fuentes a la vez salen con 1 sin leer. Una huella distinta o una pieza que ya no está falla el municipio nombrando los `franja_id` ordenados, sin huellas; `--caducadas informar` las salta y las cuenta (#709).
# Reimportar fusiona por (alias, `franja_id`) con `merge_by_instant`; todo o nada por municipio (sustitución de `revisiones/` con vuelta atrás). Se niega con `CI` o `GITHUB_ACTIONS` definidas salvo con
# `GITHUB_REPOSITORY` igual a `murcialito/paso-comun-datos` (#708), y si `--curated` es o está dentro de `candidatos`, `indicios` o `campo`. `--resumen` escribe un `resumen_importacion@1` con importador `franjas` e
# ids `franjas/<senal>/<pieza>`, que `cuerpo-pr-decisiones` acepta. `importar-decisiones-indicios` rechaza un `exportacion_franjas@1` por su esquema y a la inversa. Solo el fundador, en local, o el workflow del repo privado (`exportar-decisiones` lo llama también, por municipio con franjas y con `--paquetes-franjas`, #857); sin red, reloj ni LLM.
uv run python -m parcel_intel.cli.main importar-decisiones-franja --municipio 28043 [--municipio ...] --entrada data/raw/backoffice/<fichero>.json [--entrada ...] [--curated curated/franjas] [--revisoras curated/candidatos/revisoras.json] [--paquetes-franjas data/derived/backoffice/paquetes_franjas | --capas data/derived --estrechamiento ... --ocupacion ... --parcela-franja ... --retirados data/derived/retirada/interno --publicado site/datos] [--caducadas fallar|informar] [--resumen FICHERO]  # los dos orígenes a la vez: sale con 1 sin leer

Desde #785 (ADR 0138 §6) las entradas de `exportacion_franjas@1` con id `retirado/<pieza>/<k>` (trozos retirados por #416 con señal de franja) no van a `revisiones/` sino a `curated/franjas/<ine>/retirados/<alias>.json` (`{municipio, retirados: [{pieza, trozo, review, reviewed_by, reviewed_at, huella_sha256, review_note}]}`): un registro interno que no publica nada, sin km, líneas, coordenadas ni motivos. `revision-franja`, `publicar-franja` y `publicar-discrepancias` no lo leen; solo `paquete-franjas` (para quitar de la cola lo ya decidido). Las huellas de los trozos salen del mismo `indice.json` o, en local, de `--retirados` y `--publicado` (por defecto `data/derived/retirada/interno` y `site/datos`; solo se leen si la exportación trae trozos; con `--paquetes-franjas` van excluyentes). Una huella distinta o un trozo que ya no está falla el municipio nombrando los ids ordenados (`retirado/<pieza>/<k>`), sin huellas; `--caducadas informar` los salta. Todo o nada por municipio sobre `revisiones/` y `retirados/` a la vez. `--resumen` da ids `franjas/retirado/<pieza>/<k>`, que `cuerpo-pr-decisiones` presenta como «registro interno, no publica nada».

# Exportación con raíces de tanda (historia #1078, hija 1 de #1077): `GET /api/indicios/exportar` y `GET /api/campo/exportar` admiten `raices_tanda=1` (exacto) y, con un mapa `traslados_tanda@1` válido, emiten además la raíz de R2 de cada copia de tanda efectiva (id y huella de origen, `decision_id` real; el registro raíz de campo no lleva `indicio`). Sin el parámetro, o con otro valor, nada cambia. Aún no hay comando que las importe (hija `cerrar-tanda`).
# Importar las comprobaciones de campo del backoffice (historia #658, ADR 0123 §6): lee una `exportacion_campo@1` (la de `GET /api/campo/exportar`, #656; esquema cerrado, tope 2.000.000 bytes,
# UTF-8, sin claves repetidas) y escribe SOLO `<curated>/<ine>/<alias>.json` en formato `campo@1` (#655), un fichero por revisora: `registrado_en` = el exportado con `+00:00`, `indicio` = el de la feature
# publicada actual (`--publicado`), nunca `nota`, `fotos`, nombres de foto ni `comprobado_en`. Valida antes de escribir, sin repetir valores: claves de más (también esas tres), `@` fuera del valor
# de `esquema`, forma de referencia catastral, localizador, DNI/NIE/NIF, correo o sociedad en cualquier cadena (antes de la forma de cada campo), resultado fuera de lista, mes sin forma, instante que no es
# `AAAA-MM-DDTHH:MM:SSZ`, `id` sin la forma de su colección, `indicio` ausente en indicios o presente en candidatos, dos registros de la misma (revisora, colección, id), municipio que no casa o `resumen` que no
# cuadra. La huella de cada registro debe ser la actual: `indicio_fingerprint` del fichero publicado y `candidate_fingerprint` del fichero interno (`--entrada-candidatos`) o la huella del `indice.json` de los paquetes (`--paquetes-candidatos`, ADR 0127); si no, o si el elemento ya no
# está, falla el municipio nombrando las parejas (colección, id) ordenadas, sin huellas, y pide «vuelve a armar el backoffice, registrar y exportar». Reimportar fusiona por (colección, id) con
# `merge_by_instant` sobre `registrado_en`: nueva, sin cambios, actualizada, conservada (con `aviso`) o fallo con el mismo instante y contenido distinto; reimportar lo mismo da los mismos bytes. Todo o nada
# por municipio (sustitución del directorio `<ine>/` con vuelta atrás; `.campo-importando/` se borra siempre; un `.campo-anterior/` sin su destino es fallo que pide devolverlo a mano). Se niega con
# `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) sin leer nada, salvo con `GITHUB_REPOSITORY` exactamente `murcialito/paso-comun-datos` (#708), y si `--curated` es o está dentro de un directorio `candidatos` o `indicios`; nunca toca `curated/candidatos/` ni `curated/indicios/`.
# Salida: `<ine>: N registros, M ficheros -> <curated>/<ine>/`, `  nuevas=… actualizadas=… sin_cambios=… conservadas=…` y `  fotos: K registros con foto en el registro privado (umbral 50; ADR de #514 §7)`;
# con K >= 50 añade `  REVISAR el almacenamiento de las fotos (ADR de #514 §7)` sin salir con 1. Sale con 1 si falla una entrada o un municipio. Solo el fundador, en local, o el workflow del repo privado; sin red, reloj ni LLM.
uv run python -m parcel_intel.cli.main importar-campo --municipio 28043 [--municipio ...] --entrada data/raw/backoffice/<fichero>.json [--entrada ...] [--curated curated/campo] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--entrada-candidatos data/derived/candidatos/interno | --paquetes-candidatos data/derived/backoffice/paquetes] [--caducadas fallar|informar] [--resumen FICHERO]  # los dos a la vez: sale con 1 sin leer

# Importación tolerante a caducadas (historia #709, hija A2 de #707), común a los tres importadores. `--caducadas fallar` (por defecto) es el comportamiento de siempre: una decisión con huella distinta o un elemento que ya no existe tumba el municipio entero. `--caducadas informar` las salta tras validar el fichero entero y antes de choques y fusión, y las lista: añade a la salida `  caducadas=<n> ausentes=<n>` por municipio; cualquier otro fallo de validación sigue tumbando el municipio. Si no queda ninguna, el municipio se importa con 0 ficheros. No cambia el código de salida (0 sin fallos, 1 si falla un municipio).
# `--resumen FICHERO` escribe un `resumen_importacion@1` (importador, y por municipio: estado importado|fallo, nuevas, actualizadas, sin_cambios, conservadas, ficheros, caducadas, ausentes; ids de `candidate_id`, `tramo_id` o `candidatos|indicios/<id>`; sin huellas, notas ni alias). Se escribe aunque falle algún municipio (con recuentos a 0 y sin motivo), pero no si el uso es incorrecto. Sale con 1 sin leer si el fichero cae bajo `site/` o `curated/`.
# Cuerpo de la PR de decisiones: lee los resúmenes y escribe el cuerpo (texto fijo, recuentos e ids; máx. 200 ids por lista y «y N más»; ≤ 60.000 caracteres; sin `@`, referencias catastrales ni localizadores). Sale con 1 si un resumen no vale, la barrera salta o `--salida` está bajo `site/` o `curated/`. Sin red ni guarda de entorno: no lee nada privado.
uv run python -m parcel_intel.cli.main cuerpo-pr-decisiones --resumen resumen-candidatos.json [--resumen ...] --commit <40 hex de main> --salida cuerpo-pr.md

# Republicar tras las decisiones (historia #831, hija B de #823, ADR 0146): por municipio y EN SECUENCIA (comparten `indice.json`) comprueba la entrada de publicación (`<entradas>/<ine>/` con `manifiesto.json` y el espejo de
# `data/derived/`, de `subir-entrada-publicacion`; miembros y sha256), compara `huella_publicado` del manifiesto con `site/datos` (vale `@2` o, para entradas antiguas, `@1`), ensaya `publicar-candidatos` (solo si el municipio es `verificado` en
# `CADASTRE_MUNICIPALITIES` y la entrada trae `candidatos/interno`) y `publicar-discrepancias` sobre una COPIA de `site/datos` en un temporal (con `--cruces` y `--retirados` también en el temporal: `data/derived/` no
# cambia; `curated/` del checkout), y solo escribe en `site/datos` la lista blanca: `revision`, `campo`, `informativo`, el aviso de imágenes entre sus dos textos aprobados, los bloques `revision_indicios` e
# `indicios_informativos` de la procedencia, altas y bajas de tramos a verificar (los que siguen, iguales salvo `revision`), el borrado de `candidatos/<ine>.geojson[.procedencia.json]` sin aprobados (`no_approved`) y las
# entradas del municipio en `indice.json` (su `bbox` no cuenta: lo cambian los candidatos o el conjunto de indicios). Indicios (historia #871, ADR 0153 §4): con la colección revisable del ensayo
# y los rechazos vigentes de `<curated>/indicios` sobre ella, admite que desaparezca un tramo solo con su rechazo vigente y que reaparezca uno cuyo rechazo dejó de estarlo; lo publicado antes y
# después es la revisable menos `retirados_por_revision` tramos con la misma huella (si no, `huella_distinta`); las que siguen, iguales y en su orden (si no, `fuera_de_lista_blanca`). Reloj inyectado que lanza: un `today()` hace fallar el municipio con `reloj`. Salida: `<ine>: republicado (N ficheros; revisados R,
# retirados por revisión W, informativos I, marcas de campo F, tramos a verificar T)`, `<ine>: sin cambios` o, en stderr, `FALLO <ine>: derivados distintos de los publicados (<motivo>)` con motivo `entrada_ausente`,
# `entrada_incompleta`, `entrada_desactualizada`, `publicacion_fallida`, `huella_distinta`, `fuera_de_lista_blanca`, `fecha_consulta` o `reloj`. Un fallo no frena a los demás (esos sí se escriben); sale con 1 si falla alguno.
# `--resumen` escribe `republicacion@2` (por municipio: estado, motivo, ficheros y recuentos; sin ids ni rutas; no puede estar bajo `site/` ni `curated/`). Sin red, privado, LLM ni guarda de entorno.
uv run python -m parcel_intel.cli.main republicar-decisiones --municipio 28043 [--municipio ...] [--entradas data/derived/publicacion_entrada] [--cache-historico data/raw/ign_planimetrias] [--publicado site/datos] [--curated curated] [--resumen FICHERO]
# Cuerpo de la PR de republicación: texto fijo y recuentos con la misma barrera que `cuerpo-pr-decisiones` (sin `@`, referencias catastrales, localizadores ni ids). Sale con 1 si el resumen no vale o las rutas caen bajo `site/` o `curated/`.
uv run python -m parcel_intel.cli.main cuerpo-pr-republicacion --resumen resumen.json --commit <40 hex de main> --salida cuerpo-pr.md

# Workflow `republicar-decisiones` (historia #832, hija C de #823, ADR 0146): plantilla en `docs/plantillas/paso-comun-datos/republicar-decisiones.yml` (+ `comprobar-rutas-republicacion.sh`), que la sesión local copia al repo privado solo cuando el fundador lo pide. Se dispara al terminar «Exportar decisiones», con cada push de `catalogo/publicacion_entradas.json` o `catalogo/publicacion_historico.json` y a mano (`forzar`); ejecuta `datos-privados sincronizar --fuente publicacion_entradas --fuente publicacion_historico`, `republicar-decisiones` y `cuerpo-pr-republicacion`, y la GitHub App de ADR 0127 abre una PR (rama `republicacion-decisiones`) con solo `site/datos/**`. No añade comandos.

# Armar el despliegue del backoffice con datos (historia #436, ADR 0078 §6 y 0080): en LOCAL, copia byte a byte `wrangler.toml`, `package.json`, `src/` y `public/` de
# --worker y añade `public/paquetes/<ine>/` (índice y paquetes de `paquete-evidencia`) en --salida (INTERNO: fuera de git; se niega, sin leer nada, bajo `site/` o dentro de
# `infra/`, o si los activos de origen ya traen `paquetes/`). Antes de escribir pasa `package_document_problems` a cada paquete y al índice, el tope de bytes por paquete y la
# comprobación índice ↔ paquetes (`fichero` existe y no sobra ninguno; `candidate_id`, `municipio` y `candidate_sha256` casan); límites de Workers Free (20.000 ficheros, 25 MiB
# por fichero). Todo o nada (zona de preparación y sustitución del directorio entero; el anterior queda intacto) y reproducible byte a byte. Sale con 1 nombrando fichero y ruta
# de clave, nunca el valor; sin --municipio, o con un municipio sin paquetes (pide `paquete-evidencia`), también. Sin red ni LLM; ningún workflow lo ejecuta ni despliega.
# Después, el fundador despliega desde el directorio armado: `npx wrangler@4.169.1 deploy` (docs/runbook-backoffice.md §11). Orden: `paquete-evidencia` → `armar-backoffice`.
# Paquetes de indicios en el armado (historia #563, ADR 0107): `--municipio-indicios <ine>` (repetible) y `--paquetes-indicios` (por defecto data/derived/backoffice/paquetes_indicios, la
# salida de `paquete-indicios`) copian `public/paquetes-indicios/<ine>/` en el MISMO armado todo o nada, con la misma validación (`indicio_package_problems` a cada paquete y al índice, tope de
# 2.000.000 bytes, casación índice ↔ paquetes por `tramo_id`, `municipio` y `tramo_sha256`). Basta uno de `--municipio` o `--municipio-indicios`; sin ninguno sale con 1; un municipio sin paquetes
# de indicios pide `paquete-indicios`; unos activos de origen con `public/paquetes-indicios` salen con 1. Orden: `paquete-indicios` → `armar-backoffice`.
# Cola y ficha de los indicios (historia #567): páginas `/indicios` y `/ficha-indicio` (`js/paquete-indicio.js`, `cola-indicios.js`, `vista-*-indicio*.js`, `pagina-*-indicio*.js`; roots `ficha-indicio.js` e `inicio-indicios.js`),
# ciegas (solo `GET /api/indicios/mis-decisiones`) y con dos botones; los textos nuevos están en `domain/indicio_review_texts.py` (`INDICIO_REVIEW_TEXTS`, copia en `TEXTOS_INDICIOS` de `config.js`).
# `armar-backoffice --municipio-indicios` sale con 1 sin escribir nada mientras `INDICIO_REVIEW_TEXT_VALIDATION` (marca del fundador) no lleve la huella vigente. Capturas locales: `test/capturar-indicio.mjs`.
# Historia #774 (ADR 0135 §5 y §7): `--municipio-franjas <ine>` (repetible; basta uno de los tres) copia `public/paquetes-franjas/<ine>/` (el `indice.json` y `<señal>/<pieza>.json`) en el mismo armado, todo o nada.
# Antes pasa `strip_package_problems` a cada paquete y al índice, aplica el tope de 2.000.000 bytes por fichero y comprueba la casación índice ↔ paquetes (`franja_id`, `municipio`, `franja_sha256`, `fichero`); un
# municipio sin directorio pide `paquete-franjas`. Sale con 1 sin escribir nada mientras `STRIP_REVIEW_TEXT_VALIDATION` (marca del fundador sobre `STRIP_REVIEW_TEXTS`) no lleve la huella vigente. Unos activos de
# origen con `public/paquetes-franjas` salen con 1. Orden: `paquete-franjas` → `armar-backoffice`. Páginas nuevas: `/franjas?municipio=<ine>` y `/ficha-franja?municipio=<ine>&id=<señal>/<pieza>`; capturas locales: `test/capturar-franja.mjs`.
# Historia #746: si `<paquetes-indicios>/<ine>/cruces.json` existe, `armar-backoffice` lo valida (`indicio_crossings_problems`, tope y casación con el índice: mismo `municipio` y todo `tramos` en el índice;
# no cuenta como paquete en la casación índice ↔ paquetes) y lo copia a `public/paquetes-indicios/<ine>/cruces.json`; uno que no valga rechaza el armado entero.
# Historia #1011 (ADR 0169 §4): lo mismo con `<paquetes-indicios>/<ine>/cauces.json` (`cruces_cauce_backoffice@1`, formato de #1010): se separa de los paquetes como `cruces.json`, se valida con `watercourse_crossings_problems` (lista
# blanca exacta, tope de 200 000 bytes) y casa con el índice (mismo `municipio` y todo `tramos` en el índice); uno malo (no JSON, `tramo_id` fuera del índice, otro municipio, de más de 200 000 bytes) rechaza el armado con su motivo fijo
# (`cauces.json: …`) y no se escribe nada (acepta `@1` y `@2`, #1023); uno válido se copia a `public/paquetes-indicios/<ine>/cauces.json`. La misma barrera usa `datos-privados subir-paquetes-revision` (`indicio_package_set_problems`).
# Historia #1024 (ADR 0172): lo mismo con `<paquetes-indicios>/<ine>/grupos.json` (`grupos_tramos_backoffice@1`): se separa de los paquetes, se valida con `indicio_groups_problems` (lista blanca exacta, `largo` distinto de `corto`, ningún tramo en dos grupos, tope de 200 000 bytes)
# y casa con el índice (mismo `municipio`, `largo` y `corto` en el índice); uno malo rechaza el armado con su motivo fijo (`grupos.json: …`, sin valores) y no se escribe nada; uno válido se copia a `public/paquetes-indicios/<ine>/grupos.json`. La misma barrera usa `datos-privados subir-paquetes-revision`.
# Historia #987 (ADR 0168): el despliegue lleva `public/ambito.json` (`ambito@1`), derivado de `domain/scope.py` con `domain/backoffice_scope.py`: todas las tandas `publicada` en el orden de `SCOPE_BATCHES`
# y sus municipios en el de `SCOPE_MUNICIPALITIES`, cada uno con `ine`, `nombre` (límite del IGN), `provincia`, `comunidad` y `colecciones` (`candidatos`, `indicios`, `franjas`: las de los paquetes copiados).
# Siempre los mismos bytes. El Worker lo lee (`config.js` ya no lleva municipios). Un `--municipio`, `--municipio-indicios` o `--municipio-franjas` que no está en una tanda incluida sale con 1 sin escribir nada
# («fuera del ámbito del despliegue»); igual unos activos de origen con `public/ambito.json`. Se valida con una lista blanca exacta (tope de 64 KiB) antes de escribir; el Worker aplica las mismas reglas al cargarlo.
# Historia #1044 (hija B de #1037, ADR 0175): `<paquetes-indicios-revision>/<ine>/traslados_tanda.json` (`traslados_tanda@1`, lo escribe `trasladar-tanda`) se separa de los paquetes como `cauces.json`; el armado lo valida (`tanda_transfer_problems`, tope `TANDA_TRANSFER_MAX_BYTES` y `tanda_transfer_index_problems` contra el índice; mensajes `traslados_tanda.json: …` sin valores) y lo escribe, con los mismos bytes, en `public/traslados/tanda/<ine>.json` (nunca en `paquetes-indicios/<ine>/`), con lo que cambia la huella del despliegue. Mapa en un municipio publicado, o junto a un `traslados_backoffice@1` del mismo municipio: falla el armado sin escribir nada. `datos-privados subir-paquetes-revision` aplica la misma barrera antes de subir. Imprime `municipios con traslados de tanda: N` (sin ids) si hay alguno; sin mapa, todo queda como antes.
uv run python -m parcel_intel.cli.main armar-backoffice [--municipio 28043 ...] [--municipio-indicios 28043 ...] [--municipio-franjas 28043 ...] [--tanda <id> ...] [--paquetes-indicios-revision data/derived/revision/paquetes_indicios] [--paquetes data/derived/backoffice/paquetes] [--paquetes-indicios data/derived/backoffice/paquetes_indicios] [--paquetes-franjas data/derived/backoffice/paquetes_franjas] [--worker infra/revision-worker] [--salida data/derived/backoffice/despliegue]

# Historia #988 (ADR 0168): `--tanda <id>` (repetible) mete en el despliegue los paquetes de indicios de una tanda en `revision` (solo `revision`: una tanda en `preparacion` o `publicada` sale con 2 y `REVIEW_SCOPE_REFUSED`).
# Sus municipios entran en `ambito.json` con `estado: "revision"` y `colecciones: ["indicios"]`, y sus paquetes (de `--paquetes-indicios-revision`, por defecto `data/derived/revision/paquetes_indicios`, lo que deja
# `revision-tanda`) en `public/paquetes-indicios/<ine>/`, con la misma barrera que los del piloto (marca de los textos de indicios incluida). Sin `--tanda`, no entra nada de la tanda. Sin traslados de `curated/` para ellos. Basta `--tanda` como único tipo de paquete.
# Un `--municipio*` de una tanda sin publicar sigue saliendo con 2 (guarda de #963).

# Preparar el despliegue del backoffice sin desplegar (historia #651, ADR de #649): genera en proceso los paquetes de indicios de lo publicado (`--publicado`, como `paquete-indicios`), arma `--salida`
# Historia #987 (ADR 0168): como `armar-backoffice`, el despliegue lleva `public/ambito.json` (`ambito@1`) con las tandas publicadas y sus municipios, que entra en la huella (cambia una vez). Un municipio pedido que no está
# en una tanda incluida sale con 4 `FALLO armado: fuera del ámbito del despliegue` antes de generar nada y la salida anterior intacta.
# con el mismo caso de uso que `armar-backoffice` (sin cambiarlo) y calcula la huella `huella_despliegue@1` (sha256 de `<ruta>\t<sha256>\n` ordenadas, sin `.wrangler/`). Ni despliega ni llama a Wrangler,
# Cloudflare, la red o un LLM; no lleva guarda de entorno (lo lanzan el fundador, una sesión local o el workflow del repo privado). Hace falta algún tipo de paquete: `--municipio <ine>` (repetible) o
# `--todos-los-paquetes` (los municipios con índice bajo --paquetes), y `--municipio-indicios <ine>` o `--indicios-ambito` (los del hito); `--todos-los-paquetes` excluye `--municipio` y `--indicios-ambito` excluye
# `--municipio-indicios`. Los municipios sin indicios publicados se dejan fuera del armado sin fallar. `--estado` (opcional) lee un `estado_backoffice@1` (solo lectura: lo escribe el workflow privado) y
# `cambios: no` si su huella es la actual; sin fichero, `cambios: si`. `--resumen` escribe `preparacion_backoffice@1` (JSON canónico; nunca bajo `site/`). Salida: `huella: <64 hex>`, `cambios: si|no`,
# `candidatos: <ine,…> (<n> ficheros)`, `indicios: <ine,…> (<n> ficheros)`, `sin indicios publicados: <ine,…>` y `total: <n> ficheros, <n> bytes`; nunca ids de candidato, nombres de fichero ni valores.
# Salidas: 0 bien; 1 uso (sin tipo de paquete, exclusiones, código que no tiene 5 dígitos, --salida bajo `site/` o dentro de `infra/`, --resumen bajo `site/`), sin leer paquetes; 3 `FALLO generacion <ine>`
# (fichero publicado ilegible o en el formato anterior), sin armar; 4 `FALLO armado: <N> problemas en candidatos|indicios de <ine>` y la salida anterior intacta (el detalle, con `armar-backoffice` en local);
# 5 `FALLO estado: <campo>: <motivo>` sin repetir el valor. Orden: `paquete-evidencia` → `preparar-despliegue-backoffice` → despliegue.
# Historia #988 (ADR 0168): `--tandas-revision` (todas las tandas en `revision` de la tabla) y `--tanda <id>` (repetible, solo en `revision`; otra sale con 2) arman además los paquetes de indicios de esas tandas desde `--paquetes-indicios-revision`
# (por defecto `data/derived/backoffice/paquetes_indicios_revision`, donde los deja `datos-privados sincronizar`). Un directorio `<ine>/` cuyo INE no es de una tanda en revisión no se copia ni falla: el resumen lo cuenta en `ignorados_revision`.
# Si falta el directorio de un municipio de una tanda en revisión, sale con 4 y el despliegue anterior queda intacto. Con ellas, el resumen lleva `municipios_revision` (ordenados) e `ignorados_revision`, y la salida `revision: <ine,…> (<n> ficheros; <n> ignorados)`;
# sin ellas, el resumen y el despliegue son los de siempre byte a byte. `--tandas-revision` basta como único tipo de paquete.
# `--cruces` (historia #746, por defecto `data/derived/backoffice/cruces_infraestructura`, el destino de la sincronización del repo privado) es el directorio del fichero interno de cruces; con él los paquetes
# de indicios llevan `cruces.json` (ver `paquete-indicios`) y `huella_despliegue@1` cambia cuando cambia. Sin fichero o desfasado, despliega como antes. Imprime `cruces con infraestructura: <n> (<n> municipios
# sin cruces por aviso)` solo si hay cruces o avisos: solo recuentos.
# Historia #942 (ADR 0164): `armar-backoffice` y `preparar-despliegue-backoffice` aceptan `--curated` (por defecto `curated`, solo lectura) y leen de él los traslados de `trasladar-revisiones`
# (`curated/{indicios,candidatos}/<ine>/traslados/`) y las revisiones y comprobaciones de campo. Escriben `public/traslados/<indicios|candidatos>/<ine>.json` (`traslados_backoffice@1`, interno: el Worker
# reserva `/traslados` y no lo sirve) con las copias que `transferred_*` llevan a un elemento del índice desplegado: destino (id, huella), alias, decisión, instante, calificativos y origen raíz; las
# comprobaciones de campo en `campo`. Sin copias en un municipio y una colección no hay fichero. Un traslado mal formado o incoherente con el índice (origen sin revisión, destino no presente, indicio
# distinto, destino repetido) o una copia sin instante rechaza el armado (4, `FALLO armado: <N> problemas en traslados de <ine>`; en `armar-backoffice`, `FALLO traslados <ine>/<colección>: <motivo fijo>`),
# sin valores y con el despliegue anterior intacto. La huella cubre el fichero. Salida: `traslados: <d> decisiones y <c> comprobaciones en <m> municipios`, solo si hay alguno. Las plantillas del privado
# no cambian: corren desde la raíz del público, donde `curated/` es el de por defecto.
# Historia #1011 (ADR 0169 §4): los paquetes de indicios que genera llevan `cauces.json` (ver `paquete-indicios`); `huella_despliegue@1` cambia una vez en los municipios con algún cruce de cauce y es la de antes en los demás. Imprime `cruces de cauce:
# Historia #1024 (ADR 0172): los paquetes que genera llevan además `grupos.json` (ver `paquete-indicios`); la huella cambia una vez en los municipios con algún grupo y es la de antes en los demás. Imprime `grupos de tramos: <n> en <m> municipios (<k> ambiguos)` solo si hay alguno (o algún aviso): solo recuentos.
# <n> tramos en <m> municipios` (con `(<k> municipios sin cruces por aviso)` si hay avisos) solo si hay alguno o algún aviso: solo recuentos.
# `--paquetes-franjas` (historia #776, por defecto `data/derived/backoffice/paquetes_franjas`, destino de la sincronización de `backoffice_franjas`) incluye en el armado todos los municipios con `indice.json` bajo ese directorio (las franjas no dependen de lo publicado: un municipio sin indicios publicados se arma igual). Sin directorio, huella y salida como antes. Imprime `franjas: <ine,…> (<n> ficheros)`; un paquete que no vale sale con 4 (`FALLO armado: <N> problemas en franjas de <ine>`).
uv run python -m parcel_intel.cli.main preparar-despliegue-backoffice [--municipio 28043 ... | --todos-los-paquetes] [--municipio-indicios 28043 ... | --indicios-ambito] [--tandas-revision] [--tanda <id> ...] [--paquetes-indicios-revision data/derived/backoffice/paquetes_indicios_revision] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--paquetes data/derived/backoffice/paquetes] [--paquetes-indicios data/derived/backoffice/paquetes_indicios] [--worker infra/revision-worker] [--salida data/derived/backoffice/despliegue] [--cruces data/derived/backoffice/cruces_infraestructura] [--paquetes-franjas data/derived/backoffice/paquetes_franjas] [--estado estado_backoffice.json] [--resumen resumen.json]

# Historia #988 (ADR 0168): produce en local los paquetes de indicios de una tanda en `revision`, sin `publicar-*` ni tocar `site/` ni `curated/`. Interno; sin red ni LLM. Con `--tanda <id>` (obligatoria; una tanda que no está en
# `revision` sale con 2 y `REVIEW_SCOPE_REFUSED`) monta, por municipio y en este orden, los casos de uso de `publicar-capas` (`vias_pecuarias` y `camino_actual`), `publicar-discrepancias` y `paquete-indicios`, con TODAS las salidas bajo `--salida`
# (por defecto `data/derived/revision`): `datos/{discrepancias,vias_pecuarias,camino_actual}/<ine>.geojson` (con su `.procedencia.json`), `revisables/`, `cruces/`, `retirados/` y `paquetes_indicios/<ine>/`. Una `--salida` bajo `site/`, `curated/` o
# `infra/` sale con 1 sin escribir nada. Las entradas (`--entrada`, `--interno`, `--comparacion`, `--serie`, `--capas`, `--curated-historico`, `--cache-historico`, `--curated-vias`, `--tramos`, `--zona-edificada`, `--planeamiento-trozos`,
# `--red-ign-trozos`, `--revisiones-indicios`, `--revisoras`, `--campo`) tienen los mismos valores por defecto que `publicar-discrepancias`; las lecturas de `curated/` son de solo lectura y, para una tanda sin publicar, no traen nada. Si al municipio le falta una entrada
# (una capa, el manifiesto de comparación o la serie v3), falla con su motivo fijo en `FALLO <ine>: <fase>: <motivo>` y no sigue a la fase siguiente (sale con 1); no se inventa nada. Salida: `<ine>: <n> paquetes -> <salida>/paquetes_indicios/`.
# Historia #1011 (ADR 0169 §2 y §4): `revision-tanda` publica además `servidumbre_cauces` bajo `<salida>/datos/` (accesorio: sin capa derivada no escribe nada y un fallo es un aviso fijo `AVISO <ine>: capa de cauces: …`, no un fallo), calcula la señal
# con la capa publicada ahí y escribe `<salida>/paquetes_indicios/<ine>/cauces.json` (ver `paquete-indicios`). Si el municipio tiene algún `cruce_cauce`, escribe además el fichero interno de #1009 en `<salida>/cruces_cauce/interno/<ine>.json` e imprime
# `<ine>: N tramos con cruce de cauce -> <salida>/cruces_cauce/`.
# Historia #1024 (ADR 0172): calcula también `<salida>/paquetes_indicios/<ine>/grupos.json` (ver `paquete-indicios`) e imprime `<ine>: <n> grupos de tramos (<k> ambiguos)` por municipio y, si hay alguno, `grupos de tramos: <n> en <m> municipios (<k> ambiguos)`.
# Orden: capas internas del lote (`resumen-tanda`) → `revision-tanda` → `armar-backoffice --tanda`.
uv run python -m parcel_intel.cli.main revision-tanda --tanda <id> [--salida data/derived/revision] [--entrada data/derived/discrepancias/publicable] [--interno data/derived/discrepancias/interno] [--comparacion data/derived/comparacion_indicios] [--serie data/derived/comparacion_serie_indicios] [--capas data/derived] [--curated-historico curated/historico] [--curated-vias curated/vias_pecuarias] [--tramos data/derived/tramos_indicio/interno]

# Pasada del piloto en los 7 municipios (historia #512): sin comando nuevo. `docs/runbook-piloto-candidatos.md` fija el orden (capas previas → `catastro-caminos` → `discrepancias` → `candidatos-corte` →
# `imagenes-comparacion` → `paquete-evidencia` → `armar-backoffice`), la tabla de municipios (comparada por test con `CADASTRE_MUNICIPALITIES`), la verificación por paso y la plantilla de
# resultados («Pasada local del piloto (#512)» en REGISTRY.md, solo recuentos). La pasada real con Catastro es local y del fundador (`pendiente-local`); nada de los `pendiente_local` se publica.

# Paquete de evidencia por indicio publicado para el backoffice (historia #563, ADR 0107, que desarrolla para los indicios los ADR 0078, 0080 y 0097): en LOCAL y por lotes, un fichero
# `paquete_indicio@1` por feature de `site/datos/discrepancias/<ine>.geojson` (formato `indicios_por_tramo@1`; nombre `<tramo_id>.json`, el `id` publicado: id público de tramo o, sin eje, el del
# indicio con su `-N`) y un `indice.json` (`indice_paquetes_indicios@1`, en el ORDEN del fichero publicado) en <salida>/<ine>/ (INTERNO: fuera de git y nunca bajo `site/`; `--salida` en
# `site/` o dentro sale con 1 sin leer ni escribir nada). Solo lee LO PUBLICADO (`--publicado`: discrepancias y, para el entorno, vias_pecuarias y camino_actual): ni informe interno, ni Catastro,
# ni SIGPAC, ni el fichero `ti-…`. `tramo_sha256` = `indicio_fingerprint` (`huella_indicio@1`: sha256 de una lista blanca de campos sustantivos —geometría, km, tipo, confianza, criterio, fuentes de
# la evidencia, valores de la convergencia, estado jurídico y franja/periodo de las imágenes—; un retoque de texto, URL, atribución, fecha de descarga, `ids_anteriores` o una clave nueva NO la cambia).
# Cada paquete lleva `esquema`, `municipio`, `nombre_municipio`, `tramo_id`, `indicio`, `tramo_sha256`, `metodo_huella`, `aviso`, `atribucion`, `procedencia` de la colección, `geometria` y `propiedades`
# tal como se publican (lista blanca `ALLOWED_PROPERTIES["discrepancias"]`) y `entorno` = {vias_pecuarias, camino_actual}: las features publicadas cuya caja toca la del tramo ampliada
# `ENTORNO_GRADOS` (0,003°, valor inicial a revisar), enteras y con las propiedades del kit, o `{"estado": "sin_datos", "motivo": …}` si la capa no está publicada. Última barrera antes de escribir
# (`indicio_package_problems`): lista blanca de claves y tipos, y en toda cadena referencias catastrales, localizadores, DNI/NIE/NIF, ids `ti-…` y palabras vetadas; tope de 2.000.000 bytes por
# paquete; los mensajes nombran la ruta, nunca el valor. Todo o nada por municipio (sustituye el directorio entero; si falla, el anterior queda intacto), reproducible byte a byte, sin red, sin LLM
# y sin reloj. Una línea `<ine>: N paquetes -> <salida>/<ine>/ (<bytes> bytes)`, `<ine>: sin indicios publicados` (sin fichero o sin features: no escribe, no es fallo) o `FALLO <ine>: <motivo>`
# (stderr, sale con 1; un fichero sin `formato: indicios_por_tramo@1` o ilegible añade «vuelve a publicar con publicar-discrepancias»). Sin --municipio ni --ambito sale con 1.
# Los textos nuevos de la ficha (`INDICIO_REVIEW_TEXT_VALIDATION`, ADR 0107 §8) llegan con #567; este comando no los usa.
# Cruces con infraestructura (historia #746, ADR 0131 §2): `--cruces` (por defecto `data/derived/cruces_infraestructura/interno`, el fichero interno `cruces_infraestructura@1` de
# `publicar-discrepancias`, #745) se lee con `JsonInfrastructureCrossingReader`. Si su `huella_publicacion` casa con `publication_fingerprint` de lo publicado de hoy y trae cruces, escribe también
# `<salida>/<ine>/cruces.json` (`cruces_backoffice@2` desde #852: `municipio`, `nombre_municipio`, `regla` con `umbral_red_ign_m`, y por cruce `indicio`, `origen` (`planeamiento` | `red_ign`, lista cerrada; los dos orígenes van al documento), `via`, `km` y `metros` en metros enteros `floor(x + 0,5)`, `punto` `[lon, lat]`
# a 6 decimales y `tramos`, los `tramo_id` publicados del indicio, `[]` si se retiró entero), con la barrera `indicio_crossings_problems` y el tope de 2.000.000 bytes. Paquetes e índice no cambian.
# Con `cruces: []` no hay `cruces.json` y no se avisa; sin fichero imprime `AVISO <ine>: sin fichero de cruces`, con otra publicación `AVISO <ine>: cruces de otra publicación; vuelve a publicar con
# publicar-discrepancias` y con uno ilegible `AVISO <ine>: fichero de cruces no legible; vuelve a publicar con publicar-discrepancias`: nunca es un fallo y el municipio sale `escrito`. Con cruces añade
# `<ine>: N cruces con infraestructura`; nunca ids, km ni nombres de fichero de cruces. El Worker valida `@2` y rechaza `@1` («fichero de cruces no válido»); los cruces `red_ign` solo se pintan y cuentan con `CONFIG.cruces.redIgn.activo` (marca `CROSSING_ORIGIN_TEXT_VALIDATION` del fundador; apagado por defecto).
# Cruces de cauce (historia #1011, hija B de #1006, ADR 0169 §4): sin opción nueva, la capa se lee de `--publicado` (`<publicado>/servidumbre_cauces/<ine>.geojson`). Tras el índice se calcula la señal `cruce_cauce@1` (#1009) sobre el MISMO
# fichero del que salen los paquetes y, si algún tramo es `cruce_cauce`, se escribe `<salida>/<ine>/cauces.json` (`cruces_cauce_backoffice@1`: `esquema`, `municipio`, `metodo`, `umbrales` {fraccion_minima, metros_minimos, validados},
# `capa` {sha256, fecha_descarga} y `tramos` [{tramo_id, fraccion (2 decimales), metros_dentro y longitud_m (enteros), cauce}] en el orden del índice; sin fecha de cálculo, para que la huella del despliegue no cambie cada día), con la barrera
# Historia #1023 (ADR 0170): si algún tramo es `transversal`, el documento es `cruces_cauce_backoffice@2` (`metodo` `cruce_cauce@2`) con todos los `cruce_cauce` de los dos tipos en el orden del índice; cada tramo añade `tipo` y `metros_banda` (entero, entre `metros_dentro` y `longitud_m`) y `umbrales` añade `banda_m`, `fraccion_banda_minima` y `longitud_minima_m`. Sin transversales sigue siendo el `@1` de siempre, byte a byte. La barrera despacha por `esquema` con lista blanca exacta y exige que `metodo` case con él.
# `watercourse_crossings_problems` y el tope de 200 000 bytes. Paquetes, índice y `huella_indicio@1` no cambian. Sin capa publicada o sin ningún tramo marcado no hay `cauces.json`; una capa que no vale da `AVISO <ine>: capa de servidumbre de
# cauces no válida; sin cruces de cauce en el backoffice` (texto fijo, sin rutas) y el municipio sale `escrito`: nunca es un fallo. Con cruces añade `<ine>: N tramos con cruce de cauce`; nunca ids ni nombres de cauce. No toca `site/`.
# Grupos de tramos (historia #1024, hija A de #1018, ADR 0172): sin opción nueva. Sobre la MISMA colección revisable (lo publicado más lo retirado por revisión) se evalúa `tramo_contenido@1` (`domain/indicio_containment.py`): dos tramos con la misma `tramo.via` no nula, solo líneas,
# contrapartes (`origen` de la evidencia con papel `contraparte`) disjuntas y no vacías, el corto ≥ 50 m y ≥ 50 % del largo y ≥ 90 % del corto a ≤ 10 m del largo (EPSG:25830, `overlap_fraction` a 1 m). Un tramo que cumple con más de uno no se agrupa y se cuenta como ambiguo. Con algún par se escribe
# `<salida>/<ine>/grupos.json` (`grupos_tramos_backoffice@1`: `esquema`, `municipio`, `metodo`, `umbrales`, `tramos_ambiguos` y `grupos` [{largo, corto, fraccion (2 decimales), longitud_largo_m, longitud_corto_m (enteros)}] en el orden del índice del largo; sin fecha ni geometría), validado por
# `indicio_groups_problems` y con tope de 200 000 bytes. Paquetes, índice, `cauces.json`, `cruces.json` y `huella_indicio@1` no cambian; sin pares no hay `grupos.json`. Nunca es un fallo: si no se puede calcular, `AVISO <ine>: grupos de tramos: no se han podido calcular`. Con grupos añade `<ine>: N grupos de tramos (K ambiguos)`; nunca ids.
# Centro e imágenes de revisión (historia #760, ADR 0134 §2 y §4): cada entrada de `indice_paquetes_indicios@1` lleva `centro = [lon, lat]` (5 decimales, sobre la geometría publicada). Un paquete cuya feature no trae ninguna ventana gana el bloque `imagenes_revision` (`imagenes_revision@1`: ventanas de `comparison_windows` del tramo, las 4 primeras y `recortado: true` si es largo, una imagen por franja con la URL WMS canónica de www.ign.es o idem.comunidad.madrid, sin red al construir), fuera de `propiedades` y de `tramo_sha256`. Los paquetes que ya traen ventanas salen byte a byte iguales. Es solo del backoffice: nada de esto va a `site/`.
uv run python -m parcel_intel.cli.main paquete-indicios --municipio 28043 [--municipio ...] [--ambito] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--salida data/derived/backoffice/paquetes_indicios] [--cruces data/derived/cruces_infraestructura/interno]

# Paquetes de franjas para el backoffice (historia #771, ADR 0135): un `paquete_franja@1` por indicio de franja pendiente de revisar e `indice_paquetes_franjas@1`, en `--salida/<ine>/`
# (`indice.json` y `<senal>/<pieza>.json`). Interno: nunca bajo `site/` ni dentro de `infra/` (sale con 1). Lee FICHEROS INTERNOS, no lo publicado: la capa de vías pecuarias (`--capas`,
# `vias_pecuarias/<ine>.geojson`), los ficheros de `estrechamiento-via-pecuaria` (`--estrechamiento`) y de `parcela-en-franja` (`--parcela-franja`) y las revisiones de `curated/franjas/`
# (`--curated`, `--revisoras`) con `ListStripReviewsUseCase`, solo con las señales de puerta abierta (SIGPAC no se lee). Sin red, sin LLM y sin reloj. Entra en la cola cada (señal, pieza) con
# resultado `indicio`, confianza `alta` o `media` y estado `proposed`, `stale` o `en_disputa`; no una `baja`, ni `sin_indicio`, ni una `approved`/`rejected` con la huella vigente. Orden del
# índice: confianza (alta antes), fracción afectada de mayor a menor (`1 - fracción` en estrechamiento, la fracción en parcela en la franja) y `franja_id`. Cada paquete: `franja_id`, `fraccion` y
# `fraccion_afectada` (3 decimales), `confianza` y `confianza_texto`, `evidencia` (texto aprobado de #538 con su porcentaje), `franja_sha256` (= `strip_fingerprint`), `estado_revision`,
# `procedencia` (señal y capa), `geometria` (pieza en EPSG:4326) e `imagenes_revision` (ADR 0134 §4). El índice lleva por entrada `centro` [lon, lat]. Última barrera `strip_package_problems` sobre lo
# serializado y tope de 2.000.000 bytes por fichero: rechaza el municipio entero sin escribir nada (el directorio anterior queda intacto) y los mensajes nombran la ruta de claves, nunca el valor.
# Salida: `<ine>: N paquetes (alta a, media m)`, `<ine>: sin vías pecuarias que revisar` o `FALLO <ine>: <motivo fijo>` (stderr, sale con 1); un municipio que falla no frena el lote. Mismos
# ficheros, mismos bytes. Sin --municipio ni --ambito sale con 1.
# Trozos retirados por #416 (historia #783, ADR 0138): con `--retirados DIR` (los `<ine>.json` internos de `publicar-discrepancias`, `trozos_retirados@1`) y `--publicado DIR` (raíz de lo publicado,
# `discrepancias/<ine>.geojson`; solo para la huella) añade a la cola los trozos cuya pieza tiene `parcela_en_franja` o `estrechamiento_via_pecuaria` con confianza media o alta (SIGPAC no cuenta). Cada
# trozo se asocia a la pieza de su vía (`vp-<CD_VP>`) que contiene su punto medio (sin rescate por distancia) y sale como `retirado/<pieza>/<k>.json` (`paquete_trozo_retirado@1`: pieza y trozo en
# EPSG:4326, motivo fijo, longitud, km, señales con confianza y evidencia, procedencia con método y huella de la retirada, cuadro de imágenes centrado en el trozo) con entrada de índice
# `origen: "retirado"` y `motivo`; `k` es el ordinal del trozo entre los de su pieza en el orden del fichero. Nada va a `site/`. Un trozo sin vía, sin pieza, sin señal que cuente (o solo baja o SIGPAC) o
# con decisión resuelta en `curated/franjas/<ine>/retirados/<usuario>.json` (registro interno de #785) no entra y se cuenta. Antes se comprueba, con la misma pieza que `publicar-franja`, que el
# fichero es del método vigente y casa con la huella de lo publicado; si no, `FALLO <ine>: <motivo fijo>` y no se escribe nada de ese municipio. Sin ninguno de los dos ficheros, el municipio sale solo
# con franjas. Con la opción la salida añade `<ine>: trozos retirados: N en cola, S sin señal, P sin pieza, E sin eje, R resueltos` (o `...: sin discrepancias publicadas; solo franjas`). Con solo una
# de las dos opciones sale con 2 sin leer nada; sin ninguna, todo es byte a byte como antes (hasta #784 no hay valor por defecto).
# Historia #784 (ADR 0138 §5): desde ella `--retirados` (por defecto `data/derived/retirada/interno`) y `--publicado` (por defecto `site/datos`, la raíz que contiene `discrepancias/`) tienen valor por defecto, así que `paquete-franjas` añade los trozos por defecto; `--sin-retirados` vuelve al comportamiento de #783 sin ellos (y con `--retirados` o `--publicado` sale con 2). Un municipio sin ninguno de los dos ficheros sale solo con franjas. Los trozos llevan `retirado/<pieza>/<k>.json` y el Worker (`/api/franjas/…`) admite su id; la cola los marca («Trozo retirado del mapa») con el motivo del índice y la ficha pinta la pieza en trazo fino y el trozo resaltado. La decisión no publica nada. Capturas locales: `test/capturar-franja.mjs --retirados`.
uv run python -m parcel_intel.cli.main paquete-franjas --municipio 28043 [--municipio ...] [--ambito] [--capas data/derived] [--estrechamiento data/derived/estrechamiento/interno] [--parcela-franja data/derived/parcela_franja/interno] [--curated curated/franjas] [--revisoras curated/candidatos/revisoras.json] [--retirados data/derived/retirada/interno] [--publicado site/datos] [--sin-retirados] [--salida data/derived/backoffice/paquetes_franjas]

# Catálogo de citas normativas (historia #187, ADR 0060): curated/normativa/catalogo.json se edita a mano en una PR (guardia de curated/**), sin comando.
# Solo texto literal del texto consolidado del BOE (https://www.boe.es/buscar/act.php?id=BOE-A-…[#ancla]), con su procedencia y huellas. Lo valida el test
# de CA8 de #187; si una huella no coincide, el mensaje da la calculada (texto_sha256 o huella_catalogo) para copiarla tras comprobar el texto. Cualquier
# cambio de una cita sube `version` (y `version_catalogo` de todas).
uv run pytest tests/acceptance/test_historia_187.py -m acceptance -k ca8

# Receptor de avisos con foto (historia #368, ADR 0077): Worker de Cloudflare en JavaScript en infra/avisos-worker/ (fuera de src/parcel_intel/, sin
# dependencias npm), R2 con jurisdicción UE y Turnstile. Sus tests corren sin red con `node --test` lanzado desde pytest (si falta `node`, fallan).
# El despliegue es SOLO manual del fundador (docs/runbook-avisos.md, wrangler fijado en el README); ningún workflow ni agente despliega ni usa un token de Cloudflare.
# Bloqueos de IPs de Cloudflare en partidos (historia #533, ADR 0109): síntoma y qué hacer en el runbook; el formulario resistente es #541.
# Aviso de uso «aquí se pasaba» (historia #498, ADR 0098): contrato `aviso_uso@1` en el mismo endpoint, despachado por `contrato` (src/contrato_uso.js, fuente única
# `CONTRATO_USO`). Todo cerrado, sin texto libre ni coordenadas: municipio, capa y trail_public_id (solo la forma), décadas, modo, estado_actual, 0–2 fotos con rol
# antes/ahora, mayor_14, consentimiento_cita y correo opcional. Se guarda bajo pendientes/uso/ y contacto/uso/ (mismas reglas de ciclo de vida); límites de #368
# compartidos más 1 por origen, tramo y día (`LIMITE_USO_TRAMO_DIA`). No se publica nada; el texto del formulario está pendiente del visto bueno del fundador.
# `aviso@1` no cambia. #500 compara su dominio con `dump_usage_constants()` y `written_usage_notices()` de tests/infra/nodo_worker.py.
uv run pytest tests/infra/test_avisos_worker.py
# Formulario del aviso de uso «aquí se pasaba» en el visor (historia #499): `crearFormularioUso` (site/vista-avisos.js), `construirAvisoUso`, `validarFormularioUso` e
# `interpretarRespuestaUso` (site/avisos.js, puros) y `CONFIG.avisos.uso` (textos BORRADOR y listas cerradas de #498; un test compara `CONTRATO_USO_VISOR` con `CONTRATO_USO` del Worker).
# Mismo interruptor `AVISOS_ABIERTOS` (apagado): encenderlo exige además `AVISOS_USO_TEXTOS_VALIDACION` (fecha, comentario y sha256 de `CONFIG.avisos.uso.textos`), que da el fundador.
# Enlace «Contar que aquí se pasaba» solo en la ficha de un tramo avisable (no en el modo recorrer). No se publica ni se lee nada de lo enviado.
uv run pytest tests/acceptance/test_historia_499.py -m "acceptance or integration"
# Formulario resistente a un receptor inalcanzable (historia #541, ADR 0109 y 0111): el fallo se clasifica (`interpretarEnvio` de site/avisos.js: red, reintentable,
# definitivo; texto `noDisponibleRed` sin conexión) y, si reenviar puede servir, se ofrece «Guardar en este dispositivo». El borrador vive SOLO en el dispositivo (IndexedDB
# `paso-comun-borradores`, único acceso `globalThis.indexedDB` en app.js) con las claves exactas de la política (sin correo, token ni código); la lógica (forma, caducidad de
# 7 días, tope de 5, barrido al abrir el visor) está en site/borradores-avisos.js, puro, con almacén y reloj inyectados, y sin `fetch`: solo se envía al pulsar «Enviar» en la
# lista `#borradores`. Comprobación previa: GET `no-cors` al receptor al abrir el formulario o la lista. Solo `aviso@1` (el aviso de uso no tiene borrador). Interruptor apagado.
uv run pytest tests/acceptance/test_historia_541.py

# Moderación local de avisos (historia #428, hija C de #370; ADR 0058 y 0099; guía en docs/moderacion-avisos.md): `avisos listar|revisar|tapar|aprobar|rechazar` sobre el bucket
# privado de R2 (por la API S3, firma propia) y el espacio local data/avisos/ (fuera de git). Ningún agente, workflow ni sesión de Claude Code (tampoco en local) lanza los comandos
# `avisos` ni lee `data/avisos/`; los lanza una moderadora de `curated/avisos/moderadoras.json` desde su equipo. Con `CI`, `GITHUB_ACTIONS` o `CLAUDECODE` definidas (aunque vacías) todos
# se niegan y salen con 1 antes de leer credenciales; sin `PASO_COMUN_R2_ACCOUNT_ID`, `PASO_COMUN_R2_ACCESS_KEY_ID` o `PASO_COMUN_R2_SECRET_ACCESS_KEY` salen con 1 nombrando solo las variables
# (`aprobar` exige además `PASO_COMUN_AVISOS_URL_PUBLICA`). Ninguna salida lleva bytes de foto, correo, punto marcado ni credenciales. Sin LLM ni detección automática de caras o matrículas.
# `listar`: una línea por aviso sin decisión, por días hasta caducar (`<código> municipio=… capa=… tramo=… sentido=… mes=… fotos=… contacto=sí|no caduca_en=<n> días`), `<código>: aviso no válido`
# (sale con 1) y el almacenamiento frente a 10 GB con el aviso del 80 %. `revisar <código>`: descarga a data/avisos/<código>/ (aviso.json, fotos, `foto-N.cuadricula.png`, `comprobacion.txt` y
# `foto-N.zonas.txt` editables que no se sobrescriben), comprueba sha256 y la lista blanca de segmentos JPEG, imprime la lista, `punto marcado: sí|no` y `tramo publicado: sí|no|capa no publicada`;
# no escribe en el bucket. `tapar <código>`: rectángulo opaco por zona (`x0,y0,x1,y1` en píxeles de la foto recibida), 1024 px, sin metadatos, comprobación de opacidad; escribe `foto-N.publicar.jpg`
# y `tapado.json` (todo o nada). `aprobar <código> --moderador <usuario>`: usuario en la lista, siete puntos marcados, `tapado.json` coherente y tramo en site/datos; sube las copias a PUBLICADAS
# (`fotos/<32 hex>.jpg`), escribe `decisiones/<código>.json` (solo si no existe: la segunda moderadora sale con 1 y se borran las copias que subió), borra originales y aviso.json, escribe la propuesta
# `data/avisos/propuestas/<ine>/<id>.json` (`registro-aviso@1`, sin código; se lleva a `curated/avisos/<ine>/` en una PR) y, si hay contacto, `comunicar.txt` (0600; el correo se envía a mano y se borra).
# `rechazar <código> --moderador <usuario> --motivo <uno de los siete>`: decisión sin fotos, borra aviso.json (el punto), deja las fotos hasta `decidido_en + 7` y escribe la propuesta con `estado: rechazado`.
# Un fallo tras escribir la decisión sale con 1; repetir el mismo comando completa lo pendiente y dice «reanudado»; `rechazar` sobre un aprobado y `aprobar` sobre un rechazado salen con 1.
uv run python -m parcel_intel.cli.main avisos listar [--datos data/avisos] [--curated curated/avisos] [--sitio site/datos]
uv run python -m parcel_intel.cli.main avisos revisar ABCD-EFGH-JKMN
uv run python -m parcel_intel.cli.main avisos tapar ABCD-EFGH-JKMN
uv run python -m parcel_intel.cli.main avisos aprobar ABCD-EFGH-JKMN --moderador <usuario>
uv run python -m parcel_intel.cli.main avisos rechazar ABCD-EFGH-JKMN --moderador <usuario> --motivo caras_o_matriculas

# Caducidad y borrado a petición de los avisos (historia #373, ADR 0058): `avisos caducidad|borrar|verificar`, mismas reglas que la moderación (se niegan con `CI`, `GITHUB_ACTIONS` o
# `CLAUDECODE` definidas, exigen las variables de R2, no piden `PASO_COMUN_AVISOS_URL_PUBLICA`; ningún agente los lanza). Caso de uso `ExpireNoticesUseCase` (application/expire_notices.py) sobre el port
# `NoticeStore` y los plazos de `domain/notice.py`; la fecha de hoy solo la conoce `cli/`. Ninguna salida lleva fotos, correo, punto ni claves de objeto.
# `caducidad`: sin `--aplicar` solo lista (`<código>: <objeto> — <motivo>`: foto sin moderar a los 3 meses, foto rechazada a los 7 días, punto de un aviso decidido, contacto a los 30 días
# de la decisión o 120 de la recepción, foto original de un aviso aprobado, y la retirada de un aviso aprobado cuyo tramo ya no figura en --sitio) y no toca nada. Con `--aplicar` borra
# exactamente eso; un fallo de un objeto no detiene los demás, nombra el código y sale con 1 (repetir lo completa). Se conserva solo `decisiones/<código>.json`; la retirada por tramo
# no publicado borra la copia publicada y escribe `retiradas/<código>.json` (`retirada-aviso@1`: código, fecha y motivo; sin datos personales) al final y solo si todo se borró.
# `borrar <código>`: borra fotos, punto, contacto y la copia publicada, deja el aviso `retirado` (un rechazado no cambia de estado) e informa de que la copia sale del sitio en la
# siguiente publicación (hay que retirar su registro de curated/avisos/<ine>/ en una PR). Un código desconocido sale con 1 sin más detalle.
# `verificar`: sale con 1 si algo supera su plazo máximo (incluida la foto publicada de un aviso retirado); una retirada por tramo aún pendiente solo se informa.
uv run python -m parcel_intel.cli.main avisos caducidad [--aplicar] [--sitio site/datos]
uv run python -m parcel_intel.cli.main avisos borrar ABCD-EFGH-JKMN
uv run python -m parcel_intel.cli.main avisos verificar

# Medición de visitas del visor (historia #480, ADR 0095): GoatCounter sin script de terceros. site/medicion.js (puro) decide qué se cuenta (visita `p=/`
# y eventos municipio-<ine>, ficha-<id>, via-<CD_VP>) y app.js hace un GET sin cookies. APAGADA (`MEDICION_ACTIVA = false`); encender es una PR del
# fundador con endpoint, dominio y la marca `MEDICION_TEXTOS_VALIDACION` (CA8 lo exige) según docs/runbook-medicion.md. No mide fuera de pasocomun.org,
# con webdriver, GPC, DNT ni en el modo recorrer.
uv run pytest tests/acceptance/test_historia_480.py

# Sección de divulgación (historia #525, ADR 0106): páginas estáticas sin JavaScript en site/divulgacion/ (índice y cinco páginas, `en-preparacion` o
# `contenido`); la marca del fundador va en curated/divulgacion/validaciones.json (`validaciones_divulgacion@1`; sin fichero, sin marcas). Las comprobaciones viven
# en tests/site/divulgacion.py y las reutilizan las historias de contenido; si falta la marca o la huella no coincide, el fallo da la huella calculada a copiar.
uv run pytest tests/acceptance/test_historia_525.py

# Backoffice de revisión, esqueleto (historia #417, ADR 0078): Worker `paso-comun-revision` en JavaScript en infra/revision-worker/ (sin dependencias npm),
# activos estáticos detrás de Cloudflare Access con `run_worker_first = true`; el Worker vuelve a verificar el JWT de Access (RS256, iss, aud, exp, email)
# y la huella del correo en el secreto REVISORAS en cada petición; sin eso, 403 vacío. Tests sin red con `node --test` desde pytest (necesitan `node`; sin él, fallan).
# El despliegue, las altas y las bajas son SOLO manuales del fundador según docs/runbook-backoffice.md (wrangler fijado); ningún workflow despliega.
# Bloqueos de IPs de Cloudflare en partidos (historia #533, ADR 0109): síntoma y qué hacer en el runbook; el formulario resistente es #541.
uv run pytest tests/infra/test_revision_worker.py
# Resumen en lenguaje llano de la ficha (historia #510): plantillas puras en `infra/revision-worker/public/js/paquete.js` (`resumenCaso`, punto de extensión
# `PLANTILLAS_RESUMEN` por tipo de caso; hoy `candidato`), calculadas en el navegador a partir de `paquete@2` (sin `paquete@3`, sin LLM ni red) y pintadas al
# principio de la sección «Resumen», antes del mapa: qué es, qué apoya y qué falta, qué mirar (en forma neutra, sin votos ni revisoras). Esquema aprobado por el
# fundador el 2026-12-05 (issue #510); la redacción final de los fragmentos está pendiente de su visto bueno (`textos_aprobados_por: null`). Marca por huella
# (`VALIDACION_RESUMEN`, como `LEGAL_STATUS_TEXT_VALIDATION`): cambiar un texto exige un visto bueno nuevo.
uv run pytest tests/acceptance/test_historia_510.py
# BOCM histórico 1983–2008, boletines completos (historia #807, ADR 0141). INTERNO: texto y PDF son `INTERNAL_ONLY`, nada se publica ni va a git.
# Caché en data/raw/bocm_historico/ sobre la disposición heredada del recorrido de sesión de 2026-12 (sin migrarla): texto/<año>/<parte>.txt (páginas unidas con
# \n\f\n) + <parte>.procedencia.json, pdf/<año>/ (lo nuevo), recorrido/hechos.txt y recorrido/fallos*.txt (se leen todos; solo se escribe fallos.txt),
# indice/ y paginas/ (HTML crudo con procedencia). Nunca sobrescribe un fichero; coincidencias.jsonl (lleva texto) no lo usa ningún comando.
# `bocm-historico` es el ÚNICO que abre red: índice por año → página de cada boletín pendiente → PDF de cada parte (enlaces de la página; los nombres adivinados
# solo si no trae enlaces) → pypdf → texto y procedencia (con `extractor`). Un limitador por proceso: 10 s entre peticiones, nunca dos a la vez, 3 intentos con
# 60 s salvo 404, User-Agent `paso-comun/0.1 (+https://pasocomun.org/)`. Pide del directorio que `robots.txt` prohíbe por decisión del fundador (ADR 0141 §2).
# Un boletín entra en hechos.txt cuando están todas sus partes; una parte que falla va a fallos.txt con motivo y el lote sigue. Sale con 1 si queda algún fallo
# vigente en el rango; --reintentar pide solo los boletines con fallo vigente (sin repetir las partes leídas). Un año entero cuesta horas.
uv run python -m parcel_intel.cli.main bocm-historico --desde 1983 --hasta 2008 [--reintentar] [--raiz data/raw/bocm_historico]
# Sin red: por año, boletines hechos, textos, páginas y fallos vigentes por clase (no_encontrado, pdf_ilegible, otro); --detalle lista las partes con fallo.
# Señala por fichero y motivo (sin valores) las procedencias sin clave obligatoria, con redistribucion distinta de interna o con paginas distinto del texto, y
# los .txt sin procedencia; sale con 1 si hay alguno. Lee todo el texto (~7,6 GB en la caché real: ~1 min).
uv run python -m parcel_intel.cli.main bocm-historico-estado [--desde 1983] [--hasta 2008] [--detalle] [--raiz ...]
# Sin red, determinista: páginas con término de vía pecuaria y (municipio de --municipio, por defecto los 7, o acto) a data/derived/bocm_historico/candidatas.jsonl,
# una línea por página con parte, página, URL de la procedencia, INE y etiquetas de las listas cerradas; NUNCA texto. --salida no admite curated/ ni site/.
uv run python -m parcel_intel.cli.main bocm-historico-criba [--municipio INE ...] [--desde/--hasta] [--salida data/derived/bocm_historico/candidatas.jsonl] [--raiz ...]
# Sin red: valida curated/bocm_historico/hallazgos.json (`bocm_hallazgos@1`, solo metadatos: id bh-NNN, boletin (parte), pagina, url, ine, acto y organismo de
# listas cerradas, via —nula solo en informe_sin_vias_clasificadas—; sin texto ni particulares; lo edita una persona y lo fusiona el fundador) y lo cruza con la
# caché (parte y página existentes, url igual a la de su procedencia). Después, por municipio y acto de fondo sin hallazgo: «no localizado en el BOCM 1983–2008
# (N boletines leídos, M no legibles)», nunca «no existe». --solo-formato valida sin caché (lo que corre en CI si el fichero existe).
# Desde #810 valida también curated/bocm_historico/revisados.json (`bocm_revisados@1`: id + huella sha256 de los campos del hallazgo en el momento de la revisión; ausente = nada
# revisado): falla con id inexistente o repetido, hallazgo de acto no admitido (solo amojonamiento y referencia_clasificacion) o huella que no casa (revisión obsoleta), y con la
# caché cruza también parte y página de los revisados. Solo un hallazgo revisado puede citarse desde `estado_juridico.json` como disposición {"id": "bh-NNN", "origen":
# "bocm_historico", "fecha_descarga", "licencia"} (actos `amojonamiento` y `referencia_clasificacion`, sin `fecha`); `publicar-vias` y `publicar-discrepancias` la leen de
# curated/bocm_historico/ (carpeta hermana de la de vías pecuarias) y publican solo la cita, con un texto que exige su visto bueno (ADR 0141, enmienda de #810).
uv run python -m parcel_intel.cli.main bocm-historico-validar [--fichero curated/bocm_historico/hallazgos.json] [--revisados curated/bocm_historico/revisados.json] [--solo-formato] [--raiz ...]
```

# Lista local de descargas manuales pendientes (historia #962): las que piden captcha, certificado o Cl@ve y ningún agente puede hacer. INTERNO: solo lee `data/raw/`
# (presencia y fecha de modificación, nunca el contenido) y escribe `data/descargas_pendientes.md` (y lo imprime). Sin red, sin LLM; no escribe en `site/`, `curated/` ni git.
# Ámbito: el piloto de 7 municipios más el lote de #961 (28040, 28147, 28091), constante en `domain/manual_download.py`; `--municipios` acota. Por fuente da `esta`, `falta` (necesaria)
# u `opcional-falta`, la fecha de la copia local, el enlace de descarga, la ruta de destino y si bloquea. Shapefile, MDT02 y minutas se listan una vez con los municipios a los que sirven.
# Las líneas de la lista documental #531 salen como `sin-comprobar`. Orden estable: dos ejecuciones sobre el mismo disco dan el mismo fichero.
uv run python -m parcel_intel.cli.main descargas-pendientes [--municipios 28043,28013] [--raw data/raw] [--salida data/descargas_pendientes.md]

# Reglas candidatas (historia #1048, hija A de #1041, ADR 0173): minado determinista de las decisiones de revisión de indicios. INTERNO y LOCAL: sin LLM, sin red, sin reloj; solo lee y escribe
# un informe en `data/derived/candidatas_reglas/informe.json` (`informe_candidatas_reglas@1`, método `candidatas_reglas@1`). Se niega con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías), antes
# de leer nada, y sale con 1 si `--salida` (resuelta, con `..` o enlaces simbólicos) cae bajo `site/` o `curated/` de la carpeta de trabajo o bajo `--publicado`/`--curated`. Lee lo mismo que
# `revision-indicios` (reutiliza su caso de uso): cada revisión leída cae en una sola clase (unida, unida_por_traslado, unida_heredada, caducada, en_disputa, no_decisiva, huerfana_*) y `leidas`
# es la suma. La unidad de minado es el tramo decidido (aprobado o rechazado). Las señales son las del catálogo cerrado `senales_revision@1` (`domain/review_signals.py`): nunca `review_note`, textos,
# rótulos ni URL; los calificativos son objetivos, no señales. Condiciones de 1 o 2 señales, con soporte, precisión, redundancia, tope (`--maximo`) y las 5 descartadas más cercanas; con menos
# casos que `--soporte-minimo` el objetivo sale vacío (`pocos_casos`) sin fallar. Cada candidata lleva su impacto por entrada y `estado: candidata_no_activa`: ninguna cambia la cola ni lo publicado.
# Las reglas activas (`ACTIVE_RULES`) salen siempre, como candidata, descartada o `no_medible` (`sin_senal`, `sin_publicacion_previa`). El informe no lleva ids, coordenadas, referencias, rutas
# ni fecha (lista blanca y barrera en `domain/rule_candidate_report.py`): solo recuentos y descripciones de las condiciones, y las huellas de la procedencia. Dos ejecuciones dan los mismos bytes.
# Por defecto 5 casos, precisión 0.75 y 20 candidatas (`umbral_validado: false`). Imprime una línea por entrada, objetivo y regla activa, sin ids ni rutas leídas.
uv run python -m parcel_intel.cli.main candidatas-reglas [--municipio INE ...] [--ambito] [--tanda piloto|lote-1] [--curated curated/indicios] [--revisoras curated/candidatos/revisoras.json] [--publicado site/datos] [--revisables data/derived/discrepancias/revisables] [--salida data/derived/candidatas_reglas/informe.json] [--soporte-minimo 5] [--precision-minima 0.75] [--maximo 20]

```bash
# Relatos de las vías y de la red (historia #1111, ADR 0180). PUBLICA `site/datos/relatos.json` (`relatos@1`) y su `.procedencia.json` a partir de `curated/relatos/<clave>.json` (`relato@1`,
# clave `red` o el id `vp-…` de una vía de `vias.json`) y `curated/relatos/validaciones.json` (`validaciones_relatos@1`). Solo entra lo que tiene marca cuya huella casa; los demás se listan como
# `sin marca vigente: <clave>` (no es un error). Fuente fuera de la tabla cerrada, texto vetado, clave de vía inexistente o marca sin fichero: sale con 1, `ERROR: relatos: <ubicación>: <motivo>;
# no se ha publicado nada`, sin repetir el valor. Sin red, sin LLM, sin `data/` y sin fecha de generación (dos pasadas dan los mismos bytes). No entra en `pasada-publicacion`: se lanza en la PR
# que cambia `curated/relatos/`. Imprime `publicados: N (red: sí|no, vías: M)`.
uv run python -m parcel_intel.cli.main publicar-relatos [--curated-relatos curated/relatos] [--vias site/datos/vias.json] [--out site/datos]
```

```bash
# «Las vías» por municipio (historia #1132, ADR 0182). PUBLICA `site/vias/index.html` y una página por municipio con vías, `site/vias/<ine>/index.html`, generadas desde
# `site/datos/vias.json`, `indice.json` y `relatos.json` (orden de la tubería: `publicar-capas` → `publicar-vias` → `publicar-relatos` → `publicar-pagina-vias` → `publicar-metadatos-sitio`). Páginas estáticas sin
# JavaScript; los datos van escapados. Es dueño exclusivo de `site/vias/`: lo sustituye de una vez (directorio temporal y renombrado) y borra las páginas de municipios que ya no salen.
# Falla cerrado, con 1 y `ERROR: pagina-vias: <ubicación>: <motivo>; no se ha publicado nada` (sin repetir valores) y sin tocar `site/vias/`, si falta o no se lee un fichero, si una vía
# tiene un municipio fuera de `indice.json`, si una destacada (Vereda de la Mesa, Cordel de la Senda Galiana) no está o no tiene relato, si una vía no tiene trozo no astilla en un
# municipio suyo o si la marca de los textos fijos (`curated/paginas/validaciones.json`, clave `vias`, fijada también en `domain/trail_listing_page.py`) no es la vigente. Sin red, sin
# LLM, sin `data/` y sin fecha: dos pasadas dan los mismos bytes. Un test de sincronía falla si `site/vias/` no es lo que genera con `site/datos/`: se lanza en la PR que republica
# `vias.json`, `indice.json` o `relatos.json`. Imprime `publicadas: <n> páginas (municipios: <m>, vías: <v>)`.
uv run python -m parcel_intel.cli.main publicar-pagina-vias [--datos site/datos] [--salida site/vias]
```

```bash
# Metadatos del sitio (historia #1134, ADR 0183). PUBLICA `site/sitemap.xml`, `site/llms.txt` y el bloque delimitado de metadatos del `<head>` de `site/index.html` (`description`,
# `og:description` y JSON-LD) desde `site/datos/indice.json` y el árbol de `site/`. Orden de la tubería: `publicar-capas` → `publicar-vias` → `publicar-relatos` → `publicar-pagina-vias` →
# `publicar-metadatos-sitio` (el sitemap lee las páginas que genera `publicar-pagina-vias`). El sitemap lista cada `*.html` propio, sin `vendor/` ni las páginas `noindex`. Fuera del bloque,
# `index.html` no cambia ni un byte. Sin red, sin LLM, sin `data/` y sin fecha: dos pasadas dan los mismos bytes. No entra en `pasada-publicacion`: se lanza en la PR que publica un
# municipio nuevo o cambia páginas; si se olvida, el test de sincronía falla en CI. Falla con 1 y `ERROR: metadatos-sitio: <ubicación>: <motivo>; no se ha publicado nada` (sin repetir
# valores) si falta o no se lee un fichero, si `indice.json` está vacío o tiene un municipio no válido, si el bloque de `index.html` falta, se repite o está fuera de `<head>`, o si la marca
# de los textos fijos (`SITE_METADATA_TEXT_VALIDATION_HASH`; `curated/descubribilidad/validaciones.json`, clave `metadatos`) no es la vigente. Imprime
# `publicados: sitemap.xml, llms.txt e index.html (municipios: <m>, páginas en el sitemap: <p>)`.
uv run python -m parcel_intel.cli.main publicar-metadatos-sitio [--sitio site]
```
