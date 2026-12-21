# ADR 0155 — Bloque público `recorrido`: tabla de vuelos por fichero, ventanas compactas alineadas con `imagenes_comparacion`, convivencia con «antes y ahora» y avisos nuevos de las imágenes de los indicios

- Estado: aceptada
- Fecha: 2026-12-21
- Historia: #861 (hija B de #859), partida en dos hijas: #879 (tramos a verificar, que crea este ADR) y #880 (indicios y avisos). Consumidor: #862 (reproductor). Amplía los ADR 0049, 0092, 0097 y 0152; toca la lista blanca del ADR 0146 solo por los textos aprobados.
- Número: 0155, el siguiente libre al crearlo (`main` llegaba al 0152; 0153 está en la PR #873 y 0154 en la PR #874; lección de #313).

## Contexto
El ADR 0152 dejó la serie completa de vuelos de cada municipio en un manifiesto interno v3 (`data/derived/comparacion_serie/<ine>.json` y `comparacion_serie_indicios/<ine>.json`), con las mismas ventanas, ids y trazo que el v2. El fundador decidió el 2026-12-21 (#859, #861):
- la serie sale en **todos** los tramos, también en los indicios sin revisar;
- **no hay estado por vuelo** ni anotación manual: cada vuelo sale con su imagen y nada más;
- dos avisos nuevos para las imágenes de los indicios, aprobados tal cual (comentarios de #861 `issuecomment-7912241745` y `issuecomment-7915886867`).

El peso importa (#875 y sus hijas #876–#878). Medido el 2026-12-21: hoy cada imagen publicada ocupa ≈ 680 B, de los que ≈ 330 B son la URL del `GetMap`. Si se publicara una entrada completa por vuelo y ventana, como hace `imagenes_comparacion`, se añadirían ≈ 1,2 MB en 5 municipios (+40 % en candidatos e indicios).

## Decisión
1. **Forma compacta dentro del propio GeoJSON**, sin fichero aparte.
   - **Colección** (`FeatureCollection.properties.recorrido`): `{"politica": "imagenes_comparacion v3", "vuelos": [...]}`.
     - `vuelos` es la serie del municipio (`serie.vuelos` del manifiesto v3 de ese fichero), en su orden (cronológico).
     - Cada vuelo lleva `periodo`, `resolucion_m`, `atribucion` («Obra derivada de …», de `FLIGHTS`), `texto_alternativo`, `plantilla_url` y, si la fuente lo exige, `aviso_fuente` (IDEM).
     - La tabla depende solo del manifiesto, no de qué tramos se publican: una alta o una baja de un tramo no la cambia (ADR 0146).
   - **Feature** (`properties.recorrido`): una lista de ventanas `{"encuadre": "<min_x>%2C<min_y>%2C<max_x>%2C<max_y>", "vuelos": [i, j, …]}`.
     - `vuelos` son los índices, estrictamente crecientes, de los vuelos de la tabla que tienen imagen en esa ventana.
     - Un vuelo `sin_cobertura` en la ventana no figura.
   - **Alineación.** La ventana *k* de `recorrido` es la ventana *k* de `imagenes_comparacion`: mismo `ancho_px`, `alto_px` y `trazo_px`, que no se repiten.
     - En los tramos a verificar, la lista de ventanas de `imagenes_comparacion`.
     - En los indicios, `imagenes_comparacion.ventanas`: 0 o 1 ventana; sin ventana, `recorrido: []`.
   - **URL.** Se obtiene de `plantilla_url` sustituyendo `{encuadre}`, `{ancho}` y `{alto}`. El sink comprueba, para cada vuelo de cada ventana, que el resultado es **exactamente** `comparison_window_url(ventana, vuelo)`, la URL que pidió la caché y que el lector v3 ya exige.
   - **Peso.** La plantilla vive en `adapters/comparison_windows/router.py` (`comparison_url_template`, `fill_url_template`), junto a la URL canónica. Coste: ≈ 100 B por ventana más ≈ 450 B por vuelo de la tabla y fichero, unos 70–90 kB en los 5 municipios. Con gzip, mucho menos: las plantillas se repiten.
2. **«Antes y ahora» convive con `recorrido`.** El bloque `imagenes_comparacion` de los indicios (`ventana_antes_ahora v2`, ADR 0092/0097) y el de los tramos a verificar (ADR 0049) **no cambian**: ni forma, ni selección, ni bytes, salvo el texto del aviso de los indicios (§4). La ficha actual del visor, el dossier y la lista blanca de republicación siguen leyendo lo de siempre. El reproductor (#862) lee `recorrido`. Retirar «antes y ahora» sería otra historia, con su ADR.
3. **Indicios: la ventana del recorrido es la de «antes y ahora».** El ADR 0097 elige una ventana por tramo publicado. El recorrido de ese tramo usa **esa misma ventana**, buscada en el v3 por igualdad de `OrthophotoWindow`.
   - La elección se extrae de `build_indicio_images` a una función pura, `indicio_window_choice(stretch, comparison, selection) -> int | None`, que usan las dos.
   - Antes de elegir, el v3 entero del indicio se comprueba contra el v2: mismo estado, mismas ventanas y mismo trazo en píxeles. Una imagen v3 mala en cualquier ventana hace fallar el indicio, como en el v2.
   - Un indicio retirado en parte (#416) lleva el recorrido de cada tramo que queda publicado.
4. **Avisos de las imágenes de los indicios.** Cambian los valores de dos constantes, cada una con su marca nueva:
   - `INDICIO_IMAGES_WARNING` pasa a «Este indicio no ha sido revisado por una persona. Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas un corte del camino.». Su `INDICIO_IMAGES_TEXT_VALIDATION` lleva fecha 2026-12-21, la URL `…/issues/861#issuecomment-7912241745` y la huella nueva.
   - `INDICIO_IMAGES_WARNING_REVIEWED` pasa a «Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas un corte del camino.». `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` lleva fecha 2026-12-21, la URL `…/issues/861#issuecomment-7915886867` y la huella nueva del conjunto (las marcas de #735 no cambian).
   - Los textos viejos desaparecen de todo fichero publicado. Como todo indicio de un municipio sale con `recorrido` (§6), no hay un caso en que el aviso nuevo sea falso.
   - El aviso sigue en `imagenes_comparacion.aviso` (un solo sitio por feature) y vale para los dos bloques.
   - `site/config.js` (`textos.avisoImagenesLimitadas` y `textos.revisionIndicios.avisoImagenes`) se cambia en la misma PR: el visor exige coincidencia literal (lección de #456).
   - La lista blanca de la republicación (`_APPROVED_WARNINGS`, ADR 0146) importa las constantes, así que sigue con «sus dos textos aprobados» sin código nuevo.
5. **Procedencia.** El `.procedencia.json` gana un bloque `recorrido` con `politica` (`imagenes_comparacion v3`), `servidores` (lista blanca: IGN histórico e IDEM), `alojadas_en_el_sitio: false`, `vuelos` (los periodos de la tabla), `excluidos` y `atribucion`.
   - `excluidos` lleva, una vez por fichero, los vuelos de `serie.excluidos`: `{"periodo", "motivo", "ventanas_probadas"}`. **No van al GeoJSON**: el visor no los necesita.
   - El bloque `imagenes_comparacion` del `.procedencia.json` sigue en v2, sin cambios.
   - `fuentes` lleva una fuente por `(origen, servidor, periodo)` de todas las imágenes publicadas de los dos bloques, con su fecha de descarga más reciente (`image_sources`).
   - La `atribucion` de la colección y la `fecha_descarga` de la procedencia de la capa (y de `indice.json`) cuentan también las imágenes del recorrido.
6. **Todo o nada por municipio.** Sin manifiesto v3, o con un v3 de otro municipio, de otra política, con otros huecos o incoherente con el v2 (otro estado, otras ventanas, otro trazo, un tramo publicado ausente), falla el municipio entero sin escribir, con un motivo fijo y el comando que lo arregla (`imagenes-serie` o `imagenes-serie-indicios`). No hay un modo «sin recorrido».
7. **Última barrera en los sinks.**
   - Listas cerradas: `RECORRIDO_KEYS = ("politica", "vuelos")`, `RECORRIDO_FLIGHT_KEYS` (+ opcional `aviso_fuente`), `RECORRIDO_WINDOW_KEYS = ("encuadre", "vuelos")`.
   - Índices enteros, en rango y estrictamente crecientes.
   - Servidor de la plantilla en la lista blanca.
   - Ninguna clave `estado`, `nota`, `usuario`, `fecha` ni `huella` dentro de `recorrido`.
   - Cada fallo lanza `ValueError` con un motivo fijo.
   - La publicación no lee `curated/candidatos/<ine>/observaciones.json` para el recorrido.
8. **Republicación (ADR 0146).** La entrada de publicación gana `comparacion_serie/<ine>.json` (opcional, con los candidatos) y `comparacion_serie_indicios/<ine>.json` (obligatorio). `republicar-decisiones` los pasa a los dos comandos. La lista blanca no cambia: `recorrido` no depende de las decisiones.

## Alternativas descartadas
- **Una entrada completa por vuelo y ventana** (URL, atribución y texto alternativo, como `imagenes_comparacion`): ≈ +1,2 MB en 5 municipios y ≈ +0,25 MB por municipio nuevo; no cabe en el presupuesto de 150 kB.
- **Un fichero aparte por municipio, cargado al abrir el reproductor**: no pesa nada al abrir el mapa, pero añade dos rutas publicadas por municipio con su procedencia, su índice y su entrada en la lista blanca de republicación y en la huella `huella_publicado`. Además rompe la unidad «un tramo, un feature con toda su evidencia». Con la forma compacta, la diferencia (≈ 15 kB por municipio, mucho menos con gzip) no lo justifica. Si #875 lo pide más adelante, la forma de la ventana no cambia: solo se mueve.
- **Que el visor componga la URL del `GetMap`** con el nombre de capa y los parámetros: duplica en JavaScript la tabla de capas del adapter. La plantilla es un texto opaco, verificado por el sink.
- **Sustituir «antes y ahora» por `recorrido`**: cambia la ficha, el dossier y la lista blanca, y deja el visor sin imágenes hasta #862.
- **Elegir para el recorrido del indicio la ventana con más vuelos**: el reproductor y la ficha mostrarían encuadres distintos del mismo tramo.
- **Declarar los vuelos excluidos en el GeoJSON** o en cada ventana: ruido sin uso en el visor (ADR 0152 ya los declara una vez por municipio).
- **Estado por vuelo** (`visible`/`no_visible`/`no_concluyente`): descartado por el fundador (sin anotación manual).

## Consecuencias
- Candidatos e indicios ganan ≈ 70–90 kB en disco en los 5 municipios (presupuesto: 150 kB, comprobado en la PR con datos reales).
- Orden de la tubería: `imagenes-comparacion` → `imagenes-serie` → `publicar-candidatos`, e `imagenes-comparacion-indicios` → `imagenes-serie-indicios` → `publicar-discrepancias`. Hasta el lote real contra el IGN (≈ 35 min), la publicación de esos municipios falla con el motivo y el comando.
- `NOTICE` gana las atribuciones de obra derivada de PNOA 2012, 2015, 2018, 2021 y 2024. `site/config.js` no las necesita: la atribución viaja en cada vuelo de la tabla.
- Hasta que el fundador vuelva a subir las entradas con los manifiestos v3, `republicar-decisiones` deja los municipios sin publicar, con su motivo: es seguro, no publica nada.
- Las frases «Sin cambios» y «Sigue sin verse» de #862 presuponían un estado por vuelo que no existe: el reproductor solo tiene año, imagen y atribución.
- Sin dependencias nuevas, sin proveedor nuevo, sin red al publicar y sin LLM.

## Alcance de cada hija
- **#879** implementa §1, §2 (sin tocar nada), §5, §6, §7 y §8 para los tramos a verificar (`publicar-candidatos`), el `NOTICE` y el miembro `comparacion_serie` de la entrada. También admite `recorrido` en la lista de propiedades de la capa `candidatos` del kit de campo y del GPX (`domain/kit_campo.py`, `site/gpx.js`): se admite y no se exporta.
- **#880** implementa §3 y §4 para los indicios (`publicar-discrepancias`), los dos avisos nuevos, `site/config.js`, el miembro `comparacion_serie_indicios` y el lote real con la medición del peso.

## Precisiones de #880 (indicios)
- En una feature unida por fuente de contraste (ADR 0133), el `recorrido` sigue a las imágenes (`images_origin`): misma ventana que su «antes y ahora».
- `recorrido` se admite en la lista blanca del kit de campo y del GPX (no se exporta) y se excluye del paquete del backoffice: la revisión es ciega a la serie de vuelos.
- Los motivos de error del v3 de indicios se reescriben a `imagenes-serie-indicios` (`_for_indicios`); un fichero v3 ilegible añade «ejecuta imagenes-serie-indicios».
- El lote real (`imagenes-serie --ambito` e `imagenes-serie-indicios --ambito`), la regeneración de `site/datos` y la medida de peso (≤ 150 kB) quedan para el paso local; el orden exacto está en `docs/comandos.md` (`publicar-discrepancias`).
