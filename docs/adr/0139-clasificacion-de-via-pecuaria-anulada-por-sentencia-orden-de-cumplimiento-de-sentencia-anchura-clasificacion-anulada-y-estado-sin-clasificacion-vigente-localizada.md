# ADR 0139 — Clasificación de vía pecuaria anulada por sentencia: orden de cumplimiento de sentencia, anchura `clasificacion_anulada` y estado `sin_clasificacion_vigente_localizada`

- Estado: aceptado (publicación pendiente: ver «Pendiente»)
- Fecha: 2026-12-12 (diseño e implementación)
- Historia: #794
- Enmienda: ADR 0073 (anchura legal), ADR 0082 (estado jurídico), ADR 0085 (anchura en la ficha de inventario), ADR 0093 (anchura en `vias.json`) y ADR 0103/0088 (estado jurídico publicado)

## Contexto

En Villarejo de Salvanés, la orden de 20-05-1974 (BOE-A-1974-44786) amplió la clasificación de 1969 con dos vías. La orden de
15-09-1978 (BOE-A-1978-27728) cumple una sentencia firme del Tribunal Supremo que anula la de 1974 solo en lo referente a una de
ellas. Esa vía no figura en la orden de 1969, así que no le queda clasificación vigente localizada ni anchura legal; la
anchura curada (variable, mínimo 6 m) salía de la parte anulada. Es el primer dato curado que una disposición posterior revoca,
y los formatos de ADR 0073 y 0082 no tenían cómo decirlo. No se ha localizado una reclasificación posterior (BOE consultado;
BOPM, BOCM anterior a 2009 y Fondo Documental no consultados): «no localizada» no es «no existe».

Al implementar se comprobó que esa vía **no tiene tramo en la IDEM** de 28180 (caché del 2026-12-01) ni figura en la hoja del
inventario de la Comunidad (mayo de 2026): en `anchuras-legales` y `estado-juridico-vias` sale huérfana, antes y después de
este ADR, y nunca ha estado en `site/datos/vias.json` ni en una ficha. La cifra anulada no llegó a publicarse.

## Decisión

1. **Tipo de orden cerrado nuevo `cumplimiento_de_sentencia`** en `anchuras.json`, con campo obligatorio `anula` (id de la
   orden del catálogo que anula, de fecha anterior) y `frase_deslinde: false`. No clasifica: nunca es la `orden` de una vía.
   Una anulación parcial se expresa en las anchuras que la citan, no en la orden. Toda orden de este tipo la cita alguna
   anchura en `anulada_por`.
2. **Estado de anchura cerrado nuevo `clasificacion_anulada`**, sin cifra, con `anulada_por` (la orden de cumplimiento de
   sentencia, cuyo `anula` es la `orden` de la vía). La vía conserva su `orden` original: la procedencia de por qué no hay
   cifra son las dos órdenes. O todos los tramos de una vía están anulados o ninguno. No se guarda la cifra anulada.
3. **La asociación con la IDEM no cambia**: una unidad anulada que case sale `casada` con su estado y el texto interno
   «clasificación anulada por sentencia (orden …); la orden … que la clasificaba no rige para esta vía; sin anchura vigente».
   No se quita la vía del fichero (alternativa descartada: pasaría a «sin dato» como si no se hubiera investigado).
4. **Acto cerrado nuevo `clasificacion_anulada_sentencia`** en `estado_juridico.json`: cita, sin `fecha`, la orden de
   `anchuras.json`, toma de ella fecha y URL (como `clasificacion`) y exige en la misma vía una clasificación de la orden
   anulada que alcance todos sus tramos. Una `clasificacion` ya no puede citar una orden de cumplimiento de sentencia.
5. **Estado jurídico cerrado nuevo `sin_clasificacion_vigente_localizada`**, con prioridad entre
   `clasificada_sin_deslinde_localizado` y `antecedente_sin_deslinde_aprobado`. Una clasificación anulada no cuenta como
   clasificación; un deslinde aprobado posterior sigue mandando.
6. **Ficha de inventario**: una vía anulada no aporta anchura de orden y no cae al máximo del art. 4 de la Ley 3/1995 (la
   entrada sale sin valores).
7. **Publicación cerrada mientras no haya texto aprobado**: una anchura `clasificacion_anulada` o un estado
   `sin_clasificacion_vigente_localizada` que llegue a `vias.json` o a una ficha de indicio hace fallar la publicación con un
   motivo fijo; nunca sale la cifra anulada ni otro resultado. Las huellas aprobadas en #469 y #399 no cambian.

## Pendiente

El diseño preveía publicar la vía con textos nuevos (`clasificacion_anulada` en `vias.json`, texto de estado jurídico) con
marca propia del fundador. Como la vía no tiene tramo en la IDEM, no hay nada que publicar; la decisión de si se publica de
otra forma (p. ej. una lista de vías curadas sin tramo) o se deja así queda en #794 para el fundador.

## Consecuencias

- La anchura legal anulada no entra en ninguna medida (franjas y señales usan la anchura de la IDEM); solo cambian textos y
  citas internas.
- Si aparece una reclasificación, se cura como vía de la orden nueva: el nombre repetido en dos órdenes da `ambigua` (todas las
  candidatas, sin elegir) hasta que una historia decida la precedencia entre una clasificación vigente y otra anulada.
- Una orden que anule una clasificación entera se expresa igual, marcando todas sus vías.
- `ClassificationOrder` pasa a representar cualquier orden del BOE del catálogo; no se renombra para no tocar a sus usuarios.
- Nunca se transcriben las partes del pleito ni el texto de la sentencia: solo datos de cita.
