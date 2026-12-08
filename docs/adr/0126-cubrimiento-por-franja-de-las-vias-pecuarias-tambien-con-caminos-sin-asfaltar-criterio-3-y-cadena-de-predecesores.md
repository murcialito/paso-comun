# ADR 0126 — Cubrimiento por franja de las vías pecuarias también con caminos sin asfaltar del IGN, criterio @3 y cadena de predecesores

- Estado: aceptada
- Fecha: 2026-12-08
- Historia: #703. Enmienda el ADR 0102 (§1, §4, §5 y §6 y la lista de decisiones de producto). Aplica los ADR 0025, 0044 §3, 0050 y 0097 §5.

## Contexto

El ADR 0102 (#542) dejó que una carretera asfaltada del IGN que recorre la franja por dentro la cubriera. Por decisión del
fundador del 2026-12-02 dejó fuera los caminos de tierra: uno dentro de la franja podía ser un camino estrechado por una
ocupación. Esos casos se contaron aparte (`camino_sin_asfaltar_en_franja`) para decidir más adelante con datos.

En la revisión de un candidato de Colmenar de Oreja (2026-12-08), en una cañada de unos 75 m, el camino de tierra del IGN va
paralelo a 12-16 m del trazado, dentro del polígono, y se ve en todas las ortofotos de 1956 a 2023. La tolerancia del par
(11,18 m) lo deja fuera, y el tramo sale como candidato a corte. La ocupación del ancho, que es lo real en ese sitio, ya la
miden `parcelas_franja` (ADR 0087, 0090) y el estrechamiento (#243, #535), que no leen el informe de discrepancias.

Simulación en local con los 7 municipios del piloto. Candidatos @2 → @3: 28043 38 → 19, 28013 16 → 12, 28052 42 → 44
(se parten trozos; −23 % de metros) y el resto sin cambios. No aparece territorio nuevo. `validacion-v1` sigue sin casos
evaluables.

**Decisión del fundador (2026-12-08, comentario en #703):** para las vías pecuarias se revoca «solo carreteras», sin umbral
de anchura. Las revisiones ya hechas se tratan como en el ADR 0102.

`site/datos/discrepancias/` seguía publicado con @1 (último republicado en #603): los ids @2 nunca se publicaron.

## Decisión

1. **Caminos de tierra en vías pecuarias.** Si el sujeto es `via_pecuaria_oficial` (`STRIP_COVER_UNPAVED_SUBJECTS`), cubren
   por franja todas las contrapartes de `STRIP_COVER_COUNTERPARTS`, asfaltadas o no, con las reglas del ADR 0102 §1-§2 sin
   cambios (sección ≤ 150 m, toque con margen = tolerancia de la contraparte, ≤ 30°, racha ≥ 25 m). Las rachas se forman con
   todas a la vez: un tramo de carretera y uno de camino que se tocan suman. Los demás sujetos polígono (Catastro `VT`) siguen
   con solo carreteras. Las fuentes históricas no cambian.
2. **Sin umbral de anchura.** En una vía estrecha, un camino que va dentro ya está casi siempre a ≤ la tolerancia del par del
   pseudo-eje.
3. **Versión.** `CRITERION` pasa a `discrepancia_trazados@3` y `PREVIOUS_CRITERION` a @2. `compare_trail_versions` calcula
   @3, @2 y @1 con las mismas distancias y secciones. @3 contiene siempre a @2 (`strip_cover` es monótona en las
   contrapartes).
4. **Cambio de criterio.** `cambio_criterio` compara @2 con @3. `camino_sin_asfaltar_en_franja` solo cuenta los sujetos fuera
   de `STRIP_COVER_UNPAVED_SUBJECTS`.
5. **Cadena de predecesores** (precisa el ADR 0102 §5-§6).
   - Cada registro lleva `predecesor`, el id @2 de la misma clave, y `predecesores_anteriores`, los ids de `ANCESTOR_CRITERIA` (hoy @1). Se calculan con las mismas reglas: publicable e id único entre los de su criterio en el municipio.
   - `ids_anteriores` = id del indicio, `predecesor` y `predecesores_anteriores`, sin repetidos.
   - Un id anterior compartido por dos indicios hace fallar el municipio (`PREDECESSOR_SHARED`).
   - Un informe @2, o sin estas claves, no se lee.
6. **Revisiones.** `CUT_METHOD` no sube. Caducan solas las revisiones de los candidatos cuyo tramo cambia, porque la huella no lleva el criterio de discrepancia. En `curated/` no se migra ni se borra nada.

## Consecuencias

- Cambian todos los ids de registro y los públicos. Los enlaces publicados (ids @1) siguen resolviendo por
  `ids_anteriores`, salvo los de los indicios que desaparecen. La PR de #703 da el recuento agregado.
- Regenerar en el orden del ADR 0102: `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` →
  `publicar-discrepancias`; `candidatos-corte` → `medir-candidatos` → `revision-candidatos`.
- La tabla de convergencia (que usa `compare_trail`) también da como presente la red del IGN en una zona-polígono de vía
  pecuaria con un camino de tierra por dentro, de forma coherente con el indicio. Su etiqueta pasa a @3.
- Límites heredados del ADR 0102: las cabeceras de una franja de más de 150 m de borde a borde no tienen sección y solo
  las cubre la distancia; la sección va de borde a borde. Un camino desplazado por una ocupación dentro de la franja deja
  de ser indicio de discrepancia: la ocupación se sigue midiendo con las señales de franja, que no leen este informe.
- Sin dependencias, red, fuentes nuevas, LLM ni coste recurrente.

## Alternativas descartadas

- **Tolerancia que crece con el ancho** (semianchura o 20 m fijos): ya descartada en el ADR 0102. No tiene en cuenta la dirección:
  un cruce transversal taparía unos 140 m de una cañada de 75 m, y además necesita una anchura que no se conoce para todas las vías.
- **Umbral de anchura** (solo vías anchas): otro número sin calibrar que casi no cambia el resultado.
- **Coberturas separadas** (carretera y camino, cada uno con su propia racha de 25 m): una racha mixta continua no cubriría,
  aunque los dos sean contraparte de la misma fuente.
- **Solo el predecesor @2 en `ids_anteriores`**: rompería todos los enlaces publicados, que son @1.
- **Heredar la aprobación de los candidatos que solo se acortan**: una aprobación de un tramo más largo no vale para uno distinto.
