# ADR 0094 — Importación de las decisiones del backoffice a curated: validación entera, huella actual, fusión por instante y sustitución del directorio

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-01
- Historias: #418 (feature #319). Desarrolla el §5 del ADR 0078 y consume el `exportacion@1` del ADR 0089 §5.
- Relacionados: ADR 0047 y 0068 (revisión y doble revisión), 0055 §5 y 0059 (guarda de entorno), 0078 (backoffice), 0089 (API de decisiones).
- Correspondencia: el diseño de la issue lo llama «el ADR de #418» sin número; es este, el 0094 (el siguiente al mayor de `main`, 0093, sin ninguno más alto en las PR abiertas al crearlo).

## Contexto

El backoffice exporta (`GET /api/exportar`) las decisiones que el régimen permite. Falta llevarlas a `curated/candidatos/<ine>/revisiones/<alias>.json`, el formato de #237 que ya leen `revision-candidatos` y `publicar-candidatos`, sin cambiar esos comandos ni su lector, y sin que ningún agente apruebe o rechace. `curated/` es público: nada de la exportación puede llevar una nota, un correo o una referencia. Además, `revision.json` ya tiene revisiones heredadas, y el lector de #237 y `reconcile` rechazan combinaciones que una importación ingenua produciría.

## Decisión

1. **Comando local `importar-decisiones`**, con `--municipio` (obligatorio, repetible) y `--entrada` (obligatoria, repetible). El municipio del fichero debe casar con uno pedido. Se niega si `CI` o `GITHUB_ACTIONS` están definidas (aunque vacías), como `datos-privados sincronizar`, con el texto fijo «la importación de decisiones del backoffice solo la lanza el fundador desde su terminal». Lo lanza el fundador; una sesión local de Claude Code, solo si él lo pide en esa sesión (ADR 0078 §8). Sin red, sin LLM, sin reloj, sin base.
2. **Validación entera antes de nada**: tope de 2.000.000 bytes (mirado con `stat` antes de leer), UTF-8, ninguna forma de referencia catastral ni de localizador en el texto entero, claves JSON sin duplicar, ningún `@` en ninguna clave ni en ningún texto salvo el valor de `esquema` (que se compara entero con `exportacion@1`), listas blancas exactas en cada nivel, `decision` solo `aprobado`/`rechazado`, instantes `AAAA-MM-DDTHH:MM:SSZ`, alias con el patrón de `human_review` (cubre `pc-<n>`), sin pares (alias, candidato) repetidos sin distinguir mayúsculas, `decidido_en` no posterior a `exportado_en`, `modalidad` coherente con las decisiones de su candidato (la misma tabla que `reconcile`: `simple` = una y régimen de transición; `doble` = dos de la misma decisión; `desempate` = tres, las dos primeras en disputa y la tercera de `CANDIDATE_TIEBREAKERS`, estrictamente posterior) y `resumen` que cuadra (`decisiones_exportadas` = número de decisiones, `candidatos_exportados` = número de candidatos distintos, `candidatos_con_decisiones` ≥ exportados + suma de `no_exportados`, porque el Worker puede dejar un candidato sin decisiones decisivas y sin motivo). Cualquier desviación rechaza el fichero entero; ningún mensaje repite un valor.
3. **Huella actual**: toda decisión debe tener la huella de `candidate_fingerprint` del fichero interno de candidatos de hoy; un candidato ausente, una huella distinta o un fichero interno ausente hacen fallar el municipio, nombrando todos los `candidate_id` afectados, ordenados, sin repetir huellas. Se vuelve a exportar tras volver a desplegar los paquetes.
4. **Conversión**: `reviewed_by` = alias, `reviewed_at` = `decidido_en` escrito con `datetime.isoformat()` (`+00:00`, el formato con desplazamiento de `curated/`), `candidate_sha256` = huella, `review_note` = `Motivo en el registro privado del backoffice (decisión <decision_id>).` en todo `rechazado` y en las decisiones de un desempate, y nada en el resto.
5. **Fusión con lo existente (reimportación)**: por (alias, candidato), sin entrada → nueva; igual (estado, instante, huella y nota; el instante se compara como `datetime`, así `+01:00` y `Z` del mismo instante son iguales) → sin cambios; distinta y anterior → se sustituye; distinta y posterior → se conserva y se avisa (una edición a mano más reciente gana); distinta con el mismo instante → fallo. Las entradas de otros candidatos y los ficheros de otras revisoras no se tocan. Lo que la exportación ya no trae (alguien pasó a «dudoso») no se borra: retirarlo es una edición a mano en la PR.
6. **Choques que se rechazan antes de escribir**: una revisión heredada en `revision.json` de la misma persona (sin distinguir mayúsculas) sobre el mismo candidato (la importación nunca edita `revision.json`: el fundador la retira a mano), un alias que solo difiere en mayúsculas de un fichero existente de `revisiones/` (lo detecta la lectura y, para un fichero sin entradas, una segunda barrera en el sink), dos alias de la exportación que solo difieren en mayúsculas, y cualquier conjunto que `reconcile` rechace. Si `reconcile` lo acepta pero el estado no es el que dice la `modalidad`, o el `regimen` no es el de `revisoras.json`, se importa y se avisa con valores cerrados.
7. **Escritura todo o nada por municipio**: se prepara el directorio `revisiones/` completo en una zona hermana (`.revisiones-importando/`, copiando byte a byte los ficheros que no cambian) y se sustituye con dos `os.replace` (`revisiones/` → `.revisiones-anterior/`, preparación → `revisiones/`) y vuelta atrás si falla el segundo; las zonas temporales se borran siempre. Si al empezar queda `.revisiones-anterior/` sin `revisiones/` (un corte entre los dos `os.replace`), no se borra: el municipio falla y pide devolverlo a mano. Serialización determinista (`indent=2`, `ensure_ascii=False`, entradas por `candidate_id`, claves en el orden del formato). Si nada cambia, no se escribe nada.
8. **Hexagonal**: dominio `backoffice_export.py` (entidad, coherencia, conversión y fusión, solo stdlib); ports `BackofficeExportSource` y `CandidateReviewSink` (nuevos), `CutCandidateSource` y `CandidateReviewSource` (sin cambios); adapters `backoffice_export/json_file.py` y `curated_candidates/review_sink.py`; caso de uso `application/import_backoffice_decisions.py`; composition root en `cli/main.py`. El lector de #237 (`curated_candidates/files.py`) no cambia.

