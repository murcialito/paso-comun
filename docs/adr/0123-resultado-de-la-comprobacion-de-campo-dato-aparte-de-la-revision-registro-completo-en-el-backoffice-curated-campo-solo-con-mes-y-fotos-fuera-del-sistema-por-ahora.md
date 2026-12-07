# ADR 0123 — Resultado de la comprobación de campo: dato aparte de la revisión, registro completo en el backoffice, curated/campo solo con mes y fotos fuera del sistema por ahora

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-06
- Historias: #514 (feature #503, épica #5). Hijas: #655 (dominio, curated y listado; crea este ADR), #656 (API), #657 (ficha), #658 (importación). Consumidores: #515 (visor) y #547 (casos de validación de campo).
- Desarrolla los ADR 0078, 0089 y 0094 para un dato nuevo; aplica el ADR de #513 (ADR 0107), los ADR 0047, 0055, 0064 y 0068.
- Numeración: 0123, el siguiente al mayor de `main` (0121) y de las PR abiertas (0122, #675). En otras issues, «el ADR de #514».

## Contexto

Las revisoras pueden ir al terreno a mirar un tramo de indicio o un candidato a corte. Hoy lo apuntan en el móvil y el sistema no lo sabe. El fundador decidió en #503 (2026-12-02): el resultado de campo es un dato aparte (`comprobado_en_campo` | `no_comprobable` | sin comprobar), no un estado de revisión ni `dudoso`; `confianza` no cambia; en público solo «comprobado sobre el terreno, <mes y año>»; notas internas; fotos en el repo privado por ahora, sin R2, y «que no se nos olvide revisarlo cuando la app tenga uso real».

## Decisión

### 1. El dato
- Elemento: (municipio, colección, id). Colección `indicios` (id = `tramo_id` del ADR de #513, huella `indicio_fingerprint`, `huella_indicio@1`) o `candidatos` (id = `candidate_id`, huella `candidate_fingerprint`, ADR 0047).
- Resultado cerrado: `comprobado_en_campo` | `no_comprobable`. Sin registro = «sin comprobar». No hay más valores.
- Es independiente de la revisión: se registra, lista y caduca igual si el elemento está aprobado, rechazado, en disputa o sin revisar. No toca `confianza`, la convergencia, el estado de revisión, su huella ni `revisiones/<alias>.json`.
- Una revisora declara su **última** comprobación de cada elemento: un registro nuevo suyo sustituye al anterior (que se conserva en R2), como el cambio de opinión del ADR 0078.

### 2. Dónde vive cada parte

| Parte | Registro privado (R2) | `curated/campo/` (git público) | `site/` (#515) |
|---|---|---|---|
| Colección, id, huella, resultado | sí | sí | resultado |
| Fecha de la comprobación | instante con zona (`comprobado_en`) | solo **mes** `AAAA-MM` | mes y año, en el texto aprobado |
| Alias | sí | sí (nombre del fichero) | nunca |
| `registrado_en`, `registro_id` | sí | sí | nunca |
| Nota (≤ 1000) y nombres de foto (≤ 10) | sí | **nunca** | nunca |
| Fotos (binarios) | **nunca** | nunca | nunca |

Ninguna parte entra en el kit de campo, QField, los paquetes del backoffice ni el paquete público.

### 3. `curated/campo/<ine>/<alias>.json` (formato `campo@1`)

    {"formato": "campo@1", "municipio": "28043",
     "comprobaciones": [{"coleccion": "indicios", "id": "<tramo_id>", "indicio": "<id público del indicio>",
                         "resultado": "comprobado_en_campo", "mes": "2026-12",
                         "huella_sha256": "<64 hex>", "registrado_por": "<alias = nombre del fichero>",
                         "registrado_en": "2026-12-03T10:00:00+00:00", "registro_id": "<16 hex>"}]}

- `indicio` solo (y siempre) en `indicios`; sirve para el motivo de huérfana. Una entrada por (colección, id).
- Lista cerrada de claves; `nota`, `notas`, `fotos` o `comprobado_en` son claves desconocidas (se cuentan sin nombrarlas). Barrera de `archive_text_problem` en toda cadena salvo el valor de `formato`, **antes** de la forma de cada campo. Stdlib `json`; ningún mensaje repite un valor.
- Entrada humana bajo la guardia de `curated/**`: la escribe `importar-campo` en la máquina del fundador y llega en su PR; ningún agente escribe registros reales. Directorio aparte: ningún lector de `curated/candidatos/` ni de `curated/indicios/` lo ve.

### 4. Registro privado en el backoffice (API)
- `POST /api/campo/registros`, cuerpo cerrado `{municipio, coleccion, id, huella, resultado, comprobado_en, nota?, fotos?}`, rol `revisora` o `desempate`, mismo orden de comprobaciones y códigos que `POST /api/decisiones` (ADR 0089 §2). `comprobado_en`: `AAAA-MM-DDTHH:MM:SS` con `Z` o `±HH:MM`, no antes de 2026-01-01 ni más de 24 h por delante del reloj del Worker (`422 fecha_no_valida`). Nota (`422 nota_no_valida`): no vacía, ≤ `MAX_NOTA_CAMPO` = 1000, sin forma de referencia catastral ni localizador, sin palabra vetada, sin forma de DNI/NIE/NIF, correo o sociedad y sin marca de `FIELD_NOTE_MARKERS`. Fotos (`422 fotos_no_validas`): lista de 1 a 10 nombres con `PHOTO_NAME_RE` = `^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(jpe?g|png|heic)$` (sin distinguir mayúsculas; sin rutas) y la misma barrera. La huella debe ser la del índice desplegado de su colección (`409 huella_caducada`). Cuerpo ≤ 4096 bytes: ningún binario llega al Worker.
- Objeto `registro_campo@1` en `campo/<ine>/<coleccion>/<id>/<alias>/<AAAAMMDDTHHMMSSZ>-<registro_id>.json` (put condicionado), con `{esquema, registro_id, municipio, coleccion, id, huella, resultado, comprobado_en, revisora, registrado_en, nota?, fotos?}` y `customMetadata` `resultado`, `sha`, `mes` (de `comprobado_en` en su propio desfase) y `fotos` (recuento). El prefijo `campo/` no se solapa con `decisiones/` ni `decisiones-indicios/`.
- `GET /api/campo/mis-registros?municipio=` → `mis_registros_campo@1`: solo los de quien llama, el último por (colección, id), con `coleccion`, `id`, `resultado`, `mes`, `registrado_en`, `vigente`. Nunca nota, fotos ni `comprobado_en`; nunca nada de otra persona (revisión ciega).
- `GET /api/campo/exportar?municipio=` (rol `exportar`) → `exportacion_campo@1`: `{esquema, municipio, exportado_en, registros: [{coleccion, id, indicio (solo indicios, del índice), huella, resultado, mes, revisora, registrado_en, registro_id}], resumen: {registros_leidos, registros_exportados, no_exportados: {huella_caducada, fuera_del_indice}, con_fotos}}`. Solo el último por (revisora, colección, id) y solo con huella vigente. **Nunca** nota, fotos ni `comprobado_en`. `con_fotos` cuenta todos los objetos del municipio con `fotos` > 0.
- Sin `get` por objeto al listar o exportar (`list` con `customMetadata`; tope de 20 operaciones). Coste: unos bytes por registro.

### 5. Ficha del backoffice
Sección «Comprobación de campo» en la ficha del candidato y en la del tramo de indicio: resultado (dos opciones), fecha (por defecto hoy; se envía a las 12:00 con el desfase del navegador), nota opcional, nombres de foto (uno por línea) y el último registro propio. Textos nuevos en `domain/field_check_review_texts.py` con marca `FIELD_CHECK_REVIEW_TEXT_VALIDATION` y copia en `TEXTOS_CAMPO` de `config.js`; interruptor `CONFIG.campo.activo` (apagado) que solo se enciende con la marca vigente.

### 6. Importación
`importar-campo` (local; se niega con `CI` o `GITHUB_ACTIONS`; lo lanza el fundador o, si él lo pide en esa sesión, Claude Code) sigue el ADR 0094: validación entera (tope de 2.000.000 bytes, UTF-8, claves cerradas sin duplicar, ninguna `@` salvo el valor de `esquema`, barrera de `archive_text_problem`, valores cerrados, `resumen` que cuadra); huellas iguales a las de hoy (indicios: fichero publicado; candidatos: fichero interno) o falla el municipio; conversión (`registrado_en` con `+00:00`, `indicio` de la feature actual); fusión por (colección, id) con `merge_by_instant` sobre `registrado_en` (mismo instante y distinta = fallo); sustitución del directorio `<ine>/` con vuelta atrás; reproducible byte a byte. Se niega si `--curated` es o está dentro de `candidatos` o `indicios`.

### 7. Fotos y recordatorio
- Por ahora las fotos se quedan **en el móvil** de quien las hizo o, si el fundador lo decide, **en el repo privado** `murcialito/paso-comun-datos` como adjunto con su catálogo (ADR 0055: inmutables, con procedencia; ningún agente lo toca). El sistema solo guarda sus **nombres de fichero**, en R2.
- **R2 (o cualquier almacenamiento) para fotos queda descartado** hasta un ADR propio con estimación de coste (cf. ADR 0064 y 0099).
- **Recordatorio con criterio**: se revisa esta decisión en cuanto ocurra lo primero de:
  1. el registro privado de un municipio llega a **50 registros con foto** (`con_fotos` ≥ 50; `importar-campo` lo imprime en cada importación y avisa con `REVISAR` al llegar);
  2. una revisora que no es el fundador registra su primera comprobación con foto;
  3. el fundador necesita enseñar una foto a otra persona (ayuntamiento, revisora) desde el sistema.

### 8. Marca pública (la publica #515)
`public_field_mark(element)` da `{valor: "comprobado_en_campo", mes, texto}` con el **último mes** de las comprobaciones **vigentes** `comprobado_en_campo` del elemento (de cualquier revisora). Texto: `FIELD_CHECK_MARK_TEMPLATE` = «Comprobado sobre el terreno, {mes} de {anio}» con el mes en letra (`MONTH_NAMES`). `no_comprobable`, caducadas, huérfanas y «sin comprobar» no dan marca. Marca `FIELD_CHECK_TEXT_VALIDATION` (`TextValidation`, huella del texto canónico: plantilla y nombres de los meses); sin ella vigente, `UnapprovedFieldCheckTextError` **solo si hay una marca que dar**. No dice que el camino sea público ni nada sobre la finca.

### 9. Caducidad, huérfanas y listado
- **Caducada**: huella distinta de la actual del elemento. **Huérfana**: el elemento ya no está; motivo cerrado: en indicios `id_anterior`, `tramo_sustituido`, `indicio_retirado` (misma función y prioridad que #565, `orphan_reason`); en candidatos `candidato_retirado` o `sin_fichero_de_candidatos`. Nunca se borran ni se trasladan.
- `revision-campo --municipio … [--ambito] [--curated curated/campo] [--publicado site/datos] [--entrada-candidatos data/derived/candidatos/interno]` (sin red, LLM, reloj ni escritura): por municipio, los elementos con comprobaciones (indicios en el orden del fichero publicado, después candidatos por `candidate_id`) con `<coleccion> <id> huella=<actual> marca=<texto|-|textos sin aprobar>` y debajo `  <alias> <resultado> <mes> vigente|caducado`; luego `huérfana <coleccion> <id> <alias>: <motivo>[ -> <ids>]` y el resumen `comprobados=N no_comprobables=M caducados=C huerfanos=H marcas=K`. Sale con 1 con caducadas, huérfanas o un municipio en fallo.

### 10. Hexagonal
Dominio `field_check.py`, `field_check_texts.py`, `field_check_import.py`, `field_check_review_texts.py`; ports `FieldCheckSource`, `FieldCheckExportSource`, `FieldCheckSink`; adapters `curated_field_checks/{files,sink}.py`, `backoffice_export/field_check_json_file.py`; casos de uso `list_field_checks.py`, `import_field_checks.py`; composición en `cli/main.py`. Worker: `src/campo.js` y rutas en `src/api.js`; páginas: `public/js/campo.js`, `public/js/vista-campo.js`. Sin dependencias nuevas.

## Consecuencias
- Coste 0 €: unos bytes por registro en el bucket existente; sin credenciales ni variables nuevas; despliegue manual del fundador como hoy.
- Republicar indicios o regenerar candidatos con cambios sustantivos caduca las comprobaciones: hay que volver a registrar (o retirar la entrada en una PR).
- Una nueva comprobación de una revisora sustituye a la suya anterior en `curated/`: si en octubre no pudo comprobar lo que comprobó en marzo, su marca desaparece salvo que otra revisora la sostenga. El historial completo queda en R2.
- #515 lee `curated/campo/` con `FieldCheckSource` y `reconcile_field_checks`, y publica `public_field_mark`. #547 usa resultado y mes de las vigentes.
- El fichero publicado de la máquina del fundador debe ser el de git al importar (como en el ADR de #513).

## Alternativas descartadas
- Tercer estado de revisión o `dudoso`: lo descartó el fundador.
- Subir `confianza` por campo: lo descartó el fundador; haría opaco el número.
- Fichero editado a mano en `curated/` con notas: git es público.
- Notas en `data/` local o en el repo privado: se pierden o no las puede escribir una revisora; ningún agente tiene acceso.
- Guardar el día en `curated/`: no hace falta para publicar ni para caducar, y sitúa a una persona en un lugar un día concreto.
- Fotos en R2 ya: coste y moderación sin uso real que lo justifique (§7).
- Conservar en `curated/` todas las comprobaciones de cada revisora: más historial público sin uso; queda en R2.

## Valores iniciales a revisar con el fundador
No bloquean; cambiarlos es tocar una constante y anotarlo aquí. El fundador aceptó los cuatro primeros tal cual el 2026-12-07, en chat en la sesión local; el quinto lo decide #515.
- Umbral del recordatorio: **50** registros con foto por municipio, y los otros dos disparadores (§7).
- `MAX_NOTA_CAMPO` = 1000 caracteres, ≤ 10 nombres de foto y `FIELD_NOTE_MARKERS` (honoríficos, «herederos», «hermanos», formas de sociedad y «polígono»; no «finca» ni «parcela», que son vocabulario normal de campo).
- `registrado_en` en `curated/` (público): coincide con el día de la visita si se registra desde el campo. Alternativa: registrarlo al volver, o que el Worker lo redondee al día siguiente.
- Que la marca use el **último** mes vigente `comprobado_en_campo` aunque otra comprobación posterior sea `no_comprobable`.
- Que «comprobado sobre el terreno» se publique también junto a un indicio rechazado («revisado a mano: sin confirmar»): lo decide #515.

## No verificado
- Lo mismo que el ADR 0089 da por no verificado de R2 (`onlyIf` y `customMetadata` en `list`) vale para el prefijo `campo/`.
