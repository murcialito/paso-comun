# ADR 0151 — La carretera asfaltada del IGN cubre la franja de una vía pecuaria frente a Catastro (cobertura de un tercero, dentro del criterio @4)

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-22
- Historia: #845. Enmienda el ADR 0102 (§1: la cobertura por franja ya no es solo de la contraparte del par) y el ADR 0147 (§3: el `@4` incluye esta cobertura). Enmienda el ADR 0148 con un motivo más de `sin_traslado`. Aplica los ADR 0025, 0050, 0044 §3, 0126 y 0146.

## Contexto

Revisando indicios en el backoffice (2026-12-21), el fundador encontró tramos `SOLAPE` de vía pecuaria frente a Catastro que una carretera asfaltada recorre por dentro. Uno era de unos 400 m. Otro, de unos 60 m, estaba en una vía de unos 19 m de ancho, con la carretera en diagonal, de 12 m a 1 m del eje. Frente al IGN no salen, porque las asfaltadas cubren la franja desde el ADR 0102. Pero cada par se evalúa por separado y, en el par con Catastro, la carretera no cuenta. Medido sobre lo publicado, la red asfaltada cubre al menos el 90 % de 10 de los 99 tramos con contraparte Catastro de cinco municipios del piloto (unos 990 m).

## Decisión

1. **Cobertura de un tercero.** En los pares de `THIRD_PARTY_COVER_PAIRS` (hoy solo vía pecuaria → Catastro `VT`), las carreteras asfaltadas del IGN (`paved_road`, ADR 0050) cubren la franja con la misma regla `strip_cover` del ADR 0102. Los caminos sin asfaltar del IGN no cubren. Los sujetos línea y las fuentes históricas no cambian.
2. **Margen**: el de la fuente que cubre, `strip_border_margin_m("ign_red_transporte")` = 5 m desde el borde. En una franja de 19 m equivale a 14,5 m desde el eje. Ángulo, racha y sección, los del ADR 0102. Son valores razonados, no calibrados.
3. **Qué cambia y qué no.** La cobertura entra solo en el criterio actual. Las distancias, la tolerancia, el radio y los trazados implicados son los del par. `fraccion_solapada` cuenta solo lo que cubre Catastro. La carretera nunca convierte una ausencia o un desplazamiento en `SOLAPE`: solo los quita si cubre todo. `compare_trail` (y con él la columna «¿aparece?» de la convergencia) no recibe cobertura.
4. **Rastro.** Cada indicio al que la carretera le quita metros lleva `margen_borde_red_ign_m`, `longitud_cubierta_por_red_ign_m` y los tramos del IGN que cubren (`trazados_cobertura`, con su procedencia; fuera de `trazados`, que tras el primero son todos del lado B). El `record_id` añade `cobertura_ids` solo si hay cobertura. El bloque `cambio_criterio` del informe interno cuenta los sujetos y metros cubiertos (`cubierto_por_red_ign`, por el tipo que tendrían sin la carretera) y lista sus ids públicos anteriores (`ids_anteriores_cubiertos_por_red_ign`). Los campos nuevos solo se escriben si no están vacíos. Nada de esto se publica.
5. **Versión: dentro de `@4`, no `@5`.** El diseño de la historia pedía `@5` para no cambiar la PR de #846, que estaba en desarrollo. Al desarrollar esta historia, #846 ya estaba fusionada y ni `discrepancia_trazados@4` ni `prioridad_red@2` se habían publicado: todo entra en la misma regeneración única de los ADR 0147 a 0150. Se pliega en `@4`:
   - `CRITERION` sigue en `@4`, `PREVIOUS_CRITERION` en `@3` y `ANCESTOR_CRITERIA` en `(@2, @1)`. La cadena de predecesores no crece.
   - El `predecesor` es el id `@3` publicado, así que los enlaces y el traslado del ADR 0148 se conservan sin cambios.
   - El bloque `cambio_criterio` compara `@3` con `@4`, así que mezcla el efecto del pseudo-eje (ADR 0147) con el de la carretera. El efecto de la carretera sola lo da `cubierto_por_red_ign`, que se mide sobre el `@4` sin la carretera.
   - Los lectores siguen rechazando `@3` y anteriores con el mensaje de #846. Ninguna fixture cambia de versión.