## Consecuencias

- Antes de la primera importación de Colmenar de Oreja, el fundador retira en una PR las aprobaciones heredadas «de prueba» de `revision.json` de los candidatos que pasen por el backoffice; si no, la importación falla con el `candidate_id`.
- El flujo es: desplegar paquetes → decidir → exportar → `importar-decisiones` → PR del fundador → `revision-candidatos` / `publicar-candidatos`. Una huella caducada obliga a repetir desde el despliegue.
- Reimportar es idempotente: el mismo fichero da los mismos bytes y no reescribe nada.
- Un cambio de `exportacion@1` sube la versión del esquema y la importación lo rechaza hasta que se adapte (ADR 0089).
- Las notas reales siguen solo en R2; en `curated/` solo queda el texto fijo con el `decision_id`.

## Desviaciones del diseño de la issue

- El diseño pedía «ningún `@`» sobre el texto entero, pero el propio valor legítimo `"esquema": "exportacion@1"` lleva una `@`: se comprueba sobre las claves y textos del documento ya analizado, salvo el valor de `esquema`, que se compara entero.
- `merge_reviewer_file` también lo valida `ReviewerFile` (revisiones `por_revisora` de esa persona, por `candidate_id`, sin repetir), y el caso de uso rechaza dos alias de la exportación que solo cambian en mayúsculas (el Worker no los genera, pero el lector de #237 los rechazaría como «dos ficheros de la misma revisora»).

## No verificado

- La primera importación real la hace el fundador en local con una exportación de su despliegue; los tests usan exportaciones sintéticas y las del doble del Worker.

## Enmienda (historia #944, ADR 0164)

La coherencia de la `modalidad` (§2) ya no exige que el fichero lleve él solo todas las decisiones de su modalidad: `BackofficeExport` e `IndicioBackofficeExport` aceptan un grupo menor, y el caso de uso lo completa con las copias vigentes que `curated/` traslada a ese elemento (ADR 0148), con la misma tabla; por persona gana la exportada. Sin copias que lo completen, el municipio se rechaza con el mensaje de siempre y sin valores.
