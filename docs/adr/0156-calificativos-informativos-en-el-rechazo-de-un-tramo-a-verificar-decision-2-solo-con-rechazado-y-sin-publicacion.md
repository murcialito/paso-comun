# 0156. Calificativos informativos en el rechazo de un tramo a verificar: `decision@2`, solo con «rechazado» y sin publicación

- Estado: aceptado
- Fecha: 2026-12-21
- Historia: #839
- Relacionados: ADR 0078, 0089, 0094, 0127, 0134 (§7), 0145, 0146

## Contexto

En el backoffice, los tramos a verificar (colección `candidatos`) solo se aprueban, rechazan o marcan dudosos con nota libre. Revisando, el fundador encuentra tramos que no son un corte pero sí algo que conviene registrar: trazado desplazado pero transitable, acceso difícil sin ocupación o camino desdibujado. Hoy los rechaza con la nota «camino desplazado, transitable — baja prioridad». Esa nota no se cuenta y no llega a `curated/`: el importador escribe un texto fijo que remite al registro privado. Los indicios ya tienen esos tres calificativos informativos (#820), pero acompañan a una aprobación, y en los tramos «aprobado» es justo lo que alimenta la publicación de candidatos a corte.

## Decisión

1. **Lista cerrada.** Los calificativos de un tramo son los tres informativos de los indicios: `desplazado_transitable`, `acceso_dificil_sin_ocupacion` y `desdibujado_sin_ocupacion`. Se excluye `estrechamiento_requiere_deslinde`, que es de vías pecuarias. Hay una constante por lado (`CANDIDATE_QUALIFIERS`, `CALIFICATIVOS_CANDIDATOS` del Worker y del front) y un test de paridad con `INFORMATIVE_QUALIFIERS`.
2. **Solo con «rechazado».** «Aprobado» y «dudoso» no llevan calificativo. Lo exigen el front, el Worker, el lector de la exportación, el dominio y el lector de `curated/`. El sistema falla hacia no publicar: la publicación solo lee aprobaciones, y un calificativo nunca puede ir con una. Cada colección declara qué decisión admite calificativo (`decisionCalificable`: indicios, «aprobado»; tramos, «rechazado»; franjas, ninguna).
3. **`decision@2`.** Las decisiones nuevas de tramos se guardan en R2 como `decision@2`: `decision@1` más `calificativos` opcional, en el cuerpo y en los metadatos. `mi-nota` lee `@1` y `@2`. Lo ya guardado no se reescribe. `mis_decisiones@1`, `mi_nota@1` y `exportacion@1` ganan la clave opcional sin cambiar de esquema, como `exportacion_indicios@1` en el ADR 0134 §7. Así la plantilla del flujo `exportar-decisiones` del repo privado (ADR 0127) no cambia.
4. **Importación.** `importar-decisiones` escribe `calificativos` como última clave opcional de la entrada de `curated/candidatos/<ine>/revisiones/<usuario>.json`, solo si no está vacía. `revision.json` no la admite. Los calificativos no entran en la resolución de la doble revisión, ni en la puerta (ADR 0089), ni en la huella del candidato. Reconvertir un rechazo es una decisión nueva y posterior en el backoffice; nada de `curated/` se reescribe a mano.
5. **Sin publicación.** Un tramo rechazado con calificativo no sale en ninguna capa ni fichero de `site/`, tampoco en la capa informativa del ADR 0145. La lista blanca de la republicación (ADR 0146) no cambia. Publicarlo sería otra historia, con textos aprobados.
6. **Cola.** Los tramos con un rechazo propio vigente con calificativo van al final de la cola, en partición estable, y hay un filtro «Solo con calificativo». `revision-candidatos --calificativo` los lista desde `curated/`.
7. **Rechazos provisionales.** Su nota solo está en R2. El botón «Buscar mis rechazos provisionales» de la cola de tramos consulta `GET /api/mi-nota` para los rechazos propios sin calificativo y marca los que contienen «desplazado» y «transitable». No hay ruta nueva, no se pinta ni se guarda la nota y nunca se lee la de otra persona.

## Consecuencias

- El fundador puede registrar qué es un tramo que no es un corte, sin riesgo de que se publique como corte.
- `curated/candidatos/` y las exportaciones de candidatos admiten una clave opcional más. Los ficheros y exportaciones de antes se leen igual, y una exportación sin calificativos no cambia ni un byte.
- Un calificativo nuevo exige una historia propia y tocar las tres constantes.
- La búsqueda de rechazos provisionales hace una petición por rechazo propio (dos operaciones de R2) y solo cuando se pulsa. No tiene coste recurrente.
- El traslado de revisiones (#847) copia la revisión entera, así que los calificativos viajan con ella.

## Alternativas descartadas

- Calificativo con «aprobado», como en los indicios: obligaría a filtrar en toda la cadena de publicación, y un fallo publicaría el tramo como corte.
- Un estado nuevo junto a aprobado, rechazado y dudoso: cambiaría la resolución de la doble revisión, la exportación y la importación.
- `exportacion@2`: obligaría al fundador a copiar a mano la plantilla del flujo privado, sin ganar nada sobre una clave opcional.
- Un comando del CLI sobre `curated/` para los rechazos provisionales: allí la nota es un texto fijo y no se puede encontrar.
- Una ruta del Worker que lea todas las notas de un municipio: choca con el tope de 20 operaciones por petición, y `mi-nota` ya da lo mismo sin superficie nueva.

## Nota de #1047: el mismo patrón para el motivo de rechazo de un indicio

Sin ADR nuevo. El motivo de rechazo de un indicio (lista cerrada de 8 valores, aprobada por el fundador el 2026-12-25; obligatorio al rechazar cuando se encienda el interruptor) usa este patrón: una clave opcional `motivo`, solo con `rechazado`, en la decisión (`decision_indicio@1`, sin versión nueva), en `exportacion_indicios@1` sin versión nueva y en la entrada de `curated/indicios/<ine>/revisiones/<alias>.json`, con lista blanca en el Worker, el lector de la exportación y el lector de `curated/`. Los rechazos ya hechos no se reescriben y quedan sin motivo. Las decisiones de grupo (#1018) copian el motivo a los dos tramos igual que la nota y el traslado (ADR 0148) copia la revisión entera. Un motivo nuevo exige una historia y tocar las constantes de Python, del Worker y del front.
