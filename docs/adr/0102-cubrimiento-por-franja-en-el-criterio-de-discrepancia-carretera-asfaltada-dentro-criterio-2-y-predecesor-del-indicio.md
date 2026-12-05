# ADR 0102 — Cubrimiento por franja en el criterio de discrepancia: una carretera asfaltada que recorre la franja por dentro la cubre, criterio @2 y predecesor del indicio

- Estado: aceptada
- Fecha: 2026-12-02
- Historia: #542. Enmienda el ADR 0025 (§4 y §7) y precisa el ADR 0097 (§5). Aplica los ADR 0030, 0044 §3 y 0050.

Numeración: el diseño decía «el siguiente libre». `main` llega a 0099 y las PR abiertas #550/#553 usan el 0100 y
#554 el 0101, así que es el 0102 (lección de #354 y #480).

## Contexto

El criterio de discrepancia (ADR 0025) reduce una franja sujeto (vía pecuaria, parcela de Catastro `VT`) a un pseudo-eje
y busca la contraparte a ≤ la tolerancia del par de ese eje. Donde la franja se ensancha o el camino va pegado a un borde,
el camino existe dentro de la vía y el indicio sale igual. En Aranjuez, un `SOLAPE` de 8,5 km de la Vereda del Vadillo de
los Pastores tiene 3.016 m de este tipo, entre ellos el cruce del Tajo (la carretera va dentro del ensanche, a 20-80 m del
pseudo-eje) y un trozo de 750 m con el camino de tierra en el borde. En el sentido contrario (camino → vía) la franja ya
cuenta entera, porque la distancia a un polígono es 0 dentro.

