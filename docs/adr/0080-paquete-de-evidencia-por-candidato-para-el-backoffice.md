# ADR 0080 — Paquete de evidencia por candidato para el backoffice: formato paquete@1, índice de la cola y última barrera de lista blanca

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-11-29
- Historia: #393 (feature #319). Desarrolla el §10 del ADR 0078. Lo leen #394 (ficha), #396 (cola y decisiones) y el despliegue del §6 del ADR 0078.
- Relacionados: ADR 0028 y 0041 (Catastro), 0039 (candidatos), 0047 y 0068 (huella y doble revisión), 0048 y 0049 (medición e imágenes), 0050 (red asfaltada), 0054 y 0057 (convergencia), 0063 (intervalo), 0065 (prioridad), 0073 (anchura legal), 0076 (conexiones), 0078 (backoffice).
- Numeración: el diseño de #393 decía «el número libre al crearlo». Al crearlo, `main` llegaba al 0078 y la PR abierta #422 (#384) traía el 0079, así que este es el 0080. «El ADR de #393» en otras issues es este.

## Contexto

El backoffice (ADR 0078) solo sirve activos estáticos y su bucket de decisiones: no lee `data/`, ni el repo privado, ni ningún servicio interno. Para que quien revisa vea toda la evidencia de un candidato hay que reunirla antes, en el portátil del fundador, en un fichero por candidato. La evidencia ya existe repartida: candidatos (#128), discrepancias internas (#94), capas derivadas (#36, #27, #183), anchura legal (#283), manifiesto de imágenes (#122, #172), medición (#111), convergencia (#240, #315), prioridad de red (#212), observaciones por vuelo (#252, #253) y conexiones (#292).

La política de datos de #319 (ADR 0078 §7): lo transformado entra en el paquete con la cita de la Dirección General del Catastro y su fecha de acceso; Catastro tal cual solo por su WMS oficial, que carga el navegador de quien revisa; nada de quién posee las fincas ni referencias catastrales. Las revisiones son ciegas: cada persona solo ve sus decisiones (ADR 0078 §4).

## Decisión

1. **Un fichero por candidato y un índice por municipio**, en `data/derived/backoffice/paquetes/<ine>/<candidate_id>.json` e `indice.json`, con el comando local `paquete-evidencia`. Fuera de git y nunca bajo `site/`: el comando y el sink se niegan.
2. **Formato cerrado `paquete@1`** (claves en la historia #393 y en `PACKAGE_KEYS` de `domain/evidence_package.py`). Cada bloque es `{"estado": "con_datos", …}` o `{"estado": "sin_datos", "motivo": "<texto fijo>"}`: una fuente ausente nunca se rellena ni se omite en silencio. Geometría en EPSG:4326 (`[lon, lat]`, 6 decimales); todo lo medido se calcula antes en EPSG:25830.
3. **Qué lleva**: tramo, condiciones, confianza, evidencia y señales del candidato; su huella `candidate_sha256` (`candidate_fingerprint`, ADR 0047); las discrepancias base con su descripción y, si su sujeto es redistribuible, su zona; las capas de vías pecuarias (con la anchura legal de cada vía, ADR 0073), camino actual y camino asfaltado del IGN recortadas a una ventana alrededor del tramo; las imágenes del IGN y de la IDEM como enlaces a sus WMS con año y atribución (ADR 0049); enlaces al WMS de Catastro, actual y en fechas fijas (`TIME`, verificado en #236); medición, convergencia, prioridad, intervalo de desaparición y conexiones.
4. **Qué no lleva nunca**: la geometría de ninguna parcela (ni capa `catastro_vt`, ni la zona de una discrepancia cuyo sujeto es una parcela de camino), el `trail_id` de ningún trazado (puede ser una referencia catastral), identificadores de registros, nodos de la red, ni nada de las revisiones: estado, personas, notas o código de inventario. La parcela de camino se ve solo por el WMS oficial; su lectura transformada está en las señales y en la convergencia.
5. **Sin datos explícitos** para lo que aún no existe: la historia de las parcelas de camino (la descarga actual solo trae parcelas vigentes, REGISTRY.md #236) y las hojas de renovación (#306). Cuando existan, entran con `paquete@2` y una enmienda de este ADR.
6. **Índice `indice_paquetes@1`** con el orden de la cola de #215 (`review_queue_key` en `domain/network_priority.py`, la misma función que usa `revision-candidatos`): prioridad calculada por `score` desc, `confidence` desc, `candidate_id` asc; sin prioridad, al final con su motivo. Lleva la huella de cada candidato para que el Worker responda `409 huella_caducada` (ADR 0078 §4).
7. **Última barrera**: el sink serializa, pasa a cada documento `package_document_problems` (lista blanca de claves y tipos; en toda cadena, forma de referencia catastral, localizador de parcela, DNI/NIE/NIF y palabras vetadas) y comprueba el tope de bytes antes de escribir nada. Los mensajes nombran la ruta de la clave y el motivo, nunca el valor.
8. **Todo o nada por municipio y reproducible**: si un paquete falla, no se escribe nada de ese municipio y su directorio anterior queda intacto; si todo vale, el directorio se sustituye entero. Sin reloj ni red: dos ejecuciones sobre las mismas entradas dan los mismos bytes.
9. **Lo que deriva de Catastro** lleva en su procedencia la cita «Dirección General del Catastro, dd/mm/aaaa» (fecha de descarga) y el aviso del ADR 0041 §2; nunca se llama «cartografía catastral».

### Detalles de la implementación

- La red del IGN se lee como en la tabla de convergencia (`camino_actual` ∪ `camino_asfaltado`, ADR 0050) y se parte por `counterpart_only` en las claves `camino_actual` y `camino_asfaltado`. Si falta `camino_actual`, las dos salen «sin datos»; si falta solo el asfaltado (capa anterior a #183), el municipio falla, como en `discrepancias`.
- La anchura legal sale «sin datos» con `NO_LEGAL_WIDTH_LAYER` si la caché de la IDEM no está (o el municipio no es del ámbito de #283), y con `NO_LEGAL_WIDTH_ORDER` si no hay orden curada o el tramo no tiene asociación. Un fichero curado no válido hace fallar el municipio.
- Un resultado sin intervalo de #252 sale «sin datos» con una frase de un mapa cerrado (`DISAPPEARANCE_NO_DATA`), nunca con un valor leído.

### Valores iniciales a revisar con el fundador

No bloquean; cambiarlos es tocar una constante y anotarlo aquí.
- Ventana de las capas y del WMS de Catastro: 200 m alrededor del tramo (`SURROUNDINGS_M`).
- Fechas del WMS de Catastro además de la actual: 2002-01-01, 2005-01-01, 2010-01-01, 2015-01-01 y 2020-01-01 (`CATASTRO_WMS_DATES`). Lado largo de la imagen: 1200 px (`CATASTRO_WMS_LONG_SIDE_PX`).
- Tope por paquete: 2.000.000 bytes (`PACKAGE_MAX_BYTES`). En la fixture sintética, unos 13.000 bytes por paquete.
- Para un candidato cuyo trazado es una parcela de camino de Catastro, el tramo (un pseudo-eje muestreado cada 5 m) entra en el paquete porque #319 cuenta los candidatos como obra transformada. La alternativa es omitirlo y dejar solo el WMS.
- Los trazados históricos redibujados como vectores (#319, §7 del ADR 0078) no entran en `paquete@1`: su presencia está en la convergencia. Se pueden añadir en `paquete@2`.

## Consecuencias

- El paquete es la única fuente de datos de la ficha (#394) y de la huella que comprueba el Worker (#396). Cambiar su forma exige `paquete@2`, una enmienda de este ADR y actualizar la ficha en la misma PR.
- Regenerar candidatos cambia huellas y deja «caducadas» las decisiones sobre la huella anterior, como en el ADR 0047: el fundador vuelve a desplegar y quien revisa decide de nuevo.
- Generar los paquetes recalcula la convergencia de todos los candidatos; cuesta segundos por municipio.
- `revision-candidatos` y el índice comparten el orden: un cambio del orden de la cola es un cambio de `review_queue_key`.

## No verificado

- El tamaño máximo de imagen que admite el GetMap del WMS de Catastro: lo comprueba el fundador en local (CA15 de #393).
- El peso real de los paquetes de Colmenar con datos reales (CA15 de #393).

## Enmienda: paquete@2 (historia #468)

- **§2 pasa a `paquete@2`.** El formato sigue cerrado; `EVIDENCE_PACKAGE_SCHEMA` es `paquete@2` y un `paquete@1` ya no vale (la ficha lo rechaza con su mensaje fijo de esquema). El índice sigue siendo `indice_paquetes@1`: su forma no cambia. Hay que regenerar los paquetes y volver a desplegar la ficha (ADR 0078, despliegue manual del fundador).
- **§3 gana el bloque `parcelas_franja`**, justo después de `convergencia`: qué piezas `via` de la vía pecuaria de los registros base del candidato tienen indicio de parcela en la franja según Catastro (#443, ADR 0087) y según SIGPAC (#241, ADR 0071), y si coinciden (lectura por tramo de #467, ADR 0090). Por pieza lleva el nombre y el `CD_VP` de la IDEM (nunca el id de pieza), la lectura de cada fuente (valor, confianza, fracción redondeada a 4 decimales y motivo fijo) y la coincidencia; en el bloque, la coincidencia del tramo (`convergente` o `no_convergente`), los métodos, la procedencia de cada fuente (la de Catastro con su cita) y un aviso fijo.
- **Qué no lleva**: geometría, usos SIGPAC, identificadores de recinto o de parcela, referencias catastrales ni número de parcelas. La lista blanca de `PACKAGE_KEYS` y `package_document_problems` rechazan cualquiera de ellos.
- **Medida de la pieza entera.** La medida es de la pieza entera de la vía en el municipio, no del tramo, y la señal de Catastro sale indicio en 13 de 14 piezas de Colmenar con umbrales sin calibrar (#444): el aviso del bloque lo dice y la confianza de cada fuente se ve por separado. No se suman confianzas ni cambia la `confianza` del candidato ni el orden de la cola.
- **Sin datos**: un candidato sin piezas `via` sale `NO_LIVESTOCK_PIECES`; sin informe de discrepancias (o sin sus registros base), con el mismo motivo que `discrepancias`. Una pieza sin datos de Catastro o sin fichero de #443 es `sin_cobertura` con motivo, nunca «sin indicio». Un fichero de #443 o #241 no válido o que no casa con la capa hace fallar el municipio (`parcelas en la franja: <motivo>`).
- **Interno**: SIGPAC es de uso interno y el paquete nunca va a `site/` (§1). Los textos del bloque son internos y no necesitan el visto bueno del fundador que sí tiene la sección pública de #467.
- `paquete-evidencia` acepta `--parcela-franja` (por defecto `data/derived/parcela_franja/interno`) y `--ocupacion` (por defecto `data/derived/ocupacion/interno`).
