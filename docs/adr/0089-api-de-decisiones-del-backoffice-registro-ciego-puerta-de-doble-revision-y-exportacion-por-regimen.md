# ADR 0089 — API de decisiones del backoffice: registro ciego, puerta de la doble revisión y exportación por régimen

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-01
- Historias: #463 (hija de #396, feature #319). Desarrolla el §4 y el §5 del ADR 0078.
- Relacionados: ADR 0047 y 0068 (revisión y doble revisión), 0078 (backoffice), 0080 (paquete e índice).

## Contexto

El ADR 0078 fija dónde se guardan las decisiones (R2, un objeto por decisión, nunca se sobrescribe) y la ruta de exportación, pero no los detalles de la API del Worker. Esta decisión los fija sin tocar `src/parcel_intel/`: el dominio de Python (`reconcile`, #237) sigue siendo la única fuente de verdad del estado de un candidato, y la API solo registra y exporta con las mismas reglas.

## Decisión

### 1. Rutas

Todas pasan por los pasos 1 a 4 del Worker de #417 (configuración, JWT, `REVISORAS`, rutas reservadas); una ruta o un método que no es de esta lista da `404` vacío.

| Ruta | Rol | Qué hace |
|---|---|---|
| `POST /api/decisiones` | `revisora` o `desempate` | Registra una decisión |
| `GET /api/mis-decisiones?municipio=<ine>` | `revisora` o `desempate` | Lo de quien llama |
| `GET /api/exportar?municipio=<ine>` | `exportar` | `exportacion@1` |

Sin el rol, `403 {"error":"sin_permiso"}`. Los errores llevan siempre un código fijo en `{"error": …}` y nunca repiten el cuerpo, la nota ni un alias.

### 2. `POST /api/decisiones`

Cuerpo cerrado: `{municipio, candidate_id, candidate_sha256, decision, nota?}`. Orden de comprobaciones, y nada se escribe hasta el último paso:
1. rol (`403 sin_permiso`);
2. `Content-Type: application/json` (`415 tipo_no_admitido`);
3. `Origin` igual al de la petición, y presente (`403 origen_no_admitido`): la API solo se llama desde la página del propio Worker;
4. cuerpo de hasta 4096 bytes, leído con tope (`413 cuerpo_demasiado_grande`);
5. JSON y claves (`400 peticion_no_valida`);
6. nota (`422 nota_no_valida`): si viene, no vacía, ≤ 500 caracteres, sin forma de referencia catastral ni localizador de parcela y sin palabra vetada; obligatoria en `rechazado`;
7. huella: la del candidato en `/paquetes/<ine>/indice.json` desplegado (un candidato que ya no está cuenta como huella distinta) (`409 huella_caducada`; sin índice, `404 municipio_desconocido`);
8. puerta de la doble revisión (§4) (`409 revision_completa`); en un desempate la nota es obligatoria (`422`);
9. `put` solo de crear (`onlyIf: {etagDoesNotMatch: "*"}`); si el objeto ya existía, `409 conflicto`.

Respuesta `201 {"decision_id", "decidido_en"}`. `decidido_en` es el reloj del Worker, al segundo, en UTC; `decision_id`, 16 hex aleatorios. El objeto es el `decision@1` del ADR 0078 §4 en `decisiones/<ine>/<candidate_id>/<alias>/<AAAAMMDDTHHMMSSZ>-<decision_id>.json`, con el alias de `REVISORAS`, nunca el correo, la IP ni el agente de usuario.

*Nota (#839, 21-12-2026).* Desde el ADR 0156 las decisiones nuevas de tramos son `decision@2` (`decision@1` más `calificativos` opcional, solo con «rechazado»); `mi-nota` lee las dos y lo guardado no se reescribe.

El objeto lleva además `customMetadata` de R2: `decision`, `sha` (la huella) y `nota` (`"1"`/`"0"`, solo si hay nota). Sirven para listar sin `get`: una página de `list` (hasta 1000 objetos) con `include: ["customMetadata"]` trae todo lo necesario.

### 3. Cambio de opinión y «dudoso»

Cada persona tiene por candidato una lista de decisiones; cuenta la última por (`decidido_en`, `decision_id`). Un `dudoso` posterior a un `aprobado` deja a esa persona **sin decisión decisiva**. `dudoso` nunca se exporta.

### 4. Revisión ciega y puerta

- `mis_decisiones@1` devuelve solo las decisiones de quien llama (la última por candidato, con `vigente` = su huella es la del índice), los `cerrados` y, **solo si es desempatadora y no es una de las dos en disputa**, las `disputas` (con las dos decisiones, sin nota). Nada más de otra persona.
- Desempatadora = rol `desempate` **y** alias en `DESEMPATADORES` (`CANDIDATE_TIEBREAKERS` de Python): el rol sin estar en la lista no basta, porque `reconcile` rechazaría el desempate.
- Puerta: sean `otras` las decisivas **vigentes** de las demás personas en ese candidato. Con 0 o 1, abierto. Con 2 en disputa y quien llama desempatadora, abierto (es el desempate). Con 2 de acuerdo, con 2 en disputa y quien llama no desempatadora, o con 3 o más, `409 revision_completa`, y el candidato sale en sus `cerrados`.

### 5. `GET /api/exportar` (`exportacion@1`)

`{esquema, municipio, exportado_en, regimen: "doble"|"transicion", decisiones: [{candidate_id, candidate_sha256, decision, revisora, decidido_en, decision_id, modalidad}], resumen}`; **nunca `nota`**. `regimen` sale de la variable `REVISION_DOBLE` (`"1"` = doble), que el fundador pone en `wrangler.toml` de acuerdo con `curated/candidatos/revisoras.json` y despliega.

Por candidato, con la última decisión decisiva de cada persona:

| Situación | Sale | `modalidad` |
|---|---|---|
| Una decisión, régimen de transición | sí | `simple` |
| Una decisión, `REVISION_DOBLE = "1"` | no: `una_sola_decision` | |
| Dos de acuerdo | las dos | `doble` |
| Dos en disputa | no: `disputa_sin_desempate` | |
| Disputa y tercera de una desempatadora, posterior y con nota | las tres | `desempate` |
| Cualquier otra combinación de tres o más | no: `inconsistente` | |
| Alguna decisión con huella distinta de la del índice | no: `huella_caducada` | |
| Candidato que ya no está en el índice | no: `fuera_del_indice` | |
| Solo `dudoso` | no: `dudoso` | |

`resumen` cuenta candidatos con decisiones, exportados, decisiones exportadas y cada motivo en `no_exportados`. Las huellas de las decisiones que salen coinciden con la del índice. El test de aceptación convierte la exportación en `CandidateReview(origin="por_revisora")` y comprueba el estado con `reconcile`; en `rechazado` y en el desempate, la importación (#418) escribe el texto fijo del ADR 0078 §5 con el `decision_id`.

### 6. Notas y constantes

Las constantes de `src/decisiones.js` repiten las de Python (`MAX_NOTE_LENGTH`, `CADASTRAL_REFERENCE_RE`, `PARCEL_LOCATOR_RE`, `BANNED_WORDS`, `GITHUB_USER_RE`, `CANDIDATE_TIEBREAKERS`) y un test las compara, y compara también 16 notas de prueba pasadas por las dos implementaciones. La comparación de palabras vetadas es sin mayúsculas ni tildes y por subcadena, como `banned_words_in`.

### 7. Coste y tope de operaciones

Cada petición hace como máximo **20 operaciones** de R2 y `ASSETS` (cada `list`, `put`, `get` y cada `fetch` de `ASSETS`); si hiciera falta una más, `503 no_disponible`. Un `POST` hace 3 (índice, `list` del candidato, `put`); `mis-decisiones` y `exportar`, 2 más las páginas de `list` (1 por cada 1000 decisiones). Con 300 candidatos y 900 decisiones, 2 operaciones. Las operaciones de clase A son cientos al año, muy por debajo del millón mensual gratuito (ADR 0078 §4). Coste: 0 €.

## No verificado

- Que R2 admita `onlyIf: {etagDoesNotMatch: "*"}` en `put` como «crear solo si no existe» y que `list` con `include: ["customMetadata"]` devuelva los metadatos en la lista: se lee así en la documentación de R2 de la API de Workers, pero no se ha probado contra el servicio. El doble de los tests lo imita. El fundador lo comprueba en el primer despliegue (runbook, registro de pruebas).
- El orden de dos decisiones del mismo segundo de dos personas distintas se resuelve por alias, como `reconcile`; un desempate exige `decidido_en` estrictamente posterior, así que el segundo de diferencia importa.

## Consecuencias

- La interfaz de la cola (otra hija de #396) solo necesita estas tres rutas.
- `REVISION_DOBLE` pasa a ser la única variable no secreta del Worker: está en `wrangler.toml` y cambiarla es un despliegue manual del fundador.
- La importación (#418) lee `exportacion@1`; cualquier cambio de ese formato sube la versión del esquema.
- `REVISION_DOBLE` se valida en el paso 1 del Worker (CA11): solo `"0"` o `"1"`; ausente o cualquier otro valor da `403` vacío en toda petición, para que un error de escritura no rebaje en silencio la doble revisión. Los alias de `REVISORAS` se comparan sin distinguir mayúsculas (como `clavePersona`); dos iguales cierran el acceso.

## Riesgo conocido

- Dos `POST` simultáneos de personas distintas sobre el mismo candidato pueden superar la puerta de doble revisión (`list` y `put` no son atómicos). No corrompe nada: la exportación lo resuelve como `inconsistente` y no sale.

## Enmienda (historia #944, ADR 0164)

Con decisiones trasladadas, la exportación resuelve con las decisiones efectivas (directas de R2 y copias de `curated/`) pero solo emite las directas, con la `modalidad` de las efectivas. Un elemento cuyas efectivas son todas copias no se exporta ni cuenta en `no_exportados`. `exportacion@1` y `exportacion_indicios@1` no cambian de claves.
