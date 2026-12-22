# ADR 0130 — Cruces con suelo de infraestructuras del planeamiento: intervalos por trozo, recorte propio sobre la retirada de #416 y uso solo interno

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-09
- Historia: #706. Enmienda los ADR 0096 (§3, §6) y 0128 (§1, §2, §3, §7). Parte de #415, #416, #729. Consumidor: #737.
- Enmendado por el ADR 0132 (§4): se publica una señal binaria por vía en la ficha (texto fijo); los cruces siguen internos.

## Contexto
Revisando indicios en el backoffice (2026-12-08), el fundador vio trozos que solo cruzan un corredor de autovía o ferrocarril clasificado por el planeamiento como «Suelo No Urbanizable Protegido. Infraestructuras». Como indicio no aportan, pero una infraestructura que corta una vía pecuaria sin paso habilitado es un caso clásico: no se descartan, se quedan en uso interno. La clase solo aparece en 28052 (8 polígonos). La categoría predominante de #416 no sirve: un cruce mide decenas de metros dentro de un trozo de cientos.

## Decisión
1. **Lista cerrada.** Un polígono es de infraestructuras si su categoría es `no_urbanizable` y su `clasificacion_detalle`, normalizada (sin tildes, mayúsculas, paréntesis ni espacios repetidos), es exactamente «Suelo No Urbanizable Protegido. Infraestructuras». Los «Sistemas Generales de Infraestructura» (EDAR, depósitos) quedan fuera. Ampliar la lista es otra historia.
2. **Señal en `planeamiento-trozos`.** Las 7 categorías y el reparto «menor área primero» no cambian; los polígonos de infraestructuras siguen siendo `no_urbanizable`. Cada trozo gana los intervalos, en metros a lo largo del trozo, que el mismo reparto asigna a un polígono de la lista (port `LineZoneIntervalsPort`, shapely por segmento y polígono a polígono). Su suma no puede superar los metros `no_urbanizable` más 0,05 m (`PlanningCoverInconsistentError`). Método `planeamiento_trozo@2`; la lista y la nota interna van en `reglas.infraestructura` del fichero interno (enmienda del ADR 0096 §6: la lista es una constante del método, no un dato por trozo). La capa derivada de #398 y su lector no cambian. Un fichero `@2` sin la señal es ilegible.
3. **Recorte propio, no motivo de trozo.** En `publicar-discrepancias`, en los trozos que se publican, una racha de 25 m o más seguidos (los trozos de una franja son anillos: la racha puede cruzar el arranque) es un cruce. Con eje, sus km se obtienen proyectando el cruce sobre las líneas de los tramos del indicio dentro de los km del trozo (#729); si no proyecta, no se retira y se cuenta. Los km de los cruces se suman a R del ADR 0128 §2 y el recorte, el residuo y los ids siguen igual. Sin eje, el trozo se parte con `line_between`. `WithdrawalReason` y `by_route` no cambian. Método `retirada_trozos@2`.
4. **Uso interno.** Los cruces y la nota «Cruce con infraestructura prevista en el planeamiento (suelo de infraestructuras): revisar si hay paso habilitado» solo viven en el fichero interno; la ficha del backoffice es #737. El `.procedencia.json` publica la regla, la lista (clave `clases_planeamiento`: la clave `clases` está vetada en el `.procedencia.json` de indicios por #316), el umbral (valor inicial no validado) y los recuentos, nunca la nota, la geometría ni ids. Publicar la nota exige la marca del fundador (ADR 0124).
5. **Coherencia.** Un fichero de planeamiento por trozo `@1` falla con el motivo fijo de «otro método» (ADR 0128 §6).

## Consecuencias
- En 28052 dejan de dibujarse los cruces con los corredores de infraestructuras (recuento real en `REGISTRY.md`); en los demás municipios las features no cambian y solo cambia el `.procedencia.json`.
- Hay que volver a ejecutar `planeamiento-trozos` en todos los municipios antes de publicar.
- Límite: un cruce partido en el límite entre dos trozos se mide por trozo y puede quedarse publicado (sesgo hacia publicar).
- Los recortes cambian ids de tramo como en el ADR 0128 (los enlaces antiguos abren la primera parte).
- Sin red, sin LLM, sin coste recurrente y sin dependencias nuevas.

## Alternativas descartadas
- Octava categoría `infraestructura`: el predominante casi nunca la elegiría y cambiaría la ficha del ADR 0124 y el backoffice.
- Buscar «infraestructura» en el texto: retiraría EDAR y depósitos, que no son corredores.
- Motivo `infraestructura` en `WithdrawalReason`: la decisión es por trozo entero y `by_route` alimenta un texto publicado (#730).
- Medir las líneas de los tramos publicados contra los polígonos en `publicar-discrepancias`: dejaría de ser una señal por trozo y no serviría sin eje (ADR 0128, alternativas).
- Calcular los km en `tramos-indicio`: acopla un fichero interno a la política de publicación (ADR 0128).
- Dar prioridad a los polígonos de infraestructuras en el reparto: cambiaría los metros de las 7 categorías y la retirada de #416.

## Enmienda 2026-12-21 (historia #844): ver ADR 0150
