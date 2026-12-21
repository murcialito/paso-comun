# ADR 0129 — Marca pública de la revisión y del campo en los indicios publicados: render antes de escribir, solo decisiones vigentes, «sin confirmar» visible y fuera de la huella

- Estado: propuesta (la acepta el fundador al aprobar la PR de #735)
- Fecha: 2026-12-09
- Historias: #515 (feature #503, épica #5). Hijas: #735 (contrato de publicación; crea este ADR) y #736 (visor).
- Aplica los ADR 0044, 0068, 0092, 0097, 0107 (ADR de #513), 0123 (ADR de #514) y 0128.
- Numeración: el siguiente al mayor de `main` y de las PR abiertas al crearlo.
- Enmendado por: ADR 0153 (#871, 2026-12-21) en §2, §3, §5, §8 y §9 y en la alternativa descartada «ocultar los rechazados». Un tramo con rechazo vigente (lo que aquí se marcaba «sin confirmar») ya no se publica: desaparecen la marca «sin confirmar», su leyenda, su estilo, `FIELD_MARK_ON_UNCONFIRMED` y `REVISION_INDICIOS_VALIDACION`; `revision.estado` solo admite `revisado`, y `revision_indicios` pasa a `marca_revision_indicio@2` con `retirados_por_revision`. La huella de los textos de la marca se conserva byte a byte. Lo que sigue describe la decisión de 2026-12-09.

## Contexto
Los tramos de indicio publicados se revisan en el backoffice (ADR 0107) y se comprueban en campo (ADR 0123); los resultados llegan a `curated/indicios/` y `curated/campo/`. El visor no lo muestra. El fundador decidió en #503 (2026-12-02) que un indicio rechazado no se oculta (ocultarlo se leería como «no se detectó»): se muestra atenuado con la marca neutra «revisado a mano: sin confirmar», sin motivo. La huella `huella_indicio@1` se calcula sobre la feature publicada; la marca que se publica tiene que corresponder a lo que vio quien decidió.

## Decisión
1. **Render antes de escribir.** `PublishedDiscrepancySink.render(publication)` devuelve la colección que se escribiría, leída con el mismo parser que el lector del backoffice. El caso de uso calcula la huella de cada tramo sobre ella, cruza `reconcile_indicios` y `reconcile_field_checks` (solo la colección `indicios`) y añade las marcas antes de `publish`. Todo o nada por municipio, como siempre.
2. **Contrato en la feature** (claves opcionales, ausentes si no hay marca):
   - `revision = {"estado": "revisado" | "sin_confirmar", "texto": <texto aprobado>}`. Sin modalidad, revisoras, fechas ni notas.
   - `campo = {"valor": "comprobado_en_campo", "mes": "AAAA-MM", "texto": <FIELD_CHECK_MARK_TEMPLATE>}` (ADR 0123 §8).
   - Un tramo con `revision` lleva el aviso de imágenes `INDICIO_IMAGES_WARNING_REVIEWED`, porque el de siempre dice que no se ha revisado.
   - `formato` sigue siendo `indicios_por_tramo@1`. Las claves nuevas y el aviso quedan fuera de la lista blanca de la huella (ADR 0107 §2): publicar una marca no caduca nada.
   - *Nota (#825, ADR 0145).* Clave opcional `informativo = {"textos": [<texto aprobado>, …]}` en un tramo `revisado` con calificativos informativos vigentes (#820): solo los textos aprobados, nunca el identificador del calificativo. También fuera de la huella y del paquete del backoffice; bloque `indicios_informativos` en el `.procedencia.json`.
3. **Solo decisiones vigentes.** `revisado` si `resolve_reviews` da `approved` (huella vigente por construcción). `sin_confirmar` si da `rejected` y todas las decisiones que lo fijan llevan la huella actual: un rechazo sobre otra versión, o sin huella, no da marca aunque la tabla común diga que un rechazo no caduca, porque la marca pública afirma algo de lo que se ve hoy. Sin revisión resuelta, en disputa, caducada o huérfana: sin marca.
4. **Caducadas y huérfanas avisan, no fallan.** Un fichero de revisión o de campo no válido hace fallar el municipio. Las aprobaciones caducadas y las revisiones o comprobaciones huérfanas (también las de un id que pasó a `ids_anteriores`) dejan su tramo sin marca, y la CLI da los recuentos y manda a `revision-indicios` y `revision-campo`. Es la regla de la marca de campo (ADR 0123 §8). Si fallara, ninguna mejora de la tubería se publicaría sin borrar antes revisiones de `curated/`, y la versión nueva no se podría revisar porque no estaría publicada. Se aparta del CA7 original de #515.
5. **Campo junto a «sin confirmar».** Por defecto no se publica (`FIELD_MARK_ON_UNCONFIRMED = False`): junto al rechazo se leería como su motivo. El valor entra en la huella de los textos y lo fija el fundador al dar la marca.
6. **Textos con marca.** `domain/indicio_public_review_texts.py` con `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`, la da el fundador). Solo se exige si hay una marca de revisión que dar; la de campo sigue con `FIELD_CHECK_TEXT_VALIDATION`. El estilo y la leyenda del visor llevan `REVISION_INDICIOS_VALIDACION` en `config.js`, comprobada por los tests del visor. Sin texto público para `no_comprobable`.
7. **Revisión ciega intacta.** `paquete-indicios` quita `revision` y `campo` de las propiedades y su barrera los veta. El kit de campo, QField y el GPX los admiten y no los exportan.
8. **Procedencia.** El `.procedencia.json` gana `revision_indicios` = `{metodo: "marca_revision_indicio@1", criterio, textos, recuento: {revisados, sin_confirmar, sin_marca, comprobados_en_campo}}` solo si el municipio tiene revisiones o comprobaciones. Sin ids, alias ni fechas de decisión. Un municipio sin ellas no cambia ni un byte.
9. **Visor.** Pinta lo publicado: `sin_confirmar` con un trazo gris discontinuo y atenuado propio (distinto del atenuado de #478), nunca filtrado; marcas de texto en la ficha y entrada de leyenda; una forma o un texto desconocidos se pintan como hoy, sin marca.
10. **Hexagonal.** Dominio: `indicio_public_review.py`, `indicio_public_review_texts.py` y `indicio_public_marks.py` (solo los tipos de la marca: `published_discrepancy` los importa y no puede importar `indicio_public_review` sin ciclo; por eso `with_review_marks` vive en `published_discrepancy.py` y `PublicFieldMark` pasó a `field_check_texts.py`, reexportado por `field_check`); cambios en `published_discrepancy.py`, `indicio_images.py`, `indicio_package.py` y `kit_campo.py`. Port: `PublishedDiscrepancySink.render`. Se reutilizan `IndicioReviewSource` y `FieldCheckSource`. Adapters: `published_layers/discrepancy_sink.py` y `published_indicios/reader.py` (parser compartido). Composition root: `cli/main.py` (`--revisiones-indicios`, `--revisoras`, `--campo`).

11. **Colección vacía.** Si el municipio se queda sin indicios (#416) no se leen revisiones ni comprobaciones: no hay tramo que marcar y las huérfanas se avisarán en la primera publicación con indicios.

## Consecuencias
- Coste 0 €: unos bytes por feature marcada; sin red, credenciales ni dependencias.
- Republicar con cambios de geometría, km, fuentes o confianza deja tramos sin marca hasta que se vuelvan a revisar. La CLI lo dice, y `revision-indicios` sale con 1 hasta que se resuelva.
- La primera revisión importada exige la marca de los textos para publicar ese municipio. Hasta entonces, la tubería publica como hoy.
- El visor depende de dos marcas del fundador: los textos en Python y el estilo en `config.js`.

## Alternativas descartadas
- Calcular la huella desde las entidades del dominio: duplica la serialización (decimales, orden, bloques) y puede no casar con la del backoffice.
- Hacer fallar la publicación con caducadas o huérfanas (CA7 original): bloquea la tubería y la revisión de la versión nueva (§4).
- Ocultar los rechazados: lo descartó el fundador (#503).
- Publicar la modalidad (simple, doble o desempate) o el número de revisoras: más superficie sin uso, y en un rechazo insinúa el grado del desacuerdo.
- Publicar la marca de campo junto a «sin confirmar» por defecto: se leería como el motivo.
- Bloque de revisión dentro de la huella: la propia marca caducaría su aprobación.
- Exigir la marca de los textos siempre: pararía `publicar-discrepancias` en todos los municipios antes de que exista una revisión.

## Valores iniciales a revisar con el fundador
No bloquean; cambiarlos es tocar una constante, rehacer la marca y anotarlo aquí.
- Textos: «Revisado a mano.», «Revisado a mano: sin confirmar.» y el aviso de imágenes de revisado.
- `FIELD_MARK_ON_UNCONFIRMED` = `False`.
- Estilo de `indicioSinConfirmar` (#736).
