# 0164. Decisiones trasladadas en el backoffice: copias resueltas en la preparación, fichero interno reservado y exportación solo de las directas

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-24
- Historias: #941 (hijas #942, #943 y #944). Enmienda los ADR 0148 §6, 0122 §2, 0089 (exportación) y 0094 §2.

## Contexto

`trasladar-revisiones` (ADR 0148) trasladó unas 180 revisiones tras el criterio @4. `curated/` las resuelve, pero el Worker solo compara R2 con el par (id, huella) del `indice.json`. Por eso el backoffice ve caducados unos 51 candidatos que conservan el id y pendientes unos 10 candidatos y 123 indicios con id nuevo. Si el Worker aplicara las reglas de traslado sobre R2, vería decisiones que `curated/` no tiene: las tomadas sobre ids viejos tras la exportación, o rechazos caducados nunca exportados.

## Decisión

1. **Copias resueltas en Python.** El armado del backoffice (`preparar-despliegue-backoffice` y `armar-backoffice`) lee `curated/` con los lectores existentes y calcula, con `transferred_indicio_reviews`, `transferred_candidate_reviews` y `transferred_field_checks`, las copias que llegan a cada elemento del índice desplegado. El Worker no reimplementa ni el encadenado ni la regla de qué viaja.
2. **Fichero interno `traslados_backoffice@1`** en `public/traslados/<colección>/<ine>.json` del directorio armado. Por copia lleva destino (id, huella), alias, decisión, instante, calificativos y origen raíz (id, huella), sin notas ni texto libre. Va con las comprobaciones de campo en `campo`. Barrera de lista blanca, tope de 2.000.000 bytes y serialización determinista. Un municipio y una colección sin copias que lleguen a un elemento presente no tienen fichero.
3. **Ruta reservada.** `/traslados` está en las rutas reservadas del Worker (404 al navegador). El Worker la lee solo con `env.ASSETS.fetch`. Mantiene el registro ciego del ADR 0089.
4. **Validez.** Un traslado mal formado, o incoherente con el índice (`transfer_problem`: origen sin revisión, destino no presente salvo cadena, indicio distinto, destino repetido), o una copia sin instante, hacen fallar el armado con un mensaje fijo sin valores (`FALLO armado: <N> problemas en traslados de <ine>`, fase `armado` del ADR 0122, salida 4). El Worker ignora entero un fichero que no valida.
5. **Resolución en el Worker.** Por persona cuenta la más reciente entre la directa de R2 y la copia. En empate, la directa si es vigente y si no, la copia. Vigente si su huella es la del índice. La raíz de una copia no se lista como propia sobre su id viejo. Cierre, desempate, cola, ficha y nota usan las efectivas.
6. **Exportación e importación.** La exportación resuelve con las efectivas, emite solo las directas con la modalidad de las efectivas, y no cuenta los elementos cuyas efectivas son todas copias. La importación completa la comprobación de la modalidad con las copias que `curated/` traslada a ese elemento. `exportacion@1` y `exportacion_indicios@1` no cambian de claves.

## Consecuencias

- La cola, la ficha y el campo muestran lo mismo que `revision-indicios`, `revision-candidatos` y `revision-campo`. Un traslado nuevo en `curated/` cambia la huella del despliegue y se despliega solo.
- Unos paquetes de candidatos más viejos que los traslados bloquean el despliegue hasta regenerarlos y subirlos.
- Las decisiones tomadas sobre ids viejos entre la exportación y el redespliegue siguen huérfanas (ADR 0148).
- Sin dependencias, proveedores, red, LLM ni coste. Nada va a `site/`.
- La plantilla `desplegar-backoffice.yml` no cambia: corre desde la raíz del checkout del público, donde `--curated` toma `curated/` por defecto.

## Alternativas descartadas

- **Lista de pares (id, huella) de origen en cada entrada del índice**, con la regla aplicada en el Worker: muestra decisiones que `curated/` no tiene y obliga a tocar el índice, el front y dos generadores de paquetes.
- **Escribir las copias en R2**: muta el almacén de decisiones y las reexportaría como nuevas.
- **Exportar también las copias**: las duplica en `curated/`.
- **Fichero servido en `/paquetes/`**: cualquier revisora vería las decisiones de las demás.

## Nota de la historia #944 (exportación e importación)

- La exportación del Worker (`exportar`, `indicios/exportar`, `franjas` sin traslados) mezcla las directas de R2 con las copias (`conTraslados`), resuelve con `resolverExportacion` y emite solo las entradas directas. Un elemento con todas sus efectivas trasladadas no se exporta ni suma a `no_exportados`, aunque la copia esté caducada. La copia de una desempatadora cuenta como desempate con nota (la nota fija de `curated/`, ADR 0094 §4). `campo/exportar` descarta las comprobaciones que una copia de la misma persona y el mismo elemento sustituye como efectiva.
- `candidatos_con_decisiones` sigue contando los elementos con alguna decisión directa en R2, de modo que el `resumen` cuadra con ADR 0094 §2 (≥ exportados + no exportados).
- `check_export_mode(label, group, regime, noun, carried=())` aplica la tabla a la unión de las copias vigentes y el grupo (por persona gana el grupo). `BackofficeExport` y `IndicioBackofficeExport` solo exigen «modalidad conocida y grupo no mayor que su modalidad» (`check_export_group`); la comprobación completa la hacen los casos de uso con las copias de `curated/`.
- Corrección de paso: los casos de uso de importación reconstruían el `CandidateReviewSet` / `IndicioReviewSet` final sin `transfers` ni `no_transfers`, así que el estado resuelto tras importar ignoraba los traslados y el aviso de modalidad saltaba. Ahora los conservan.

## Nota de enmienda del ADR 0175 (historia #1043)

El ADR 0175 enmienda §1, §2 y §5 solo para una tanda en `revision`, que no tiene nada en `curated/`: allí el Worker construye las copias desde R2 con el mapa `traslados_tanda@1` (los pares los calcula `trasladar-tanda` sin leer decisiones), con la forma de §2 y la resolución de §5, y se aplican al leer. Para las tandas publicadas nada cambia: siguen las copias resueltas del armado.
