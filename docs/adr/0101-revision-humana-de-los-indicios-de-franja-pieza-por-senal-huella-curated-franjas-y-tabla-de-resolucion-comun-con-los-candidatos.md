# ADR 0101 — Revisión humana de los indicios de franja: pieza por señal, huella, curated/franjas y tabla de resolución común con los candidatos

- Estado: propuesta
- Fecha: 2026-12-02 (diseño del arquitecto; implementado en #534)
- Historias: hija de #245 (feature #200). Publicación en la hermana; #446 añade su señal. Desarrolla los ADR 0047 y 0068; aplica los ADR 0071, 0087 y 0090.

## Contexto

Las señales de franja (#243 estrechamiento por Catastro, #241 ocupación por SIGPAC, #443 parcela en la franja) dan un resultado por pieza `via` de la capa de vías pecuarias, medio sobre la pieza entera en el municipio. El fundador decidió en #200 que solo se publique lo que una persona haya revisado, como los candidatos a corte. La revisión de candidatos (ADR 0047/0068) está atada a `CutCandidate` y a su `candidate_id`.

## Decisión

1. Elemento revisable = (municipio, señal, pieza), con el id de pieza de la capa derivada (dato público). Solo las piezas con `indicio`; una revisión de algo que ya no es indicio es huérfana.
2. Contrato `StripSignalSpec` / `STRIP_SIGNALS` (`domain/strip_signals.py`): señal, método aceptado, fuente de la que deriva, si el fichero lista todas las piezas, comando para regenerar. Añadir una señal es añadir una entrada y su lector `StripSignalSource`.
3. Huella `strip_fingerprint`: señal, método, municipio, pieza, código, nombre, tipo, banda de confianza, fracción a 3 decimales y geometría de la pieza a 0,01 m. Excluye procedencias, anchuras en metros y recuentos de parcelas.
4. Entrada humana en `curated/franjas/<ine>/revisiones/<usuario>.json`, formato cerrado, solo ficheros por revisora; régimen compartido con los candidatos (`curated/candidatos/revisoras.json`). Ningún agente aprueba ni rechaza.
5. Una sola tabla de resolución (`domain/review_resolution.py`, `resolve_reviews`) para candidatos y franjas; `candidate_review.py` la envuelve sin cambiar mensajes ni comportamiento. Desempatadores comunes (`REVIEW_TIEBREAKERS`, reexportado como `CANDIDATE_TIEBREAKERS`). `ReviewerRoster` y `TRANSITION` se quedan en `candidate_review.py` (su error es `InvalidCandidateReviewError`, que los tests de #237 fijan); la tabla recibe el régimen por un `Protocol` (`double_required()`).
6. Lector de #243 (`GeoJsonWidthSignalReader`): confianza numérica a banda con `confidence_level`; `sin_parcela_camino` cuenta como `sin_indicio` sin fracción; un cociente mayor que 1 en `sin_indicio` se acota a 1; no lee anchuras ni recuentos.
7. Comando interno `revision-franja`, sin red, sin escribir nada; la salida no lleva rutas ni notas.

## Consecuencias

- Cambiar el método de una señal o la geometría de una pieza caduca sus aprobaciones; cambiar una procedencia, no.
- El backoffice y `importar-decisiones` siguen siendo solo de candidatos; conectarlos a franjas es una historia posterior (el formato usa los mismos campos y alias).
- Las anchuras en metros de #243 están mal escaladas (perímetro de la IDEM, #535); no se usan aquí.

## Alternativas descartadas

- Tramo sobre el eje (#458) como elemento: atribuiría a un tramo corto lo medido en toda la pieza (ADR 0090 §4).
- Extender `curated/candidatos/<ine>/`: mezcla elementos y huellas distintos y obligaría a tocar el lector de #237.
- Un id opaco por hash: el id de pieza ya es público y estable mientras no cambie la IDEM.
- Copiar la tabla de resolución: dos tablas acabarían divergiendo.
