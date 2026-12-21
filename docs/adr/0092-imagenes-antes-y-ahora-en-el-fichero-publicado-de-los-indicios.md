# ADR 0092 — Imágenes «antes y ahora» en el fichero publicado de los indicios: una ventana, dos épocas, aviso aprobado y todo o nada

- Estado: aceptada
- Fecha: 2026-12-01
- Historia: #456 (feature #447, épica #5). Consumidor: #457 (visor). Aplica los ADR 0042, 0049, 0052 y 0057; amplía el ADR 0057 §8.

Numeración: el diseño lo proponía como 0086. `main` llega a 0090 y la PR abierta #466 usa 0091, así que pasa al 0092,
el siguiente al mayor de `main` y de las PR abiertas (lección de #354).

## Contexto

Los tramos a verificar aprobados publican todas sus ventanas y franjas (ADR 0049). Los indicios
(#94) son automáticos y sin revisión humana, y solo llevaban la tabla de convergencia (ADR 0057).
El fundador decidió el 2026-12-01 (#447) dos niveles: en el indicio, pocas imágenes («antes y
ahora») con un aviso; todo lo disponible, solo tras revisión humana. El manifiesto de los
indicios (#314) ya existe y `publicar-discrepancias` ya lo lee para la tabla.

## Decisión

1. **Selección en el dominio** (`domain/indicio_images.py`, solo stdlib, sin red):
   - épocas fijas: franjas `1956-1957` (AMS) y `reciente` (PNOA 2023) de `COMPARISON_SLOTS`;
   - ventana: la de mayor longitud de trazo entre las que tienen las dos épocas; si ninguna las
     tiene, la de mayor longitud con lo que haya y las franjas que faltan declaradas «sin
     cobertura de ese vuelo»; en empate, la primera del manifiesto;
   - longitud de trazo de una ventana = longitud en metros (EPSG:25830) del tramo (`image_axis`
     del registro interno) recortado al rectángulo cerrado de la ventana (Liang–Barsky por
     segmento), redondeada a 0,01 m. Las ventanas se solapan por el margen de 50 m (ADR 0042 §2);
     no se corrige.
   - El criterio se versiona: `ventana_antes_ahora v1`. Cambiar las épocas o la regla sube la versión.
2. **Validación igual que los candidatos.** Antes de elegir se comprueba el manifiesto entero del
   indicio con las funciones de ADR 0049 (`check_comparison_coherent` y `publish_window`:
   coherencia exacta con el tramo, franjas completas, sin `fallo`, vuelo, periodo, resolución,
   atribución, licencia y redistribución de cada imagen, en todas las ventanas). La URL la cierra
   el lector (ADR 0049 §2).
3. **Forma publicada.** Cada feature de `discrepancias/<ine>.geojson` gana `imagenes_comparacion`,
   un objeto con lista cerrada `aviso`, `ventanas` (cero o una, cada una con la forma de ADR 0049
   §1 y solo las dos franjas) y `no_disponible` (`null` o «Imagen no disponible»). La colección
   gana `comparacion` (`politica`, `seleccion`, `servidas_por`, `no_disponible`; sin huecos) y el
   `.procedencia.json` el bloque `imagenes_comparacion` (selección, criterio, franjas, periodos,
   política, aviso, servidores, `alojadas_en_el_sitio: false`, atribuciones) y una fuente por
   vuelo publicado. La fecha de la procedencia de la capa es la más reciente entre la evidencia y
   las imágenes publicadas. La serialización de la ventana se mueve a
   `adapters/published_layers/comparison.py` y se comparte con candidatos sin cambiar sus bytes.
4. **Aviso aprobado** (literal del fundador, #447): constante `INDICIO_IMAGES_WARNING` con
   `INDICIO_IMAGES_TEXT_VALIDATION` (fecha, URL del comentario, sha256 de la huella). Si la huella
   no coincide, el dominio y el sink se niegan a publicar («el aviso de las imágenes no tiene el
   visto bueno del fundador», sin repetir el texto).
5. **Todo o nada, con la excepción de ADR 0057 §4.** Sin manifiesto, manifiesto de otra política,
   tramo ausente o incoherente, `fallo` o imagen fuera de la lista blanca: falla el municipio, sin
   escribir, con `indicio <public_id>: imágenes de comparación: <motivo>` (nunca el `record_id`).
   Un `tramo_demasiado_largo` publica el bloque sin ventanas, con «Imagen no disponible». Una
   ventana sin ninguna de las dos imágenes NO es fallo: se publica con las dos omisiones declaradas
   (a diferencia de un tramo a verificar, ADR 0049 §6), porque un indicio no se ha aprobado con
   esas imágenes a la vista y ocultarlo sería peor.
6. **Kit y GPX.** `publicar-kit-campo`, QField y `site/gpx.js` admiten `imagenes_comparacion` en
   los indicios y no lo exportan.
7. **Sin port nuevo.** `PublishDiscrepanciesUseCase` recibe el mismo `ComparisonManifestSource`
   que la tabla; el paso de imágenes va después de la tabla para no cambiar sus mensajes (un
   manifiesto que ya rompe la tabla sigue fallando con el mensaje de la tabla).

### A revisar con el fundador (no bloquea)
- El texto alternativo «Ortofoto de <periodo> con el indicio marcado» (en candidatos dice «tramo
  a verificar», que en un indicio exageraría su estado). No entra en la huella del aviso.
- Que una ventana sin ninguna de las dos imágenes se publique vacía y declarada en lugar de
  hacer fallar el municipio.

### Alternativas descartadas
- **Elegir la ventana de mayor discrepancia**: depende del criterio de discrepancia y de las capas;
  el fundador eligió la más larga, determinista.
- **Medir la longitud en `trazo_px`**: lleva todas las partes del tramo, también las de fuera de la
  ventana; recortarlo en píxeles da lo mismo con redondeos peores.
- **Pedir al manifiesto solo dos franjas**: cambia #314 y la política v2; el manifiesto completo ya
  existe y sirve a la tabla.
- **Publicar los huecos de la serie**: con dos épocas, el hueco es 1958–2022 y lo explica el aviso.
- **Un port nuevo que devuelva el manifiesto ya comprobado desde la tabla**: acopla la tabla y las
  imágenes; leer dos veces un JSON local cuesta milisegundos.

## Consecuencias
- Orden sin cambios: `discrepancias` → `imagenes-comparacion-indicios` → `publicar-discrepancias`.
- Los ficheros de indicios crecen unos 2–4 kB por indicio; el tope de 3.000.000 bytes no cambia.
- El visor ignora el bloque hasta #457 (`fichaComparacion` exige una lista).
- Sin dependencias nuevas, sin proveedor nuevo, sin coste recurrente, sin red al publicar y sin LLM.

## Enmienda del 2026-12-21 (historia #860)
El ADR [0152](0152-serie-completa-de-vuelos-en-las-imagenes-de-comparacion-manifiesto-v3-y-enmienda-del-adr-0092.md) (`0152-serie-completa-de-vuelos-en-las-imagenes-de-comparacion-manifiesto-v3-y-enmienda-del-adr-0092.md`) sustituye el principio «en el indicio, pocas imágenes; todo lo disponible, solo tras revisión humana»: por decisión del fundador del 2026-12-21 (#859), la serie completa de vuelos se publicará en todos los tramos, revisados o no. Se mantiene todo lo demás de este ADR (validación de cada imagen, listas blancas, todo o nada, `alojadas_en_el_sitio: false`, `ventana_antes_ahora`). La historia #860 no cambia los bytes de ningún fichero publicado ni el aviso `INDICIO_IMAGES_WARNING` ni su huella; el recorrido no se puede publicar en un indicio sin revisar (#861) hasta que haya un aviso nuevo aprobado por el fundador. Detalle en la sección «Enmienda del ADR 0092» del ADR 0152.
