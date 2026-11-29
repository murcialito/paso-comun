# ADR 0067 — Publicación de capas de superficies: montes de utilidad pública con entidad propia, mismo sink y polígonos válidos

- Estado: aceptada
- Fecha: 2026-11-29
- Historia: #224 (épica #4, feature #197); amplía el ADR 0036. Consumidor: #226 (visor)

## Contexto

El ADR 0036 fijó cómo se publican capas en `site/datos/`:

- la marca de redistribución en el formato común y la puerta `PublishableLayer`;
- un catálogo único de capas y un sink todo o nada;
- GeoJSON RFC 7946 en EPSG:4326 y el índice regenerado entero.

Añadir una capa exige ADR (decisión 3). Las piezas de #84 son de trazados: la entidad es `Trail` (con `SourceKind`, papel y tipo) y el lector es `MunicipalTrailLayerPort`.

La capa de montes de utilidad pública de #220 (IDEM `Zonas:IDEM_MA_MONTES_UP`, CC BY 4.0 Comunidad de Madrid) tiene otras características:

- son polígonos que no son trazados;
- tiene un formato derivado propio (`codigo_monte`, `nombre`, `area_m2`);
- la fuente publica campos de titularidad, que el parser descarta.

## Decisión

1. **Entidad y lector propios.** En el dominio, `PublicUtilityForestPiece` y `DerivedPublicUtilityForestLayer`. El port es `MunicipalPublicUtilityForestLayerPort` y el lector, `GeoJsonPublicUtilityForestLayerReader`. Los montes no se convierten en `Trail`: un `SourceKind` nuevo entraría en el vocabulario de discrepancias, y papel y tipo no tienen sentido para un monte (lección de 0012).
2. **Catálogo de superficies junto al de trazados.** `AreaLayerId`, `AreaLayerSpec` y `PUBLISHED_AREA_LAYERS` viven en `domain/published_layers.py`, con la atribución literal de `NOTICE` y el aviso. `PUBLISHED_LAYERS` sigue siendo el catálogo de trazados. `--capa` acepta la unión de los dos, `PUBLISHABLE_LAYER_IDS`, y sin `--capa` se publican las mismas dos capas de trazados que antes. `montes_utilidad_publica` entra en `INDEXED_LAYER_IDS`: los tres sinks (capas, discrepancias y candidatos) la conservan al regenerar el índice.
3. **Mismo caso de uso, mismo sink, una sola publicación.** `PublishLayersUseCase` recibe un port opcional de montes y produce `TrailLayerPublication | AreaLayerPublication`. `PublishedLayerSink.publish` acepta las dos. Así, trazados y montes pedidos juntos siguen siendo todo o nada y el índice se escribe una vez. La capa vacía se omite antes de la puerta (#86).
4. **Lista blanca en las dos puntas.** El lector rechaza cualquier propiedad que no esté en la lista y no imprime nunca los valores. Las features admiten `codigo_monte`, `nombre`, `area_m2`, `fecha_dato` y `procedencia`; la colección tiene su propio juego fijo. El fichero publicado lleva solo `codigo_monte`, `nombre`, `fecha_dato` y `procedencia`, y el municipio va en la colección.
5. **Polígonos válidos tal como se publican.** Las capas de superficies se comprueban con `shapely.is_valid` después de reproyectar y redondear. Un polígono no válido se repara con `make_valid` y vuelve a comprobarse: se conservan solo las partes de área > 0, sin huecos, con redondeo y en un orden determinista. Los ids reparados quedan en `transformacion.poligonos_reparados` de la procedencia (solo en las capas de superficies) y en la salida del comando. Si la reparación deja la pieza vacía, con huecos o inválida, la publicación falla entera con un mensaje que nombra la capa, el municipio y el id.
6. **Simplificación sin cambios.** Mismo umbral (3 000 000 bytes) y tolerancia (2,0 m en EPSG:25830) que el ADR 0036, parte a parte, conservando el número de partes.

### Umbrales y criterios de producto (a revisar con el fundador)

- Las astillas de borde se publican, como en vías pecuarias: Chinchón (monte `184`, 122 m²) y Belmonte de Tajo (monte `182`, 1 920 m²) entran en el índice con la capa de montes. Quitarlas es el mismo umbral pendiente del ADR 0032/0036.
- No se publica `area_m2`: el parser solo lee anillos exteriores y el área sobrestima los montes con claros.
- El aviso público es el de #220: «cartografía informativa del catálogo de montes de utilidad pública». La atribución es `CC BY 4.0 Comunidad de Madrid`.
- Una pieza que no se puede publicar como polígono válido hace fallar la publicación: no se omite en silencio.

## Consecuencias

- Con los datos reales del 2026-11-29, la astilla de Belmonte de Tajo (`182`) deja de ser válida al redondear a 6 decimales y se repara: pasa de 6 a 7 partes válidas. Es el único caso real (`REGISTRY.md`, «Publicación (#224)»).
- Una segunda capa de superficies (p. ej. Red Natura 2000) añadirá su entrada a `PUBLISHED_AREA_LAYERS`. Además, habrá que generalizar el port de lectura por capa, porque hoy solo existe el de montes. Seguirá necesitando ADR (decisión 3 del 0036).
- La comprobación de validez no se aplica a las vías pecuarias, que también son polígonos y tienen astillas por debajo de 1 m². Extenderla puede cambiar los ficheros ya publicados: es otra historia (deuda).
- Los ficheros publicados de trazados, discrepancias y candidatos no cambian, y sus procedencias no ganan `poligonos_reparados`.
- Sin red, sin LLM y sin coste recurrente: ficheros estáticos en GitHub Pages.
