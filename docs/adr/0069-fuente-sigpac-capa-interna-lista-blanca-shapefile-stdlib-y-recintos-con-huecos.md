# ADR 0069 — Fuente SIGPAC como capa interna: lista blanca, Shapefile con la librería estándar y recintos con huecos

- Estado: aceptado
- Fecha: 2026-11-27 (diseño); 2026-11-29 (implementación)
- Historia: #239 (hija de #200; fuente verificada en #216)
- Número: el diseño de #239 lo llamaba «ADR 0052», pero ese número ya estaba ocupado en `main`
  (vuelos históricos de la Comunidad de Madrid), el 0064 lo ocupa la PR abierta de #104 y el
  0065–0068 ya están fusionados. «ADR 0052» en la issue #239 y en sus hermanas (#241, #245) =
  **este ADR 0069**.

## Contexto

La señal de ocupación de la franja de la vía pecuaria (#241) necesita los recintos SIGPAC de los
municipios del ámbito con su uso. La Comunidad de Madrid los distribuye como un ZIP Shapefile por
término municipal (EPSG:4258), enumerado en un feed ATOM de dos niveles: el feed de servicio
(`ds.cm_sigpac.xml`) enlaza un feed por municipio (`dataset_feeds/sigpac.tm.<ine>.xml`), y éste, el
ZIP. El DBF tiene 20 campos, ninguno de titularidad; el uso (`USO_SIGPAC`) es orientativo para la
PAC. La licencia es CC BY 4.0 según la ficha y los términos HVD del FEGA, pero el «Acuerdo de
Distribución del FEGA» que cita el feed no se ha podido leer: queda `asumido` (REGISTRY.md, #216).
El fundador decidió en #200 que SIGPAC sea solo capa interna hasta aclararlo.

`domain.geometry.Geometry` no modela huecos y todos los parsers los descartan (ADR 0011, 0015,
0028). Los recintos SIGPAC pueden tener huecos ocupados por otros recintos («islas»); si se
descartan, la isla queda cubierta dos veces y la fracción de franja ocupada de #241 sale inflada.

## Decisión

1. **Port único** `SigpacEnclosurePort.get_municipal_enclosures(ine_code) -> MunicipalSigpacEnclosures`
   (`ports/sigpac_enclosure.py`). Es el contrato que consume #241, inyectando el mismo adapter con
   la caché cruda en modo sin red. No hay lector del GeoJSON derivado: el GeoJSON es un artefacto
   inspeccionable, no una entrada.
2. **Entidad con huecos propia** (`domain/sigpac_enclosure.py`): `SigpacEnclosure(record_number,
   use_code, parts: tuple[EnclosurePart(exterior, holes)], srid=25830, repaired)`. No se amplía
   `Geometry` (tipo compartido); si otra fuente necesita huecos, se mueve con su propio ADR.
3. **Lista blanca**: geometría y `USO_SIGPAC`. El lector del DBF recorre los descriptores solo
   para calcular el desplazamiento de ese campo y extrae únicamente sus bytes y la marca de
   borrado; ningún otro valor se decodifica. Sin identificadores SIGPAC (`DN_PK`, `POLIGONO`,
   `PARCELA`, `RECINTO`): si #241 o una historia posterior los necesita como evidencia, se añaden
   con su propio razonamiento. `record_number` (posición en el fichero cacheado) da el orden y el
   `id` del GeoJSON.
4. **Shapefile y DBF con la librería estándar** (`zipfile`, `struct`), sin `pyshp` ni GDAL: solo
   hace falta el tipo de forma 5 y un campo, el formato es estable y documentado, y ya se leyó así
   en #216. Tipos de forma distintos de 0 y 5 son error. El `.prj` debe ser ETRS89 geográficas;
   cualquier otro es error, sin intentar adivinar.
5. **Geometría** en el adapter (`pyproj`, `shapely`): anillos horarios exteriores y antihorarios
   huecos (convención Shapefile); cada hueco al exterior más pequeño que lo contiene; sin anillo
   horario o con hueco huérfano, todo como exterior. Reproyección EPSG:4258 → EPSG:25830 con
   `always_xy=True`. Geometría inválida: `make_valid` y solo partes de dimensión 2, marcada
   `reparado`; si no queda nada, descarte con motivo. Nada se descarta en silencio: el resumen
   cuenta reparados, descartes por motivo, usos vacíos y usos fuera de la tabla de #216 (que se
   conservan tal cual).
   - **Ajuste en la implementación (2026-11-29):** «el exterior más pequeño que lo contiene» se
     comprueba primero con el **hueco entero** (`covers`) y solo si ninguno lo cubre, con su
     `representative_point()` (lo que decía el diseño). Con solo el punto, un hueco que rodea una
     isla del mismo registro (exterior, hueco, isla con su propio hueco) se asigna a la isla,
     porque su punto representativo cae dentro de ella, y el recinto sale «reparado» con otra
     forma. Lo destapó un test sintético (`test_hueco_va_al_exterior_mas_pequeno_que_lo_contiene`).
     En el dato real de los 7 municipios del ámbito las dos reglas dan ficheros idénticos byte a
     byte.
6. **Sin recorte con el límite del IGN**: el ZIP ya es del término; recortar añadiría una
   dependencia y astillas de borde (lección de #220). El cruce con tramos que pasan de un término
   a otro lo resuelve #241.
7. **Descarga y caché**: feed de servicio, feed del municipio y ZIP por la caché cruda común
   (`CachedRawFetcher`, inmutable, sha256 y fecha); la URL del ZIP sale siempre de los feeds y debe
   empezar por `https://idem.comunidad.madrid/`. Se valida el contenido antes de cachear.
   `canonical_url` deja de añadir `?` cuando no hay parámetros (ninguna clave existente cambia).
8. **No redistribuible**: el adapter marca `Redistribution.INTERNAL_ONLY` explícitamente, el caso
   de uso lo comprueba, y `sigpac` no entra en `PUBLISHED_LAYERS` ni en `INDEXED_LAYER_IDS`. La
   capa derivada `data/derived/sigpac/<ine>.geojson` (formato común de ADR 0030/0036, propiedades
   por recinto `uso_sigpac` y `reparado`, procedencia y resumen en la colección) nunca va a `site/`.

## Para pasar a publicable

Hace falta que el fundador confirme en #200 que el Acuerdo de Distribución del FEGA permite
redistribuir este fichero con CC BY 4.0 (o que los términos HVD cubren la distribución de la
Comunidad de Madrid), que REGISTRY.md pase la licencia a `confirmado`, y una historia propia
(#245 o posterior) que cambie la marca en el adapter, añada la atribución del FEGA con aviso de
transformación y decida qué se publica (nunca el recinto suelto: solo el indicio de #241 tras
revisión humana).

## Consecuencias

- #241 dispone de recintos con huecos y multipolígonos en EPSG:25830, reproducibles sin red.
- Sin dependencias nuevas ni coste recurrente; 7–21 MB de caché por municipio (la capa derivada
  de Colmenar de Oreja pesa unos 52 MB, fuera de git).
- El feed de servicio queda congelado en la caché: actualizar a una campaña nueva exige borrar su
  entrada a mano (anotado en REGISTRY.md).
- Un segundo tipo de polígono en el dominio (`EnclosurePart`) convive con `Geometry`; cualquier
  función de dominio que lo consuma (#241) debe tratar los huecos explícitamente.
- La lectura propia de Shapefile no cubre tipos Z/M ni ficheros multi-ZIP; si el FEGA cambia el
  formato, falla con `SigpacFormatError` y no con datos incompletos.
- La tabla de usos de #216 (21 códigos) no es la completa del FEGA: en Valdelaguna (28157) aparece
  un recinto `FF`, que se conserva y se cuenta como desconocido; #241 decide qué hace con él.

## Alternativas descartadas

- `pyshp` o GDAL/`fiona`: dependencia nueva para leer un tipo de forma y un campo.
- Reutilizar `Geometry` descartando huecos: dobles cuentas en #241.
- Leer todos los campos y filtrar después: contradice la lista blanca (lección de #220).
- Construir la URL del ZIP a mano: se rompe si la Comunidad cambia la ruta; el feed es la fuente.
- Recortar con el límite del IGN: astillas y dependencia sin beneficio para #241.
