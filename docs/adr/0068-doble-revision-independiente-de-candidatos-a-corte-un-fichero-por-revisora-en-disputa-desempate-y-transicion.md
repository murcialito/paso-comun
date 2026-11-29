# ADR 0068 — Doble revisión independiente de candidatos a corte: un fichero por revisora, en_disputa, desempate y transición

Estado: aceptado
Fecha: 2026-11-27
Historias: #237 (feature #203)
Enmienda: ADR 0047

## Contexto

El ADR 0047 fijó una revisión humana por candidato a corte en `curated/candidatos/<ine>/revision.json`. El
fundador decidió en #203 (2026-11-27) que cada candidato lo revisen dos personas sin ver la decisión de la
otra, como en Don't Lose Your Way de los Ramblers, para que ningún tramo se publique por la opinión de una
sola persona y para que puedan ayudar voluntarias sin perder rigor. Hoy solo revisa el fundador, así que
hace falta un periodo de transición.

## Decisión

1. **Un fichero por revisora.** Cada revisora escribe `curated/candidatos/<ine>/revisiones/<usuario>.json`, con
   el mismo formato cerrado que `revision.json` (`{"municipio", "revisiones": [...]}`) y estas
   restricciones: `review` solo `aprobado` o `rechazado`; `reviewed_by` obligatorio e igual al nombre del
   fichero; un `candidate_id` como mucho una vez. El nombre del fichero cumple el patrón de usuario de GitHub.
   Las reglas de cada revisión, la huella y la caducidad son las del ADR 0047.
2. **Ciega por procedimiento.** La revisión de una persona va en su propia PR, y esa PR se fusiona solo cuando
   ya existe la de la otra revisora. Las PR son públicas: la independencia depende de que las revisoras no
   miren la PR de la otra. El sistema no lo comprueba ni lo promete.
3. **Una persona, una revisión por candidato.** Dos revisiones del mismo candidato con el mismo usuario
   (sin distinguir mayúsculas, también entre `revision.json` y `revisiones/`) rechazan la lectura.
4. **Resolución** (revisiones decisivas = las que no son `propuesto`, ordenadas por `reviewed_at`):
   - ninguna: propuesto;
   - una: en transición, su estado («revisión simple»); con la doble obligatoria, propuesto (pendiente de
     segunda revisión), también si es un rechazo;
   - dos que aprueban con la huella vigente: aprobado («doble revisión»); dos que rechazan: rechazado («doble
     revisión»); una aprueba y otra rechaza: `en_disputa`;
   - tres: solo como desempate (punto 5);
   - más de tres: error.
   Una aprobación con huella antigua deja el candidato `caducado` (ADR 0047 §4), salvo dentro de una disputa:
   `en_disputa` no caduca, porque no publica nada y la decide el desempate. Un rechazo no caduca.
5. **Desempate.** Un candidato `en_disputa` se resuelve con una tercera revisión, estrictamente posterior a
   las dos, con `review_note` obligatoria, firmada por alguien de esta lista de desempatadores:
   - `murcialito`

   El estado es el de esa revisión («desempate»); si aprueba con huella antigua, `caducado`. Una tercera
   revisión sin disputa previa, anterior a alguna de las dos, sin nota o de alguien fuera de la lista
   rechaza la conciliación del municipio. Ampliar la lista exige cambiar este ADR y
   `CANDIDATE_TIEBREAKERS` en `domain/candidate_review.py` (un test comprueba que coinciden).
