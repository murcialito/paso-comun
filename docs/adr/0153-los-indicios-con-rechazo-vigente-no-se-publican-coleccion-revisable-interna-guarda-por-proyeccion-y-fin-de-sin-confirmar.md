# ADR 0153 — Los indicios con rechazo vigente no se publican: colección revisable interna, guarda por proyección y fin de «sin confirmar»

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-21
- Historias: #868 (hijas #870 y #871)
- Enmienda: ADR 0129 §2, §3, §5, §8 y §9 y su alternativa descartada «ocultar los rechazados»; ADR 0146 §1 y §2 (`huella_publicado@2` y guarda); ADR 0107 §1 (los paquetes salen de la colección revisable)
- Relacionados: ADR 0068, 0123, 0128, 0131, 0133, 0145 y el de #847 (traslado de revisiones)
- Numeración: 0147–0151 están reservados por historias abiertas.

## Contexto
En #503 el fundador decidió mostrar atenuado, como «sin confirmar», un indicio rechazado (ADR 0129). El 2026-12-21 cambió de opinión: «que no salgan si están rechazadas, nos quita credibilidad tener un indicio en una glorieta». Hoy unos 44 tramos de tres municipios llevan esa marca. Revisión, campo, importadores y backoffice leen `site/datos`: si un tramo deja de publicarse, su revisión queda huérfana, el backoffice lo pierde y la guarda del ADR 0146 niega la republicación.

## Decisión
1. **Qué se retira.** El tramo cuyo estado hoy sería `sin_confirmar`: rechazo resuelto, sin conflicto de orígenes y con todas las decisiones sobre la huella actual o la de su origen unido. El tramo no se escribe en `site/datos`. Un rechazo sobre otra huella no retira nada. `en_disputa`, caducadas y huérfanas siguen publicadas sin marca. Las aprobaciones, igual que en el ADR 0129.
2. **Colección revisable interna.** `publicar-discrepancias` escribe en `data/derived/discrepancias/revisables/<ine>.geojson` lo que publicaría sin aplicar decisiones (sin marcas, el aviso de siempre, mismas barreras). Solo depende de la entrada de publicación. Viaja al privado como miembro opcional de esa entrada. Revisión, campo, importadores y paquetes del backoffice leen lo publicado más las features de la revisable que no están publicadas, al final y marcadas como retiradas. Lo verifican con la huella `huella_indicio@1` y con el recuento público.
3. **Contrato público.** `revision.estado` solo admite `revisado`. Desaparecen la marca «sin confirmar», su leyenda, su estilo, su filtro y `FIELD_MARK_ON_UNCONFIRMED`. `revision_indicios` pasa a `marca_revision_indicio@2`, con `recuento = {revisados, retirados_por_revision, sin_marca, comprobados_en_campo}` y sin ids. Los demás bloques de la procedencia describen la tubería antes de la revisión y no cambian con una retirada. La huella de los textos de la marca se conserva byte a byte: la marca del 2026-12-09 sigue valiendo.
4. **Guarda.** `huella_publicado@2` no cuenta las features de los indicios. La guarda admite que desaparezca un tramo solo si las revisiones de `curated/` dan su rechazo vigente sobre la revisable del ensayo. Exige que lo publicado, antes y después, sea esa revisable menos `retirados_por_revision` tramos, con las mismas huellas. Admite que reaparezca un tramo cuyo rechazo dejó de estar vigente. Una entrada `@1` se acepta mientras quede alguna.
5. **Visor.** Pinta lo publicado. Una forma antigua o desconocida (`sin_confirmar`) se pinta sin marca (ADR 0129 §9). Los tokens `indicioSinConfirmar` del sistema de diseño se quedan sin uso.
6. **Hexagonal.**
   - Dominio: `indicio_revisable.py` y cambios en `indicio_public_review*.py`, `indicio_public_marks.py`, `published_discrepancy.py`, `indicio_package.py` y `republication*.py`.
   - Ports: `RevisableIndicioSink` (nuevo) y `PublishedDiscrepancySink.layer_text`. `PublishedIndicioSource` e `IndicioReviewSource` se reutilizan.
   - Adapters: `published_layers/revisable_writer.py` y `published_indicios/revisable_reader.py`.
   - Composition root: `cli/main.py` y `cli/republicacion.py`.

## Consecuencias
- Coste 0 €: un fichero interno por municipio (del tamaño de lo publicado) dentro de la entrada que ya se sube. Unos minutos más de sincronización en dos workflows del privado. Sin credenciales nuevas.
- El mapa deja de mostrar lo descartado a mano. El público solo ve cuántos se descartaron, no cuáles. Las decisiones siguen en `curated/indicios/`, que es público, como hasta ahora.
- Tras fusionar #870 hay que hacer una vez, en local, `publicar-discrepancias` y `subir-entrada-publicacion`, y copiar las plantillas al privado. Sin eso, `exportar-decisiones` falla con un mensaje fijo en cuanto haya un tramo retirado.
- Un rechazo equivocado deja de verse en el mapa, pero sigue en el backoffice y en `revision-indicios`. Se revierte con una decisión nueva.

## Alternativas descartadas
- Seguir publicando «sin confirmar» (ADR 0129): lo descarta el fundador.
- Publicar la lista de ids retirados o un `site/datos` aparte: publica cuáles se descartaron, contra la decisión.
- Recalcular en el privado la revisable desde la entrada en cada workflow: repite el ensayo entero, con su caché histórica, en tres workflows.
- Conservar solo los retirados (no la revisable entera): depende de `curated/`, y la copia subida quedaría vieja tras la primera republicación.
- Recalcular los bloques de la procedencia tras retirar: cada decisión movería recuentos, fuentes y fechas, y la huella de la entrada quedaría desactualizada en cada republicación.
- Cambiar la huella de los textos: obligaría a una marca nueva del fundador para textos que no cambian.

## No verificado
- Que la sincronización de `publicacion_entradas` quepa en los tiempos de `exportar-decisiones` y `desplegar-backoffice`. Se mide en el primer run.