6. **Revisiones.** Lo que cambia de id se traslada con el ADR 0148. Lo que desaparece o pierde el tramo por la carretera queda huérfano con el motivo `cubierto_por_red_ign`, listado para el fundador. `trasladar-revisiones` lee el informe interno nuevo (`--discrepancias`) y falla el municipio con un mensaje fijo si no lo hay. Un tramo de menos de 10 m (`tramo_no_significativo`, #843, ADR 0149) gana sobre `cubierto_por_red_ign`.

## Medida (CA7, 2026-12-22, datos locales del piloto)

`discrepancias --ambito` con el código de `main` (sin la carretera) y con el de esta historia, sobre las mismas capas derivadas, sin identificadores. Tiempo igual (unos 67 min de CPU los dos).

| Municipio | Indicios VP→Catastro (antes → después) | Indicios con metros cubiertos por la red IGN | Metros no coincidentes (antes → después) | Tramos publicados que salen de la zona |
| --- | --- | --- | --- | --- |
| Aranjuez | 11 → 11 | 6 | 15.572 → 7.985 | 4 (867 m) |
| Chinchón | 11 → 10 | 5 | 14.187 → 13.044 | 1 (50 m) |
| Colmenar de Oreja | 10 → 10 | 5 | 12.698 → 11.871 | 2 (149 m) |
| Villarejo de Salvanés | 2 → 2 | 2 | 1.481 → 51 | 0 |
| Villaconejos | 2 → 2 | 0 | 1.340 → 1.340 | 0 |
| Belmonte de Tajo, Valdelaguna | 0 | 0 | 0 | 0 |

Los metros no coincidentes son de pseudo-eje (las dos orillas). Los dos casos del fundador en Aranjuez (el tramo de unos 400 m y el diagonal de unos 60 m) salen de la zona. Un indicio desaparece entero; los demás pierden la parte cubierta. Las revisiones sin trasladar se cuentan en la pasada conjunta (hacen falta `tramos-indicio` y `publicar-discrepancias` regenerados).

## Consecuencias

- Se regenera en la pasada conjunta de los ADR 0147 a 0150. Esta decisión no añade otra pasada ni otra versión.
- Un informe `@4` escrito en local con el código de #846 antes de esta historia se lee como vigente, sin la carretera. No se ha publicado ninguno; la pasada conjunta los regenera.
- Las cabeceras de una franja (media anchura cada una) no las cubre nunca la carretera, porque su sección va a lo largo de la franja, paralela a ella. En una ausencia frente a Catastro de una vía de más de unos 11 m de ancho, la carretera de punta a punta no basta para quitar el indicio. Lo mismo pasaba con la franja frente al IGN; allí lo cubre la distancia al pseudo-eje.
- Una carretera que va por dentro de la franja oculta lo que pase a sus lados. Lo siguen midiendo `parcelas_franja` y `estrechamiento`, que no leen el informe.
- Sin fuente nueva, red, dependencias, LLM, coste recurrente ni texto público nuevo.

## Alternativas descartadas

- **Rebajar la confianza en lugar de cubrir**: deja indicios que nadie puede comprobar sobre el terreno.
- **Meter la carretera como contraparte del par** (en `counterpart_trails` o en las distancias): rompe el formato del informe y la columna «¿aparece en Catastro?», y la tolerancia del par no es la de la carretera.
- **Un margen medido desde el eje** (de 5 a 10 m): no cubre el caso diagonal del fundador.
- **Subir a `@5`** (diseño original): una versión y un eslabón más de predecesores para un criterio que nunca se publicaría solo.
- **Contar también los caminos sin asfaltar del IGN**: el ADR 0126 los admite solo en el par con el propio IGN.
