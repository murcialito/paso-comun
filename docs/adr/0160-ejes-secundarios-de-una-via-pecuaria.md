# ADR 0160 — Ejes secundarios de una vía pecuaria (ramales y partes separadas): `eje_franja_voronoi@2` dentro de `tramos_indicio@4`

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-22
- Historia: #902 (hijas A #904, B #905 y C #906). Enmienda el ADR 0091 (§2 a §5: eje único y `ramificado`/`partes_no_encadenables` como fallo), el ADR 0097 (bloque `tramo` e id público), el ADR 0148 (§1: clave de vía y paso de unidad a tramos), el ADR 0149 (§6: el cambio se pliega en `@4`) y el ADR 0159 (`vias.json` y cinta). Aplica los ADR 0044 §3, 0140, 0146, 0151 y 0155. La hija A precisa también los ficheros internos de revisión de los ADR 0131 y 0136 (§9).

## Contexto
El eje de una vía (ADR 0091) es el camino único del esqueleto de Voronoi podado. Si tras la poda queda una unión de grado ≥ 3, la vía sale `sin_eje_no_ordenable/ramificado`. Si sus partes no se encadenan a ≤ 250 m, sale `partes_no_encadenables`. En los dos casos el indicio entero es la unidad. No le actúan el descarte de grupos cortos (ADR 0149) ni la partición por tramos, no se puede revisar por partes y en el visor no tiene km. Caso del fundador (2026-12-22): un indicio de unos 27 km junta la parte que va por una carretera con un desvío real del camino. En el piloto, unos 9 indicios en 5 municipios y 3 indicios por partes separadas.

## Decisión
1. **Descomposición.** Tras la poda, cada parte es un árbol.
   - El **camino principal** de la parte es el camino más largo entre dos hojas (empate: el par de hojas menor por coordenadas, ordenado).
   - Al quitarlo, cada subárbol que queda cuelga de un nodo del principal. Su **ramal** es el camino más largo desde ese nodo de empalme hasta una hoja (empate: la hoja menor). Lo que cuelga de un ramal se trata igual, de forma recursiva.
   - No hay umbral nuevo: la poda ya garantiza que toda rama terminal mide al menos el umbral de espolón. Un ramal que, por redondeo, quede por debajo se descarta con lo que cuelga de él.
   - Una parte sin uniones sigue por el código actual: mismo camino, mismos bytes.
2. **Ejes de la vía y numeración.**
   - Los caminos principales de las partes se encadenan como hoy (Kruskal, ≤ 250 m). Cada grupo encadenado se orienta con km 0 al oeste (regla actual) y se simplifica.
   - El grupo más largo es el **eje principal** (número 0, empate: el de km 0 menor por coordenadas). Conserva la clave `vp-…` y todos los campos de `StripAxis`.
   - Cada ramal es un **eje secundario de tipo `ramal`**, con km 0 en su empalme, `sale_de` = el número de su eje padre y `km_empalme_m` = la proyección del empalme sobre el padre ya simplificado.
   - Cada grupo no principal es un **eje secundario de tipo `parte`**, con km 0 en su extremo oeste y sin padre.
   - Los números 1…n salen de recorrer en anchura desde el principal. Los hijos de cada eje van primero los ramales por `km_empalme_m` (empate: primer punto tras el empalme) y después, solo en el principal, las partes por su km 0.
   - Siguen sin eje `bucle`, `esqueleto_no_disponible` y `sin_geometria`. `ramificado` y `partes_no_encadenables` dejan de producirse, pero siguen siendo valores válidos al leer lo publicado antes (lado anterior del traslado).
   - Método del eje: `eje_franja_voronoi@2`. Los umbrales no cambian.
3. **Proyección de los trozos.** Cada pieza de 1 m tiene como candidatos los ejes con sus dos extremos a ≤ `max_offset_m` (el radio de hoy).
   - **Zona de empalme.** Un ramal deja de ser candidato si la proyección de algún extremo de la pieza cae a menos de ese radio de su km 0 y su padre también es candidato. Así los bordes del principal no crean tramos de pocos metros en el arranque de cada ramal. Las partes no tienen zona de empalme.
   - Gana el candidato de menor distancia máxima de los dos extremos (empate: el número menor). Sobre él se aplica el salto de proyección de hoy.
   - Los intervalos se funden (25 m), se miden en el municipio y se descartan por cortos (< 10 m) **dentro de cada eje**. Un tramo nunca cruza de un eje a otro. Un tramo del principal que pasa por un empalme sigue siendo uno solo: el principal es continuo.
   - Cada tramo, cada intervalo de trozo y cada grupo descartado lleva su número de eje. El trozo va al tramo de mayor peso, como hoy, aunque esté en otro eje.
