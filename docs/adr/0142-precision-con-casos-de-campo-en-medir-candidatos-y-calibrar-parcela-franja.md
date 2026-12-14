# ADR 0142 — Precisión con casos de campo en `medir-candidatos` y `calibrar-parcela-franja`: colecciones por separado, referencia frente a método medido

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-14
- Historias: #548 (feature #539, épica #5). Desarrolla el ADR 0125 (§2, §8 y §9) y aplica el ADR 0038 (arnés y `MATCH_CRITERION_V1`) y el ADR 0087 (calibración de la franja).

## Contexto
El ADR 0125 deja los casos de campo en `curated/validacion/campo/<ine>.json` (`casos_campo@1`) para medir la precisión del piloto, nunca la cobertura, con un mínimo de 10 casos por municipio. Faltaba decidir cómo se usan en los dos informes de medición: contra qué conjunto se casa cada caso, cuándo un caso deja de valer, cómo se tratan las dos colecciones (`indicios`, `candidatos`) y qué hacer con un método medido distinto del que generó los casos (umbrales nuevos).

## Decisión
1. **Bloque aparte.** `medir-candidatos` y `calibrar-parcela-franja` añaden a su informe un bloque `campo` con solo agregados. `cobertura` y `precision` (cota inferior) siguen saliendo solo de `casos.json`; ninguna cobertura se calcula con casos de campo.
2. **Colecciones por separado.** Cada comando mide las dos colecciones contra su propio conjunto (candidatos a corte o ejes de las piezas con indicio) y da sus cifras por separado. Nunca se da una precisión que mezcle `indicios` y `candidatos`. El criterio es geométrico; cada cifra dice de qué colección sale.
3. **Referencia frente a método medido.** Un caso es `caso_caducado` si su elemento no existe o su huella cambió en la **referencia** de la que salió (lo publicado en `site/datos/discrepancias/` con `indicio_fingerprint`; el informe interno de candidatos de referencia con `candidate_fingerprint`), con `stale_field_cases`. Si está señalado o no se mira contra el **método medido** (`--entrada`). Así, medir umbrales nuevos no caduca los casos y un caso que el método nuevo deja de señalar cuenta como `ya_no_senalado`. Con los valores por defecto, en `medir-candidatos` referencia y método medido coinciden.
4. **Emparejamiento.** Un caso está señalado si algún elemento del método medido de su municipio cubre al menos `min_overlap` de la longitud del caso a `max_distance_m` o menos (`MATCH_CRITERION_V1`, paso `SAMPLE_STEP_M`), por elemento y no por unión, como el arnés de #110. Con varias líneas, la fracción se pondera por la longitud de cada línea.
5. **Recuentos y cifra.** Por caso, en este orden: `caso_caducado`, `ya_no_senalado`, verdadero positivo (`positivo` señalado) o falso positivo (`negativo` señalado). Precisión = verdaderos / (verdaderos + falsos) solo con `FIELD_CASE_MIN_EVALUABLE` (10) evaluables o más, por municipio y colección y en el total de cada colección; por debajo, «no hay casos suficientes para cifrar» y los recuentos. Se añaden los recuentos de motivos del fichero (los 9 del ADR 0125 §4, con 0).
6. **Sin ids ni valores.** Ni el informe ni la consola llevan ids de caso o de candidato; un fichero de campo no válido falla su municipio con un motivo sin valores, no se escribe el informe y el comando sale con 1. Sin ficheros de campo no se lee nada más y el bloque sale con ceros y «no hay casos de campo».
7. **Frase de circularidad sin marca.** La cabecera es `FIELD_CASE_CIRCULARITY`, la misma de `casos-campo`. Es texto interno, no se publica, y no lleva marca del fundador; si un día se publica la precisión de campo, esa historia trae su texto y su marca.
8. **Hexagonal.** Dominio `field_precision.py` (stdlib; reutiliza `line_overlap_fraction` y `stale_field_cases` sin cambiarlos); caso de uso `measure_field_precision.py` con los ports existentes `FieldCaseSource`, `PublishedIndicioSource` y `CutCandidateSource`; composición en `cli/main.py` (`--campo`, `--publicado`, `--referencia-candidatos`). Sin ports, adapters ni dependencias nuevas.

## Consecuencias
- Coste 0 €: cálculo local sobre ficheros pequeños.
- Mientras no haya comprobaciones de campo importadas, el bloque sale con ceros; las cifras llegan cuando el fundador importe comprobaciones y regenere con `casos-campo`.
- La colección `candidatos` solo tendrá casos en municipios que publican candidatos y con trazados redistribuibles (ADR 0125 §7); casi todas las cifras saldrán de `indicios`.
- Con la referencia por defecto, un caso de `candidatos` vigente siempre está señalado en `medir-candidatos`; `ya_no_senalado` solo aparece al medir un `--entrada` distinto o en `calibrar-parcela-franja`.
- `publicar-candidatos` no cambia: su lector de `medicion.json` ignora claves nuevas.
- #549 congela los ficheros de campo; este bloque los lee igual estén o no congelados.

## Alternativas descartadas
- Usar en `calibrar-parcela-franja` solo los casos de `indicios` y en `medir-candidatos` solo los de `candidatos`: dejaba sin medir la mayoría de casos en cada comando y obligaba a decidir qué colección «vale» para cada señal.
- Una sola precisión con las dos colecciones juntas: mezcla elementos de distinta naturaleza y oculta de dónde sale la cifra.
- Mirar la vigencia contra el método medido: al cambiar umbrales cambian confianza y fracciones, y con ellas la huella de cada candidato; todos los casos caducarían y no se podría medir un método nuevo.
- Contar etiquetas sin emparejar: un negativo que el método ya no señala contaría como falso positivo de unos umbrales que ya lo corrigieron.
- Marca del fundador en la frase de circularidad: es texto interno, la marca no protege nada y haría desaparecer la cabecera al cambiar la frase.
