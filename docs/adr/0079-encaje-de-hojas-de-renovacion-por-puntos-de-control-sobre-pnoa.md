# ADR 0079 — Encaje de hojas de renovación sin cuadrícula por puntos de control sobre PNOA (uso interno)

- Estado: aceptada
- Fecha: 2026-11-29
- Historias: #384 (este ADR y su implementación), #308 (encaje por cuadrícula), #307 (lectura), #306 (consumidor)
- Enmienda: ADR 0074 (§3, §5, §6 y §7 para las hojas sin cuadrícula). Reutiliza el ADR 0043 (puntos de control sobre PNOA).

Numeración: el diseño de la issue proponía el 0077. Al abrir la PR, el 0077 lo traían dos PR abiertas (#375 y #382) y el 0078 otra (#421), así que este ADR toma el 0079 (lección de #354). El nombre del fichero no lleva «cuadricula»: `test_historia_307.py` localiza el ADR 0074 por «renovacion» y «cuadricula» en el nombre y exige que sea uno solo.

## Contexto

La ejecución local de #308 (2026-11-29) mostró que ninguna de las 83 hojas de la 2.ª renovación de Colmenar
lleva la cuadrícula UTM impresa: ni cruces ni marcas en el margen, solo las coordenadas escritas como texto
junto al borde, sin marca que diga a qué punto del borde se refieren. El encaje del ADR 0074 no se les puede
aplicar. El TP, el Avance y la 1.ª renovación tampoco tienen cuadrícula (ADR 0074, Consecuencias).

El ADR 0043 ya ajusta documentos históricos con puntos de control leídos sobre PNOA. Su tubería
(`curated/historico`, `ControlPoint`) no sirve tal cual (ADR 0074, Alternativas): publica sus puntos y prohíbe
el Catastro. Aquí la imagen es del Catastro y todo es interno.

## Decisión

1. **Segundo método, misma unidad.** `hoja.json` con `formato: hoja_renovacion_puntos@1` encaja la hoja por
   puntos de control; `hoja_renovacion@1` sigue siendo la cuadrícula, sin cambios. Mismo `unit_id`, mismo
   directorio, misma aprobación (`aprobacion_encaje@1`), mismo comando (`catastro-historico encaje`) y misma
   ruta de salida (`encaje_hoja_puntos@1`, con las claves comunes de `encaje_hoja_renovacion@1`). Una unidad
   con ficheros de los dos métodos falla («<fichero>: no corresponde al método de la unidad»).
2. **Pares directos a EPSG:25830.** Una persona mide en la hoja y en PNOA (CC BY 4.0, 1:1000 o mayor, el
   vuelo más cercano a la fecha de la hoja que muestre el detalle) detalles reconocibles en los dos:
   cruces de caminos, esquinas de edificios, vértices de parcela estables, puentes, hitos. Nunca una
   coordenada de Catastro. El detalle y el motivo de descarte son vocabularios cerrados: no hay texto libre,
   y ninguna celda puede llevar una referencia catastral. El datum no entra en el ajuste: hay una sola afín,
   no dos hipótesis.
3. **Ajuste y reparto.** Afín de 6 parámetros con `fit_affine_pairs` (ADR 0074 §5). Mínimo 6 retenidos
   (ADR 0043) en 3 o más cuadrantes, con un reparto `sqrt(λmin/λmax)` de la covarianza de sus píxeles de al
   menos 0,20 (los cuadrantes no detectan puntos casi alineados). Descarte solo humano, con motivo cerrado
   y como máximo el 25 %; sin descarte automático, que con pocos puntos pierde potencia (lección de #308).
   Una afín reflejada es veredicto negativo. Una degeneración exacta (colineales, repetidos) es un veredicto
   negativo `sin ajuste: …`, nunca un fallo de la unidad.
4. **Umbrales: los de #308, también en la comprobación.** RMSE LOO ≤ 0,6 mm × escala y residuo máximo
   ≤ 1,4 mm × escala sobre los puntos de control; y, sobre **3 o más puntos de comprobación obligatorios**,
   RMSE ≤ 0,6 mm × escala y máximo ≤ 1,4 mm × escala (3 m y 7 m a 1:5000). Un punto de comprobación a menos
   de 1 mm de papel de uno de control (retenido o descartado) no es independiente y hace fallar la unidad,
   nombrando los dos identificadores. No se relaja ningún umbral: la comprobación de la 3.ª dio 2,9-3,0 m,
   así que puede que hojas reales no pasen; si ocurre, se decidirá con esos datos en otra enmienda.
   Enmendado el 2026-11-30 (#437): el método por puntos es de clase `aproximada` y usa los umbrales de
   «encaje aproximado» de la enmienda del ADR 0074 (LOO 6 m, residuo 9 m, comprobación 6,5 m y 9 m,
   ≥ 8 retenidos).
5. **Coordenadas del margen: comprobación, nunca control.** Cada lectura (eje E o N, píxel del borde al que
   apunta el rótulo y valor en el CRS declarado) se compara con el ajuste bajo las dos hipótesis
   (declarada y alternativa, con EPSG:1632 como en el ADR 0074 §6), con tolerancia 10 mm × escala (50 m a
   1:5000, menor que la mitad de la separación en E entre hipótesis, ~109 m en Colmenar). Estados:
   `confirmada` (solo la declarada es compatible), `contradicha` (solo la alternativa), `incompatible`
   (ninguna, o las dos) y `no_comprobada` (sin ajuste, sin lecturas o sin al menos una por eje).
   `contradicha` e `incompatible` hacen negativo el veredicto: un datum mal declarado o un error grosero
   (otra hoja, un rótulo mal leído) no se aprueban. `no_comprobada` no lo cambia. El margen nunca entra en el
   ajuste. `crs_declarado` sigue siendo obligatorio y aquí declara la hipótesis del margen.
   - Para comparar, el punto del rótulo se forma con el valor leído y la otra coordenada del ajuste
     (`(valor, N)` para una lectura E): esa coordenada está en EPSG:25830 y se trata como de la hipótesis;
     el error que eso introduce es de milímetros (el gradiente de la Helmert en ~208 m).
   - Si ninguna hipótesis es compatible, el motivo nombra las lecturas fuera de tolerancia con las dos
     (o, si no hay ninguna así, las que fallan con la declarada). Si las dos lo son (no debería ocurrir con
     una lectura N, separación ≈ 208 m > 2T), el motivo dice «compatible con las dos».
6. **Huella `huella_encaje_hoja_puntos@1`.** sha256 del JSON canónico de la declaración (sin
   `encajado_por/en`), los puntos de control, los de comprobación, las lecturas del margen, la operación de
   datum y la versión del método (`encaje_puntos_control@1`). A diferencia del ADR 0074 §8, la comprobación y
   el margen entran en la huella porque sostienen el veredicto. Cualquier cambio caduca la aprobación.
7. **Envolvente.** La salida lleva la envolvente convexa en píxeles de los puntos retenidos: fuera de ella la
   afín extrapola (ADR 0043). #306 la usa.
8. **Licencia y salidas**: las del ADR 0074 §9, sin cambios. Uso interno; nada va a `site/`. La procedencia
   añade `fuentes_coordenadas` (los vuelos PNOA citados) y `referencia_coordenadas: "PNOA, CC BY 4.0 (scne.es)"`.

## Alternativas descartadas

- **Usar las coordenadas del margen como puntos de control**: su posición en el borde es incierta (el rótulo
  no lleva marca), con errores de decenas de metros; y meterían el datum en el ajuste.
- **Reutilizar `curated/historico` y `ControlPoint`**: por las mismas razones que en el ADR 0074.
- **Descarte automático por LOO como en #308**: con 6-10 puntos, un atípico infla el LOO de todos y la mediana
  no lo separa.
- **Umbrales más laxos para puntos humanos**: no hay datos reales que los justifiquen todavía.
- **Detección automática de detalles o registro imagen-PNOA**: fuera de alcance; un escaneado de 1994-2005 y
  una ortofoto actual no se casan de forma fiable sin revisión.

## Consecuencias

- Sin dependencia, proveedor ni coste nuevos.
- `SheetSpec` delega sus comprobaciones comunes en `check_sheet_header` (las comparte con `PointSheetSpec`);
  las huellas, la salida y el `encaje.json` de las unidades por cuadrícula no cambian byte a byte (CA15).
- La fila «no aplicable» de la 2.ª en `REGISTRY.md` (sección de #308) se queda para el método por cuadrícula,
  porque la exige `test_historia_308.py`; la del método por puntos va debajo, `pendiente-local`.
- Los productos sin cuadrícula (TP, Avance, 1.ª) podrían usar este método con su propio ADR (escala, unidad
  y procedencia distintas).
- #306 lee las dos variantes de `encaje.json` por sus claves comunes.
- Medir una hoja cuesta unos 9-10 puntos (6 de control, 3 de comprobación) y 2 lecturas del margen.

## Límites

- El error medido es el de los puntos, no el del dibujo lejos de ellos.
- PNOA y la hoja están separados hasta 15 años: un detalle puede haber cambiado; por eso hay descarte con motivo.
- El estado del margen depende de dónde ponga la persona el píxel del rótulo.
- Que un camino conste en una hoja de 1994-2005 no prueba que sea público ni que no conste prueba un corte:
  es un indicio fechado, nunca un dictamen.

## Umbrales de producto (a revisar con el fundador en la PR)

- Mínimo de 6 puntos, reparto 0,20, 1 mm de independencia y 10 mm de tolerancia del margen: valores
  iniciales, sin calibrar sobre hojas reales.
