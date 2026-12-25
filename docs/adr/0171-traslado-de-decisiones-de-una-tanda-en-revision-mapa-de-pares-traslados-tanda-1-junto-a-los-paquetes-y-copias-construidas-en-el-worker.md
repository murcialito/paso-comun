# 0171. Traslado de decisiones de una tanda en revisión: mapa de pares `traslados_tanda@1` junto a los paquetes y copias construidas en el Worker

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-25
- Historia: #1037 (hijas #1043, #1044, #1045 y #1046). Enmienda los ADR 0164 §1, §2 y §5 y 0168 §6. Aplica los ADR 0148, 0122 y 0055.

## Contexto

Un criterio de discrepancia nuevo (`discrepancia_trazados@5`, #1033) cambia id y huella de todos los indicios. Para las tandas publicadas, `trasladar-revisiones` (ADR 0148) escribe el traslado en `curated/` y el armado lleva las copias ya resueltas al Worker (ADR 0164). Una tanda en `revision` no tiene nada en `curated/` (ADR 0168 §6): sus decisiones solo están en R2, que ni el repo público ni una sesión local leen. Regenerar el lote 1 con `@5` dejaría todas sus decisiones sobre ids que ya no se sirven. Decisión del fundador (2026-12-25, opción B de #1034): trasladarlas antes de fusionar #1033.

## Decisión

1. **Pares sin decisiones, en local.** `trasladar-tanda` (solo tandas en `revision`, `REVIEW_DEPLOYMENT_COMMANDS`) compara, por municipio, los paquetes de indicios desplegados (bajados con `datos-privados sincronizar`) con los recién generados por `revision-tanda`, con la regla de ADR 0148 §1 y §4 (`match_elements`, mismo umbral). Como no conoce las decisiones, todos los tramos anteriores que cambian cuentan como revisados: un n→1 no se traslada (`ambiguo_varios_origenes`). Mismo id con otra huella es un par.
2. **Fichero `traslados_tanda@1`** en el directorio de paquetes del municipio (`traslados_tanda.json`): tanda, criterios, método, umbral, pares `{destino: {tramo_id, tramo_sha256}, origenes: [{tramo_id, tramo_sha256}], solape}` y `sin_traslado` `{tramo_id, motivo}`. Sin personas, decisiones ni texto libre. Lista blanca exacta, motivos cerrados (los de ADR 0148 sin `no_vigente`), tope de 2.000.000 bytes, serialización determinista, coherencia con el índice del mismo directorio. La misma barrera en `trasladar-tanda` (antes de escribir), en `subir-paquetes-revision` y en el armado; mensajes fijos sin valores.
3. **Transporte.** El mapa viaja con los paquetes de la tanda (`subir-paquetes-revision` → `desplegar-backoffice` del privado). El armado no lo copia a `public/paquetes-indicios/`: lo escribe en `public/traslados/tanda/<ine>.json`, bajo la ruta reservada del ADR 0164 §3. Un mapa en un municipio publicado, o junto a un `traslados_backoffice@1` del mismo municipio, hace fallar el armado.
4. **Copias construidas en el Worker** (enmienda de ADR 0164 §1). Solo para el mapa de tanda, el Worker aplica la regla de qué viaja de ADR 0148 §3 sobre R2: por persona, la última decisión sobre el origen; viaja un rechazo, o una aprobación con la huella del origen del par; `dudoso` no. La copia tiene la forma de `traslados_backoffice@1` (ADR 0164 §2) y entra en `conTraslados`; la resolución de ADR 0164 §5 no cambia. El mapa se ignora entero si no vale o si existe el fichero de `curated/` del municipio. Ni se escriben copias en R2 ni se exportan (ADR 0164 §6).
5. **Al leer.** El mapa se aplica en cada petición: una decisión tomada sobre un id de origen tras calcular el mapa también viaja. Para las tandas en revisión desaparece el hueco entre exportación y redespliegue del ADR 0148.
6. **Cadena.** Un mapa por despliegue: si el desplegado ya trae mapa, el nuevo lo compone (orígenes del más reciente al más antiguo, como mucho 8) y conserva los pares de los tramos sin cambios. `subir-paquetes-revision` se niega si lo desplegado trae mapa y lo nuevo no. Hasta entonces (hija D, #1046), `trasladar-tanda` falla el municipio si los paquetes desplegados ya llevan mapa, para no perderlo en silencio.
7. **Decisiones de la tanda** (enmienda de ADR 0168 §6). Siguen solo en R2 mientras la tanda esté en `revision`. La historia que la pase a `publicada` deberá llevar a `curated/` los traslados de tanda (como fichero de ADR 0148 §5) o emitir las copias: con la exportación de hoy, las directas sobre ids viejos no salen.

### Detalles de la hija A (#1043)

- El lado anterior y el nuevo se leen de **paquetes** (`paquete_indicio@1` más `indice_paquetes_indicios@1`) con la lectura de `subir-paquetes-revision`, no de revisables. `package_transfer_elements` da los mismos `TransferElement` que `indicio_element` sobre el revisable del que salieron los paquetes; una prueba lo fija con un eje secundario y un tramo sin eje (ADR 0160 §7).
- Los motivos `retirado_por_cruce` y `cubierto_por_red_ign` salen con los mismos colaboradores que `trasladar-revisiones`: los cruces de `<salida de revision-tanda>/cruces` y, si se pide, el informe de `--discrepancias`. «El indicio sale en los paquetes nuevos» se lee del índice nuevo; un indicio absorbido por una unión (#759) no cuenta como publicado, lo que solo afecta al motivo `retirado_por_cruce` de un tramo sin eje.
- `--ensayo` no escribe nada y da los recuentos por motivo sin ids. Una tanda que no está en `revision`, o un `--municipio` fuera de la tanda, sale con 2 sin leer nada.
- La guarda de `--municipio*` de `REVIEW_DEPLOYMENT_COMMANDS` (ADR 0168) solo rechaza en este comando los municipios de una tanda en `preparacion`: el municipio de una tanda en `revision` es justo lo que acota, y el propio comando rechaza (2) los que no son de la tanda pedida.
- Hasta la hija B (#1044), `subir-paquetes-revision` y el armado no conocen `traslados_tanda.json` y lo rechazan como fichero que no está en el índice: el mapa se calcula y se comprueba en local, pero aún no viaja.

## Consecuencias

- Regenerar una tanda en revisión deja de costar sus decisiones, salvo los casos ambiguos o sin pareja, que el comando cuenta por motivo.
- El Worker vuelve a aplicar una regla de traslado, pero solo una (qué viaja), y solo donde no hay `curated/` con el que discrepar: el motivo de la alternativa descartada en el ADR 0164 no se aplica.
- Un n→1 se pierde aunque solo uno de los orígenes tenga decisión. Se mide con el ensayo del lote 1.
- Si los paquetes sincronizados no son los desplegados, las aprobaciones no viajan (huella distinta). Lo cubre el orden del runbook (sincronizar justo antes) y la comprobación con una revisora tras el despliegue.
- Una petición del Worker sobre un elemento con mapa lee un fichero y lista un prefijo de R2 más por origen, dentro de `OPERACIONES_MAX`.
- Sin dependencias, proveedores, red, LLM ni coste. Nada va a `site/` ni a `curated/`. La plantilla del privado no cambia.

## Alternativas descartadas

- **Leer R2 desde local para escribir copias resueltas**: el repo público ni sus sesiones tienen credenciales de R2 (ADR 0078, 0127), y añadirlas abre un acceso que hoy no existe.
- **Escribir las copias en R2** (como en ADR 0164): muta el almacén de decisiones y las haría parecer directas.
- **Exportar la tanda a `curated/` antes de regenerar**: contradice ADR 0166 y 0168 §2 (nada de una tanda no publicada en `curated/`).
- **Mapa servido en `/paquetes-indicios/`**: no lleva datos personales, pero mezcla en la ruta del navegador un fichero que solo usa el Worker; `/traslados` ya está reservada.
- **Elegir en el Worker, con R2, el único origen con decisión en los n→1**: decide por el fundador en los casos ambiguos (ADR 0148) y añade otra regla al Worker.
- **Lado anterior = copia local de la salida anterior de `revision-tanda`**: puede no ser lo desplegado; los paquetes sincronizados sí lo son.
