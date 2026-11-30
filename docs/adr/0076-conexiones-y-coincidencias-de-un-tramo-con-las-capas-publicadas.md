# ADR 0076 — Conexiones y coincidencias de un tramo con las capas publicadas: muestreo con condición de dirección, vías por nombre y la red del IGN como una red

Estado: propuesto
Fecha: 2026-11-29
Historias: #292 (feature #277; ficha de inventario del ADR 0070; consumidor #192)

Numeración: el diseño de la issue proponía el 0072. Al abrir la PR, el 0072 ya estaba en `main` (#354) y el 0073 lo traen dos PR abiertas (#365 y #375), así que este ADR tomó el 0074. Al actualizar la rama con `main`, el 0074 (#307) y el 0075 (#299) ya estaban fusionados, y pasó a ser el 0076 (lección de #354).

## Contexto

La ficha de inventario del dossier (ADR 0070) tiene el campo «Conexiones y coincidencias con las capas consultadas», que recibe una lista ya redactada de `InventoryConnection` (como mucho 12, `MAX_INVENTORY_CONNECTIONS`). Hay que producirla a partir de lo ya publicado: las vías pecuarias (polígonos: franjas de la IDEM, sin huecos) y la red del IGN sin asfaltar (líneas partidas en cada cruce y sin nombre), en EPSG:4326 y sin simplificar. El dominio no puede usar librerías de geometría y no conoce EPSG:4326 (ADR 0036). Un trazado que cruza una cañada de 75 m tiene más de 50 m «dentro de la franja», y llamarlo coincidencia sería falso en un documento para el ayuntamiento.

## Decisión

1. **Lectura**: port `PublishedTrailLayerSource.read(layer, municipio) -> tuple[ConnectionLayerElement, ...] | None` (`ports/published_trail_layers.py`), implementado por `PublishedTrailGeometrySource` (`adapters/published_layers/trail_geometry_source.py`) sobre `PublishedLayerFileReader` de #213. Lista blanca `nombre` y `tipo` (`nombre` siempre `None` en la red del IGN); una clave de titularidad o referencia catastral (`forbidden_property_keys`, ahora pública en `domain/kit_campo.py`), un polígono con huecos, una geometría del tipo equivocado para la capa o un `nombre`/`tipo` que no es texto hacen fallar la lectura con `PublishedLayerFileError`, que nombra la ruta, el elemento y la clave, nunca el valor. Reproyección 4326→25830 con `to_metric` en `adapters/published_layers/projection.py`, que sigue siendo el único sitio que conoce EPSG:4326.
2. **Muestreo**: el trazado se muestrea con `trail_samples` (piezas de ≤ 5 m, ADR 0025). Una muestra está cubierta por un elemento si está a ≤ 15 m (0 dentro de una franja) de su segmento más cercano **y** el ángulo sin sentido entre la pieza y ese segmento es ≤ 30°. Los segmentos de longitud cero (la red publicada trae alguna línea degenerada de dos puntos iguales) no cuentan para la dirección: un elemento sin ningún otro segmento no cubre nada, aunque sí puede enlazar en un extremo. Un recorrido continuo son muestras cubiertas consecutivas de la misma parte; cuenta si mide ≥ 50 m. La longitud se informa redondeada a 10 m.
3. **Grupos**: una vía pecuaria es el conjunto de features con el mismo nombre normalizado (espacios colapsados, sin casefold; sin nombre, cada feature es su propio grupo). La red del IGN es un solo grupo: una entrada de coincidencia con la longitud de la unión y, por extremo, una entrada con el número de líneas que enlazan sin participar en la coincidencia.
4. **Enlaces**: extremos de `start_end_points` (ADR 0070); a ≤ 25 m. Una vía que coincide no enlaza; en la red del IGN no enlazan las líneas que participan en la coincidencia. Un trazado cerrado da las dos entradas.
5. **Orden y tope**: (capa, posición a lo largo del trazado, inicio < coincide < fin, nombre, id; y el texto como último desempate). Las entradas de la red del IGN (≤ 3) siempre caben; si las vías no caben en el resto de las 12, salen las primeras y la última línea dice cuántas relaciones con vías pecuarias se omiten.
6. **Capas ausentes**: `missing_layers` en el resultado; sin ninguna, `ConnectionsError` con el municipio. Un fichero roto no es una capa ausente: su error se propaga.
7. **Nombres**: el de la vía pecuaria sale tal cual de la capa (nombre oficial); si la descripción no pasaría la validación de `InventoryConnection` (palabra vetada, forma de referencia catastral o más de 200 caracteres), sale «una vía pecuaria» y se cuenta en `names_withheld` (una por entrada construida, antes del tope). Ningún mensaje repite el nombre.
8. **Entrada**: `check_connection_inputs` valida el municipio (cinco cifras ASCII) y el trazado (partes de ≥ 2 puntos, pares numéricos finitos no `bool`, dentro del rango de EPSG:25830 de #289) con `ConnectionsError(campo, motivo)` antes de leer ninguna capa.
9. *Nota de #290 (ADR 0085)*: `ConnectionsResult` gana `livestock_matches` (valor por defecto `()`): una
   `LivestockTrailMatch` por cada línea «Coincide con …vía pecuaria…» que queda en `connections` tras el tope, en su
   orden, con los elementos que participan en la coincidencia (`MatchedLivestockElement`: `id`, `nombre`, `tipo` de la
   capa) y el nombre del grupo, o `None` si se retiró. Ninguna por los enlaces en un extremo. `connections`,
   `missing_layers` y `names_withheld` no cambian.
10. Sin comando: lo consume #192 en `cli/` con `ComputeInventoryConnectionsUseCase(PublishedTrailGeometrySource(Path("site/datos")))`, que pasa `result.connections` a `InventorySheet.connections` e imprime `missing_layers` y `names_withheld` como aviso.

### Umbrales a calibrar (producto, no arquitectura)

Valores iniciales no validados, a calibrar con la medición de #111: `MATCH_TOLERANCE_M` = 15 m, `MIN_OVERLAP_M` = 50 m, `ENDPOINT_TOLERANCE_M` = 25 m, `PARALLEL_MAX_ANGLE_DEG` = 30° y el redondeo a 10 m (`LENGTH_ROUNDING_M`). Los cuatro umbrales son inclusivos; el del ángulo lleva un margen de 1e-9 en el coseno para que exactamente 30° siga contando (las piezas salen de restar coordenadas de seis cifras y su coseno se desvía ~1e-11; 1e-12 no bastaba).

### Textos de producto (visto bueno del fundador)

Todos los de `CONNECTION_TEXTS` en `domain/inventory_connections.py`. Los propuso el arquitecto y tienen el visto bueno del fundador del 2026-11-29 (#277, https://github.com/murcialito/paso-comun/pull/376#issuecomment-7259191040) con dos cambios: los extremos pasan de «inicio»/«fin» a «extremo inicial»/«extremo final» (la plantilla `En el {extremo} conecta…` no cambia) y se añade la variante singular `CONNECTION_VP_MORE_ONE` para n = 1 (`CONNECTION_VP_MORE` queda para n ≥ 2). `CONNECTION_TEXT_VALIDATION` lleva esa fecha, esa URL y la huella de `compute_connection_text_hash()`: `f6cc53ff9a1c29fd808073c199e62fca67a1ba8d6e38324c0e89a3ea371258c3`. Cualquier cambio de un texto cambia la huella y exige un visto bueno nuevo.

Con el tope del punto 5, cuando las vías no caben se omiten siempre al menos dos (se quitan las que sobran y una más para dejar sitio a la línea final), así que hoy `CONNECTION_VP_MORE_ONE` no se llega a usar; queda aprobado por si cambia el tope.

| Constante | Texto |
|---|---|
| `CONNECTION_VP_MATCH` | Coincide con la vía pecuaria «{nombre}» a lo largo de unos {metros} m |
| `CONNECTION_VP_MATCH_UNNAMED` | Coincide con una vía pecuaria a lo largo de unos {metros} m |
| `CONNECTION_IGN_MATCH` | Coincide con trazados sin asfaltar de la red del IGN a lo largo de unos {metros} m |
| `CONNECTION_VP_LINK` | En el {extremo} conecta con la vía pecuaria «{nombre}» |
| `CONNECTION_VP_LINK_UNNAMED` | En el {extremo} conecta con una vía pecuaria |
| `CONNECTION_IGN_LINK_ONE` | En el {extremo} conecta con un trazado sin asfaltar de la red del IGN |
| `CONNECTION_IGN_LINK_MANY` | En el {extremo} conecta con {n} trazados sin asfaltar de la red del IGN |
| `CONNECTION_END_START` | extremo inicial |
| `CONNECTION_END_END` | extremo final |
| `CONNECTION_VP_MORE` | Y {n} coincidencias o conexiones más con vías pecuarias |
| `CONNECTION_VP_MORE_ONE` | Y 1 coincidencia o conexión más con vías pecuarias |

## Alternativas descartadas

- **Una entrada por línea del IGN**: las líneas vienen partidas en cada cruce y sin nombre; saldrían frases idénticas que no se distinguen y llenarían el tope.
- **Solo distancia, sin dirección**: un cruce de una franja ancha se redactaría como coincidencia.
- **Recorte exacto con shapely tras un port** (`LineClippingPort` + buffer): exacto, pero añade dos ports al caso de uso, no resuelve el cruce y el muestreo de 5 m ya es el criterio del proyecto (ADR 0025); el error de ≤ 5 m por cambio queda por debajo del redondeo a 10 m.
- **Leer las capas derivadas de `data/derived/`**: tienen más detalle, pero el dossier se entrega fuera y debe apoyarse solo en lo que cualquiera puede comprobar en el sitio.
- **Descartar los huecos de un polígono**: un punto dentro del hueco mediría 0 (lección de 0011); hoy no hay ninguno y, si aparece, mejor fallar.
- **Rechazar las líneas degeneradas de la red**: la de 28043 trae al menos una (dos puntos iguales); rechazarla haría fallar la lectura de todo el municipio.
- **Relación «cruza»**: útil, pero es texto y regla nuevos; queda para otra historia.

## Consecuencias

- La ficha de inventario puede decir con qué vías y trazados del IGN coincide o enlaza un tramo, con datos que cualquiera puede comprobar en el sitio.
- Un cruce de una vía pecuaria no se informa (ni como coincidencia ni como enlace, salvo que caiga en un extremo).
- En las tapas de una franja la coincidencia puede perder hasta una semianchura. Si una misma vía viene en dos piezas que se tocan, en la unión se pierde hasta una semianchura a cada lado (dos franjas de 20 m que suman 400 m dan «unos 380 m»), aunque sigue saliendo una sola entrada.
- Una vía que sigue en el municipio vecino se mide hasta el límite del término.
- `domain/kit_campo.py` expone `forbidden_property_keys`; el kit de campo y este lector comparten la lista.
- Verificado con el extracto real de 28043 (CA14): sobre la línea `280430189506` alargada 100 m, el cálculo da «unos 900 m» y shapely 898,62 m, tanto con el `buffer(15)` de la línea como con el de la unión de las 16 líneas del extracto. El cálculo lee sin errores las capas publicadas de los siete municipios del ámbito.
