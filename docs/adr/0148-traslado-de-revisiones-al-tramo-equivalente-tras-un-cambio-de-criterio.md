# ADR 0148 — Traslado de revisiones al tramo equivalente tras un cambio de criterio

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-21
- Historia: #847 (hija B de #838). Enmienda la regla de no trasladar revisiones (lección de #565; ADR 0126 §6 y alternativa descartada; ADR 0147 §5). Aplica los ADR 0044 §3, 0062 §5, 0097 §5, 0123, 0129, 0146 y 0153.

## Contexto

El criterio de discrepancia `@4` (ADR 0147) cambia todos los ids de indicio y de tramo, y los de los candidatos cuyo tramo se mueve. Con la regla anterior, todas las revisiones de indicios quedaban huérfanas; entre ellas, la revisión completa de Chinchón y las decisiones de Villarejo. La medida previa de #846 dejaba, además, 3 revisiones de candidato y 5 de indicio sin pareja. **Decisión del fundador (2026-12-21): «Sí, que las traslade».**

Desde #870 y #871 (ADR 0153), un tramo con rechazo vigente ya no está en `site/datos`: sigue solo en la colección revisable interna.

## Decisión

1. **Correspondencia** (`traslado_revision@1`, `domain/review_transfer.py`).
   - Indicios: tramo nuevo con el indicio viejo en `ids_anteriores` (o el mismo id de indicio), mismo tipo, misma vía (o los dos sin eje) y solape de km ≥ 0,5 sobre la mayor de las dos longitudes. Sin eje los dos, el solape vale 1; por debajo de 1 m los dos, solo si los intervalos son iguales.
   - Candidatos: mismo trazado y fuente, y solape mutuo ≥ 0,5 a 2 m (densificado a 1 m; el mínimo de los dos cocientes).
   - Solo 1→1. El motivo de un descarte es el primero que falla en el orden `sin_pareja`, `solape_insuficiente`, `tipo_distinto`, `via_distinta`; con varios candidatos, el del par que más lejos llegó.
   - El umbral 0,5 es un valor inicial no validado; se mide en la pasada real (CA8 de #847).
2. **Lado anterior.** Los indicios de antes se leen con `RevisableIndicioFileReader` (lo publicado más lo retirado por revisión, ADR 0153). Si no, los rechazos de los tramos retirados no se trasladarían y esos tramos volverían al mapa sin marca tras la regeneración.
3. **Qué viaja.** Solo las revisiones y comprobaciones de campo vigentes: un rechazo siempre; una aprobación o una comprobación, solo con la huella del elemento viejo. Viaja la revisión **entera** (`dataclasses.replace`): cambian solo los campos que dependen del elemento (id, indicio, huella); estado, nota, calificativos, persona, fecha y cualquier campo que añada una historia posterior (p. ej. los calificativos de candidatos de #839) viajan sin tocar este código. La marca pública (ADR 0129) y la retirada por rechazo (ADR 0153) salen de la resolución, sin texto nuevo.
4. **Sin traslado.** 1→n (`ambiguo_varios_destinos`), n→1 (`ambiguo_varios_origenes`), `sin_pareja`, `solape_insuficiente`, `tipo_distinto`, `via_distinta` y `no_vigente` (caducada o ya huérfana antes del cambio) quedan huérfanos con su motivo cerrado y se listan para el fundador. Un elemento cuyo id no cambia no necesita traslado.
5. **Rastro.** Las revisiones originales no se tocan. Cada pasada escribe un fichero nuevo, `curated/<indicios|candidatos>/<ine>/traslados/<AAAA-MM-DD>-<criterio_destino>.json`, con método, municipio, colección, fecha, criterios de origen y destino, umbral, procedencia (commit de `site/datos` y ruta de los candidatos anteriores, nunca absoluta), huellas de origen y destino, solape y los no trasladados. Nunca se edita un fichero existente. Lo escribe solo el comando local `trasladar-revisiones` y va en la PR de republicación, que fusiona el fundador.
6. **Resolución.** `IndicioReviewSet`, `CandidateReviewSet` y `FieldCheckSet` llevan `transfers` (al final, con defecto); los lectores de `curated/` los cargan, así que todo lo que resuelve revisiones (publicación, listados, importadores, backoffice, `republicar-decisiones`) ve el traslado sin ports nuevos. Los traslados se encadenan en orden de fichero. Una revisión trasladada vale mientras la huella del elemento sea la de destino; después caduca como cualquier otra. Por persona prevalece la decisión más reciente; en empate, la directa. La original trasladada a un elemento presente deja de ser huérfana.
7. **Validez al publicar.** `publicar-discrepancias` y `publicar-candidatos` fallan el municipio con un mensaje fijo, sin valores, si un traslado tiene origen sin revisión ni comprobación, destino no publicado (salvo que sea origen de uno posterior), indicio de destino distinto o destino repetido. El lector rechaza huellas mal formadas, motivos desconocidos y claves fuera del formato.
8. **Lector con stdlib `json`**, no pydantic, como los demás lectores de `curated/`: los errores de pydantic repiten el valor de entrada y aquí ningún mensaje puede hacerlo (lección de #565).

## Consecuencias

- Un cambio de criterio deja de costar la revisión hecha, salvo en los casos ambiguos, que se ven en la PR.
- Hay que exportar las decisiones del backoffice justo antes de regenerar. Las tomadas entre la exportación y el redespliegue apuntan a ids viejos y quedan huérfanas, como hoy.
- `republicar-decisiones` no cambia: los traslados forman parte de `curated/` y el ensayo solo cambia bloques `revision`/`campo` o retira rechazos, dentro de la lista blanca.
- Los rechazos heredados por una feature unida (#759) desde sus orígenes no unidos no se trasladan: solo viaja lo que cuelga del `tramo_id` del elemento viejo. Una feature unida cuya única decisión vigente es heredada no genera traslado (escribirlo fallaría la publicación por «origen sin revisión»): se lista en `sin_traslado` como `ambiguo_varios_origenes`. Si la pasada real lo muestra, historia aparte.
- Sin dependencias, red, LLM ni coste.

## Alternativas descartadas

- **Reescribir los ficheros de revisiones con los ids nuevos**: rompe la inmutabilidad y el rastro de lo que vio quien aprobó.
- **Trasladar por huella idéntica**: la huella lleva `tramo_id` y criterio, así que nunca coincide.
- **Trasladar por solape sin exigir el predecesor**: en una vía con varios indicios podría pasar la revisión a otro indicio.
- **Elegir el mejor solape en los casos 1→n**: decide por el fundador en los casos en que hace falta mirarlo.
- **Copiar una lista cerrada de campos de la revisión**: obligaría a tocar el traslado cada vez que una decisión gana un campo.

## Enmienda (historia #845, ADR 0151, 2026-12-22)

Motivo nuevo de `sin_traslado` en los indicios: `cubierto_por_red_ign`, para un indicio sin pareja (`sin_pareja` o `solape_insuficiente`) cuyo id anterior está en `ids_anteriores_cubiertos_por_red_ign` del informe interno de discrepancias nuevo. `trasladar-revisiones` lo lee con `--discrepancias`; sin informe del municipio, falla ese municipio con un mensaje fijo.

## Enmienda (historia #847, 2026-12-23, decisión del fundador)

Pasada real con `discrepancia_trazados@4`: 48 aprobaciones de candidatos caducaron en `publicar-candidatos` sin que el traslado las tocara. Esos candidatos conservan el `candidate_id` y la geometría, pero cambia algo de evidencia (p. ej. `longitud_base_m`) y `registros_base`, así que cambia la huella y la aprobación deja de ser vigente.

- **§4 (mismo id).** «Un elemento cuyo id no cambia no necesita traslado» solo vale si su **huella** tampoco cambia. Mismo id y misma huella: nada, sigue vigente. Mismo id y huella distinta, con una revisión vigente sobre la huella ANTERIOR: se traslada.
- **§1 (correspondencia).** El candidato nuevo con el mismo id que el viejo es un candidato de correspondencia como cualquier otro (mismo trazado y fuente, solape ≥ 0,5, regla 1→1). Si pasa, el traslado tiene `origen` = `destino` y lleva la huella de origen y la de destino. Si no pasa, el elemento sale en `sin_traslado` con su motivo. Es el mismo caso que en indicios, donde la correspondencia ya admitía «el mismo id».
- **Resolución y validez (§7).** `destino repetido` y `origen sin revisión` aceptan que origen y destino sean el mismo id. Al resolver, la copia trasladada gana a la directa caducada de la que procede (iguales salvo la huella), en lugar de perder el desempate por fecha.
- Alcance: candidatos y sus comprobaciones de campo. Los indicios no cambian en esta enmienda (su tramo cambia de id con el criterio).
- **Huérfanas listadas (2026-12-23).** Una revisión huérfana de candidato cuyo id figura en el `sin_traslado` de un traslado de candidatos, con su motivo, no bloquea `publicar-candidatos` (el candidato ya no existe y no se publica nada de él); una huérfana que ningún `sin_traslado` lista sigue bloqueando. La salida cuenta las listadas por motivo, sin ids. **Ampliado a indicios y campo (#935, 2026-12-23):** la misma regla vale para `revision-indicios` (`IndicioReviewState.listed_orphans()` y `blocking_orphans()`; el `sin_traslado` de `curated/indicios/<ine>/traslados/`), `revision-candidatos` (`is_current()` usa las bloqueantes) y `revision-campo` (clave colección + id). Una listada se informa aparte por motivo, sin ids ni revisoras; una caducada o una huérfana no listada sigue haciendo salir con 1. Así `exportar-decisiones` abre la PR aunque el traslado deje revisiones sin trasladar. `importar-decisiones-indicios` y los avisos de `publicar-discrepancias` no cambian.

## Enmienda (historia #942, ADR 0164, 2026-12-24)

§6 daba por visto que el backoffice veía los traslados. No era así: el Worker solo conoce R2 y el `indice.json`. `preparar-despliegue-backoffice` y `armar-backoffice` leen ahora `curated/` (`--curated`), calculan con `transferred_*` las copias que llegan a cada elemento del índice desplegado y las dejan en `public/traslados/<colección>/<ine>.json` (`traslados_backoffice@1`), una ruta reservada que el Worker no sirve al navegador. Un traslado incoherente con el índice hace fallar el armado.

