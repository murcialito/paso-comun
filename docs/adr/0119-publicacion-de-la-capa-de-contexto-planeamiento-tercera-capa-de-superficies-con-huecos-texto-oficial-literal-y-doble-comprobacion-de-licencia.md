# ADR 0119 — Publicación de la capa de contexto «Planeamiento»: tercera capa de superficies, con huecos, texto oficial literal y doble comprobación de licencia

- Estado: aceptada
- Fecha: 2026-12-06
- Historia: #401 (hija de #328); amplía los ADR 0036, 0067 y 0072. Parte de #388 (licencia), #398 (capa derivada) y #494 (huecos, ADR 0116). Consumidores: #402 (visor), #403 y #416

## Contexto

El fundador decidió el 2026-11-28 (#328) mostrar el planeamiento como capa de contexto, con el texto oficial literal y su fuente, con un rótulo neutro y sin afirmar ilegalidades, y solo si la licencia permite redistribuir. #388 confirmó la licencia `CC BY 4.0 Comunidad de Madrid` del WFS `UsoDelSuelo` y eligió `VPLA_V_CLASIFICACION` para los 7 municipios. #398 escribe la capa derivada por municipio y #494 conserva sus huecos (`formato: "planeamiento@2"`). El valor de las parcelaciones catalogadas contiene la palabra «ilegales»: es una cita de la Administración, no una conclusión nuestra.

## Decisión

1. **Tercera capa de superficies, un port por capa** (ADR 0072, decisión 2): `PlanningZone` y `DerivedPlanningLayer` (`domain/planning_zone.py`), `MunicipalPlanningLayerPort` (`ports/planning_layer.py`), `GeoJsonPlanningZoneReader` (`adapters/trail_layers/planning_reader.py`) y `PlanningLayerPublication`. `planeamiento` entra en `AreaLayerId`, `PUBLISHED_AREA_LAYERS`, `PUBLISHABLE_LAYER_IDS` e `INDEXED_LAYER_IDS`. Sin `--capa` se siguen publicando solo las dos capas de trazados. No entra en el kit de campo ni en QField.
   - El diseño llamaba al lector `GeoJsonPlanningLayerReader`; ese nombre ya lo usa el lector de #415 (`adapters/road_layer_files/planning_reader.py`, que no publica y devuelve otra entidad), y los dos se importan en `cli/main.py`. El de esta historia se llama `GeoJsonPlanningZoneReader`. `PlanningLayerUnavailableError` ya existía (de #415) y se reutiliza.
2. **Formato publicado.** `site/datos/planeamiento/<ine>.geojson`, EPSG:4326, 6 decimales. Por feature, construidas campo a campo: `categoria` (cerrada: `urbano`, `urbanizable`, `no_urbanizable`, `parcelacion_catalogada`), `texto_oficial`, `instrumento`, `fecha_instrumento` y `fecha_consulta`; `id` = `CDID` de IDEM. La colección lleva `capa`, `municipio`, `nombre_municipio`, `atribucion` (`CC BY 4.0 Comunidad de Madrid`), `aviso` (`PLANNING_NOTICE`) y `procedencia`. El sidecar añade `texto_oficial` (la regla `OFFICIAL_TEXT_RULE`) y `transformacion.poligonos_reparados`.
3. **Texto oficial literal.** `DS_CLASIF_DET` si no está vacío y, si no, `DS_CLASIF_GEN`, sin corregir tildes, mayúsculas ni espacios (`official_text`). Ningún texto propio del proyecto (categoría, aviso, atribución, constantes) contiene esa palabra. Sin `instrumento` o sin fecha del instrumento, el municipio no se publica («no se publica una clasificación sin su instrumento»).
4. **Polígonos con huecos válidos tal como se publican.** Es la decisión 5 del ADR 0067 extendida a polígonos con huecos: `valid_polygon_parts_geojson` (`adapters/published_layers/polygons.py`) conserva los huecos al reparar. Al reparar, un anillo que el redondeo a 6 decimales deja sin área (menos de 4 posiciones distintas o área nula) se descarta, hueco o parte: con datos reales `make_valid` cortó en Chinchón (`93738`) una astilla de unos 0,00004 m² en un nodo nuevo sin redondear, y al redondearla colapsaba en un punto. Si tras eso queda vacía o inválida, `PublishedLayerError` con capa, municipio e id. Montes y servidumbre siguen con `valid_polygon_geojson`, sin cambios.
5. **Doble comprobación de licencia.** El lector solo da la capa por redistribuible si la marca es `publicable` y además la licencia leída es la de `PLANNING_LICENSE` (`redistribution_for_license`). Si no, la procedencia se construye como de solo uso interno, la puerta `PublishableLayer` la rechaza y el comando sale con 1 sin escribir nada. Una licencia nula no pasa ni el formato.
6. **Derivado anterior a los huecos o incoherente.** Un fichero sin `formato: "planeamiento@2"`, con una clave fuera de la lista blanca (feature, colección o procedencia, todas con `extra="forbid"`), una `categoria` que no casa con `classify_planning`, ids repetidos o una procedencia de feature distinta de la de la colección es corrupto, con la pista `regenera la capa con planeamiento-municipios --sin-red`. Los mensajes nombran fichero, posición y campo, nunca el valor.
7. **Simplificación** como el ADR 0036 (3 000 000 bytes, 2,0 m), por parte y conservando los huecos (`simplify_polygon_parts`). Con los datos de hoy ningún municipio la necesita (Aranjuez, el mayor, pesa 1 922 992 bytes).

### A revisar con el fundador

- El texto sale sin tilde («Catalogo»), como lo da IDEM. La cita completa la compone el visor (#402).
- Se publican las cuatro categorías, no solo la parcelación catalogada.
- La fecha publicada es la del instrumento de la capa, no prueba su vigencia actual; lo dice el aviso. No se ha localizado un plan especial de regularización posterior (REGISTRY.md, #388), lo que no significa que no exista.

## Consecuencias

- Una cuarta capa de superficies vuelve a añadir entidad, port, lector y ramas en el caso de uso y en el sink, y necesita ADR (decisión 3 del 0036).
- Montes, servidumbre, trazados, indicios y candidatos publicados no cambian ni un byte; publicar planeamiento solo reescribe sus ficheros y el índice.
- Los ids publicados (`CDID`) dependen de IDEM; nada los enlaza todavía. Si #403 los usa, deberá tratarlos como inestables.
- El visor no la pinta hasta #402 (`app.js` ignora una capa del índice sin entrada en `config.js`).
- Sin red al publicar, sin LLM y sin coste recurrente: ficheros estáticos.
