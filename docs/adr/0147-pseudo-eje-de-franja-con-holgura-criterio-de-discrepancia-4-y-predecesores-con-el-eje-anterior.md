# ADR 0147 — Pseudo-eje de franja con holgura al borde opuesto, criterio de discrepancia @4 y predecesores con el eje anterior

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-21
- Historia: #846 (hija A de #838). Enmienda el ADR 0025 (§2, pseudo-eje de las franjas), el ADR 0102 §1 (las secciones salen del mismo recorrido de piezas) y el ADR 0126 §3 y §5 (versiones y cadena de predecesores). Aplica los ADR 0044 §3, 0050, 0062 §5, 0097 §5 y 0146.

## Contexto

El pseudo-eje de una franja desplaza cada lado del anillo por su normal interior la misma semianchura media `h = |área| / perímetro`. Donde la franja es más estrecha que `h` (puntas agudas, cabeceras recortadas por el límite municipal), la muestra sale por el lado opuesto, fuera de la vía. En el piloto (2026-12-21), de 63 a 345 muestras de vía pecuaria por municipio quedaban a más de 1 m fuera. 7 de los 83 candidatos sobre vías tenían menos del 90 % de su longitud dentro de la vía, y uno, ninguna: disparaba «dentro de cierre» sobre una parcela por la que la vía no pasa. El mismo pseudo-eje lo usan las discrepancias, `strip_cover`, `image_axis`, los candidatos y la prioridad de red.

Una semianchura local `min(h, t/2)` movía del 40 al 60 % de las muestras y cambiaba resultados donde no había fallo. Con una holgura de 1 m al borde opuesto solo se mueven las muestras con sección `t < h + 1 m` (del 1 al 10 %), y ningún candidato queda por debajo del 90 %. Aun así, las puntas entran en casi todas las zonas `SOLAPE` de vía (del 40 al 100 % por municipio), así que cualquier corrección cambia la mayoría de los ids.

## Decisión

1. **Pseudo-eje con holgura.** Cada punto del pseudo-eje (medio y extremos de cada pieza) se desplaza `h` si su sección (rayo por la normal interior hasta el primer borde) es ≥ `h + STRIP_AXIS_CLEARANCE_M` o no tiene corte; si no, `min(h, max(t/2, t − STRIP_AXIS_CLEARANCE_M))`. `STRIP_AXIS_CLEARANCE_M = 1,0 m`, valor razonado, no calibrado. Un extremo de pieza en un **vértice agudo** (la arista vecina forma menos de 90° con la de la pieza) no tiene sección, porque el rayo sale del polígono nada más empezar: se desplaza `h` si ese punto queda dentro del sujeto o a no más de la holgura de su borde y, si no, se queda sobre el borde. No se descarta ni se recorta ninguna muestra: el número, el orden y el peso no cambian, y donde nada se mueve el resultado es idéntico bit a bit.
2. **Un solo recorrido de piezas** (`domain/strip_pseudo_axis.py`; el nombre `strip_axis.py` ya era el eje de Voronoi del ADR 0091) para `trail_samples` y `strip_cover`. Las secciones transversales no cambian.
3. **Versiones.** `CRITERION` pasa a `discrepancia_trazados@4`, `PREVIOUS_CRITERION` a `@3` y `ANCESTOR_CRITERIA` a `(@2, @1)`. `prioridad_red` pasa a `@2` y su lector rechaza `@1`. No suben `CUT_METHOD`, `CANDIDATE_ID_METHOD`, `CONVERGENCE_METHOD`, `tramos_indicio`, `retirada_trozos` ni `cruces_infraestructura` (precedente de los ADR 0050, 0102 §6 y 0126 §6). El lector de candidatos rechaza un fichero con otro `criterio_discrepancias`.
4. **Predecesores con el eje anterior.** `@3`, `@2` y `@1` se calculan con el pseudo-eje anterior (`legacy_trail_samples`), que solo existe para eso. Así `predecesor` es el id hoy publicado y la cadena de enlaces del ADR 0126 §5 se conserva. Sujetos sin piezas movidas (y líneas): un solo cálculo de distancias. `newly_covered_bbox` compara `@4` con `@3`.
5. **Revisiones.** Cambian todos los ids de indicio y de tramo. Las revisiones se trasladan al tramo equivalente con el ADR 0148 (decisión del fundador, 2026-12-21). Lo que no tiene pareja única queda huérfano y se lista. En `curated/` no se reescribe nada: el traslado es un fichero nuevo.

