# 0134. Usabilidad del backoffice: portada por municipio con mapa, centro de cada caso en los índices de paquetes, lectura de la nota propia, imágenes de revisión para los indicios sin ventana y calificativo «estrechamiento: requiere deslinde»

- Estado: aceptado
- Fecha: 2026-12-11
- Historia: #760
- Relacionados: ADR 0078, 0080, 0086, 0089, 0092, 0097, 0107, 0122, 0123, 0127, 0129, 0133

## Contexto

Revisando Villaconejos, el fundador se perdió en el backoffice: la cola de candidatos pinta el municipio por su código INE, no hay forma de elegir un caso en el mapa, el motivo de un rechazo propio no se vuelve a ver y muchas fichas de indicio salen sin ortofotos. El motivo está guardado en R2, en el cuerpo de la decisión, pero ninguna ruta lo devuelve. Los indicios publicados llevan como mucho una ventana con dos épocas, y la mayoría ninguna (ADR 0092 y 0097: el visor solo enseña lo mínimo de un indicio no revisado). Desde #567 los indicios son la cola principal de revisión. Con más municipios, una página por colección con todos los municipios no escala. Además, el fundador necesita marcar, al aprobar, los indicios bien fundados cuyo problema es un estrechamiento de la franja, que solo resolvería un deslinde. Hoy eso solo cabe en la nota libre, que no se cuenta ni llega a `curated/`.

## Decisión