4. **Ids.**
   - `axis_key(vía, 0)` = `vp-…`; `axis_key(vía, n)` = `vp-…~n`.
   - El id interno es `stretch_id(record_id, axis_key, km)` y el público `public_stretch_id(id del indicio, axis_key, km)`. `STRETCH_ID_KEY` y `tramo_publico@1` no cambian.
   - En una vía sin ejes secundarios no cambia ningún id, km ni huella.
   - El orden de los tramos de un indicio es `(eje, km_inicio)`.
5. **Fichero interno `tramos_indicio@4`** (se pliega: el `@4` de #843 no se ha publicado).
   - `metodo_eje` pasa a `eje_franja_voronoi@2`. Un fichero con `@1` se rechaza con `STRETCH_FILE_METHOD`.
   - Cada entrada de `ejes` conserva sus claves (las del principal) y añade `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]`.
   - Cada tramo lleva `eje` (0 en el principal).
   - `intervalos_km` y `tramos_descartados_km` pasan a ternas `[eje, inicio, fin]`.
   - `resumen` añade `vias_con_ejes_secundarios`, `ejes_secundarios` y `tramos_en_ejes_secundarios`.
6. **Publicación.**
   - El bloque `tramo` de un tramo de eje secundario añade `eje: {n, tipo, sale_de, km_empalme_m}` (metros enteros). En el principal no se escribe, así que sus bytes y su huella no cambian.
   - La etiqueta y el aviso de km de los ejes secundarios son textos nuevos con marca propia del fundador (`SECONDARY_STRETCH_TEXT_VALIDATION`). Sin la marca, `publicar-discrepancias` falla el municipio que tenga algún tramo de eje secundario, con un mensaje fijo. Los textos del principal no cambian.
   - La unión por casi igualdad (ADR 0140) usa `axis_key` como clave de vía: no se unen tramos de ejes distintos.
   - El `recorrido` (ADR 0155) no cambia de forma: cada tramo publicado, de cualquier eje, lleva la ventana de su «antes y ahora».
   - `vias.json` añade `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]` a las vías que los tienen. `longitud_eje_m` sigue siendo la del principal.
7. **Traslado (enmienda del ADR 0148 §1).**
   - La clave de vía de un indicio es `axis_key`: misma vía y mismo eje.
   - **De unidad a tramos.** Un elemento viejo sin eje con vía V y un tramo nuevo con eje de la misma vía V y del mismo linaje se emparejan con solape 1. Se aplica la regla 1→1 de siempre: con un único tramo nuevo se traslada; con varios, `ambiguo_varios_destinos`, que se lista para el fundador.
   - Los motivos de los ADR 0149 y 0151 siguen igual.
8. **Visor (modo Ruta).** La cinta del principal muestra solo sus tramos y marca cada empalme. Cada eje secundario tiene su cinta debajo, en orden de número, con su longitud y su rótulo aprobado.
9. **Precisiones de la hija A (#904).**
   - **Subárboles de un mismo nodo.** Si de un nodo del principal (o de un ramal) cuelgan dos subárboles, cada uno da su ramal, los dos con el mismo `km_empalme_m`; el empate se resuelve por el primer punto tras el empalme (§2).
   - **Varios componentes en una parte.** Si el esqueleto de una sola parte deja varios componentes útiles (hasta ahora, `ramificado`), cada uno es un árbol y su camino principal se encadena con los de las demás partes como si fuera otra parte. `partes` sigue contando los anillos usados.
   - **El principal no es siempre la rama «natural».** Es el camino más largo entre hojas: en una «Y» con un tronco más corto que los brazos, el principal va de brazo a brazo y el tronco es el ramal.
   - **Entradas sin eje.** Las entradas de `ejes` con `eje: "no"` llevan también `ejes_secundarios: []`, para que el esquema sea uno solo.
   - **Lector.** El lector pasa al dominio los números de los ejes secundarios de cada vía (`IndicioStretchFile.secondary_axes`). Un `ejes_secundarios` fuera de forma (números que no son 1…n, un ramal sin `sale_de` o sin `km_empalme_m`, una parte con ellos, un padre que no es anterior) deja el fichero ilegible. Un tramo, un intervalo o un grupo descartado de un eje que no existe, o tramos que se solapan dentro de un eje, dan `STRETCH_FILE_INVALID`.
   - **Retirada y cruces (#416, #706).** `KmInterval(eje, inicio, fin)` obliga a cada consumidor a llevar el eje (mypy). Lo retirado (R) y lo que queda (K) se funden por eje y cada tramo solo se recorta con los de su eje. Los registros de los ficheros internos de trozos retirados y de cruces (ADR 0136 y 0131) siguen siendo uno por trozo o por cruce: van con el eje que más km suyos lleva (empate: el número menor), con `via` = su `axis_key` y `km` de ese eje. En el principal no cambia nada. La clave `vp-…~n` es interna: lo que se publica de ella es cosa de la hija B.
   - **Salida de `tramos-indicio`.** Una tercera línea por municipio: `ejes secundarios (#904): vias, ejes (ramal, parte), tramos, indicios (con tramos)`.
10. **Guarda de publicación entre las hijas A y B (sustituida por la #905).** Entre la #904 y la #905, `publicar-discrepancias` solo recibía el eje principal (`principal_axis_only`): omitía, sin fallar, los tramos de ejes secundarios y contaba lo omitido. La #905 la quita y publica de verdad (§11).
11. **Publicación de los ejes secundarios (#905).**
   - **Bloque `tramo.eje`.** `{n, tipo, sale_de, km_empalme_m}` en metros enteros, solo en los tramos de ejes secundarios (`sale_de` y `km_empalme_m` son `null` en una parte). El lector del fichero interno lleva a cada indicio los datos de los ejes de su vía (`IndicioStretches.axes`). `tramo.via` sigue siendo `vp-…`: la clave `vp-…~n` solo entra en el hash del id público y en la clave de unión.
   - **Textos.** Etiquetas `ramal {n} · km {inicio}–{fin} · {tipo} · {municipio}` y `parte {n} · …`, aviso de km de los ejes secundarios y los dos rótulos de la cinta del modo Ruta (los usa la #906). El fundador los aprobó en #902 (2026-12-22); la marca (`SECONDARY_STRETCH_TEXT_VALIDATION`) lleva su huella y la referencia al comentario, sin URL. Sin marca válida, el municipio con algún tramo de eje secundario falla con un mensaje fijo (`tramos de indicio: …`); los municipios sin ellos no se tocan.
   - **Huella y bytes.** En el eje principal no cambia nada (ni la feature, ni el id, ni la huella `indicio_fingerprint`, ni el `.procedencia.json`). La huella del paquete del backoffice solo cambia si el tramo trae `eje` (campos planos `eje_n`, `eje_tipo`, `eje_sale_de`, `eje_km_empalme_m`). El bloque `tramos` del `.procedencia.json` gana `tramos_ejes_secundarios` solo si hay alguno.
   - **Orden y unión.** Los tramos publicados van por `(vía, eje, km inicio, km fin, id)`. La unión de ADR 0140 usa la clave de eje: no junta tramos de ejes distintos.
   - **Traslado.** `TransferElement.route` es la clave de eje. Un par de tramos con eje solo se traslada si es el mismo eje (`via_distinta` si no). Una unidad vieja (sin eje) se empareja con los tramos nuevos de su misma vía base con solape 1 y se aplica la regla 1→1 (`ambiguo_varios_destinos` si quedan varios).
12. **Cintas de los ejes secundarios y `vias.json` (#906).**
   - **Dato.** `publicar-vias --tramos-indicio` añade `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]` (por número, 2 decimales, tal cual del fichero interno, sin recalcular) solo a las vías que los tienen; las demás salen con los mismos bytes. `longitud_eje_m` sigue siendo la del principal. Se valida la forma (números 1…n, ramal con padre anterior y km dentro de él, parte sin padre, longitud finita > 0) y una vía con ejes secundarios sin eje principal falla. El bloque `longitud_eje` del `.procedencia.json` no cambia.
   - **Cintas.** `cinta.js` (`ejesSecundarios`, `tramosDeCinta`, `rotuloDeEje`) reparte los indicios por eje: uno con `tramo.eje` nunca va a la cinta del principal, sino a la de su eje con los km de ese eje; si el eje no existe o el km se sale, va a «no se pueden situar». El principal marca cada empalme con una insignia numerada y cada eje secundario lleva debajo su rótulo (la misma insignia) y su cinta, en orden de número; un ramal de otro ramal marca su empalme en la cinta de su padre. Cada cinta ocupa el ancho completo con su propia escala y sus marcas de km: la longitud de cada eje va en su final.
   - **Textos y marca.** Los dos rótulos, «Ramal {n} · sale del km {km}» y «Parte {n} · separada del resto de la vía», son copia literal de `SECONDARY_RIBBON_*_TEMPLATE` (aprobados el 2026-12-22 en #902; sellados con `SECONDARY_STRETCH_TEXT_VALIDATION`). El visor lleva su propia marca, `RUTA_EJES_SECUNDARIOS_VALIDACION` (sha256 del JSON de los dos rótulos, con la referencia al comentario por número y sin URL); un test comprueba que los textos coinciden con los del dominio. Sin la marca, `app.js` no entrega los rótulos: no se dibujan las cintas secundarias ni las marcas de empalme y sus tramos van a «no se pueden situar» (que, si su texto no está aprobado, oculta la cinta como en el ADR 0159 §4).
   - **Móvil.** Con cintas secundarias el dock de la tarjeta se limita a 36 % del alto y se desplaza, para no comerse el mapa.
   - **Dato publicado en el sitio.** `site/datos/vias.json` no se regenera en esta historia (`pendiente-local`: exige `tramos-indicio@4` y `data/`); mientras tanto el visor no ve ejes secundarios y todo sigue como en el ADR 0159.

## Medida
Pendiente de la pasada local (CA8 de #904, `pendiente-local`): por municipio, vías que pasan a tener ejes secundarios, ejes secundarios, tramos sobre ellos, indicios que cambian de motivo y tiempo; sin identificadores. Comando: `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_904.py -k ca8 -s`, con `PASO_COMUN_904_ANTES` apuntando a un directorio de `tramos_indicio` anterior para contar los cambios de motivo.

Mientras tanto, sobre las 7 respuestas reales de la IDEM grabadas en `tests/fixtures/livestock_trails/` (el «Bloque 0» del ADR 0091, 67 elementos, oráculo de `test_historia_458.py` CA9), con el código de esta historia:

| Detalle con `@1` | Elementos | Con `@2` |
|---|---|---|
| `ramificado` | 5 | 5 con eje: 14 ramales (de 43 a 250 m) y 2 partes |
| `partes_no_encadenables` | 3 | 3 con eje: 4 partes (de 524 a 2974 m) |
| con eje | 59 | 59 idénticos (línea, longitud, partes y huecos) |

El cálculo del eje de cada elemento tarda menos de 1 s en un portátil. En el escenario de Colmenar de `test_historia_458.py` (caché real de la IDEM y un camino sintético), el fichero de `tramos-indicio` es idéntico al de `main` en todas las vías salvo la ramificada, que pasa de `sin_eje_no_ordenable` a dos tramos (uno en el principal y otro en su ramal).

## Consecuencias
- Los indicios de vías con ramales o partes separadas se parten, se descartan por cortos y se revisan por tramos, como los demás.
- La regeneración única espera a las tres hijas y a la marca de los textos. Hay que regenerar las imágenes de los tramos nuevos.
- Las revisiones de esos indicios cuando eran unidad se trasladan solo si el resultado es un único tramo; las demás se listan.
- La numeración de los ejes secundarios es estable para unos mismos datos de la IDEM. Un cambio de la capa puede renumerarlos y cambiar sus ids, como ya pasa con los km.
- Sin fuente nueva, red, dependencias, LLM ni coste recurrente. Textos públicos nuevos con marca del fundador.
- Con la hija B, `publicar-discrepancias` ya publica los ejes secundarios; la regeneración única sigue esperando a la #906 y a la pasada local.

## Alternativas descartadas
- **km 0 de cada ramal en su extremo oeste**: mantendría literal el aviso actual, pero un ramal que sale hacia el oeste empezaría en su punta libre. El km no diría nada de dónde sale.
- **km de los ramales continuando los del principal**: los intervalos de dos ejes se solaparían y los ids chocarían.
- **Un tramo del principal que se corta en cada empalme**: movería ids y km de tramos legítimos de vías con eje.
- **Seguir sin eje con `partes_no_encadenables`**: con la misma maquinaria cuesta poco tratarlas y dejaría 3 indicios como unidad.
- **No publicar como tramo estas vías**: deja el caso del fundador sin resolver.
- **Subir a `tramos_indicio@5`**: un método más para algo que nunca se publicaría solo (mismo razonamiento que el ADR 0151 §5).
- **Partir los registros de trozos retirados y cruces por eje**: daría varios registros por trozo y contaría dos veces sus metros; el trozo que cruza un empalme es raro y el recorte, que sí va por eje, no depende del registro.

## Enmienda (historia #1148, 2026-12-31)

El eje de cada vía se publica en `site/datos/ejes.json` y `publicar-vias` lo calcula desde la caché de la IDEM con el mismo cálculo que `tramos-indicio`, cuyo fichero interno pasa a ser solo una comprobación: ver el [ADR 0184](0184-eje-aproximado-de-cada-via-pecuaria-publicado-en-ejes-json.md).