6. **Transición y entrada en vigor de la doble revisión.** `curated/candidatos/revisoras.json`, formato cerrado
   `{"revisoras": ["<usuario>", ...], "vigente_desde": "AAAA-MM-DD"}`. Con dos o más revisoras activas la
   doble revisión es obligatoria; sin el fichero, o con menos de dos, rige la transición (vale una
   revisión). El cambio se declara añadiendo o editando ese fichero en una PR, que por estar bajo
   `curated/**` necesita la aprobación del fundador. La doble revisión rige desde que esa PR se fusiona:
   el código no lee el reloj, y `vigente_desde` solo deja escrita la fecha para quien lea el fichero y
   para el listado (#242). Con dos revisiones de un candidato se aplica la resolución doble aunque rija la
   transición.
7. **Compatibilidad.** `revision.json` sigue siendo válido tal cual: cada entrada aprobada o rechazada cuenta
   como la revisión de su `reviewed_by`, y las `propuesto` no deciden nada. Puede convivir con
   `revisiones/`.
8. **Capas.** Dominio puro en `domain/candidate_review.py` (`CandidateReviewSet`, `ReviewerRoster`,
   `ReviewedCandidate.reviews/used/mode`, estado `en_disputa`, modalidades `simple`, `doble`, `desempate`) y
   `domain/human_review.py` (`github_user_key`). El port `CandidateReviewSource.reviews` devuelve un
   `CandidateReviewSet` con las revisiones y la política. El adapter `adapters/curated_candidates/` lee los
   tres ficheros con stdlib y mensajes sin valores. La publicación (#244) y el listado con concordancia
   (#242) consumen el estado sin recalcularlo.

### Decisiones de producto a revisar con el fundador

No bloquean; cambiarlas solo exige tocar este ADR y sus tests.

- Quien desempata no puede ser una de las dos personas en disputa (una revisión por persona y candidato).
  Con un solo desempatador, una disputa en la que participó el fundador queda `en_disputa` hasta que se
  amplíe la lista.
- Al declarar la doble revisión, los candidatos con una sola revisión vuelven a propuesto (pendiente de
  segunda) y la siguiente publicación (#244) los retira. Las revisiones simples anteriores no se
  conservan como válidas.
- En transición vale la revisión simple de cualquier persona con usuario de GitHub válido, no solo la del
  fundador: lo controla la aprobación de la PR de `curated/**`.
- Las revisoras activas solo cuentan para fijar el régimen. Una revisión de alguien que no está en
  `revisoras.json` se acepta igual.

### Notas de implementación (#237)

- Además de lo que nombraba el diseño, el estado `en_disputa` y la eliminación de
  `ReviewedCandidate.review` tocan `application/generate_dossier.py` (#192): un tramo en disputa no genera
  dossier («no está aprobado (en disputa entre revisoras)»), y la marca de revisión de prueba se busca en
  las `review_note` de todas las revisiones usadas, no solo en una.
- En la línea de un candidato `caducado`, `revision-candidatos` imprime en `aprobada=` la huella de la
  última aprobación caducada de `used` (en un desempate, la del desempatador).
- Dos ficheros de la misma revisora (nombres que solo difieren en mayúsculas) que revisan el mismo
  candidato fallan nombrando el `candidate_id` y `reviewed_by`; si no comparten candidato, fallan con
  «dos ficheros de la misma revisora» y la ruta del directorio.

### Publicación (#244)

`publicar-candidatos` no cambia de regla: solo sale lo que `CandidateReviewState.approved()` devuelve
resuelto. Se añade la marca pública por tramo (`revision`: `simple`, `doble` o `desempate`, con las frases
del ADR 0048, enmienda de #244) y el comando cuenta aparte los candidatos pendientes de segunda revisión
(una sola revisión decisiva con doble revisión obligatoria) y los `en_disputa`; ninguno hace fallar el
municipio ni sale en el fichero. Los recuentos por modalidad no identifican tramos ni personas.

## Consecuencias

- Los ficheros por revisora son públicos, como `revision.json`: dicen quién revisó qué y cuándo, nunca
  geometría ni datos de Catastro. Cuántos candidatos están en disputa también queda a la vista.
- `en_disputa` no bloquea el listado ni la publicación del resto; el candidato no se publica hasta el
  desempate.
- Una revisión rechazada por formato invalida el municipio entero, como en el ADR 0047.
- La independencia es tan fuerte como la disciplina de no mirar las PR ajenas. Una garantía técnica
  (canal privado) se descartó en #203 por coste y escala.
