# ADR 0065 — Prioridad de red de los candidatos a corte: grafo de piezas, bloqueo del tramo y puntuación aparte de la confianza

- Estado: aceptada
- Fecha: 2026-11-29 (diseño del 2026-11-27)
- Historia: #212 (feature #202, épica #5). Consumidor: #215.
- Amplía el ADR 0039 sin cambiarlo. Reutiliza los ADR 0025 (muestreo), 0030 (índice de rejilla y capas ausentes), 0031 (límites del IGN), 0047 (huella de revisión, que no se toca) y 0050 (red del IGN = sin asfaltar ∪ asfaltada).
- Número: el diseño lo dejaba al siguiente libre; el 0064 lo ocupa la PR abierta de #104, así que este es el 0065.

## Contexto

La revisión humana de candidatos (#168) no tiene orden. El fundador decidió en #202 que la prioridad es interna, solo ordena la revisión, no cambia la confianza ni se publica. El Parc du Morvan puntúa «no es un fondo de saco»: lo que más vale es un tramo cuyo cierre aísla caminos públicos. Las capas de vías pecuarias (franjas poligonales) y de camino actual del IGN (ejes) ya están derivadas por municipio en EPSG:25830, sin titularidad. El dominio solo admite stdlib.

## Decisión

1. **Entidad propia** `NetworkPriority` en `domain/network_priority.py`, separada de `CutCandidate`: un candidato no lleva su prioridad. Método versionado `CriterionRef("prioridad_red", 1)`; cualquier cambio de pesos, constantes o algoritmo sube la versión.
2. **Grafo de piezas**, no de nodos geométricos: los nodos son las piezas de 5 m de `trail_samples` (ADR 0025), que tratan igual ejes y franjas (pseudo-eje). Aristas: piezas consecutivas de la misma parte (y cierre del anillo en franjas), y entre partes distintas si `distancia ≤ reach_p + reach_q + tolerancia del par`, con `reach` = semianchura de la franja (0 en ejes). Dos piezas no consecutivas de la misma parte nunca se unen por cercanía.
3. **Red** = trazados con papel `via` de `via_pecuaria_oficial` e `ign_red_transporte`. La red del IGN es la sin asfaltar **más la asfaltada** (`camino_actual` ∪ `camino_asfaltado`, ADR 0050): una carretera también es salida pública, y sin ella un camino que desemboca en una carretera contaría como fondo de saco. Como en `discrepancias`, si hay camino actual y falta el fichero asfaltado (capa anterior a #183) el municipio falla y pide regenerar; sin ninguno de los dos, la capa del IGN consta ausente (`sin_datos`). Ni Catastro (interno) ni los históricos forman red; un candidato cuyo sujeto no está en la red aporta su tramo solo a su propio cálculo.
4. **Bloqueo**: el tramo del candidato y las piezas del mismo trazado sujeto a ≤ `pair_tolerance_m(sujeto, ign_red_transporte)`. Los demás trazados que crucen el tramo siguen abiertos.
5. **Resultado**: trozos = componentes sin las piezas bloqueadas que tocan la frontera del bloqueo, descartando las de menos de 25 m. Uno → `alternativa` (0). Ninguno → `sin_conexion` (0). Dos o más → `une_partes`: +2 una vez, y +1 por cada trozo aislado (todos menos el más largo) que no llega al límite del término (`fondo_de_saco`). Llegar al límite cuenta como salida, porque la red sigue en el municipio vecino.
6. **Sin datos ≠ 0**: sin una de las dos capas o sin límite municipal (también un límite que falta en la caché con `--sin-red`, convertido en el composition root), la prioridad es `sin_datos` con motivo y puntuación nula. Una capa vacía sí está disponible.
7. **Almacenamiento aparte**: `data/derived/prioridad_red/interno/<ine>.json`, escrito por un port propio (`NetworkPrioritySink`) y leído por otro (`NetworkPrioritySource`, para #215). No se toca el fichero de candidatos ni la huella de revisión (ADR 0047): recalcular la prioridad nunca hace caducar una aprobación. Es interno: lleva `candidate_id` (ADR 0039 §12) y nunca va a `site/`.
8. **Evidencia trazable**: cada prioridad lleva los pesos aplicados con sus recuentos, los trozos aislados (longitud, salida, trazados de la red y puntos de unión con el tramo), los trozos descartados y los parámetros. Solo identificadores de vías pecuarias e IGN.
9. **Determinista**, sin LLM ni red: orden canónico de elementos y piezas, desempates escritos, redondeo a 3 decimales y a 0,01 m.

### Umbrales de producto a revisar con el fundador

Razonados, no calibrados. Cambiarlos sube la versión del método, no la arquitectura:

- pesos `une_partes` = 2 (una vez) y `fondo_de_saco` = 1 (por trozo);
- trozo mínimo de 25 m;
- distancia de bloqueo = tolerancia del par sujeto–IGN (11,18 m en vías pecuarias);
- los caminos que cruzan el tramo siguen abiertos;
- llegar al límite del término cuenta como salida;
- anejos (descansaderos, abrevaderos) fuera de la red;
- solo dos fuentes forman red (ni Catastro `VT` ni históricos); la red asfaltada del IGN cuenta.

### Alternativas descartadas

- **Campo de prioridad en `CutCandidate` o en su evidencia.** Entraría en la huella de #168 (ADR 0047 §3) y cada recálculo haría caducar aprobaciones.
- **Modificar `confidence`.** La confianza mide el indicio; la prioridad, el valor para la red. El fundador fijó que no se mezclan (#202).
- **Grafo de nodos por extremos y cruces.** Las franjas no tienen eje ni extremos; reducirlas a línea pide un eje medial que no hay en stdlib. Las piezas ya existen y el tramo del candidato está hecho de ellas.
- **Rejilla raster de celdas transitables.** Trata bien las franjas, pero pierde los trazados y los puntos de unión que pide la evidencia.
- **Unir por cercanía también las piezas de la misma parte.** Con franjas de 38 m el alcance (~43 m) salvaría cortes de 25 m: ningún candidato aislaría nada.
- **Shapely tras un port.** El volumen no lo pide y el dominio ya tiene las primitivas (ADR 0025 §3, 0030 §2).
- **Solo la red sin asfaltar del IGN** (como decía el diseño §4). Inflaría los fondos de saco de todo camino que acaba en una carretera.

## Consecuencias

- #215 ordena la cola con `NetworkPrioritySource` sin recalcular nada.
- El cálculo depende de la frescura de las capas derivadas; regenerarlas y volver a ejecutar `prioridad-red` es determinista.
- Límites conocidos: el grafo es municipal (lo de fuera del término no se ve; por eso el límite cuenta como salida); una cancela que cierre también el camino que cruza no se ve; dos vías pecuarias superpuestas cuentan como alternativa la una de la otra; la red del IGN no recoge todas las sendas, así que puede faltar una alternativa real (la prioridad sale más alta, el lado conservador para revisar).
- Sin coste recurrente ni PostGIS; ningún LLM interviene.
