# ADR 0176 — Desplazamiento de menos de 50 m sin indicio y longitud en la confianza: criterio de discrepancia @5

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-25
- Historia: #1020 (hijas #1033 y #1034). Enmienda el ADR 0025 (paso 10, confianza; paso 11 nuevo) y el ADR 0147 §3 (versiones y cadena de predecesores). Complementa el ADR 0149 (longitud no significativa). Aplica los ADR 0044 §3, 0148, 0164 y 0168.

## Contexto

El criterio evalúa cada `roadlink` del IGN entero y aislado. Un trozo corto que sale casi en perpendicular desde un nudo junto a una vía pecuaria no tiene ninguna muestra en tolerancia, pero su mediana cae en el radio de búsqueda, así que sale DESPLAZAMIENTO. Como la confianza de un DESPLAZAMIENTO solo depende de la mediana, un trozo de 34 m sale «alta». Estos indicios no tienen eje (`sin_eje_via_no_pecuaria`) y el descarte de menos de 10 m del ADR 0149 no les llega. Medición de la madre (2026-12-25, #1020): de los 10 DESPLAZAMIENTO con sujeto IGN publicados o en revisión del piloto y el lote 1, 9 miden menos de 50 m y uno 61 m. La medición completa sobre los informes internos (#1033, CA10) da 4 con sujeto IGN de menos de 50 m en el piloto, todos en un municipio, de 0, 9, 33 y 34 m (publicados solo los de 33 y 34 m), y 7 de 8 en el lote 1 (0 a 42 m).

## Decisión

1. **Longitud mínima.** Un DESPLAZAMIENTO cuyo `longitud_sujeto_m` es menor que `DISPLACEMENT_MIN_LENGTH_M = 50 m` no es indicio (decisión del fundador, 2026-12-25, #1020). El umbral es inclusivo: 50 m se conserva. No hay regla de ángulo: con la longitud no aporta casos.
2. **Longitud en la confianza.** La confianza de un DESPLAZAMIENTO que se conserva se multiplica por `min(1, L / 100 m)`, la misma escala (`MIN_SIGNIFICANT_LENGTH_M`) que SOLAPE y AUSENTE_EN_FUENTE.
3. **Paso 11, sobre `@4`.** La regla se aplica al resultado `@4` ya calculado, con su evidencia y su confianza redondeadas. Todo lo que no es DESPLAZAMIENTO es idéntico a `@4` salvo la etiqueta.
4. **Alcance.** Todo DESPLAZAMIENTO. Con `kinds_kept`, ninguno conservado tiene como sujeto una vía pecuaria, así que son justo los «sin eje».
5. **Convergencia sin la regla.** `appears` llama a `compare_trail(..., displacement_floor=False)`: un tramo corto desplazado sigue siendo «No aparece». La regla es sobre qué es un indicio, no sobre si una fuente muestra un trazado.
6. **Versiones.** `CRITERION` = `discrepancia_trazados@5`, `PREVIOUS_CRITERION` = `@4` (pseudo-eje con holgura, calculado como hasta ahora) y `ANCESTOR_CRITERIA` = `(@3, @2, @1)` (pseudo-eje anterior). `predecesor` es el id `@4` publicado y `predecesores_anteriores` los de `@3`, `@2` y `@1`. No suben `prioridad_red`, `tramos_indicio`, `retirada_trozos`, `cruces_infraestructura`, `CUT_METHOD` ni `CANDIDATE_ID_METHOD`. Los lectores rechazan los informes y candidatos `@4`.
7. **Revisiones.** Cambian todos los ids de indicio y de tramo, y todas las huellas, porque el criterio forma parte de los dos. Las revisiones de `curated/` se trasladan con el ADR 0148: los tramos que se quedan casan 1→1 con solape 1, y los candidatos con origen = destino. Las decisiones de una tanda en `revision`, que solo están en el Worker, siguen lo que decida el fundador en #1034.

## Consecuencias

- Medido en local con la caché real (#1033, CA10). En el piloto desaparecen 4 DESPLAZAMIENTO con sujeto IGN, todos en 28013, de 0, 9, 33 y 34 m. Solo los de 33 y 34 m estaban publicados: los otros dos no eran publicables. Desaparece también 1 con sujeto Catastro en 28019, de 33 m, interno y sin publicar. En el lote 1 desaparecen 7 de los 8 con sujeto IGN, y el de 61 m sigue «baja». Ningún SOLAPE ni AUSENTE_EN_FUENTE cambia.
- Como el @5 no cambia la cobertura, `road_covered_m` es 0 en el @5 y `cambio_criterio` @4 → @5 no lleva `cubierto_por_red_ign` ni sus ids (revisión de la PR #1050). Un DESPLAZAMIENTO que desaparece no se rotula, por tanto, como cubierto por la red del IGN.
- Hay que regenerar la cadena entera, trasladar y republicar (hija B, #1034, con su runbook). La republicación automática (ADR 0146) falla hasta la pasada local con subida.
- Los enlaces publicados siguen resolviendo por `ids_anteriores`, salvo los de los indicios que desaparecen.
- Sin dependencias, red, fuentes, LLM ni coste recurrente. Ningún texto público nuevo: `descripcion_criterio` no cambia.

## Alternativas descartadas

- **Ángulo máximo respecto a la vía**: añade un parámetro que, con estos datos, la longitud ya cubre (decisión del fundador).
- **Solo el descarte de menos de 10 m**: deja los tres casos de 33-42 m.
- **Solo degradar la confianza**: los deja en el mapa como «baja».
- **Unir `roadlink` por nudos de grado 2**: mejora de método aparte (#1035). Aquí solo arregla 3 de 10 y no el caso de Ciempozuelos.
- **Aplicar la regla en la publicación o en `tramos-indicio`, sin versión nueva**: daría dos algoritmos con la misma etiqueta y una confianza que el criterio no explica (precedente del ADR 0147).
- **Congelar la clave del id en `@4`**: las huellas cambian igual, porque llevan el criterio.
- **Aplicar la regla también en la convergencia**: un tramo corto desplazado pasaría a «Aparece».