**Decisión del fundador (2026-12-02, comentario en #542), posterior al diseño: solo carreteras.** Un tramo de vía deja de
salir como indicio solo si lo recorre por dentro de la franja una **carretera asfaltada** de la red del IGN (#183, ADR
0050). Un camino de tierra dentro de la franja pero separado del eje (el caso del sur de Aranjuez) **sigue saliendo**:
puede ser justo un camino que se ha estrechado porque la vía está ocupada, y esa pista no se pierde. Esos casos se
cuentan aparte para decidir más adelante, con datos, si merecen otro tratamiento.

## Decisión

1. **Cubrimiento por franja.** Con sujeto polígono y fuente B en `STRIP_COVER_COUNTERPARTS` (`{"ign_red_transporte"}`),
   una muestra del pseudo-eje también está cubierta si una **carretera asfaltada** (`ComparableTrail.paved_road`, que la
   detección y la tabla de convergencia toman de `Trail.counterpart_only`, ADR 0050) recorre la franja por dentro a su
   altura. Sección de la muestra: desde el punto medio de su pieza en el borde, por la normal interior, hasta el primer
   borde del sujeto (≤ 150 m; si no, sin sección). Toque: un segmento de la contraparte corta la sección alargada el
   margen por los dos lados. Toque alineado: además forma ≤ 30° con el borde. Racha: muestras consecutivas (cíclicas por
   anillo) que tocan; una sin sección la corta. Cubierta por franja: toca y su racha suma ≥ 25 m de piezas con toque
   alineado. Las fuentes históricas, Catastro `VT` como contraparte, los caminos sin asfaltar y los sujetos multilínea no
   cambian. Código: `domain/strip_cover.py` (solo stdlib) y las constantes en `domain/discrepancy_criterion.py`.
2. **Margen de borde = tolerancia posicional de la fuente B** (5 m para el IGN), no la del par: la franja dibujada es la
   referencia, y sumar su error taparía el camino que corre pegado por fuera de una vía ocupada. Un trazado a más de 5 m
   fuera del borde dibujado nunca cubre; uno a 4 m, sí (CA3).
3. **Solo añade cobertura.** Lo cubierto con @1 sigue cubierto; clasificación, zona, confianza y medidas, con las mismas
   fórmulas. Si cubre algo, la evidencia añade al final `margen_borde_m` y `longitud_cubierta_por_franja_m`, y los
   implicados incluyen las carreteras que cubren por franja. Sin cubrimiento, el resultado es idéntico al de @1 salvo
   `criterion`.
4. **Versión.** `CRITERION` pasa a `discrepancia_trazados@2`. `compare_trail_versions` calcula @2 y @1 con las mismas
   distancias (`PREVIOUS_CRITERION`); `compare_trail` devuelve @2. Si @1 no ve discrepancia, no se calculan secciones.
5. **Predecesor y cambio de criterio.** Cada registro lleva `predecesor`: el id público base (ADR 0044 §3) del registro
   @1 de la misma clave (fuente A, trazado A, fuente B), si era publicable y su id no colisionaba en el municipio. El
   informe (interno y publicable) lleva el bloque agregado `cambio_criterio`, sin ids: por par y tipo anterior, sin
   cambios; cambian de tipo, de zona, de confianza u otros (contrapartes o evidencia); desaparecen, con sus metros; metros
   perdidos; los que aparecen; y `camino_sin_asfaltar_en_franja`: por par y tipo actual, los indicios que un camino sin
   asfaltar recorre por dentro de la franja y los metros que cubriría (el recuento que pide el fundador). Un informe @1 (o
   sin estas claves) no se lee: hay que regenerar.
6. **Enlaces** (precisa el ADR 0097 §5). `ids_anteriores` = id del indicio y, si lo hay, su predecesor (sin eje: solo el
   predecesor). Un indicio @1 que desaparece o colisionaba no se hereda y su enlace enseña «tramo no publicado»; un
   predecesor compartido por dos indicios hace fallar el municipio (`PREDECESSOR_SHARED`). Los ids de tramo y los sufijos
   `-N` de @1 no se heredan. `regla_ids_anteriores` del `.procedencia.json` lo dice.

### Umbrales y decisiones de producto a revisar con el fundador

Razonados, no calibrados; se revisan con la pasada real (CA8-CA10) y cada cambio sube la versión:
- 30° de alineación, 25 m alineados como mínimo, 150 m de sección como máximo;
- margen = solo la tolerancia de la contraparte;
- solo carreteras asfaltadas del IGN (decisión del fundador); Catastro `VT` sigue entrando como **sujeto**;
- los `SOLAPE` vía → IGN que **aparecen** al dejar de ser `DESPLAZAMIENTO` (que esa dirección no conserva) se publican
  como cualquier indicio;
- `CUT_METHOD` no sube (precedente del ADR 0050): solo caducan las revisiones de los candidatos cuyo tramo cambia.

## Consecuencias

- Cambian todos los ids de registro y los públicos (el criterio está en su hash). Los enlaces publicados siguen
  funcionando por `ids_anteriores`, salvo los de los indicios que desaparecen.
- Hay que regenerar en orden: `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` →
  `publicar-discrepancias`; y `candidatos-corte` → `medir-candidatos` → `revision-candidatos`.
- Límite conocido: la sección va de borde a borde, así que en una franja ancha con una carretera por un lado el otro lado
  también queda cubierto. La ocupación parcial la miden las señales de franja (#241, #443) y el estrechamiento (#243),
  que no leen el informe de discrepancias (CA5).
- Límite conocido (visto al montar CA4 y CA7): una pieza cuyo rayo cruza la franja en diagonal larga (bordes oblicuos de
  un ensanche alto, cabeceras de una franja de más de 150 m) no tiene sección y nunca se cubre por franja. Por eso un
  indicio sin ninguna muestra cubierta con @1 (`AUSENTE_EN_FUENTE`, `DESPLAZAMIENTO`) no puede desaparecer con @2: los
  pseudo-ejes de las cabeceras cruzan la franja de borde a borde, así que una carretera que llega a los extremos ya cubre
  algo con @1, y una que no llega deja sin cubrir las cabeceras. Pasa a `SOLAPE` con lo no cubierto en los extremos.
- Límite conocido (huecos): la normal interior se toma, como en el pseudo-eje (ADR 0025), por la orientación de cada
  anillo. Un anillo interior con la misma orientación que el exterior tiene secciones que van hacia dentro del hueco, no de la franja, y casi nunca cubren. Además, las piezas del
  borde exterior frente al hueco cortan antes el hueco y no ven una carretera que vaya al otro lado. Lo comprueba CA1.
- Coste: secciones solo para los sujetos que ya eran indicio con @1, con índices de rejilla sobre las aristas del sujeto
  y los segmentos de las contrapartes. Sin dependencias, red, fuentes ni coste recurrente. Ningún LLM.

## Alternativas descartadas

- **Comparar con el eje de #458** (esqueleto de la IDEM): vive tras un port con shapely y se calcula después de
  `discrepancias`; meterlo en el criterio invertiría el orden de comandos y sacaría la geometría del dominio.
- **Fracción del camino dentro de la franja** (longitud del camino dentro / longitud del tramo): es global, no dice qué
  trozo cubre, y un cruce largo en diagonal contaría igual que un camino a lo largo.
- **Distancia al pseudo-eje con tolerancia igual a la semianchura local**: sin dirección, un cruce transversal taparía
  dos semianchuras de franja; en una cañada de 75 m, unos 140 m por cruce.
- **Margen = tolerancia del par (11,18 m)**: tapa el camino de servicio que corre pegado por fuera de una vía ocupada.
- **Cualquier camino del IGN o de Catastro como contraparte de franja** (el diseño): el fundador lo descartó; un camino
  de tierra dentro de la franja puede ser la huella de una ocupación.
- **Subir la versión sin predecesor**: rompería todos los enlaces publicados, también los de los indicios que no cambian.