## Consecuencias

- Regenerar toda la cadena de discrepancias, candidatos y prioridad (orden en `docs/comandos.md`). La republicación automática (ADR 0146) falla en cada municipio (`publicacion_fallida`) hasta la siguiente pasada local con subida, porque su entrada lleva un informe `@3`.
- Los enlaces publicados siguen resolviendo por `ids_anteriores`, salvo los de los indicios que desaparecen.
- Las franjas con piezas movidas calculan las distancias dos veces; `trail_samples` lanza dos rayos por pieza (`strip_axis_pieces` se memoiza por forma).
- Sin dependencias, red, fuentes nuevas, LLM ni coste recurrente.

## Alternativas descartadas

- **Recortar solo el tramo del candidato** (`candidato_corte@3`): deja el artefacto en las discrepancias, en `image_axis` y en los tramos de indicio.
- **Quitar las muestras de fuera**: cambia pesos y longitudes, y deja huecos en las zonas y en los tramos.
- **Semianchura local `min(h, t/2)`**: más cercana a un eje medio, pero mueve la mitad de las muestras y cambia resultados sin fallo.
- **Mantener `@3`**: dos algoritmos con la misma etiqueta, y solo salva un 20 % de los ids.
- **Eje medio real (esqueleto)**: fuera de alcance; el eje de los tramos ya es el esqueleto del ADR 0091.

## Límites conocidos

Donde la franja tiene menos de 2 m de ancho, el pseudo-eje va por la mitad de la sección. Fuera de las puntas, el eje sigue a `h` del borde aunque la vía se estreche (ancho entre `h + 1` y `2h`). Las secciones de más de 150 m siguen sin franja.

### Enmienda (historia #931, 2026-12-23): el candidato puede separarse del eje de los tramos del indicio

Medida local sobre el piloto con `discrepancia_trazados@4` (muestras cada 2 m del candidato contra la unión de los tramos de su indicio): los 73 candidatos quedan dentro de la franja de su vía (100 % de la longitud a 1 m), pero 6/73 tienen algún punto a más de 15 m de los tramos de su indicio y 17/73 a más de 5 m; por longitud, el 1,6 % del candidato está a más de 15 m y el 6,1 % a más de 5 m. Los tramos son trozos del eje Voronoi del elemento completo de la IDEM (ADR 0091); el candidato sale del pseudo-eje de la franja recortada por municipio (ADR 0025). Tres causas, ninguna es un fallo:

1. **Cuerpo con desplazamiento constante.** `h = área / perímetro` no es la semianchura local: con el perímetro inflado por bordes irregulares, o en una franja que se ensancha, el pseudo-eje queda a `|semiancho local − h|` del eje (≈ 10 m en el piloto).
2. **Cabeceras recortadas por el límite municipal y puntas agudas.** El pseudo-eje de una pieza corta cruza la franja de borde a borde (pieza transversal) o va pegado al borde (holgura de 1 m); queda a lo sumo a la semianchura de la franja (≈ 35-37 m en vías de 71-75 m). El eje Voronoi termina antes de la cabecera.
3. **Picos hacia el borde** en cruces y ensanches: una muestra a 1-5 m del borde en medio de un tramo bien colocado, hasta ≈ 32 m.

Es esperable. El candidato siempre está dentro de la vía, y la distancia máxima observada es la semianchura de la franja. Ningún consumidor relaciona un candidato con los tramos por geometría: el vínculo es `registros_base` (la comparación por distancia de `candidate_evaluation` es con casos conocidos, no con tramos). Por eso no cambia ninguna versión (`discrepancia_trazados@4`) ni ningún id, ni hace falta texto público nuevo. Los casos se fijan con geometrías sintéticas en `tests/domain/test_strip_pseudo_axis.py`. Un pseudo-eje más cercano al eje medio sería otra historia con ADR (cambia casi todos los ids).

## Enmienda (historia #845, ADR 0151, 2026-12-22)

El `@4` incluye también la cobertura de un tercero del ADR 0151: en el par vía pecuaria → Catastro `VT`, una carretera asfaltada del IGN que recorre la franja por dentro la cubre. Se pliega aquí en lugar de subir a `@5` porque ni `@4` ni `prioridad_red@2` se llegaron a publicar.
