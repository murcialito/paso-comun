# ADR 0128 — Retirada de trozos de indicio en zona edificada, urbana o urbanizable: decisión por trozo, recorte de tramos por km y colección vacía

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-09
- Historia: #416 (madre #328). Parte de #414 (ADR 0084), #415 (ADR 0096), #458/#729 (ADR 0091) y #459 (ADR 0097). Precisa el ADR 0097 §1, §3 y §5 y el ADR 0057 (convergencia). Consumidor: #730.

## Contexto
Un indicio que cruza una urbanización dibuja una línea sobre casas con número de portal, y eso señala viviendas (riesgo de `docs/vision.md`). El fundador decidió el 2026-11-29 (#328) que los trozos en zona edificada, parcelación catalogada, suelo urbano o urbanizable sectorizado dejan de publicarse como indicio ordinario, y el 2026-12-02 (#416) que el urbanizable «sin precisar» se retira y el «no sectorizado» no. Las señales ya existen por trozo (`zona-edificada`, `planeamiento-trozos`). Lo publicado es por tramo sobre el eje de la IDEM (ADR 0097) o, sin eje, la zona entera.

## Decisión
1. **Por trozo.** Un trozo (`indicio_pieces`) se retira si `zona_edificada = si` o si su categoría predominante es `parcelacion_catalogada`, `suelo_urbano`, `suelo_urbanizable_sectorizado` o `suelo_urbanizable_sin_precisar`. `sin_datos` en una señal no retira por esa señal: se cuenta y se avisa. El motivo es el primero en el orden parcelación catalogada → zona edificada → suelo urbano → suelo urbanizable (`domain/piece_withdrawal.py`, método `retirada_trozos@1`).
2. **Tramos con eje.** R = unión de los intervalos de km de los trozos retirados (#729), fundida a 25 m. Un tramo que no toca R (intervalos cerrados) sale intacto. Uno que lo toca se parte en (K ∩ tramo) − R, donde K es lo mismo con los trozos que quedan. Se descartan las partes de menos de 25 m que tocan R (residuo) y las de longitud nula a 0,01 m. Cada parte recalcula km, longitud, `muy_corto`, su id interno `ti-` y su id público (`tramo_publico@1`); su línea es el trozo de la línea del tramo original (`line_between`), y su `ids_anteriores` añade el id público del tramo original. Un trozo retirado sin intervalos (fuera del eje) no resta nada.
3. **Sin eje.** Con algún trozo retirado, la geometría es la MultiLineString de los trozos que quedan (el pseudo-eje si era franja). Sin ninguno, la zona como hasta ahora.
4. **Indicio o municipio entero.** Un indicio sin trozos que queden, o con eje y sin ningún tramo que quede, no sale. Se quita después de asignar los ids públicos, así que los sufijos `-N` de los demás no cambian. Un municipio sin features que queden publica una colección vacía con su `.procedencia.json`, que sustituye a la anterior; la colección vacía no tiene entrada en `indice.json` (no tiene extensión) y los lectores del índice la saltan.
5. **Lo demás sobre lo publicado.** La tabla de convergencia de un indicio recortado mide los trozos que quedan (`ConvergenceStretch.selection`): filas de capa e históricas sobre ellos, y de ortofoto solo las ventanas que los tocan (la coherencia con el manifiesto sigue siendo con el indicio entero, que no cambia). Las imágenes por tramo, la cita del callejero (ADR 0117) y el contexto de planeamiento (ADR 0124) se calculan sobre las líneas publicadas. Un indicio retirado entero no pasa por la tabla, las imágenes, el estado jurídico, el callejero ni el planeamiento. Un indicio sin trozos retirados sale byte a byte igual.
6. **Coherencia.** `publicar-discrepancias` lee los dos ficheros de señal y exige, para cada indicio publicado, el método vigente, el mismo municipio y criterio, todos sus trozos en orden con la misma longitud (0,01 m) y, en el de planeamiento, el sha256 de la capa derivada de hoy (ADR 0084 §8, ADR 0096 §1). Las entradas sobrantes se ignoran. Si no, falla todo o nada con un motivo fijo que manda a regenerar. Orden de los fallos: #94 → interno → tramos → zona edificada → planeamiento por trozo → tabla → imágenes → estado jurídico → callejero → planeamiento.
7. **Procedencia.** Bloque `retirada` en el `.procedencia.json` (lista cerrada): método `retirada_trozos@1`, política, umbrales (25 m, 100 m, residuo 25 m, fusión 25 m) con «valores iniciales no validados», métodos de las señales y de los tramos, procedencia de la capa de planeamiento con sha256, origen, licencia y fechas mínima y máxima de las construcciones (sin URLs de teselas) y recuentos por motivo. Nada de Catastro ni de la zona de planeamiento como geometría; ningún id.
8. **Interno intacto.** Ningún fichero interno cambia; el indicio completo sigue en el informe interno para #319.

## Consecuencias
- El piloto deja de dibujar indicios sobre casas por las dos señales. El texto de qué comprobar en lo retirado lo publica #730, en la ficha de la vía (la lista vía → motivos ya se calcula en `WithdrawalNotes.by_route`, sin publicarse).
- `publicar-discrepancias` gana dos entradas obligatorias (`--zona-edificada`, `--planeamiento-trozos`). `zona-edificada` necesita la caché de Catastro: la tubería completa solo corre en local.
- Los tramos recortados cambian de id. Los enlaces antiguos siguen abriendo su primera parte, y las decisiones del backoffice sobre ellos dejan de casar por huella.
- Sesgo hacia retirar de más: un trozo `si` se retira entero y R funde huecos de 25 m. Límite: la regla por predominante deja publicados los metros urbanos de un trozo mayoritariamente rural; CA9 de #416 los mide en Aranjuez para que el fundador decida.
- Sin red, sin LLM, sin coste recurrente y sin dependencias nuevas.

## Alternativas descartadas
- Recortar lo publicado midiendo cada tramo contra los polígonos del planeamiento y un buffer de construcciones: más preciso en el borde, pero `publicar-discrepancias` tendría que leer Catastro y la decisión dejaría de ser la del trozo (CA1).
- Recalcular los tramos en `tramos-indicio` solo con los trozos que quedan: mete la política de publicación en un fichero interno (CA7) y lo acopla a las señales.
- Retirar el tramo entero si toca un trozo retirado: en Aranjuez se perderían km rurales del mismo tramo.
- Publicar los km retirados con su texto: volvería a situar el trozo sobre las casas (#730 lo da por vía, sin km).
- Medir la tabla de un indicio recortado sobre las líneas de los tramos (eje de la IDEM) en vez de sobre sus trozos: cambiaría lo que mide la tabla (la zona del indicio, ADR 0057) solo por haber retirado algo.

## Actualización (#706)
Enmendado por el ADR 0130: cruces con suelo de infraestructuras del planeamiento (intervalos por trozo en `planeamiento_trozo@2` y recorte propio en `retirada_trozos@2`).

## Enmienda 2026-12-21 (historia #844): ver ADR 0150
