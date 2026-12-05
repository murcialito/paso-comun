# ADR 0107 — Revisión de los indicios publicados en el backoffice: la feature publicada como elemento, huella por lista blanca, paquete propio, rutas y prefijo de R2 aparte y curated/indicios

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-05
- Historias: #513 (feature #503, épica #5). Hijas: #563 (huella, paquete y armado), #564 (API), #565 (listado), #567 (ficha y cola), #566 (importación). Consumidores: #514 (resultado de campo) y #515 (reflejo en el visor).
- Desarrolla para los indicios los ADR 0078, 0080, 0086, 0089 y 0094; aplica los ADR 0044, 0068, 0097 y 0101.
- Numeración: el siguiente al mayor de `main` y de las PR abiertas al crearlo. En otras issues, «el ADR de #513».

## Contexto

El backoffice (ADR 0078) revisa candidatos a corte: un paquete por candidato (0080), una ficha (0086), una API con registro ciego y puerta de doble revisión (0089) y una importación a `curated/candidatos/` (0094). Los indicios de discrepancia se publican en `site/datos/discrepancias/<ine>.geojson`, una feature por tramo sobre el eje de la vía (ADR 0097), con ficha, convergencia, estado jurídico e imágenes, pero sin `candidate_id`, sin huella y sin medición. El fundador decidió en #503 (2026-12-02): estados solo `aprobado` y `rechazado`, sin `dudoso`; candidatos e indicios siguen separados; esta historia no publica nada (#515); las notas solo van al registro privado; el formato de `revisiones/<alias>.json` de los candidatos no se toca.

## Decisión

### 1. Elemento revisable
- (municipio, feature publicada de `discrepancias`), identificada por su `id`: el id público de tramo (ADR 0097 §4) o, en un indicio sin eje, el id público del indicio, con el sufijo `-N` del ADR 0044 si lo lleva. En los contratos se llama `tramo_id`, como el parámetro `tramo=` de los enlaces del visor. Forma: `TRAMO_ID_RE = ^[0-9a-f]{16}(-[1-9][0-9]*)?$`.
- Se revisa **lo publicado**: la única entrada es `site/datos/discrepancias/<ine>.geojson` con su `.procedencia.json` y `formato: indicios_por_tramo@1`. No se leen el informe interno, Catastro, SIGPAC ni el fichero interno de tramos. Un fichero en el formato anterior hace fallar el municipio («vuelve a publicar con publicar-discrepancias»).
- Todas las features del fichero son revisables, también los tramos `muy_corto` y los indicios sin eje.

### 2. Huella `huella_indicio@1`
sha256 (64 hex) del JSON canónico (`sort_keys`, separadores compactos, `ensure_ascii`) de esta **lista blanca**:
- `metodo` (`huella_indicio@1`), `municipio`, `tramo_id`, `indicio`;
- `geometria`: líneas y anillos en EPSG:4326 tal como se publican (6 decimales), como `{lineas, poligonos}`;
- `tipo`, `confianza` y `criterio`;
- `evidencia`: por fuente y en orden, `papel`, `origen` y `anio`;
- `tramo`: con eje, `estado`, `via`, `km_inicio`, `km_fin` y `muy_corto`; sin eje, `estado`, `via`, `motivo` y `detalle`;
- `convergencia`: `metodo`, `criterio` y, por fila y en orden, `fuente`, `tipo_evidencia`, `valor` y `anio`;
- `estado_juridico`: por elemento, `via`, `estado` y, por acto, `tipo`, `fecha` y `cita`; `null` si la feature no lo lleva;
- `imagenes`: de la ventana publicada, la lista de (`franja`, `periodo`) de sus imágenes; `[]` sin ventana.

