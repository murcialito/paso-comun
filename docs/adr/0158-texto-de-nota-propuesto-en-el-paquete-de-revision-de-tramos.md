# ADR 0158: Texto de nota propuesto en el paquete de revisión de tramos a verificar

- Estado: aceptado
- Fecha: 2026-12-22
- Historia: #840
- Relacionados: ADR 0078, 0080, 0086, 0089, 0134 §4 y §7, 0156

## Contexto

El fundador pide que la caja de nota de la ficha de un tramo a verificar traiga un texto
precalculado para aprobar o rechazar. Los motivos rápidos de #848 son frases fijas que no leen la
evidencia. Los botones Aprobar, Rechazar y Dudoso envían al pulsarse, así que el texto no puede
cambiar al elegir decisión sin un segundo clic. CLAUDE.md prohíbe llamar a un LLM en una consulta
y la nota vive solo en R2 (ADR 0078 §5, 0089).

## Decisión

1. El texto se calcula al generar el paquete (`paquete-evidencia`) con la función pura
   `propose_notes` de `domain/review_note_proposal.py`: plantillas fijas con huecos numéricos,
   sin LLM, sin fechas ni azar. Mismo candidato y evidencia → mismo texto byte a byte.
2. El paquete `paquete@2` gana la clave opcional de primer nivel
   `nota_propuesta = {metodo: "nota_propuesta@1", aprobado, rechazado, dudoso}`, fuera de la
   huella del candidato y dentro de la lista blanca `PACKAGE_KEYS`. No hay esquema nuevo; los
   paquetes antiguos sin la clave siguen valiendo. En el front, `validarPaquete` admite las claves
   de `CLAVES_OPCIONALES_PAQUETE` sin validarlas y `notaPropuesta` descarta en silencio un bloque
   mal formado (la ficha sale sin los botones).
3. Rechazo: reglas en orden de prioridad (la primera que aplica fija el texto):
   `va_por_carretera` (>= 50 % del tramo a <= 10 m de la capa `camino_asfaltado` del IGN del
   paquete, medido en EPSG:25830 con `overlap_fraction`), `cruce_o_glorieta` (conexión con la red
   del IGN y tramo <= 60 m) y `artefacto_geometria` (tramo < 40 m). Cada texto empieza por la
   etiqueta del motivo rápido de #848. Sin regla, un texto genérico que no afirma hechos.
   Aprobación: condiciones y fracción de apoyo de cada señal, con vocabulario de indicio a
   verificar. Dudoso: texto genérico.
4. La ficha ofrece dos botones, «Texto propuesto: aprobar» y «Texto propuesto: rechazar», que
   rellenan la caja con la regla de `notaConMotivo` (#848); no envían. Confirmar sigue siendo
   Aprobar o Rechazar. Se descarta que el texto siga al botón de decisión (doble clic): un descuido
   registraría una decisión con la nota de la contraria.
5. El texto depende solo del paquete: igual para todas las revisoras, sin consultar decisiones
   (ADR 0089). El Worker no cambia ni distingue una nota propuesta de una escrita.
6. Alcance: solo candidatos. Indicios y franjas reutilizarían el módulo en historias propias.

### Umbrales y redondeo (confirmados por el fundador el 2026-12-22)

Son cifras de redacción interna: eligen qué frase se propone, no deciden ni descartan nada ni se
publican. `PAVED_TOLERANCE_M = 10`, `PAVED_MIN_FRACTION = 0,5`, `CROSSING_MAX_M = 60` (inclusive),
`SHORT_STRETCH_M = 40` (estricto). Las cifras del texto se redondean a metros y porcentajes enteros
con `round` de Python (mitad al par).

Las reglas comparan la longitud medida, sin redondear, y el texto muestra los metros redondeados al
entero. Así, un tramo de 39,9 m cae en la regla de menos de 40 m aunque el texto diga «tramo de
solo 40 m».

El fundador confirmó estos umbrales y este redondeo el 2026-12-22.

## Consecuencias

- Sin coste recurrente ni fuente nueva. El texto no sale nunca a `curated/` ni a `site/`.
- Para que aparezca hay que regenerar y volver a subir los paquetes, después de que el front que
  admite la clave opcional esté desplegado; al revés, la ficha daría error.
- Cambiar la redacción o un umbral cambia la huella de plantillas
  (`note_proposal_text_fingerprint`) y exige tocar su test fijado.
- Las frases de condición, los rótulos de señal y las etiquetas de los motivos rápidos están
  copiados del front (`FRASES_CONDICION`, `ROTULOS_SENAL`, `TEXTOS_NAVEGACION.motivos_rapidos`);
  los tests de aceptación los cruzan.
