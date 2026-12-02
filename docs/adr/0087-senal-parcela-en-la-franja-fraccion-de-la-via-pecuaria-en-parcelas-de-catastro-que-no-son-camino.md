# ADR 0087 — Señal «parcela en la franja»: fracción de la franja de la vía pecuaria en parcelas de Catastro que no son camino, núcleo tras banda de tolerancia y relación con el ADR 0071

- Estado: aceptado
- Fecha: 2026-11-30 (diseño e implementación)
- Historias: #443 (hija de #442; calibración en #444, convergencia en #445, publicación en #446)

Numeración: el diseño de #443 reservaba el «0086». Al crear el fichero, `main` llegaba al 0085 y la PR abierta #448 (historia #394) ya traía el 0086, así que este es el 0087. Las issues hermanas deben citarlo como «el ADR de #443».

## Contexto

`parcela_no_camino` (ADR 0039) mira el eje del trazado; `ocupacion_franja_sigpac` (ADR 0071)
mide la franja con los recintos de la PAC. Nadie mide si el lindero declarado de una finca
catastral entra en la franja de una vía pecuaria. El Catastro rústico tiene errores de lindero de
varios metros, del orden de la anchura de una vereda, y a veces no dibuja la vía como parcela
propia. Las parcelas de Catastro son de licencia INSPIRE: uso interno. El dominio es solo stdlib.

## Decisión

1. **Señal hermana de la de SIGPAC, no la misma con otra fuente.** Método `parcela_en_franja@1`,
   módulo `domain/parcel_strip.py`, port `ParcelStripCoverPort` (`ports/parcel_strip.py`),
   caso de uso `DetectParcelInStripUseCase` (`application/detect_parcel_in_strip.py`), fichero
   interno propio. No se generaliza `StripCover`/`EnclosureCoverPort`: el contrato de SIGPAC son
   áreas por código de uso; este necesita clases con prioridad y una erosión. Tampoco es
   `CutSignalProvider` (ADR 0071 §1). No se toca ningún fichero de #241 ni de #243.