1. **Portada y municipio.** `/` es una portada con buscador (comunidad, provincia, municipio o código INE, sin tildes ni mayúsculas) sobre una tabla estática de municipios en `config.js`. `municipio.html` tiene las pestañas «Indicios» y «Tramos a verificar» (las colas de hoy) y una vista de mapa. El estado (municipio, pestaña, vista, zona y caso elegido) va en la URL, validado. La ficha vuelve a ese estado. `indicios.html` redirige a la portada.
2. **Centro por caso.** Las entradas de `indice_paquetes@1` y `indice_paquetes_indicios@1` ganan la clave opcional `centro = [lon, lat]` (5 decimales), el punto a mitad de longitud del tramo. Para los candidatos se mide en EPSG:25830 y se pasa a WGS84. Para los indicios se calcula sobre la geometría publicada (equirrectangular local): es un marcador, no una medida. No entra en ninguna huella, no cambia ningún id ni sube el esquema. Los lectores ignoran la clave y un índice sin ella sigue valiendo (la vista de mapa lo avisa y se queda en la lista). Convive con `origenes` (ADR 0133).
3. **Nota propia.** `GET /api/mi-nota` y `GET /api/indicios/mi-nota` (municipio e id) devuelven solo la última decisión de quien pregunta, con su nota si la tiene. Hacen una lista del prefijo del caso y, si hay nota, una sola lectura del objeto. Requieren permiso de decidir. La identidad de servicio no puede usarlas. Los errores llevan un código fijo. La nota de otra persona nunca sale antes de exportar (ADR 0089). No se añade la nota a `mis-decisiones`: costaría una lectura de R2 por decisión.
4. **Imágenes de revisión.** `paquete-indicios` añade al paquete interno (`paquete_indicio@1`, fuera de `propiedades` y de la huella) el bloque `imagenes_revision` (`imagenes_revision@1`), solo cuando la feature publicada no trae ninguna ventana. Ventanas con `comparison_windows` del tramo en EPSG:25830. Si el tramo es largo, las cuatro primeras y `recortado`. Una imagen por franja de `COMPARISON_SLOTS` con el primer vuelo de la franja y la URL canónica del manifiesto (`comparison_window_url`), sin red al construir y sin elegir por disponibilidad: lo que no cubre un vuelo sale «Imagen no disponible». Extiende el ADR 0092 solo en el backoffice: el visor y el fichero publicado no cambian.
5. **Textos.** Los rótulos de interfaz van sin marca. El glosario de términos técnicos y los avisos de las imágenes de revisión explican la evidencia: llevan marca del fundador por huella en `config.js` y un interruptor, sin bloquear el armado (patrón de #682). Sin marca, la ficha queda como antes.
6. **Aviso de principio.** «Indicio a verificar, no es un dictamen…» pasa a ser una línea pequeña con icono, con el texto íntegro siempre visible, en todas las páginas. Un test lo exige.
7. **Calificativo de la aprobación de un indicio** (ampliado por #820: ver la nota al final de este punto). Una aprobación de indicio puede llevar `calificativos` de una lista cerrada, con un valor inicial, `estrechamiento_requiere_deslinde`. Es el caso en que el indicio está bien fundado pero lo que se ve es un estrechamiento de la franja, que solo resolvería un deslinde. Se admite solo con `aprobado` y solo en indicios. Viaja en el cuerpo y en los metadatos de la decisión en R2, en `mis_decisiones_indicios@1` y en `exportacion_indicios@1`, como clave opcional sin cambio de esquema. Llega a `curated/indicios/<ine>/revisiones/<alias>.json` como clave opcional `calificativos` de la entrada, con `importar-decisiones-indicios`. `revision-indicios` lo cuenta y lo lista (`--calificativo`). No entra en ninguna huella ni en la resolución de la doble revisión. En el estado de un tramo cuenta si lo lleva alguna aprobación vigente de las que fijan el estado. Es interno: no se publica (ni en la marca pública del ADR 0129 ni en el visor, el kit o el GPX) y no lleva texto libre ni dato de titularidad. Se distingue de `no_comprobable` del campo (ADR 0123), que significa «no se pudo ver».

   *Nota (#820, 16-12-2026, aprobada por el fundador).* La lista pasa a cuatro valores: `estrechamiento_requiere_deslinde` (rotulado en interfaz «Estrechamiento de la franja», válido también con la vía deslindada), `desplazado_transitable` (trazado desplazado respecto al oficial pero transitable) y `acceso_dificil_sin_ocupacion` (obra o desnivel que dificulta el paso sin ocupación; se descarta «desuso» porque suena a veredicto jurídico) y `desdibujado_sin_ocupacion` (el camino se ha ido desdibujando con el tiempo, sin ocupación). Los tres últimos son informativos, de prioridad baja: `revision-indicios` y la cola del backoffice los ponen al final sin cambiar el orden del resto. Siguen internos, fuera de toda huella y de lo publicado; su capa pública es la historia #825. El dossier no ordena indicios hoy.

   *Nota (#825, 17-12-2026, ADR 0145).* Enmienda acotada de «es interno»: la pertenencia a la capa informativa y su texto aprobado se publican desde #825 (clave `informativo` de la feature y capa `discrepancias_informativas` del visor, desmarcada); el identificador del calificativo sigue interno, y `estrechamiento_requiere_deslinde` no se publica de ninguna forma.

   *Nota (#839, 21-12-2026, ADR 0156).* Desde el ADR 0156 la colección de tramos a verificar admite los tres calificativos informativos, pero solo con un rechazo (`decision@2`); aquí siguen solo con la aprobación de un indicio. Cada colección declara qué decisión admite calificativo (`decisionCalificable`).

8. **Interfaz sin popups.** El mapa del municipio no usa `bindPopup` ni `setContent` (la prueba estática de #394 CA11 los prohíbe, porque meten HTML). Pinchar un marcador rellena una tarjeta al lado del mapa (debajo en móvil) con el rótulo, el estado, la confianza y el enlace a la ficha, y deja el marcador resaltado. Los marcadores son `divIcon` con un nodo construido con `createElement`: forma y texto además del color, para no depender de él. La franja de fuentes de la ficha y el resumen técnico se pliegan tras un botón con `aria-expanded`. El resumen en lenguaje llano va antes de la caja de decisión, en el DOM y en pantalla.

## Consecuencias

- Revisar escala por municipio y se puede elegir en el mapa sin tocar ids, huellas ni decisiones.
- El paquete de indicio gana un bloque y el índice una clave: la lista blanca de ambos crece y las fixtures se regeneran.
- Una ficha con decisión propia hace una petición más (1–2 operaciones de R2).
- Las imágenes de revisión no las ha mirado una persona y pueden salir en blanco si un vuelo no cubre; el aviso lo dice. No se publican.
- Un municipio nuevo exige una fila en la tabla de `config.js`; un test la compara con `cadastre_codes`.
- `curated/indicios/` y las exportaciones de indicios admiten una clave opcional más. Los ficheros de antes se leen igual. Un calificativo nuevo es un valor más de la lista cerrada y requiere una historia propia. Llevar los estrechamientos a un dossier o a una solicitud de deslinde queda para después: hoy solo se cuentan y se listan.

## Alternativas descartadas

- Construir las URL WMS en el navegador desde la geometría WGS84: obligaría a proyectar a EPSG:25830 en JS o a pedir EPSG:4326 a dos servicios con orden de ejes distinto, y duplicaría la rejilla de ventanas que ya está probada en el dominio.
- Devolver la nota en `mis-decisiones`: una lectura de R2 por decisión propia; choca con el límite de subpeticiones.
- Meter las imágenes de revisión en el fichero publicado: contradice el ADR 0092 (lo publicado de un indicio no revisado es lo mínimo).
- Esconder el aviso de principio tras un icono: el principio exige que se lea siempre.
- Un tercer estado `estrechamiento` junto a `aprobado`/`rechazado`: cambiaría la resolución de la doble revisión, la importación y la marca pública. El indicio sí está bien fundado, así que es una aprobación con matiz.
- Buscar el estrechamiento en la nota libre: no se puede contar, y la nota no llega a `curated/`.
- Reutilizar `no_comprobable` del campo: significa otra cosa («no se pudo ver»).
