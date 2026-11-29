# ADR 0072 — Publicación de la zona de servidumbre aproximada de los cauces: segunda capa de superficies, un port por capa y capa vacía explícita en el derivado

- Estado: aceptada
- Fecha: 2026-11-29
- Historia: #354 (hija A de #251, épica #4, feature #196); amplía los ADR 0036 y 0067. Parte de #247 (licencia) y #250 (capa derivada)

Nota de numeración: el diseño de #251 lo proponía como ADR 0068; ese número y el 0069 ya estaban ocupados en `main` y el 0070 en una PR abierta (#358). Renumerado de 0071 a 0072 tras la revisión: la PR abierta #360 (historia #241) ya añade el ADR 0071. Comprobadas el 2026-11-29 todas las PR abiertas (#344, #358, #360, #364): ocupan 0064, 0070 y 0071; el 0072 está libre (lección de #212).

## Contexto

El ADR 0067 añadió la primera capa de superficies a `publicar-capas` (montes de utilidad pública), con entidad, port y lector propios. Dejó abierto qué hacer con la segunda: «habrá que generalizar el port de lectura por capa». La segunda es la zona de servidumbre aproximada de los cauces de #250: franjas «eje + semianchura + 5 m» calculadas a partir de la colección `watercourse` de IDEE (IGN), en EPSG:25830. Tiene tres particularidades:

- es una obra derivada de un producto del IGN. La licencia (#247) la permite con la fórmula «Obra derivada de <identificador> <fecha> CC-BY 4.0 <atribución>», visible junto a los datos y repetida en resumen, linaje y restricciones de acceso;
- el fundador aprobó en #196 un texto de ficha literal y la quiere como capa de contexto, no como indicio;
- `servidumbre-cauces-municipios` (#250) no escribía fichero para un municipio sin cauces, así que «sin cauces» y «capa no generada» no se distinguían.

La tabla de productos del SCNE (`http://www.scne.es/tablaProductos.php`, leída el 2026-11-29) da para «Hidrografía» el identificador `IGR_HIDROGRAFIA v1`, la fecha `2023` y la atribución «IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es». El metadato de la colección (`spaignHIDROGRAFIA_IGR`) declara «IGR-HY CC BY 4.0 SCNE»: la licencia remite a la tabla, así que se usa la tabla.

## Decisión

1. **Atribución.** `Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es` (variante 1 de la tabla), en una constante de dominio (`WATERCOURSE_EASEMENT_ATTRIBUTION`) que copian literalmente `NOTICE` y, en la hija B, `site/config.js`. La variante 2 no se usa porque su lista de productores no se pudo leer entera.
2. **Un port por capa de superficies.** `WatercourseEasementPiece` y `DerivedWatercourseEasementLayer` (dominio), `MunicipalWatercourseEasementLayerPort` (port) y `GeoJsonWatercourseEasementLayerReader` (adapter). No se crea un port genérico: las listas blancas de cada capa son distintas y un port genérico solo movería al sink la distinción por tipo. `PublishLayersUseCase` recibe un lector opcional por capa de superficies.
3. **Catálogo.** `servidumbre_cauces` entra en `AreaLayerId`, `PUBLISHED_AREA_LAYERS` (con `method` y `card`, campos opcionales nuevos de `AreaLayerSpec`), `PUBLISHABLE_LAYER_IDS` e `INDEXED_LAYER_IDS`. Sin `--capa` se siguen publicando solo las dos capas de trazados.
4. **Formato publicado.** `site/datos/servidumbre_cauces/<ine>.geojson`, EPSG:4326 con 6 decimales y polígonos válidos sobre lo publicado (ADR 0067, decisión 5). Propiedades por feature, construidas campo a campo: `nombre`, `anchura_usada`, `ancho_m` y `ficha` (el texto aprobado, literal). Colección: `capa`, `municipio`, `nombre_municipio`, `atribucion`, `aviso`, `metodo` y `procedencia`. El sidecar añade `metodo`, `ficha`, `metadatos_licencia` (`resumen`, `linaje` y `restricciones_acceso`, los tres con la atribución) y `transformacion.poligonos_reparados`. Montes y trazados no cambian ni un byte.
5. **Capa vacía explícita en el derivado.** `servidumbre-cauces-municipios` escribe para un municipio sin cauces una colección sin features con la procedencia del límite del IGN, como montes y vías pecuarias. En `publicar-capas`, sin fichero = fallo con la pista de regenerar y colección vacía = «capa vacía, no se publica». Enmienda el criterio de #250 que decía «no escribe fichero» (`test_historia_250.py::test_ca4`).
6. **Capa de contexto en el visor** (hija B): apagada por defecto, debajo de todas las demás, gris azulado apagado, continua y fina, con relleno tenue; la ficha muestra el texto aprobado desde `config.js`. No entra en el kit de campo.
7. **Simplificación sin cambios** (ADR 0036): 3 000 000 bytes, 2,0 m.

## Consecuencias

- Una tercera capa de superficies añade otra vez entidad, port, lector y ramas en el caso de uso y en el sink, y sigue necesitando ADR (decisión 3 del 0036).
- Los derivados de servidumbre escritos antes de este ADR no tienen el fichero de los municipios sin cauces: hay que regenerarlos con `servidumbre-cauces-municipios --sin-red`.
- Los ids publicados (`<ine>-<k>`) no son estables si IDEE añade o quita un cauce. Nada los enlaza.
- Si el fundador prefiere la variante 2 de la atribución, se cambian la constante, `NOTICE` y `config.js` en una PR, y se vuelve a publicar.
- Sin red, sin LLM y sin coste recurrente.
