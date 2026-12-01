# ADR 0074 — Encaje de hojas de renovación del Catastro por la cuadrícula UTM impresa (uso interno)

- Estado: aceptada
- Fecha: 2026-11-29
- Historias: #305 (contenedor), #307 (este ADR y las piezas de lectura), #308 (encaje, veredicto y aprobación), #306 (consumidor), #268 (feature), #287 (datos)

## Contexto

El fundador descargó de la Sede Electrónica del Catastro la cartografía histórica de rústica de Colmenar de
Oreja (REGISTRY.md, historia #287). La 2.ª renovación (1994-2005) y la 3.ª (2005-2006) son hojas 1:5000
escaneadas a unos 200 ppp, un PDF por polígono y hoja, con un JPEG sin georreferenciar. Llevan impresas las
coordenadas UTM de la cuadrícula en el margen y los cruces de la cuadrícula dentro del mapa. No se sabe en
qué sistema de referencia están (lo probable es ED50 / UTM 30N, EPSG:23030).

Su licencia (Resolución de la DGC de 23-03-2011, cláusulas 5 y 8) no permite difundir el original ni sus
recortes, así que su uso es solo interno. El fundador decidió en #268 (2026-11-28) encajarlas por la
cuadrícula impresa, no con puntos de control a mano, para anotar por candidato si el trazado consta (#306).

La tubería de `curated/historico` (ADR 0043) no sirve tal cual: espera renders del WMS del IGN, sus puntos de
control se leen sobre PNOA y se publican, y por eso prohíbe que vengan del Catastro.

## Decisión

1. **Unidad propia: la hoja.** `unit_id` = `<ine>-<2R|3R>-<hoja>` (p. ej. `28043-2R-POL009`). Su entrada
   humana vive en `curated/catastro_historico/<unit_id>/`, bajo CODEOWNERS (guardia de #50): `hoja.json`,
   `cruces.csv`, `comprobacion.csv` y `aprobacion.json`. Ningún agente escribe ahí.
2. **Imagen de trabajo.** El flujo JPEG que hay dentro del PDF, extraído tal cual con código propio (stdlib)
   y decodificado con Pillow, solo en `adapters/catastro_historico/`. Se trabaja en los píxeles del JPEG,
   nunca en los de un visor que aplique `/Rotate` o EXIF. Si el PDF no trae exactamente una imagen
   `DCTDecode` (sin filtros encadenados, sin `/Decode`, sin cifrar, EXIF 1, hasta 200 Mpx), falla y dice por
   qué (`SheetPdfFormatError`); no se amplía en silencio.
3. **Lo mínimo humano.** Dos cruces ancla (su píxel aproximado y la coordenada leída del margen), el sistema
   de referencia declarado y el paso de la rejilla. Con un solo cruce no se distingue una hoja recta de una
   girada 180°, y el ajuste saldría perfecto pero espejado.
4. **Lo automático.**
   - Las anclas, localizadas a subpíxel, dan escala y giro (semejanza en números complejos, sin reflexión).
   - El sistema predice cada nodo de la rejilla, lo busca con un detector de cuatro semibrazos (numpy) y
     reajusta por anillos. La respuesta es el mínimo de los cuatro semibrazos menos la mediana de la
     ventana: una línea sola, una «T» o una esquina dan respuesta baja; un cruce, alta. El centro se afina a
     subpíxel con el centroide del perfil transversal de los brazos.
   - Se descarta automáticamente, con motivo, el cruce cuyo residuo LOO supere 3 veces la mediana y
     0,3 mm × escala.
   - Un ancla inconsistente o una reflexión hacen negativo el veredicto.
   - Sin OCR.
5. **Ajuste y umbrales.**
   - Afín de 6 parámetros píxel → EPSG:25830 (ADR 0043), en `domain/affine_fit.py`.
   - Mínimo 4 cruces retenidos, en 3 o más cuadrantes, y como máximo un 25 % de descartes.
   - RMSE LOO ≤ 0,6 mm × escala y residuo máximo ≤ 1,4 mm × escala: los mismos milímetros de papel del
     ADR 0043, que a 1:5000 son 3 m y 7 m.
6. **Sistema de referencia: declarado, nunca asumido.**
   - `crs_declarado` ∈ {EPSG:23030, EPSG:25830} es obligatorio.
   - ED50 → ETRS89 por **EPSG:1632** («ED50 to ETRS89 (7)», Helmert de 7 parámetros, España peninsular
     salvo el noroeste, ±1,5 m), fijada con una tubería PROJ literal en
     `adapters/catastro_historico/datum.py`. Verificada en #307 contra `TransformerGroup` (PROJ 9.8.1,
     pyproj 3.8.0): coincide a < 1 mm con la operación «(7)». Desplazamiento en (468000, 4437000):
     (−109,44 m; −207,56 m), 234,6 m.
   - Cada cruce se transforma antes del ajuste.
7. **Comprobación independiente.**
   - En una hoja de ~3 km, el desplazamiento entre las dos hipótesis es casi constante y la afín lo
     absorbe: el RMSE de los cruces no sirve para elegir. Se ajusta con las dos hipótesis.
   - Se mide el residuo en 3 o más puntos de comprobación: cruces de caminos que se ven en la hoja, con
     coordenada leída sobre PNOA, nunca sobre Catastro.
   - La hipótesis de menor residuo se anota en REGISTRY.md por producto.
8. **Aprobación con huella.**
   - La huella es el sha256 del JSON canónico de la declaración, las anclas, los cruces detectados (al
     0,01 px) y la operación de datum.
   - Una persona aprueba copiando la huella en `aprobacion.json`.
   - Si algo cambia, la aprobación caduca y el comando sale con 1, como en #139 y #168.
   - Solo un encaje aprobado vigente sirve a #306, que reejecuta el caso de uso.
9. **Salidas y licencia.**
   - El informe, por stdout y en `data/derived/catastro_historico/<ine>/<unit_id>.encaje.json`, lleva
     parámetros, métricas, cruces en píxeles, huella y procedencia (DGC, fecha de acceso, «solo uso
     interno», `publicable: false`).
   - La imagen de trabajo va solo a `data/derived/…/trabajo/`.
   - Nada va a `site/`. En git solo entra la entrada humana, que no reproduce la imagen. El sistema no
     lee texto de las hojas, así que no puede leer titulares.
10. **Reparto.** #307 construye las piezas de lectura (extracción, Pillow, localizador, datum, comando
    `catastro-historico extraer`, fixtures sintéticas y este ADR). #308 construye el encaje y la
    aprobación sobre ellas.

## Alternativas descartadas

- **Reutilizar `ControlPoint` y `curated/historico`**: su invariante «nunca del Catastro» protege una
  publicación que aquí no existe. Saltárselo cambiándole el nombre a la fuente sería mentir en el dato.
- **pypdf**: no hace falta para un flujo DCT, y sería otra dependencia. **PyMuPDF**: AGPL.
  **poppler/pdftoppm**: binario externo (no está instalado), y además rasteriza: no da los píxeles nativos.
- **OCR de los rótulos del margen** (Tesseract): binario externo, propenso a errores en cifras manuscritas o
  borrosas. Leer dos rótulos a mano cuesta menos que verificar un OCR.
- **Una sola ancla y la orientación declarada**: un error de orientación da un ajuste perfecto y falso.
- **Malla NTv2 (EPSG:15932)**: más exacta, pero no viene en las ruedas de pyproj. Exige red o
  `PROJ_DATA`, y el resultado dependería del entorno. En CI, `TransformerGroup` la lista como operación no
  disponible (las «(12)» y «(16)» de ±0,2 m). La 1632 deja un sesgo de ~1,5 m, constante en la hoja, por
  debajo de la mitad del umbral (3 m) y dos órdenes por debajo de la diferencia entre hipótesis.
- **Dejar que pyproj elija la operación**: elegiría según las mallas que encuentre; no es reproducible.
- **Helmert de 4 parámetros**: no absorbe la contracción anisótropa del papel (ADR 0043).

## Consecuencias

- Dependencia nueva: Pillow (MIT-CMU, gratuita, sin coste recurrente, compatible con la licencia del código
  del ADR 0035), importable solo en `parcel_intel.adapters` (contrato de import-linter, que además la
  prohíbe en el dominio). No es un proveedor nuevo: no hay fuente ni coste nuevos.
- `georeferencing.fit_affine` y `affine_fit.fit_affine_pairs` harán el mismo cálculo (un test de #308 lo
  comprueba). Cuando se fusione #221, `georeferencing` puede delegar en `affine_fit`.
- Los otros 6 municipios entran con el mismo procedimiento cuando estén descargados. El TP, el Avance y la
  1.ª renovación no traen coordenadas: necesitarían puntos de control, con otro ADR.
- Si #294/#295 llevan los derivados internos al repo privado, solo cambian los directorios por defecto.
- Los PDF sintéticos de la fixture van versionados: el sha256 del JPEG depende de la versión de libjpeg.

## Límites

- El encaje mide el error de los cruces impresos, no la exactitud con que se dibujó la hoja ni su
  deformación local lejos de ellos.
- La precisión de EPSG:1632 (±1,5 m) es un sesgo no medido por los residuos.
- El localizador puede confundir con un cruce una intersección de cuatro lindes a menos del radio de
  búsqueda del nodo previsto; lo caza el descarte por residuo de #308.
- Que un camino conste en una hoja de 1994-2006 no prueba que sea público. Que no conste, tampoco prueba
  un corte. Es un indicio fechado, nunca un dictamen.

## Umbrales de producto (a revisar con el fundador en la PR)

- 0,6 mm y 1,4 mm de papel (3 m y 7 m a 1:5000), extendidos desde el ADR 0043.
- Mínimo de 4 cruces en 3 cuadrantes, y descarte automático a partir de 3 veces la mediana y 0,3 mm de papel.
- Respuesta mínima del detector de cruces 0,5 y radios de 60 px (anclas), 25 px (búsqueda) y brazo de 24 px:
  valores iniciales, sin calibrar sobre hojas reales.

## Enmienda (#308, 2026-11-29)

- La respuesta mínima del localizador es por unidad (`deteccion.puntuacion_minima` de `hoja.json`) y llega en
  `SheetRasterPort.open(..., min_score)`; el umbral sigue dentro del localizador.
- La reflexión no se puede ver en dos anclas (siempre admiten una semejanza sin reflejo): se vigila en la afín
  final (determinante `b·f − c·e > 0` → «hoja reflejada: revisa las anclas»). Una imagen reflejada con las anclas
  sobre un eje de simetría de la rejilla no se detecta por los cruces; la delata la comprobación sobre PNOA.
- Si los puntos de comprobación (≥ 3) dan menor residuo con la hipótesis alternativa, el veredicto es negativo:
  un encaje con el datum equivocado no se puede aprobar.
- Con menos de 4 cruces no hay afín y el veredicto es negativo sin métricas.

## Enmienda (#384, 2026-11-29)

- Las hojas sin cuadrícula impresa (las 83 de la 2.ª renovación de Colmenar) se encajan por puntos de control sobre PNOA con el segundo método del [ADR 0079](0079-encaje-de-hojas-de-renovacion-por-puntos-de-control-sobre-pnoa.md); este ADR sigue rigiendo el método por cuadrícula, sin cambios.

## Enmienda (2026-11-30, historia #437): clase de exactitud y umbrales de «encaje aproximado»

Decisión del fundador del 2026-11-30 (issue #437).

### Contexto

La primera hoja real de la 2.ª renovación encajada por puntos de control sobre PNOA (polígono 12 de
Colmenar, ADR 0079) salió no aceptable con los umbrales de este ADR: 9 de 10 puntos retenidos, residuo
máximo 4,47 m, RMSE LOO 5,01 m y comprobación independiente de 6,06 m (máximo 7,82 m), frente a 3 m y 7 m
a 1:5000. El margen confirma ED50 y la afín es correcta: el error es de lectura. Casar una linde
catastral con el borde de un campo o un camino en PNOA tiene un error de unos 3-4 m (riesgo R4 de #384).
Es estructural del método por puntos y no se arregla midiendo más. Los umbrales de este ADR se
pensaron para cruces impresos que se localizan casi al píxel.

### Decisión

1. **Clase de exactitud.** Todo encaje lleva una clase cerrada: `precisa` o `aproximada`. La fija
   el método, no el producto. `cuadricula` (este ADR) es siempre `precisa`, y `puntos_control_pnoa`
   (ADR 0079) es siempre `aproximada`. Hoy eso significa 3.ª = `precisa` y 2.ª = `aproximada`.
2. **Umbrales de «encaje aproximado» (perfil `aproximada@1`), más laxos que los de la 3.ª.** Se
   dan en metros sobre el terreno, no en mm de papel, porque el error es de la lectura sobre PNOA:
   - RMSE LOO ≤ 6 m y residuo máximo ≤ 9 m sobre los puntos de control;
   - comprobación independiente (≥ 3 puntos, ADR 0079): RMSE ≤ 6,5 m y máximo ≤ 9 m;
   - al menos 8 puntos retenidos, en 3 o más cuadrantes. El ajuste sigue exigiendo 6 (ADR 0043):
     con 6 o 7 se miden y se informan, pero el veredicto es negativo.
   El resto de condiciones del ADR 0079 no cambia: reparto ≥ 0,20, ≤ 25 % de descartes, no
   reflejada, independencia de 1 mm de papel y estados del margen. Los motivos llevan el sufijo
   «(encaje aproximado)» en lugar de la escala.
3. **Los umbrales de la 3.ª no cambian** (perfil `precisa@1`): 0,6 mm y 1,4 mm × escala (3 m y 7 m
   a 1:5000), ≥ 4 cruces retenidos en ≥ 3 cuadrantes, y la comprobación elige la hipótesis de datum.
4. **Huella.** La del método por puntos pasa a `huella_encaje_hoja_puntos@2`, con la clase y el perfil
   (`aproximada@1`), así que toda aprobación anterior caduca. Cambiar una cifra del perfil es un
   perfil nuevo (`aproximada@2`) y también caduca las aprobaciones. La huella por cuadrícula
   (`huella_encaje_hoja@1`) no cambia: su clase es constante y la fija su `formato`, que ya entra en
   la huella. Así las aprobaciones vigentes de la 3.ª se mantienen. Si una unidad por cuadrícula
   pudiera llegar a ser `aproximada`, su huella pasaría a `@2`.
5. **`encaje.json`.** Pasa a `encaje_hoja_renovacion@2` y `encaje_hoja_puntos@2`, con el bloque
   obligatorio `exactitud` (`clase`, `perfil`, `rmse_loo_m`). El lector (`FittedSheetSourcePort`)
   rechaza los `@1`, una clase ausente o fuera del conjunto y una clase que no corresponde al método.
   Nunca repite el valor.
6. **Regla de uso en #306.** Para una hoja `aproximada`, el recorte muestra «encaje aproximado
   (±<RMSE LOO> m)» y dibuja el trazado con un halo de esa anchura. Solo se admite «consta» o
   «no consta» si la persona anota que el trazado queda a más del doble del RMSE LOO de cualquier
   lindera dudosa. Si no, el único resultado posible es «no concluyente». Nada de esto va a `site/`.

### Consecuencias

- La hoja del polígono 12 de la 2.ª (5,01 / 4,47 / 6,06 / 7,82 m, 9 puntos) es aceptable como
  `aproximada`. Su aprobación sigue siendo humana (ADR 0047).
- Un encaje `aproximado` sirve para decir si un trazado consta o no en la hoja cuando está lejos de
  las linderas. No sirve para medir anchuras ni para afirmar desplazamientos de pocos metros.
- Cambia el sha256 del `encaje.json` de las unidades por cuadrícula, pero no su huella. Los
  `encaje.json` `@1` ya escritos se regeneran con `catastro-historico encaje --todas`.
- La salida del comando imprime la clase y los umbrales aplicados, y el resumen cuenta las unidades
  escritas por clase.
- Los umbrales de `aproximada` son absolutos: no se reescalan con la escala de la hoja. Si se
  encajan hojas a otra escala, se revisan en otra enmienda.
- Sin dependencia, proveedor ni coste nuevos.
