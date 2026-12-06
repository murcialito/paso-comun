# ADR 0115 — Capa de contexto del Nomenclátor Geográfico Básico: fuentes, manantiales, pozos y puentes cerca de los trazados, sin nombre publicado

- Estado: aceptada
- Fecha: 2026-12-05
- Historia: #619 (hijas #631, #632 y #633); parte de #586 (verificación) y #214. Amplía los ADR 0036, 0067 y 0072

## Contexto

El NGBE (IGN) es un producto nuevo de un proveedor ya registrado, con licencia CC BY 4.0 `confirmado` (REGISTRY.md, #586). El fundador lo quiere como capa de contexto del visor (comentario del 2026-12-05 en #619): solo las fuentes, manantiales, pozos y puentes con nombre, a ≤ 200 m de una vía pecuaria o del camino actual, fuera del kit de campo y con un texto de ficha aprobado. El servicio no tiene clases «Fuente» ni «Puente»: van en «Hidrónimo puntual» (`5.5`) y «Construcción/instalación abierta» (`2.2.1`), y solo el nombre (`etiqueta`) los distingue. Ese nombre puede contener el de una persona. `numberMatched` no coincide con lo que entrega el servicio. El 90 % de los topónimos viene de la BTN25.

## Decisión

1. **Descarga.** API Features `https://api-features.ign.es/collections/namedplace/items` por municipio: bbox del término del IGN (EPSG:25830 → EPSG:4326 lon,lat, +0,001°), `limit=1000`, siguiendo `rel=next` hasta que no haya enlace o la página venga vacía, sin ids repetidos, como mucho 50 páginas y con caché cruda inmutable en `data/raw`. `numberMatched` se anota y no se compara.
2. **Filtro cerrado en el dominio** (`domain/named_place.py`, método `nomenclator_ngbe_cercania@1`), por este orden: dentro del término; clase admitida por pareja exacta código–nombre (`5.5` «Hidrónimo puntual», `2.2.1` «Construcción/instalación abierta»); palabra inicial exacta de la etiqueta en una tabla cerrada (`5.5`: Fuente, Manantial, Pozo; `2.2.1`: Puente, Pontón, Puentecillo), sin normalizar; y distancia ≤ 200 m, en EPSG:25830, al borde de una pieza derivada de `vias_pecuarias` o `camino_actual` del municipio (0 = dentro). El umbral es un valor inicial **no validado** (a revisar con el fundador). Los descartes se cuentan por motivo cerrado. Un código mal formado, un tipo vacío o una pareja incoherente hacen fallar el municipio. Cambiar la tabla o el umbral sube la versión del método.
3. **Sin nombre.** La etiqueta solo se usa en memoria para clasificar. No se guarda, no se imprime y no se publica. Se publica el subtipo (`fuente|manantial|pozo|puente`), que el visor rotula. Publicar nombres exigiría una lista blanca curada y otra decisión.
4. **Capa de contexto.** No es indicio ni señal, no cambia `confianza` ni `convergencia` y no entra en el kit de campo.
5. **Publicación (hijas #632 y #633).** Primera capa de **puntos** de `publicar-capas` (`PointLayerId`, `PUBLISHED_POINT_LAYERS`), con port y lector estricto propios (ADR 0072 §2) y capa vacía explícita en el derivado (ADR 0072 §5). `site/datos/nomenclator_ngbe/<ine>.geojson` lleva solo `id`, `subtipo`, `fecha_dato` y `ficha`. El sidecar lleva la regla del filtro y el umbral. La ficha es el texto aprobado, con marca por huella (`NAMED_PLACE_TEXT_VALIDATION`): sin marca, o con otra huella, no se publica.
6. **Visor (hija #633).** Tipo de capa `punto` (círculos), apagada por defecto, oculta si no hay ficheros, con estilo propio de contexto y rótulo por subtipo.
7. **Reparto.** La hija A (#631) entrega el derivado: dominio, port de descarga, caso de uso, adapter `nomenclator_ign`, escritor `named_place_writer` y el comando `nomenclator-ngbe-municipios`. Nada de `site/` ni del visor.

## Consecuencias

- Un topónimo no prueba que el lugar exista ni que sea accesible. La ficha lo dice y la capa no alimenta ningún indicio.
- No es cobertura independiente de la BTN25: no debe sumarse como segunda fuente en ninguna convergencia futura.
- Los recuentos dependen del umbral no validado y de las capas de trazados del momento. Regenerar trazados obliga a regenerar esta capa.
- Cada familia de capas nueva sigue añadiendo un tipo de capa propio (puntos aquí) en vez de forzar una forma común.
- Dependencia nueva de terceros: ninguna (`pyproj` ya estaba y solo se usa en el adapter). Coste recurrente: ninguno (datos públicos, lote local, ficheros estáticos).

## Alternativas descartadas

- **Publicar la etiqueta**: puede llevar el nombre de una persona; contradice «nunca se nombra a propietarios».
- **Normalizar mayúsculas, tildes y espacios al clasificar**: adivina; una variante cae en `etiqueta_fuera_de_lista`.
- **Medir contra las capas publicadas**: están en EPSG:4326 y redondeadas; las derivadas son la misma geometría en la proyección métrica y sin redondeo.
- **Un port de shapely para la distancia**: ~30 candidatos por municipio, `distance_point_to_shape` del dominio basta.
