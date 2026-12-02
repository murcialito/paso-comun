# ADR 0088 — Estado jurídico de la vía pecuaria en la ficha publicada de los indicios

- Estado: propuesto
- Fecha: 2026-11-30
- Historias: #399 (hija de #366, épica #4)
- Extiende: ADR 0082 (estado jurídico curado), ADR 0044 y 0057 (publicación de indicios y tabla de convergencia), ADR 0073 (anchura legal)

Numeración: el diseño lo propuso como 0085. #290 se fusionó antes con su 0085 y las PR abiertas #448 y #451 ya
usan 0086 y 0087, así que pasa al 0088, el siguiente al mayor de `main` y de las PR abiertas (lección de #354).

## Contexto

#390 dejó el estado jurídico de las vías pecuarias como dato curado por municipio, con su asociación exacta con
los tramos de la IDEM y textos internos. El fundador decidió en #366 y #399 que se publique en la ficha de los
indicios como anotación, sin efecto en la confianza, y aprobó sus textos (2026-11-29 y 2026-11-30). El informe
interno de discrepancias guarda por indicio el `id` de las piezas de vías pecuarias, que es el de la capa
derivada de #83; esa capa no guardaba el municipio (`CD_MUNI`) del tramo, que la asociación de ADR 0082 §5
necesita. La capa de un municipio contiene piezas de tramos de municipios vecinos. El BOCM no publica condiciones
de reutilización: el ADR 0082 marcó sus disposiciones como de uso interno, «solo datos de cita».

## Decisión

1. **Propiedad `estado_juridico`** en cada indicio publicado que toca alguna pieza de vías pecuarias (sujeto o
   contraparte): lista de elementos `{via, estado, texto, actos: [{tipo, fecha, cita, url}]}`, uno por vía y estado
   distintos, en orden determinista. Sin vía, el indicio no cambia. No cambia `confianza`, `evidencia`, `texto` ni
   `convergencia`.
2. **Piezas desde la capa derivada**, no desde la caché cruda: el `trail_id` del informe es el `id` de su feature.
   La capa gana `municipio_tramo` (el `CD_MUNI`); una capa sin él es «anterior a #399» y hace fallar la publicación
   con la pista de regenerarla. Regenerar no cambia los ids.
3. **Asociación por el municipio del tramo**: cada pieza se asocia con el fichero de su `CD_MUNI` (ADR 0082 §5),
   reutilizando el paso por tramo de `associate_legal_statuses` (`associate_trail_legal_status`); fuera del
   ámbito, `sin_datos`. Los anejos no aportan elemento.
4. **Textos públicos únicos y validados** en `domain/published_legal_status.py`, con marca de validación
   (`TextValidation`) cuya huella falla un test si cambian: «Vía deslindada (resolución de d-mm-aaaa, cita[; …])»,
   «Vía con deslinde de una parte (resolución de …); tramo no localizado en las fuentes consultadas», «Vía con
   deslinde en tramitación», «Vía clasificada; deslinde no localizado en las fuentes consultadas», «acuerdo
   municipal de deslindar (aaaa); sin deslinde aprobado localizado» y «Sin datos de estado jurídico». Un estado
   sin texto aprobado (deslinde sin tramo asignado sin resolución) hace fallar el municipio. `describe_legal_status`
   sigue siendo el texto interno de la CLI.
5. **Nada se degrada a «sin datos»**: un fichero curado no válido, un conflicto de tramo, un `DS_TIPO` desconocido o
   una capa ausente, antigua o que no casa con el informe hacen fallar el municipio entero (todo o nada). Que falte
   el dato (sin fichero, sin pareja exacta) sí es `sin_datos`. El `DS_TIPO` desconocido solo hace fallar en un tramo
   del ámbito: fuera de él no hay dato curado posible y la pieza sale `sin_datos`, de modo que un tipo que la tabla
   cerrada deja fuera a propósito no bloquea la publicación (`Colada-Abrevadero`, de 28132, lo era hasta #477; hoy es `via`, enmienda del ADR 0029).
   Una resolución con precisión de mes se publica «resolución de mm-aaaa, …», y la última barrera acepta esa forma.
6. **Solo datos de cita**: de cada disposición se publican tipo de acto, fecha, cita (identificador, o fecha y
   página del BOPM) y URL canónica; nunca su texto ni `tramo_descrito`. Sus procedencias, con la licencia literal de
   cada boletín, van al bloque `estado_juridico` del `.procedencia.json` con la marca de validación y un aviso de
   uso; no pasan por `PublishableLayer`, porque no se redistribuye el documento. La procedencia de cada indicio
   sigue siendo la de su trazado A.
7. **Lectura perezosa**: un municipio sin indicios sobre vías no lee la capa de piezas ni el dato curado y su
   publicación es idéntica byte a byte.
8. El kit de campo y QField admiten la propiedad y no la exportan.

## Consecuencias

- La ficha distingue un trazado apoyado en un deslinde aprobado de uno solo cartográfico, sin tocar la confianza.
- Antes de publicar con #399 hay que regenerar en local `vias-pecuarias-municipios --sin-red` y `discrepancias`.
- `publicar-discrepancias` gana `--curated-vias`; lee el dato curado de los municipios vecinos del ámbito cuando un
  indicio toca sus tramos, así que un fichero ajeno no válido bloquea la publicación del municipio.
- Los indicios sobre vías sin dato curado muestran «Sin datos de estado jurídico»: más texto en la ficha, pero
  explícito.
- Un texto nuevo (p. ej. para un deslinde sin tramo sin resolución, u ocupaciones autorizadas) exige el visto bueno
  del fundador y renovar la marca.
- Los términos de titularidad (`OWNERSHIP_TERMS`) pasan a un módulo hoja del dominio (`ownership_terms.py`);
  `dossier_checks` los reexporta. Importarlos desde `dossier_checks` formaba un ciclo con `published_discrepancy`.
- El visor pinta el bloque en una historia aparte; los tramos a verificar (`publicar-candidatos`) no lo llevan aún.
