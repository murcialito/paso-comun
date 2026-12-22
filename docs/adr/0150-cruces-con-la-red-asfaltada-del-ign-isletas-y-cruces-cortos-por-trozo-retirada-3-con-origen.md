# ADR 0150 — Cruces con la red asfaltada del IGN: isletas cerradas y cruces cortos por trozo, retirada `@3` con origen y solo tramos enteros con eje

- Estado: propuesta (la acepta el fundador al aprobar la PR de la hija A)
- Fecha: 2026-12-21
- Historia: #844 (hijas A, B y C). Enmienda el ADR 0130 (§3 y §4: un segundo origen de cruces), el ADR 0131 (formato `cruces_infraestructura@2`), el ADR 0128 (§2: recorte), el ADR 0146 (§1: un miembro más de la entrada de publicación) y el ADR 0148 (un motivo más de `sin_traslado`). Aplica los ADR 0050, 0084 §7, 0096, 0097, 0132 y 0149.

## Contexto
Revisando indicios en el backoffice (2026-12-21), el fundador encontró tres tramos de indicio que caen enteros dentro de la isleta de una glorieta: el eje de la vía la atraviesa, las carreteras la rodean y esos metros salen como «no coinciden». Los radios eran de unos 24, 27 y 46 m, y uno de los tramos no tiene eje. El planeamiento (ADR 0130) no cubre ninguno: en un municipio la clase de infraestructuras no existe, y en otro la zona empieza más allá de la glorieta.

La colección `roadlink` del IGN (CC BY 4.0, ya en `REGISTRY.md` y en `data/derived/camino_asfaltado/`, ADR 0050) no trae matrícula, nombre ni un código de glorieta confirmado. La glorieta tiene que reconocerse por su forma. Medido en local (2026-12-21) con las caras cerradas de la red asfaltada:
- Los tres casos salen con un radio equivalente máximo de 60 m y una compacidad mínima de 0,6. Con 150 m salen los mismos.
- Los tramos ficticios (`fictitious`) del IGN no son conectores cortos: en un municipio son 2.190 de 2.628 tramos asfaltados, con una mediana de 70 m. Cierran la mitad del anillo de uno de los tres casos. Sin ellos, ese caso no sale.
- Los cruces cortos (trozo de 40 m o menos, todo él a 10 m o menos de la red) son muy pocos, y casi todos miden menos de 10 m, así que ya los quita el ADR 0149.

## Decisión
1. **Señal por trozo, `red_ign_trozo@1`** (comando `red-ign-trozos`, fichero interno `data/derived/red_ign_trozos/interno/<ine>.json`, mismo patrón que el ADR 0096). Para cada trozo de cada indicio publicable:
   - `glorieta`: intervalos a lo largo del trozo dentro de una **isleta**. Una isleta es una cara cerrada de la red asfaltada del IGN, con los tramos ficticios incluidos, con radio equivalente `√(A/π) ≤ 60 m` y compacidad `4πA/P² ≥ 0,6`.
   - `cruce_corto`: verdadero si el trozo mide 40 m o menos, todos sus puntos (cada 1 m) están a 10 m o menos de un tramo asfaltado y su cuerda forma 45° o más con el tramo más cercano a su punto medio.
   - Sin capa asfaltada, todos los trozos salen `sin_datos` con motivo. Todos los umbrales son valores iniciales no validados.
   - El fichero lleva el sha256 y la procedencia de la capa. La detección de caras cerradas es del adapter (shapely); el filtro, los cruces cortos y los intervalos son del dominio y de los ports existentes.
2. **Retirada `retirada_trozos@3`.** En los trozos que se publican, los intervalos `glorieta` de `ROAD_ISLAND_MIN_RUN_M = 5 m` o más (las rachas pueden cruzar el arranque del anillo) y el trozo entero si es `cruce_corto` son cruces con origen `red_ign`. Lo que ya cubre el planeamiento o la retirada de #416 no se cuenta otra vez: la unión de intervalos conserva el origen `planeamiento` donde se solapan.
   - **Con eje**: un cruce `red_ign` solo se aplica a un tramo si lo deja sin ninguna parte publicable (lo que queda son residuos de menos de 25 m que tocan lo retirado). Si no, el tramo no se toca y el cruce cuenta como `parcial`. Así ningún tramo largo se parte ni cambia de km o de id por cruzar una carretera.
   - **Sin eje**: el trozo se parte con `line_between`, como en el ADR 0130. Partirlo no cambia ningún id.
