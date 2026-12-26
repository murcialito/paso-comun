# ADR 0178 — Dirección de paso de un polígono en la regla del ángulo (dentro de `discrepancia_trazados@5`)

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-26
- Historia: #1074 (hija de #1039). Enmienda el ADR 0177 §1 (quita la excepción de las contrapartes poligonales). No cambia los ADR 0025, 0102, 0126, 0147, 0151 ni 0176.

## Contexto
La regla del ángulo del ADR 0177 descarta la cobertura de una muestra del eje de una vía pecuaria cuando el segmento más cercano de la contraparte forma más de 60° con el eje. Al cerrar la PR #1064 se añadió una excepción: si la contraparte más cercana es un polígono, la regla no se aplica, porque el borde más cercano de un polígono no es una dirección de paso. Con una franja comparada consigo misma, el borde más cercano era a veces un remate y daba SOLAPE falso. Pero los caminos de Catastro (`catastro_vt`) son polígonos, así que la excepción apagaba la regla en todas las comparaciones con Catastro, y un camino de Catastro que cruza la vía volvía a cubrirla. Tomar el borde lateral más cercano (sin cabeceras) tampoco basta: en las puntas reales de una vereda hay aristas cortas y oblicuas que no son cabecera, y ahí falla también la dirección de la pieza del sujeto.

## Decisión
1. **Dirección de paso de un polígono** (`domain/polygon_direction.py`, solo stdlib). Junto a un punto `p`: se toma `q`, el punto del borde más cercano a `p` (vale con `p` dentro). Con las aristas de todos los anillos recortadas al disco de radio `COVER_POLYGON_DIRECTION_RADIUS_M` = 25 m centrado en `q`, se suma el tensor de orientación con ángulo doble, ponderado por la longitud recortada. La dirección es la de la resultante. Si su coherencia (|resultante| / longitud) es menor que `COVER_POLYGON_DIRECTION_MIN_COHERENCE` = 0,5, o no hay aristas en el disco, el polígono no tiene dirección junto a `p`.
2. **Regla con contraparte poligonal.** Si la contraparte más cercana de una muestra es un polígono, se compara su dirección de paso en el punto de la muestra con la del sujeto: la dirección de paso del sujeto en el mismo punto si el sujeto es una franja, o la de la pieza si es una línea. Mismo umbral de 60° (ADR 0177 §1). Si alguna de las dos direcciones no está definida, la muestra no se descarta. Las cabeceras del sujeto siguen sin descartarse (ADR 0177 §3).
3. **Contraparte lineal, sin cambios.** Pieza del sujeto frente al segmento más cercano, como en el ADR 0177.
4. **Versión.** Sigue `@5`: nunca se publicó un `@5` y el cambio entra antes de la primera regeneración (#1034). `@4` y los antecesores no aplican la regla.

## Consecuencias
- Un camino de Catastro que cruza la vía (o acaba en ella en T) deja de cubrirla, como uno del IGN. Un polígono alineado cubre, y un polígono comparado consigo mismo nunca se descarta, porque las dos direcciones salen de la misma función en el mismo punto.
- En un cruce o una esquina de caminos la dirección no está definida y se cubre como antes: la regla solo quita cobertura donde la dirección es clara.
- Hay una asimetría aceptada: frente a una línea, la franja del sujeto sigue usando la dirección de su pieza, que en las puntas oblicuas puede fallar. Unificarlo cambiaría el `@5` frente al IGN ya medido en #1039 y queda para otra historia si la medición lo pide.
- El radio (25 m) y la coherencia (0,5) son razonados, no calibrados. Se miden en la regeneración del lote 1 (#1034).
- Coste: un índice de aristas cacheado por polígono y solo para muestras ya cubiertas por un polígono. Sin red ni dependencias.

## Alternativas descartadas
- **Mantener la excepción**: apaga la regla en todo Catastro.
- **Borde más cercano que no sea cabecera** (`_is_head` en la contraparte): 18 muestras falsas en la Vereda de la Mesa real consigo misma (puntas oblicuas).
- **Eje largo de todo el polígono** (o de cada parte): los caminos de Catastro son largos, curvos y ramificados, y una dirección global no dice nada junto a la muestra.
- **Una versión `@6`**: sin ningún `@5` publicado, solo añade ruido a la cadena de predecesores.
