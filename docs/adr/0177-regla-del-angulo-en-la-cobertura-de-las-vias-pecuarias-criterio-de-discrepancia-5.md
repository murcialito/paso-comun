# ADR 0177 — Regla del ángulo en la cobertura de las vías pecuarias (dentro de `discrepancia_trazados@5`)

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-25
- Historia: #1039 (hija C de #1020, hermana de #1033). Completa el ADR 0176 (longitud mínima del DESPLAZAMIENTO y longitud en la confianza); las dos entran juntas en la versión `@5` y no se fusionan antes de #1037.
- No cambia los ADR 0025, 0102, 0126, 0147 ni 0151.

## Contexto
Con la caché real, en solo lectura (piloto: 73 registros; lote 1: 50), un camino que cruza casi en perpendicular una vía pecuaria cubre unos metros de su eje y quita al sujeto un SOLAPE o una AUSENCIA que son reales (el caso de Morata y varios SOLAPE cortos). Ningún indicio de vía desaparece con ningún umbral: la regla solo quita cobertura, así que los indicios se alargan o se unen. Con 75° cambian de longitud 21 (piloto) y 15 (lote 1); con 60°, 33 y 20; con 45°, 35 y 24, pero 45° ya trata como no cubiertos caminos que siguen la vía en una curva.

## Decisión (fundador, 2026-12-25)
1. **Regla.** En los sujetos de `COVER_ANGLE_SUBJECTS` (`via_pecuaria_oficial`), una muestra del eje solo cuenta como cubierta por el par si, además de estar a `tolerancia_par_m` o menos, el segmento más cercano de la contraparte forma como mucho `COVER_MAX_ANGLE_DEG` = 60° con la dirección local del eje (ángulo entre rectas, de 0° a 90°; el sentido no importa). El resto del criterio es igual. La cobertura por franja ya exige su ángulo máximo y no cambia. La regla solo se aplica cuando la contraparte más cercana es una línea: si es una franja (polígono), su borde no es una dirección de paso y la muestra se cubre como antes.
2. **Versión.** Misma `@5` que el ADR 0176: nunca se publicó un `@5`, así que no hace falta una versión más. `@4` y los antecesores se calculan exactamente como antes (sin la regla): solo el criterio actual (`current`) la aplica, y por tanto `predecesor` y `cambio_criterio` comparan el `@4` publicado con el `@5` ya filtrado.
3. **Dirección del eje.** La de la pieza del pseudo-eje (extremo a extremo de la muestra). En una franja, las cabeceras (el borde cruza el eje: sección transversal medible nula o mayor que `COVER_HEAD_SECTION_FACTOR` = 2,5 veces la anchura `2·h`) no tienen dirección de eje y no se descartan, para que un camino que entra por la cabecera no deje al sujeto con una ausencia espuria.
4. **Convergencia.** También se aplica ahí (a diferencia de la longitud mínima, que no entra): un cruce perpendicular no puede decir «Aparece». `appears` usa la misma regla y sigue llamando con `displacement_floor=False`.
5. **Efectos.** `road_covered_m` y `road_from_kind` quedan a 0 y `None` en el `@5`, como en el ADR 0176 (ningún cambio de `@4` a `@5` se debe a la carretera); `unpaved_strip_m` sale del cálculo del `@5` con la regla, coherente con `current`. Puede nacer algún indicio nuevo de menos de 25 m, que el descarte de menos de 25 m deja fuera.
6. **Límite de la medición.** Se midió por segmento (eje de unos 5 m frente al tramo del IGN o de Catastro), no sobre ventanas de 30-50 m; con ventana, los cambios serían algo menores en curvas.

## Alternativas descartadas
- **45°**: trata como no cubiertos caminos que en una curva o un cruce en Y siguen la vía (riesgo de falsos indicios).
- **75°**: apenas toca nada más que los cruces claros.
- **Una versión `@6`**: sin publicar ningún `@5`, solo añade ruido a la cadena de predecesores.