2. **Clases de parcela por la referencia** (`footprint_kind`, como #128 y #243): rústica de número
   ≥ 9000 = camino (incluye otro dominio público; no se comprueba `VT`); rústica < 9000 = no
   camino; referencia no rústica (urbana o ilegible) = otra, que nunca cuenta como no camino.
3. **Cuatro fracciones que suman 1** sobre el área de la pieza (nunca se renormaliza, salvo el
   exceso de redondeo): camino, no camino, otra y sin parcela. Lo solapado se asigna por
   prioridad camino > no camino > otra (a favor del dominio público: menos indicios falsos).
4. **Banda de tolerancia por erosión.** Núcleo = franja ∩ (unión(no camino) − unión(camino))
   erosionada `PARCEL_STRIP_TOLERANCE_M`. La unión va antes de erosionar: el lindero entre dos
   fincas no camino no resta; sí lo hace el borde con camino, con «otra» y con el hueco sin
   parcela. Una entrada de profundidad d en la franja deja un núcleo de anchura d − t. El
   veredicto usa la fracción de núcleo; la fracción no camino bruta va como evidencia.
5. **Fracción exacta con `shapely` tras el port** (ADR 0032, 0071 §2;
   `adapters/shapely_geometry/parcel_strip_cover.py`, `buffer(-t)` por defecto). Las referencias
   catastrales no cruzan el port: el caso de uso clasifica, deduplica (gana la primera) y pasa
   solo geometrías, ordenadas por referencia dentro de cada clase. Se piden las teselas de la
   rejilla de #37 que solapan el bbox de la pieza ampliado `t`: toda parcela que pueda tocar la
   erosión dentro de la franja está en ellas. Una tesela no disponible (`TILE_UNAVAILABLE`, o que
   falta en la caché con `--sin-red`) deja la pieza `sin_datos`, nunca «sin indicio». Una pieza
   menor que el área mínima es `no_evaluable` y no pide teselas.
6. **Evidencia** por pieza, sin geometría de Catastro: las cuatro fracciones, el núcleo, la mayor
   mancha conexa del núcleo (m²) y el número de parcelas no camino que tocan el núcleo. La
   mancha no entra en el veredicto de `@1`.
7. **Franja enchufable**: el port recibe cualquier polígono. Hoy la franja es la superficie de
   la IDEM (`franja: "idem_superficie"`); una anchura legal (ADR 0073) o un deslinde (#366)
   serán otra fuente de franja y una versión nueva del método, sin tocar `ParcelStripCoverPort`
   ni `assess_parcel_strip`.
8. **Salida interna** `data/derived/parcela_franja/interno/<ine>.geojson` (EPSG:25830,
   `solo_uso_interno`) con el comando `parcela-en-franja`: una feature por pieza (todos los
   resultados, para calibrar en #444), lista blanca pydantic `extra="forbid"`, sin referencias,
   titularidad ni geometrías de parcela o de núcleo, reproducible byte a byte. Nunca va a
   `site/`; no está en `publicar-capas` ni en el kit de campo.

### Umbrales de producto (valores iniciales, NO validados; se calibran en #444)

| Parámetro | Valor | Por qué |
|---|---|---|
| `PARCEL_STRIP_TOLERANCE_M` | 3,0 m | Orden del error de lindero del Catastro rústico; en una vereda (20,89 m) deja ~15 m de franja útil. |
| `PARCEL_STRIP_THRESHOLD` | 0,15 | En una vereda, una entrada de ~6 m (3 m más allá de la banda) a lo largo de toda la pieza. Más bajo que en SIGPAC (0,50): aquí la banda ya quita el ruido de borde. |
| `MEDIUM_CONFIDENCE_FRACTION` | 0,30 | — |
| `HIGH_CONFIDENCE_FRACTION` | 0,50 | Media franja más allá de la banda. |
| `MIN_PIECE_AREA_M2` | 500 m² | El mismo criterio de astilla que el ADR 0071. |

La confianza es una banda de fracción, no una probabilidad validada.

### Calibración (historia #444)

`calibrar-parcela-franja` mide la señal sin cambiarla: imprime por municipio los histogramas
por décimas de la fracción en parcela que no es camino, del núcleo y de las otras tres
fracciones (camino, parcela «otra», sin parcela), con los recuentos de indicio, sin indicio,
`no_evaluable` y `sin_datos`; y evalúa con el arnés de #110 (`MATCH_CRITERION_V1`: 30 m, 0,5) el
pseudo-eje de cada pieza con indicio como línea candidata, con método propio
`parcela_en_franja@1` y escribiendo en `data/derived/validacion/parcela_franja.json` (nunca en
`medicion.json`, que lee `publicar-candidatos`). Una pieza `sin_datos` o `no_evaluable` no es
candidata y no entra en el denominador de la precisión. La precisión es cota inferior.

Valores elegidos hasta que haya números reales: umbral 0,15, banda de tolerancia 3 m, confianza
media 0,30 y alta 0,50, área mínima 500 m². **Son valores iniciales no validados**: los datos que
los justificarían salen del Catastro real de Colmenar (15 tramos y conjunto congelado), que un
runner de Actions no puede descargar (CA6, `pendiente-local`). Cuando el fundador pase la
medición en local y pegue los informes en la issue, se anotan aquí los números y, si cambian los
umbrales, se sube el método a `parcela_en_franja@2` con su ADR. Se piden al fundador en la
issue #444 la validación del umbral, la banda y la confianza, y la decisión sobre
`fraccion_parcela_otra` (suelo urbano).

### Oráculo (cálculo a mano)

Franja = rectángulo x ∈ [0, 500], y ∈ [0, 20] (área 10 000 m²); parcelas que se salen de la
franja en x ∈ [−100, 600] salvo que se diga otra cosa; t = 3 m. Cada caso es una pieza aparte,
desplazada para que no compartan parcelas.

| caso | parcelas (y salvo nota) | camino | no camino | otra | sin parcela | núcleo | mancha m² | parcelas | resultado |
|---|---|---|---|---|---|---|---|---|---|
| baja | F [−100, 8], R [8, 120] | 0,60 | 0,40 | 0 | 0 | 0,25 | 2500 | 1 | indicio baja |
| media | F [−100, 10], R [10, 120] | 0,50 | 0,50 | 0 | 0 | 0,35 | 3500 | 1 | indicio media |
| alta | F1 x[−100, 250], F2 x[250, 600], ambas y[−100, 120] | 0 | 1 | 0 | 0 | 1,0 | 10000 | 2 | indicio alta |
| borde | F [−100, 2], R [2, 120] | 0,90 | 0,10 | 0 | 0 | 0 | 0 | 0 | sin_indicio |
| solape | F [−100, 10], R [8, 120] | 0,60 | 0,40 | 0 | 0 | 0,25 | 2500 | 1 | indicio baja |
| vacía | ninguna | 0 | 0 | 0 | 1 | 0 | 0 | 0 | sin_indicio |
| otra | U (urbana) [−100, 12], R [12, 120] | 0,40 | 0 | 0,60 | 0 | 0 | 0 | 0 | sin_indicio |
| local | F x[200, 300] y[−100, 15]; R = x[−100, 200]∪x[300, 600] y[−100, 120] y x[200, 300] y[15, 120] | 0,85 | 0,15 | 0 | 0 | 0,1128 | 1128 | 1 | sin_indicio |
| astilla | franja 20 × 20 m (400 m²) | — | — | — | — | — | — | — | no_evaluable |

Bloque 0 (2026-11-30): los nueve casos se ejecutaron contra el adapter antes de fijarlos en los
tests y salieron todos tal cual, sin desviación (`tests/parcel_strip_support.ORACLE`; el caso
«local» deja una fracción sin parcela de 2,8·10⁻¹⁷ por redondeo). Además, CA11 compara el adapter
sobre la pieza real `2804303` de 28043 (dos anillos con curvas, fixtures de #36) con dos parcelas
sintéticas en diagonal contra un oráculo independiente
(`tests/fixtures/parcela_franja/oraculo_shapely.py`) que erosiona de otra forma (resta el
`buffer(+t)` del complemento): coinciden al 1e-6 m².

## Consecuencias

- Segunda señal de franja, interna. #444 la calibra, #445 la lleva a la convergencia y #446 la
  publica tras revisión humana; ninguna geometría ni atributo de parcela sale nunca.
- Límites conocidos: (a) si Catastro no dibuja la vía como parcela, el núcleo ≈ 1 en una vía
  sana, que se ve igual que una vía absorbida (por eso `fraccion_camino` va en la evidencia y
  CA8 cuenta en local las piezas con `fraccion_camino` < 0,05); (b) los huecos de parcela se
  descartan al leer (ADR 0028), así que un hueco sin parcela cuenta como no camino; (c) la
  fracción es media por pieza y diluye una entrada local; (d) «camino» no comprueba la clase `VT`.
- La primera pasada con el Catastro real es local (`pendiente-local`): Catastro rechaza a los
  runners de Actions.
- Cambiar un umbral, la tolerancia, la regla de clases o la fuente de la franja sube la versión.

## Alternativas descartadas

- Generalizar `EnclosureCoverPort` con clases de Catastro como «usos»: mezcla contratos y obliga
  a tocar #241/#245.
- Erosionar cada parcela por separado: el lindero entre dos fincas contiguas dejaría un hueco
  falso de 2t en el núcleo.
- Tolerancia por contracción de la franja (−t desde sus bordes): penaliza el error de la IDEM
  en vez del de Catastro y no quita las astillas de lindero en el interior.
- Contar las urbanas como no camino: en suelo urbano la vía suele estar desafectada o
  urbanizada; se mide aparte (`fraccion_parcela_otra`) y se revisa en #444.
- Usar la mayor mancha en el veredicto ya: sin datos para fijar su umbral.