Fuera quedan los textos (etiqueta, texto, rótulo, avisos, descripciones, textos de las filas), las atribuciones, las URL, las fechas de descarga o de consulta, los píxeles, `ids_anteriores` y cualquier clave que añadan historias posteriores (las de #515). Volver a descargar, retocar un texto aprobado o publicar el resultado de la revisión no caduca nada. Cambiar la geometría, los km, el tipo, la confianza, las fuentes, un valor de la convergencia, el estado jurídico o el vuelo de las imágenes sí la caduca. Función pura `indicio_fingerprint` (`domain/indicio_package.py`); la usan el paquete, el listado y la importación.

### 3. Paquete `paquete_indicio@1` e índice `indice_paquetes_indicios@1`
- Comando local `paquete-indicios` → `data/derived/backoffice/paquetes_indicios/<ine>/<tramo_id>.json` e `indice.json`. Fuera de git y nunca bajo `site/` (se niega). Sin red, sin LLM y sin reloj; todo o nada por municipio, con sustitución del directorio; reproducible byte a byte.
- No amplía `paquete@2`: es otro elemento, con otra huella y otra fuente (solo lo publicado). Mezclarlos obligaría a tocar la ficha, la API y los lectores de candidatos.
- Paquete, lista cerrada: `esquema`, `municipio`, `nombre_municipio`, `tramo_id`, `indicio`, `tramo_sha256`, `metodo_huella`; `aviso`, `atribucion` y `procedencia` de la colección publicada (el `aviso` es `WARNING` de `domain/public_card.py`); `geometria` (GeoJSON en EPSG:4326, tal como se publica); `propiedades` (las de la feature publicada, tal cual, con la lista blanca `ALLOWED_PROPERTIES["discrepancias"]` del kit de campo); y `entorno` = {`vias_pecuarias`, `camino_actual`}: las features publicadas de esas capas cuya caja toca la caja del tramo ampliada `ENTORNO_GRADOS`, enteras y con la lista blanca del kit, o `{"estado": "sin_datos", "motivo": …}` si la capa no está publicada.
- Índice: `esquema`, `municipio`, `nombre_municipio` e `indicios` = [{`tramo_id`, `indicio`, `tramo_sha256`, `fichero`, `tipo`, `confianza`, `estado_tramo`, `via`, `km_inicio`, `km_fin`, `longitud_m`, `muy_corto`, `rotulo`}] (`null` donde el tramo no lo tiene), en el **orden del fichero publicado** (ADR 0097 §6), que es el orden de la cola.
- Última barrera antes de escribir (`indicio_package_problems`): lista blanca de claves y tipos en todos los niveles; en toda cadena, ninguna forma de referencia catastral, localizador de parcela, DNI/NIE/NIF, id interno `ti-…` ni palabra vetada; tope de 2.000.000 bytes por paquete. Los mensajes nombran la ruta de la clave, nunca el valor.
- Un municipio sin fichero publicado: «sin indicios publicados»; no escribe y no es fallo.

### 4. Despliegue
`armar-backoffice` gana `--municipio-indicios` (repetible) y `--paquetes-indicios` (por defecto `data/derived/backoffice/paquetes_indicios`). Copia índices y paquetes a `public/paquetes-indicios/<ine>/` en el mismo armado todo o nada, con la misma validación: barrera, tope y casación índice ↔ paquetes por `tramo_id`, `municipio` y `tramo_sha256`. Basta uno de `--municipio` o `--municipio-indicios`. Los activos de origen no pueden traer `paquetes-indicios/`. Sin la marca vigente de los textos nuevos (§8), se niega a armar indicios.

### 5. API del Worker
- Rutas nuevas, con las mismas reglas y el mismo orden de comprobaciones del ADR 0089, sin tocar las de candidatos: `POST /api/indicios/decisiones`, `GET /api/indicios/mis-decisiones?municipio=<ine>` y `GET /api/indicios/exportar?municipio=<ine>`.
- Cuerpo cerrado `{municipio, tramo_id, tramo_sha256, decision, nota?}`. `decision` solo `aprobado` o `rechazado`. Nota obligatoria al rechazar y en un desempate, con las mismas reglas de contenido.
- La huella se compara con `/paquetes-indicios/<ine>/indice.json`.
- R2: el mismo bucket `paso-comun-revision`, con prefijo propio `decisiones-indicios/<ine>/<tramo_id>/<alias>/<AAAAMMDDTHHMMSSZ>-<decision_id>.json`, objeto `decision_indicio@1` (los campos de `decision@1` con `tramo_id` y `tramo_sha256`) y los mismos `customMetadata`. El prefijo `decisiones/` de los candidatos no cambia, y ninguna ruta de una colección lista el de la otra.
- `mis_decisiones_indicios@1` y `exportacion_indicios@1` tienen la forma de sus parejas, con `tramo_id` y `tramo_sha256`. El `resumen` cuenta `tramos_con_decisiones`, `tramos_exportados`, `decisiones_exportadas` y `no_exportados`, con los motivos del ADR 0089 §5 salvo `dudoso`: `una_sola_decision`, `disputa_sin_desempate`, `huella_caducada`, `fuera_del_indice` e `inconsistente`.
- Las reglas puras se parametrizan por colección (`CANDIDATOS`, `INDICIOS`); las rutas de candidatos responden byte a byte como antes. Mismo `REVISION_DOBLE`, mismos `DESEMPATADORES` y mismo tope de 20 operaciones.

### 6. Entrada en `curated/indicios`
`curated/indicios/<ine>/revisiones/<alias>.json`, formato cerrado, un fichero por revisora (patrón del ADR 0101):

    {"municipio": "28043",
     "revisiones": [{"tramo": "<tramo_id>", "indicio": "<id público del indicio>",
                     "review": "aprobado", "reviewed_by": "<alias = nombre del fichero>",
                     "reviewed_at": "2026-12-03T10:00:00+00:00",
                     "huella_sha256": "<64 hex; obligatoria al aprobar>",
                     "review_note": "<obligatoria al rechazar>"}]}

- Una entrada por `tramo`. `indicio` es el id público del indicio al que pertenecía el tramo al decidir; solo sirve para informar de las huérfanas.
- Régimen: `curated/candidatos/revisoras.json`, el mismo de los candidatos y las franjas. Tabla: `resolve_reviews` de `domain/review_resolution.py`, sin copia. Desempatadores: `REVIEW_TIEBREAKERS`.
- Es entrada humana bajo la guardia de `curated/**`: ningún agente aprueba ni rechaza. Nunca se escribe bajo `curated/candidatos/`. No hay `revision.json` heredado para indicios.

### 7. Caducidad, huérfanas e `ids_anteriores`
- **Caducada**: una aprobación con `huella_sha256` distinta de la actual (también en doble revisión y en desempate, como en `resolve_reviews`).
- **Huérfana**: una revisión de un `tramo` que ya no está en el fichero publicado. Nunca se traslada sola a otro tramo, porque su huella sería otra y aprobaría algo que nadie vio. Se informa con un motivo cerrado:
  - `tramo_sustituido`: su `indicio` sigue publicado (como `indicio` o en `ids_anteriores` de alguna feature); se listan los `tramo_id` actuales que lo llevan;
  - `id_anterior`: su `tramo` está en `ids_anteriores` de una feature (enlace antiguo); se nombra la feature a la que resuelve (ADR 0097 §7);
  - `indicio_retirado`: en cualquier otro caso.
- El listado sale con 1 si hay caducadas o huérfanas. La importación rechaza antes de escribir una decisión con huella distinta de la actual o sobre un id que no está.

### 8. Textos que ve la revisora
La ficha muestra tal como vienen en el paquete los textos ya aprobados: ficha de #16, rótulo y aviso de km, imágenes y estado jurídico. Arriba lleva el `aviso` del paquete, el mismo del visor. Los textos nuevos (títulos de páginas y secciones del indicio, estados de la cola que no existan ya, «sin paquetes desplegados») van en `domain/indicio_review_texts.py` con la marca `INDICIO_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) y en `TEXTOS_INDICIOS` de `config.js`, y un test compara las dos copias. Sin la marca vigente, `armar-backoffice --municipio-indicios` sale con 1. Los rótulos que se comparten con la ficha del candidato (Aprobar, Rechazar, nota, errores de la API) se reutilizan de `TEXTOS` sin cambios.

### 9. Listado e importación
- `revision-indicios` (local, sin red; no escribe nada): por municipio y en el orden del fichero publicado, da el estado (`propuesto`, `aprobado`, `rechazado`, `caducado` o `en_disputa`), la modalidad, la huella actual y el rótulo. Debajo, una línea por revisión decisiva, sin nota. Después, las huérfanas con su motivo y un resumen. Sale con 1 si hay caducadas, huérfanas o un municipio en fallo; `en_disputa` no hace salir con 1.
- `importar-decisiones-indicios` (local; se niega con `CI` o `GITHUB_ACTIONS`) sigue el procedimiento del ADR 0094 con `exportacion_indicios@1`:
  - validación entera; ningún `@` salvo el valor de `esquema`; sin notas;
  - huellas iguales a `huella_indicio@1` sobre el fichero publicado de hoy;
  - conversión con `BACKOFFICE_NOTE_TEMPLATE`; `indicio` sale de la feature actual;
  - fusión por (alias, tramo) según el instante;
  - sustitución del directorio `revisiones/` con vuelta atrás.

  Escribe solo en `curated/indicios/<ine>/revisiones/` y se niega si `--curated` es un directorio `candidatos` o está dentro de él. `importar-decisiones` rechaza un `exportacion_indicios@1` por su esquema, y viceversa.
- Lo común con los candidatos (coherencia de la `modalidad` y fusión por instante) se extrae a `domain/review_import.py` sobre un `Protocol`; los envoltorios de los candidatos dan los mismos mensajes, byte a byte (lección de #534).

### 10. Hexagonal
- Dominio: `indicio_package.py` (entidad `ReviewableIndicio`, huella, paquete, índice, barrera y entorno por cajas), `indicio_review.py` (revisión, conjunto, `reconcile_indicios` y huérfanas), `indicio_backoffice_export.py` (exportación, conversión y fusión), `review_import.py` (lo extraído) e `indicio_review_texts.py`.
- Ports: `PublishedIndicioSource`, `IndicioPackageSink`, `IndicioReviewSource`, `IndicioReviewSink` e `IndicioExportSource`. Para el entorno se reutiliza `PublishedLayerSource` del kit, y se amplía `BackofficeDeploymentDirectory`.
- Adapters: `adapters/published_indicios/reader.py`, `adapters/evidence_packages/indicio_json_sink.py`, `adapters/curated_indicios/{files.py, review_sink.py}` y `adapters/backoffice_export/indicio_json_file.py`. Validación con stdlib `json`, sin pydantic, para que ningún error repita el valor de entrada.
- Composition root: `cli/main.py`. En el Worker: `src/colecciones.js`, `api.js` y `decisiones.js`.

## Consecuencias
- Coste 0 €: unos bytes por decisión en el bucket existente, y unos cientos de ficheros estáticos más por despliegue (≈ 130 paquetes en un municipio grande), muy por debajo de 20.000 ficheros y 25 MiB por fichero. Sin credenciales ni variables nuevas; el despliegue sigue siendo manual del fundador.
- Volver a publicar los indicios con otra geometría, otros km u otras fuentes caduca las aprobaciones y deja huérfanas las revisiones de los tramos que cambian de id: hay que volver a armar, decidir, exportar e importar.
- El fichero publicado de la máquina del fundador debe ser el de git al importar: se publica y se sube antes de armar, o va en la misma PR que la importación.
- #514 usa la misma clave (municipio, `tramo_id`) e `indicio`. #515 lee `curated/indicios/` con `reconcile_indicios` y publica sin que sus claves nuevas entren en la huella.

## Alternativas descartadas
- Ampliar `paquete@2` o usar `candidate_id`: mezcla elementos con huellas distintas y obliga a tocar la ficha, la API y los lectores de los candidatos.
- Huella de la feature entera: un retoque de un texto aprobado, o la propia marca de #515, caducaría todas las aprobaciones.
- Revisar el indicio entero en vez del tramo: un indicio largo mezcla tramos que se ven distintos en campo, y el visor ya enlaza por tramo.
- Trasladar sola la revisión de un tramo sustituido a los nuevos tramos: aprobaría algo que nadie vio.
- Mismo prefijo de R2 para los dos: los ids tienen la misma forma y los listados se mezclarían.
- Meter los indicios en `importar-decisiones`, despachados por esquema: más cómodo, pero toca el comando de los candidatos.
- Leer el informe interno para el paquete: más evidencia, pero abre la puerta a Catastro y a los `record_id`, y la revisión es de lo publicado.

## Valores iniciales a revisar con el fundador
No bloquean; cambiarlos es tocar una constante y anotarlo aquí.
- `ENTORNO_GRADOS` = 0,003 (≈ 250-330 m).
- `MUNICIPIOS_INDICIOS` de la cola = los 7 del ámbito; uno sin paquetes desplegados sale «sin paquetes desplegados».
- Qué entra en la huella (§2).

## No verificado
- El comportamiento de R2 que el ADR 0089 da por no verificado (`onlyIf` y `customMetadata` en `list`) vale igual para el prefijo nuevo.
