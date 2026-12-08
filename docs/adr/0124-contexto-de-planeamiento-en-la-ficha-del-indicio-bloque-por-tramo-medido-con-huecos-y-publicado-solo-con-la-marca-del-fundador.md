# ADR 0124 — Contexto de planeamiento en la ficha del indicio: bloque por tramo, medido con huecos y publicado solo con la marca del fundador

- Estado: aceptada
- Fecha: 2026-12-08
- Historia: #403 (hija de #328). Amplía los ADR 0044, 0097, 0117 y 0119. Parte de #388, #398, #494 y #401. Consumidor: #416

## Contexto

El fundador decidió el 2026-11-28 (#328) que la ficha de un indicio que cruza una zona clasificada por el planeamiento como parcelación catalogada lo diga y cambie la comprobación propuesta: consultar a la Comunidad de Madrid si la vía pecuaria está deslindada o si se modificó su trazado. La capa de planeamiento ya se publica como contexto (#401, ADR 0119), con licencia CC BY 4.0 Comunidad de Madrid y huecos (#494). El valor oficial contiene «ilegales»: es una cita de la Administración, que solo aparece en el `texto_oficial` de esa capa; ningún texto propio del proyecto lo usa (palabras vetadas).

## Decisión

1. **Bloque por feature publicada.** Cada feature de `site/datos/discrepancias/<ine>.geojson` (cada tramo, o el pseudo-eje sin eje) que cruza >= 10 m de la unión de los polígonos `parcelacion_catalogada` lleva `planeamiento` = {categoria, metros_dentro (entero), texto, instrumentos [{instrumento, fecha_instrumento}], fecha_consulta}. Nunca geometría, id ni `texto_oficial` de la zona. Sin cruce no hay clave. 10 m es un valor inicial no validado.
2. **Medición con huecos.** Se lee la capa con el lector de #401 (`GeoJsonPlanningZoneReader`, huecos y doble comprobación de licencia) y se mide con un port nuevo, `LineAreaLengthPort`, sobre `PolygonPart`, contra la unión de las zonas. `LineZoneCoverPort` (#415) no sirve porque `Geometry` no modela huecos.
3. **Solo indicios sobre vía pecuaria**, con el criterio del estado jurídico (#399): la frase habla de la vía pecuaria. Los demás cruces se cuentan y no se publican.
4. **Texto con marca, sin bloqueo.** El texto sale de una plantilla con su marca por huella (`PLANNING_CONTEXT_TEXT_VALIDATION`, puesta el 2026-12-08 con el texto aprobado tal cual en el comentario del fundador de #403). Con la marca en `None` o con otra huella, no se lee la capa, no sale ningún bloque, el comando no falla y el resumen da la huella calculada. El texto viaja en el dato: el visor lo pinta tal cual y no guarda copia.
5. **Fallos.** Capa ausente o no redistribuible: sin bloque, se informa y no falla. Capa corrupta, anterior a #494 o de otro municipio: falla todo o nada con la pista de regenerar. Orden de los fallos: … → callejero → planeamiento. Una capa sin ninguna zona («sin planeamiento», cuya procedencia es la interna del límite del IGN) cuenta como `disponible` sin bloques y sin procedencia de capa: no es «no redistribuible».
6. **Procedencia.** El `.procedencia.json` lleva siempre el bloque `planeamiento` (método `planeamiento_indicio@1`, estado, umbral con `validado: false`, marca, procedencia y atribución de la capa, recuentos). Con algún bloque, la colección añade la atribución «CC BY 4.0 Comunidad de Madrid».
7. **Consumidores.** El kit de campo, `site/gpx.js` y `paquete-indicios` admiten la clave sin exportarla. `huella_indicio@1` no cambia.

## Consecuencias

- Una fuente más en `publicar-discrepancias`, con su caso de uso y su port, como la cita del callejero.
- Con la marca vigente, la próxima publicación de 28043 añade el bloque a las features de los dos indicios de `vp-2804303` y la atribución a la colección; los demás municipios solo ganan el bloque del sidecar.
- #416 reutiliza el port y el lector para decidir qué trozos se retiran; el lector de #415 sigue sin aceptar huecos y debe adaptarse allí (#697).
- Sin red, sin LLM y sin coste recurrente.
