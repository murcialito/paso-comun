# ADR 0137 — Texto literal de disposiciones de carácter general del BOCM en el catálogo normativo

Estado: aceptado
Fecha: 2026-12-12
Historias: #767 (enmienda el alcance del ADR 0060, decisión 2)

> Numeración: el diseño de #767 proponía el 0135, pero el 0135 y el 0136 ya los
> habían cogido otras dos historias de franjas que diseñaban ADR a la vez.
> El 0137 era el siguiente libre el 2026-12-12, comprobado en `main` y en las ramas `claude/historia-*` al crear el fichero.

## Contexto

El catálogo normativo (ADR 0060) solo admite textos consolidados del BOE. El caso
«carretera junto a la vía pecuaria» es frecuente en el piloto (41 de 237 indicios
publicados a 15 m o menos de una carretera asfaltada), y lo regula el Decreto 7/2021, de 27
de enero, Reglamento de Vías Pecuarias de la Comunidad de Madrid (BOCM-20210201-1), arts.
26 y 27. Ese decreto no está en el BOE.

El aviso legal del BOCM (https://www.bocm.es/aviso-legal, leído el 2026-11-27 y otra vez el
2026-12-12) no publica condiciones de reutilización. Habla de la titularidad del canal, su
diseño y sus códigos, y de que reproducirlos sin autorización infringe la propiedad
intelectual. El art. 13 del texto refundido de la Ley de Propiedad Intelectual
(BOE-A-1996-8930, leído en el BOE el 2026-12-12) excluye de la propiedad intelectual las
disposiciones legales o reglamentarias, entre otros textos públicos.

El fundador decidió el 2026-12-12 (issue #767): (1) publicar el texto literal de los arts.
26 y 27 con atribución al BOCM, la URL y la fecha de consulta, y el aviso de que solo es
oficial el texto del BOCM; (2) del BOCM, admitir solo disposiciones de carácter general,
por lista cerrada de rangos, nunca anuncios ni resoluciones particulares.

## Decisión

1. **Fuente de la cita.** Cada cita lleva `fuente` ∈ {`BOE`, `BOCM`}, obligatoria en el
   JSON. Las reglas del ADR 0060 para el BOE no cambian.
2. **Identificador y URL del BOCM.** `BOCM-AAAAMMDD-N` (la misma expresión que el estado
   jurídico, `BOCM_IDENTIFIER_RE`, con una fecha válida) y la URL exacta del XML de la
   disposición, `https://www.bocm.es/boletin/CM_Orden_BOCM/AAAA/MM/DD/<identificador>.xml`,
   con la fecha del identificador y sin ancla.
3. **Solo disposiciones de carácter general.** `rango` (valor de `<metadatos><rango>` del
   XML) ∈ {DECRETO, DECRETO LEGISLATIVO, DECRETO-LEY, LEY, ORDEN}, y `apartado` (valor de
   `<analisis><apartado>`) exactamente «A) Disposiciones Generales». Las dos condiciones
   hacen falta: una orden de clasificación o de deslinde es `ORDEN`, pero va en otro
   apartado y es un acto, no una norma. En el BOE, `rango` y `apartado` son nulos. La
   exclusión de anuncios y resoluciones es una decisión de alcance y de privacidad (las
   resoluciones nombran a particulares), no de propiedad intelectual: el art. 13 también
   excluye los actos y acuerdos de los organismos públicos.
4. **Licencia propia**, cerrada: `BOCM_NORMATIVE_LICENSE` (disposición de carácter general,
   art. 13 de la LPI, cita de la fuente sin sugerir carácter oficial). Es distinta de
   `BOCM_LICENSE` (solo datos de cita, uso interno), que sigue rigiendo el estado jurídico y
   cualquier otro texto del BOCM.
5. **Texto publicado, no consolidado.** El BOCM no da texto consolidado. `ultima_actualizacion`
   es la fecha de publicación del identificador, y la atribución la rotula «Publicado en el
   BOCM». Antes de añadir una cita se consulta si el artículo se ha modificado después, y el
   resultado queda en `REGISTRY.md`. Si se modificó, no se cita sin decisión del fundador.
6. **Atribución** (`citation_attribution`, también en cualquier vista o exportación):
   «Fuente: BOCM», la URL del XML, la fecha de consulta, la de publicación y el aviso «Texto
   tal como se publicó en el Boletín Oficial de la Comunidad de Madrid, sin las
   modificaciones posteriores que pueda tener. Únicamente tiene la consideración de oficial
   el texto publicado en el Boletín Oficial de la Comunidad de Madrid.».
7. **Literal y huella** como en el ADR 0060 (§3 y §4). Regla de extracción del XML: texto
   de `<texto>` partido por líneas; el cuerpo va de la línea siguiente al título del
   artículo hasta el siguiente encabezado (Artículo, TÍTULO, Capítulo, Sección,
   Disposición), unido con `\n`, byte a byte (se conservan los tabuladores y los dobles
   espacios del XML).
8. **Formato.** `citation_payload` y la `huella_catalogo` incluyen siempre `fuente`, `rango`
   y `apartado` (nulos en el BOE). El campo de la entidad `boe_id` pasa a `identifier`. El
   catálogo sube a la versión 6.

### A revisar con el fundador (no bloquea)

- La redacción exacta del aviso informativo del BOCM y el rótulo «Publicado en el BOCM».
- Los valores de rango distintos de DECRETO no se han leído aún en un XML real. El buscador
  avanzado del BOCM (leído el 2026-12-12) lista DECRETO, DECRETO LEGISLATIVO, LEY y ORDEN
  como rangos, pero no DECRETO-LEY. Se comprueban con el XML de la primera cita de cada rango.

## Consecuencias

- El catálogo trae, en la versión 6, los arts. 26 y 27 del Decreto 7/2021 para
  `via_pecuaria_oficial`. El bloque «Normativa aplicable» del dossier los incluye con su
  atribución. Su uso en la ficha (calificativo de #760) es de otra historia.
- La comprobación de modificaciones del 2026-12-12 (texto consolidado del portal de
  legislación de la Comunidad y buscador del BOCM) no encontró ninguna; canales en
  `REGISTRY.md`.
- Si el decreto se modifica, el catálogo no se entera: hay que volver a leer el texto. El
  aviso informativo deja claro que el texto es el publicado.
- El BOCM pasa a «Publicar (solo texto de disposiciones de carácter general)» en el resumen
  de `REGISTRY.md` y tiene su sección en `NOTICE`. Todo lo demás del BOCM sigue siendo uso
  interno (ADR 0082, `BOCM_LICENSE`).
- Admitir otra fuente (normativa local, BOP) exige otro ADR con su licencia leída en el
  documento primario.
