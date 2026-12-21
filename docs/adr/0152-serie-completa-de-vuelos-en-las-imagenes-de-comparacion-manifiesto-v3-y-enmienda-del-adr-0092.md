# ADR 0152 — Serie completa de vuelos en las imágenes de comparación: manifiesto v3 aparte, serie calculada en el lote por municipio y enmienda del ADR 0092

- Estado: aceptada
- Fecha: 2026-12-21
- Historia: #860 (hija A de #859). Consumidores: #861 (bloque público `recorrido`) y #862 (reproductor). Amplía los ADR 0042 (§3, §4, §5) y 0052 (§1, §3); enmienda el ADR 0092.
- Número: 0152, el siguiente libre al crearlo. `main` llegaba al 0146 y las issues abiertas ya reservaban del 0147 al 0151 (#838, #843–#847, #850–#852; lección de #313). En el diseño de la issue figuraba como «01NN».

## Contexto
La serie v2 (ADR 0042 §3, ADR 0052) publica un vuelo por franja: 2006, 2011, 2014 y 2020 están en `FLIGHTS` pero nunca salen, y son justo los años en que un camino puede desaparecer. El fundador quiere un recorrido vuelo a vuelo de cada tramo (#859) y decidió el 21-12-2026 que se publique **en todos los tramos**, también en los indicios sin revisar («En todos», #859).
El arquitecto verificó el 2026-12-21 (detalle en `REGISTRY.md`):
- Sobre el ámbito hay vuelos PNOA de Madrid (2006, 2009, 2011, 2014, 2017, 2020 y 2023) y de Castilla-La Mancha (2012, 2015, 2018, 2021 y 2024). Los segundos cubren al menos una ventana de Aranjuez y dan blanco en Colmenar, Chinchón y Villarejo.
- Un año sin vuelo da 200 y una imagen blanca.
- `infoVuelos` ya solo devuelve el vuelo más reciente.
La lista de años válidos no se puede fijar a mano: depende del municipio y de la ventana.

## Decisión
1. **Manifiesto v3 aparte.** `imagenes_comparacion` v3 (`SERIES_POLICY`) se escribe en `data/derived/comparacion_serie/<ine>.json` (candidatos, comando `imagenes-serie`) y en `data/derived/comparacion_serie_indicios/<ine>.json` (indicios, `imagenes-serie-indicios`). El manifiesto v2 y sus consumidores (publicación de candidatos e indicios, dossier, observaciones, backoffice) no cambian. Las ventanas, los ids y el trazo son los de v2 (`comparison_windows`, `stretch_pixels`, `record_id`/`image_axis`).
2. **Candidatos y `FLIGHTS`.** `FLIGHTS` gana 2012 y 2015 (0,5 m) y 2018, 2021 y 2024 (0,25 m), con `PNOA <año> CC-BY 4.0 scne.es` (tabla del SCNE). Las entradas existentes no cambian. `SERIES_CANDIDATES` = los 17 vuelos de `FLIGHTS` ordenados por periodo. `CM_1956` sigue fuera.
3. **Serie calculada en el lote, ventana a ventana.** Se pide cada candidato en cada ventana del municipio:
   - Un vuelo entra en la serie si da imagen en al menos una ventana. Si no, queda en `serie.excluidos`: `sin_imagen_en_el_municipio`, con las ventanas probadas, o `sin_ventanas`.
   - En cada ventana, cada vuelo de la serie tiene su entrada: con imagen, o `sin_cobertura` con `imagen: null`.
   - Un fallo nunca es blanco: el municipio falla entero, sin escribir.
   - Es determinista: con la misma caché, los mismos bytes.
4. **Topes.** Antes de pedir nada: 400 ventanas (ADR 0042 §5) y `MAX_SERIES_REQUESTS_PER_MUNICIPALITY = 7.000` (ventanas × candidatos). Misma caché cruda, pausa de 1 s, User-Agent y `Accept-Encoding: identity`. Manifiesto ≤ 3.000.000 bytes.
5. **Lector v3** (`JsonComparisonSeriesReader`, port `ComparisonSeriesSource`):
   - Lista blanca de URL `comparison_window_url(ventana, vuelo)`.
   - Fuente, periodo, resolución y atribución, las de `FLIGHTS`.
   - Las entradas de cada ventana, en el orden de la serie.
   - Rechaza un manifiesto de otra política.
6. **Sin huecos nuevos.** `huecos` = `DECLARED_GAPS` de v2. Los años nuevos son posteriores a 2003 y no cierran ni abren huecos de más de 10 años.

## Enmienda del ADR 0092 (indicios sin revisar)
- El principio «en el indicio, pocas imágenes; todo lo disponible, solo tras revisión humana» (ADR 0092, Contexto, y la decisión del fundador de #447) **queda sustituido**: la serie completa de vuelos se publica en todos los tramos, revisados o no (decisión del fundador del 21-12-2026, #859).
- Se mantiene del ADR 0092: la validación de cada imagen, la lista blanca de servidores y atribuciones, el todo o nada por municipio, `alojadas_en_el_sitio: false` y la selección «antes y ahora» (`ventana_antes_ahora v1`). Esta historia no cambia los bytes de ningún fichero publicado.
- El aviso aprobado `INDICIO_IMAGES_WARNING` dice que, cuando se revise el indicio, «se mostrarán todas las ventanas y épocas disponibles». Eso deja de ser cierto en cuanto se publique el recorrido en un indicio sin revisar. Por eso #861 **no puede publicar el recorrido en un indicio sin revisar** mientras el aviso conserve esa frase. Hace falta un texto nuevo, redactado y aprobado por el fundador, con su `TextValidation` (fecha, URL del comentario y huella). Esta historia no toca el aviso ni su huella.
- #861 decide si el bloque «antes y ahora» de los indicios convive con `recorrido` o lo sustituye.

## Alternativas descartadas
- **Cambiar el manifiesto v2 a una lista de vuelos y derivar las franjas en los lectores**: toca a todos los consumidores de v2 y arriesga los bytes publicados (CA4) por una necesidad que solo tiene #861.
- **Probar en cada ventana los 21 años de `PNOA2004`…`PNOA2024`**: 9 de ellos no nombran Madrid ni Castilla-La Mancha en el `GetCapabilities` y dieron blanco en las 4 ventanas medidas: unas 9 peticiones más por ventana para nada. Si el `GetCapabilities` cambia, se añade el año a `FLIGHTS` y a `SERIES_CANDIDATES`.
- **Una lista de años fija por municipio a mano**: no es reproducible y falla en los bordes con Castilla-La Mancha (Aranjuez).
- **Un sondeo por municipio en unas pocas ventanas de muestra**: un vuelo que solo cubre una parte del término (los de Castilla-La Mancha en Aranjuez) se perdería, o saldría «sin cobertura» en ventanas donde sí tiene imagen.
- **`infoVuelos` (`GetFeatureInfo`)**: desde diciembre de 2026 solo devuelve el vuelo más reciente.
- **Declarar los vuelos excluidos en cada ventana**: añade ruido (hasta 5 entradas vacías por ventana en Colmenar). Se declaran una vez por municipio.
- **Capas `pnoa10_*` (10 cm) y `OrtoExpeditaLIDAR*`**: las primeras solo cubren núcleos urbanos. Las segundas son expeditas, con orientación directa y sin la precisión de la ortofoto PNOA. Se pueden estudiar en otra historia.

## Consecuencias
- Dos comandos nuevos y dos ficheros internos nuevos por municipio. El orden de la tubería v2 no cambia.
- Coste: unas 3.230 peticiones en el ámbito con los tramos actuales (≈ 1.900 nuevas, ≈ 35 min) y 0 € recurrentes.
- La serie de un municipio puede diferir entre el manifiesto de candidatos y el de indicios, porque salen de ventanas distintas. Cada fichero publicado usa la suya.
- `NOTICE` y `site/config.js` recogerán las atribuciones de 2012, 2015, 2018, 2021 y 2024 cuando #861 las publique. Esta historia no publica nada.
- Riesgo residual: una ventana en el borde de un vuelo de Castilla-La Mancha puede salir medio blanca y pasar la detección (ADR 0042, riesgo a).
- Sin dependencias nuevas, sin proveedor nuevo, sin red al publicar y sin LLM.
- El cliente WMS del PNOA (`adapters/pnoa/client.py`) manda desde #860 el User-Agent del proyecto (`parcel-intel-verificacion/0.1`, lección de #17), también para `imagenes-comparacion`: la clave de la caché cruda no cambia y ningún byte publicado tampoco.
