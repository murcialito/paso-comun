# ADR 0149 — Tramos de indicio de longitud no significativa: descarte bajo 10 m, motivo `sin_tramos_significativos` y método `tramos_indicio@4`

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-21
- Historia: #843. Enmienda el ADR 0091 (§5 y §8; mismo patrón que su enmienda de #793) y el ADR 0148 (lista de motivos de `sin_traslado`). Aplica los ADR 0097, 0133, 0140 y 0146.

## Contexto

Los tramos de indicio se forman uniendo las proyecciones de los trozos sobre el eje de la vía y fundiendo huecos de hasta 25 m. Un tramo de menos de 50 m se marca `muy_corto` y se publica igual. En el piloto (2026-12-21) había 9 tramos publicados de menos de 5 m y 23 de menos de 10 m, en tres municipios. Uno de ellos, de menos de 1 m, era el único tramo de un indicio y sobre el terreno la vía va por la carretera. Por debajo de 10 m el tramo está por debajo de la incertidumbre del propio método (distancia mínima al eje de 10 m, salto máximo de 5 m): no se ve en el mapa ni se puede recorrer. El histograma no tiene hueco natural: el umbral es una decisión de criterio.

## Decisión

1. **Descarte.** Tras fundir intervalos y medir la parte en el municipio, un grupo de km de longitud < `STRETCH_DISCARD_BELOW_M = 10 m` (estricto) no es tramo: no se escribe ni se publica. Sus km quedan en el fichero interno (`tramos_descartados_km`) como rastro. Valor inicial no validado; va en `umbrales` (`longitud_descarte_m`).
2. **Motivos.** Los trozos que solo daban a grupos descartados llevan `tramo_no_significativo`. Un indicio sin tramos por esta causa es `sin_tramos_significativos`; si además algún grupo cae fuera del municipio, prevalece `sin_tramos_en_municipio`. Un grupo de longitud 0 tras redondear sigue como hasta ahora.
3. **Publicación.** Un indicio `sin_tramos_significativos` no se publica (ni tabla, ni imágenes, ni feature, ni retirada de #416). Se cuenta en `tramos.sin_tramos_significativos` del `.procedencia.json`, sin ids. Un tramo entre 10 y 50 m sigue publicándose con `muy_corto`. Las dos causas de no publicar pasan por un único predicado del dominio (`stretches_unpublished`).
4. **Ids y huellas.** Un tramo conservado mantiene su id interno y público, sus km y su huella: el descarte va después de fundir y no toca a los vecinos. Ningún id de indicio cambia.
5. **Revisiones.** Las de un tramo descartado no se trasladan, porque no hay tramo. En `trasladar-revisiones` (ADR 0148), un tramo revisado de menos de 10 m sin traslado queda con el motivo `tramo_no_significativo` en lugar de `sin_pareja` o `solape_insuficiente`, y se lista al fundador. Los ficheros de revisiones no se tocan. Un tramo corto con pareja única se traslada como hasta ahora.
6. **Versión.** Método `tramos_indicio@4`; la clave del id sigue en `tramos_indicio@1`. Un fichero `@3` se rechaza con `STRETCH_FILE_METHOD`. No suben `retirada_trozos` ni `cruces_infraestructura` por esta decisión.

## Consecuencias

- Regenerar `tramos-indicio` y lo que sigue. Se hace en la misma pasada local que los ADR 0147 y 0148 y que #844 y #845, para que las revisiones se trasladen una sola vez.
- La republicación automática (ADR 0146) falla en cada municipio hasta esa pasada, porque su entrada lleva un fichero de tramos `@3`.
- Se pierden los enlaces publicados a los tramos descartados de indicios que dejan de publicarse, como en #793.
- Sin dependencias, red, LLM ni coste.

## Alternativas descartadas

- **Umbral de 5 m**: deja artefactos de 5 a 10 m que tampoco se pueden verificar.
- **Publicar el indicio como «sin eje»**: no tiene trazado que mostrar, y el caso típico es que la vía coincide con otra infraestructura.
- **Fundir el tramo corto con el vecino más cercano**: dibujaría como continuo lo que no lo es y movería ids y km de tramos legítimos.
- **Descartar antes de fundir**: cambiaría los km, y por tanto los ids, de tramos que hoy se forman fundiendo piezas cortas.
- **Tratar también los grupos de longitud 0**: retiraría indicios que hoy se publican como «sin eje»; queda para otra historia si hace falta.

## Enmienda (#1007, 2026-12-25): el mínimo de 10 m también en la retirada

**Contexto.** La retirada de trozos (ADR 0128 §2, `_stretch_parts`) solo descartaba las partes de menos de 25 m que tocan lo retirado. Una parte corta separada del corte sobrevivía con cualquier longitud mayor que 0,01 m (caso real: 0,6 m a 13,7 m del corte, publicado como `km 0,607–0,607`).

**Decisión.** Toda parte que deja la retirada y mide menos de `STRETCH_DISCARD_BELOW_M` (10 m) se descarta, toque o no lo retirado. Una parte de menos de 25 m que toca lo retirado sigue contando como residuo; las demás de menos de 10 m cuentan en `recuento.partes_no_significativas`, y el umbral sale en `umbrales.longitud_descarte_m`. La regla de cruces con la red del IGN (ADR 0150) usa la misma función: un cruce que solo deja partes de menos de 10 m vacía el tramo y se aplica. Un indicio con eje que se queda sin tramos no sale (ADR 0128 §4). Las decisiones sobre tramos que desaparecen siguen el §5: no se trasladan y se listan con `tramo_no_significativo`. Sube el método a `retirada_trozos@4`; `cruces_infraestructura@2` y `tramos_indicio@4` no suben.

**Consecuencias.** Ningún tramo publicado ni de paquete mide menos de 10 m. Ids y huellas de las partes que quedan no cambian (el método de retirada no entra en `huella_indicio@1`), así que los traslados casan igual. Los ficheros de trozos retirados `@3` se rechazan hasta repetir `publicar-discrepancias`; tras fusionar hay que repetir la pasada local y la republicación.