3. **Fichero `cruces_infraestructura@2`.** Cada cruce lleva `origen` (`planeamiento` | `red_ign`) y los `ids_anteriores` públicos del indicio. Lleva también el recuento de cruces `red_ign` parciales. Sigue siendo solo interno (ADR 0131).
4. **Público.** El `.procedencia.json` gana, en el bloque `retirada`, la regla, los umbrales, la fuente IGN y los recuentos y metros por origen, sin ids ni geometría. La política y los textos del visor no cambian. La señal pública por vía del ADR 0132 (`infrastructure_routes`, «suelo reservado a infraestructuras») sigue contando **solo** el origen `planeamiento`: no se usa para carreteras del IGN.
5. **Backoffice.** `cruces_backoffice@2` lleva `origen`. La ficha y la página de cruces muestran los de la red del IGN con el rótulo «Cruce con infraestructura (red del IGN)», sin nombre ni matrícula, y con textos propios bajo su propia marca de validación. Sin la marca, no se pintan y lo de planeamiento sale como hoy.
6. **Revisiones.** Los tramos sin cruce `red_ign` aplicado conservan su id, sus km y su huella. Las revisiones de un tramo retirado entero quedan huérfanas con el motivo `retirado_por_cruce` en `trasladar-revisiones` (enmienda del ADR 0148), listadas para el fundador. Las de un indicio sin eje partido se trasladan en la pasada conjunta (solape 1, ADR 0148).
7. **Entrada de publicación.** `red_ign_trozos/interno/<ine>.json` pasa a ser miembro obligatorio (ADR 0146 §1). Una entrada sin él no se republica.

## Consecuencias
- Hay que ejecutar `red-ign-trozos` antes de `publicar-discrepancias` en todos los municipios. Se hace en la pasada conjunta con los ADR 0147, 0148 y 0149 y con #845.
- Cambia el `.procedencia.json` de todos los municipios (método y claves nuevas): la guarda del ADR 0146 lo detecta y exige la PR local.
- Límite: un tramo con eje que pasa por una glorieta y sigue más allá conserva los metros de la isleta (sesgo hacia publicar).
- Límite: las caras urbanas pequeñas también son isletas. Lo urbano ya lo retira #416, y fuera de él solo cuenta lo que cae dentro de la cara.
- Los candidatos de corte no cambian. Ningún caso de glorieta conocido es un candidato; si aparece uno, será otra historia.
- Sin fuente nueva, red, LLM, coste recurrente ni dependencias nuevas (shapely ya está en los adapters, ADR 0032).

## Alternativas descartadas
- **Usar el código INSPIRE `roundabout` o la clase funcional**: el IGN no lo usa en ninguna muestra y no hay matrícula. Guardar `clase_funcional` y `tipo_via` en `camino_asfaltado` no aporta a esta regla.
- **Excluir los tramos ficticios**: deja abierto el anillo de uno de los tres casos.
- **Recortar también los tramos con eje a medias**: parte los tramos largos en cada carretera. Los km y los ids cambian, y las dos mitades quedan por debajo del solape del ADR 0148, así que la revisión se pierde.
- **Recortar cada cruce transversal en mitad de un trozo**: lo mismo, y una vía que cruza una carretera sin paso es precisamente un caso a revisar.
- **Calcularlo dentro de `publicar-discrepancias`**: rompe el patrón de señal por trozo (ADR 0084 §7). Hace la publicación más pesada y deja la detección sin fichero que la rastree.
- **Retirar los tramos paralelos a una carretera**: es #845 (cobertura en el criterio de discrepancia), no un cruce.
