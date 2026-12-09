# ADR 0096 — Planeamiento por trozo de indicio: categorías de contexto, «menor área primero» e informe de señal por trozo

- Estado: aceptado
- Fecha: 2026-12-02
- Historias: #415 (madre #328; consumidores #416 y #403)

## Contexto

El fundador decidió el 2026-11-29 (#328) que los trozos de indicio en parcelación catalogada, suelo urbano o urbanizable sectorizado reciban el mismo trato (no publicarse como indicio ordinario; lo hace #416). Hace falta, por trozo, cuántos metros caen en cada clase de suelo. La capa derivada de #398 (`data/derived/planeamiento/<ine>.geojson`) da cuatro categorías (`urbano`, `urbanizable`, `no_urbanizable`, `parcelacion_catalogada`) y no distingue el urbanizable sectorizado; además no conserva los huecos de IDEM, así que un polígono puede cubrir la isla de otro. IDEM no usa la palabra «sectorizado» en el ámbito: dice «Programado», «No Programado», «Apto para urbanizar» o «Suelo Urbanizable», y un polígono de Aranjuez dice «Programado» en la clasificación general y «No Programado» en el detalle.

## Decisión

1. **Informe propio.** Comando `planeamiento-trozos`: lee el informe INTERNO de discrepancias y la capa derivada de #398, y escribe `data/derived/planeamiento_trozos/interno/<ine>.json` con el formato de «señal por trozo» del ADR 0084 §7. No amplía `discrepancias` (ADR 0084 §1). Trozo, identidad `(record_id, k)` y selección de indicios, los del ADR 0084 §2; coherencia del consumidor, la del ADR 0084 §8, más el `sha256` de la capa leída.
2. **Siete categorías de contexto** (`PlanningContextCategory`, en este orden): `parcelacion_catalogada`, `suelo_urbano`, `suelo_urbanizable_sectorizado`, `suelo_urbanizable_sin_precisar`, `suelo_urbanizable_no_sectorizado`, `no_urbanizable` y `sin_clasificar` (metros sin polígono). El urbanizable se reparte según la disposición transitoria primera de la Ley 9/2001 del Suelo de la Comunidad de Madrid (BOE-A-2001-18984, #dtprimera): programado y apto para urbanizar → sectorizado; no programado → no sectorizado. «Suelo Urbanizable» sin más, o una general y un detalle que no coinciden en la sectorización → `sin_precisar`: no se adivina. Un texto fuera de la tabla hace fallar el municipio. La transitoria aplica también al no urbanizable común el régimen del no sectorizado; no se aplica aquí, porque el contexto es la clasificación dibujada, no el régimen.
3. **Metros por categoría.** Shapely detrás de `LineZoneCoverPort` (por lotes: todos los trozos del municipio contra todas las zonas). Lo que cae en varias zonas cuenta para la primera en el orden recibido; el dominio ordena las zonas por **menor área primero** (empate: id), de modo que una isla, siempre menor que el polígono en cuyo hueco está, gana sea cual sea su categoría, y el resultado no depende del orden del fichero. `sin_clasificar` = longitud − suma; un exceso de más de 0,01 m es un fallo. Valores a 2 decimales; tolerancia de la suma, 0,05 m.
4. **Predominante**: la categoría con más metros; empate exacto por el orden del punto 2.
5. **Sin capa no es fallo.** Sin fichero de la capa, o con una capa de cero polígonos, cada trozo es `sin_datos` con su motivo (nunca `no_urbanizable` ni `sin_clasificar`), se escribe el informe y se avisa en stderr. Un fichero de capa no válido sí falla el municipio.
6. **Interno.** Lleva `record_id`, así que nunca va a `site/` (ADR 0057), aunque la capa sea CC BY 4.0. Sin geometría, sin textos de clasificación ni de instrumento, sin titularidad. Método `planeamiento_trozo@1`; cambiar la tabla, la regla de solape o la tolerancia sube la versión.

## Consecuencias

- Calculable sin red, sin LLM, reproducible byte a byte; no cambia nada publicado. Publicar o retirar trozos es #416; la frase de la parcelación catalogada, #403 (puede leer este fichero en lugar de volver a cruzar).
- Límite: un hueco de IDEM que no ocupa ningún otro polígono cuenta como el polígono exterior, no como `sin_clasificar`. No se ha visto (la clasificación es una partición del término); si aparece, la corrección es conservar los huecos en #398 (#494). Cuando #494 conserve los huecos, el lector de esta historia (que hoy rechaza un hueco porque el escritor de #398 nunca lo escribe) tendrá que aceptarlos y la regla «menor área primero» seguirá valiendo.
- Qué categorías retira la publicación es decisión de producto de #416; `suelo_urbanizable_sin_precisar` y `suelo_urbanizable_no_sectorizado` quedan registradas sin decidir.
- La categoría se basa en la fecha del instrumento de la capa, no en su vigencia actual (aviso de #398): una modificación posterior no se ve.
- Ninguna dependencia nueva.

- Actualización (#697, 2026-12-09): desde #697 las zonas conservan los huecos de la capa derivada (#494): el lector acepta anillos interiores, `LineZoneCoverPort` recibe `PolygonPart` y el hueco no es zona. La ordenación «menor área primero» usa el área neta (exterior menos huecos, sumada por partes); sin huecos el resultado es idéntico al anterior. Sin cambios en el informe.

## Actualización (#706)
Enmendado por el ADR 0130: cruces con suelo de infraestructuras del planeamiento (intervalos por trozo en `planeamiento_trozo@2` y recorte propio en `retirada_trozos@2`).
