# ADR 0169 — Cruce de cauce: señal interna por tramo publicado (`cruce_cauce@1`) con la capa publicada de servidumbre, documento `cauces.json` calculado al empaquetar y tramos al final de la cola del backoffice

- Estado: propuesta (la acepta el fundador al aprobar la PR de la hija A)
- Fecha: 2026-12-25
- Historia: #1006 (madre). Hijas: A (señal y fichero interno), B (documento y armado), C (Worker).
- Sigue el patrón de señal interna de los ADR 0121, 0128 y 0165 y el de documento junto a los paquetes del ADR 0131 §2-§3. No cambia los ADR 0025, 0147 ni 0148.

## Contexto
Revisando el lote 1, el fundador encontró un tramo de unos 380 m de una vía pecuaria de Ciempozuelos sobre el Jarama con confianza alta: ni el camino del IGN ni Catastro pueden tener trazado sobre el agua, así que la discrepancia es estructural y se repetirá en cada tanda. Medido con la capa de servidumbre de cauces (#250, ADR 0072): 13 de 115 tramos de 28040, 0 de 76 de 28091 y 1 de 15 de 28147 tienen al menos la mitad del eje dentro de la franja. La confianza de `discrepancia_trazados@4` es determinista (ADR 0025 §6, ADR 0147) y se explica por su fórmula. El fundador decidió (2026-12-25) que estos tramos vayan al final de la cola con el motivo visible y sin tocar la confianza.

Tres hechos condicionan el diseño:
1. El backoffice revisa por `tramo_id` público. Los ids `ti-…` de `tramos-indicio` no llegan, y los tramos publicados ya salen recortados por la retirada (ADR 0128) y unidos (ADR 0133). La unidad tiene que ser la feature de la colección revisable.
2. El despliegue de cada hora del repo privado genera los paquetes de indicios desde `site/datos/` y no tiene `data/derived/` (ADR 0122, ADR 0131). En cambio, la capa de servidumbre está publicada en `site/datos/servidumbre_cauces/<ine>.geojson` (EPSG:4326, ADR 0072), y `revision-tanda` monta `publicar-capas` bajo `data/derived/revision/datos/` (ADR 0168 §4).
3. La franja incluye los 5 m de servidumbre de margen, por donde sí puede ir un camino legítimo. Basta tocarla para no ser nada: la regla tiene que exigir una fracción alta y una longitud mínima.

## Decisión
1. **Unidad y regla.** Por cada feature de la colección revisable de un municipio (lo publicado más lo retirado por revisión, ADR 0153: todo lo que está en el índice del backoffice), se proyectan sus líneas a EPSG:25830 (`MetricProjection`) y se miden con `LineAreaLengthPort` los metros dentro de la zona de cada cauce y de su unión. Una zona agrupa todas las franjas que tienen el mismo `nombre` (las que no tienen nombre forman otra zona), así que lo solapado en una confluencia cuenta una vez en la unión. Estado `cruce_cauce` si `metros_dentro / longitud ≥ 0,5` **y** `metros_dentro ≥ 50 m` (valores iniciales no validados, `umbral_validado: false`). Si no, `no`. `sin_datos` con motivo cerrado: `sin_capa` (el municipio no tiene capa publicada) o `sin_linea` (la feature no tiene líneas medibles). El cauce dominante es la zona con más metros dentro. Si hay empate, gana el nombre menor en orden de texto, y sin nombre va después. Método `cruce_cauce@1`: cada cambio de umbral o de regla sube la versión.
2. **Fuente de la capa: la publicada.** Se lee `<publicado>/servidumbre_cauces/<ine>.geojson` y su `.procedencia.json`: `site/datos` en el despliegue y en local, y `data/derived/revision/datos` en una tanda en revisión, que `revision-tanda` pasa a publicar también con `servidumbre_cauces`. El lector es estricto: lista blanca, ids `<ine>-<k>`, polígonos sin huecos y `redistribucion` publicable. La huella es el sha256 de los bytes del fichero. Se elige la publicada y no el derivado en EPSG:25830 para que el despliegue horario calcule la señal por sí mismo, sin transporte ni catálogo nuevo en el repo privado. La diferencia por los 6 decimales es de unos 0,1 m, despreciable frente a los umbrales.
3. **Fichero interno `cruce_cauce@1`.** El comando `cruces-cauce` (interno, sin red ni LLM) escribe `data/derived/cruces_cauce/interno/<ine>.json`, todo o nada. Lleva `formato`, `metodo`, `municipio`, `calculado_en`, `umbrales` {fraccion_minima, metros_minimos, validados: false, nota}, `capa` {estado, sha256, fuente, fecha_descarga, licencia} o `null`, `huella_indicios` (sha256 de `[tramo_id, huella_indicio@1]` de toda la colección revisable, con la función del ADR 0131 §1), `recuento` y un registro por tramo: `tramo_id`, `estado`, `motivo`, `longitud_m`, `metros_dentro` y `fraccion` (null en `sin_datos`) y `cauce` (solo en `cruce_cauce`). No lleva geometría, ids `ti-…`, ids de franja ni datos de parcela. Sirve para medir (CA3) y para la procedencia. No lo lee nada que publique o despliegue.
4. **Documento `cruces_cauce_backoffice@1`.** `paquete-indicios`, `preparar-despliegue-backoffice` y `revision-tanda` calculan la señal en el mismo proceso con el caso de uso de §1, sobre el mismo fichero del que salen los paquetes. Escriben `cauces.json` junto a `indice.json` solo si hay al menos un tramo `cruce_cauce`. Claves cerradas: `esquema`, `municipio`, `metodo`, `umbrales` {fraccion_minima, metros_minimos, validados}, `capa` {sha256, fecha_descarga} y `tramos` [{tramo_id, fraccion (2 decimales), metros_dentro y longitud_m (enteros), cauce (texto ≤ 120 o null)}], en el orden del índice. Sin la fecha de cálculo, para que la huella del despliegue no cambie cada día. Paquetes, índice y `huella_indicio@1` no cambian. Si la capa falta, no hay documento; si no vale, aviso fijo y tampoco hay documento. Nunca es un fallo: el despliegue de cada hora no cae por un dato accesorio (ADR 0131 §2). `armar-backoffice`, el lector del despliegue y la barrera de `subir-paquetes-revision` lo separan de los paquetes (lección de #746), lo validan con lista blanca y un tope de 200 000 bytes, y exigen que `tramos` esté contenido en el índice. Uno que no vale rechaza el armado.
5. **Cola y ficha.** En el Worker, con `CONFIG.cauces.activo`, la cola por municipio y la cola única del ámbito parten las filas de forma estable en tres grupos: el resto, los de cruce de cauce y, al final, los de calificativo informativo (#820). La clave va antes de la banda de confianza. La fila lleva el rótulo «Cruce de cauce», y la ficha, una sección con el motivo fijo del CA2, el cauce y los metros. `confianza` y `posicion` no cambian. Los textos van en `domain/watercourse_crossing_review_texts.py` y en su copia `TEXTOS_CRUCE_CAUCE` de `config.js`, con la marca `WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION`. Sin la marca vigente del fundador, `activo` es `false`: no se pide `cauces.json`, y cola y ficha quedan como antes byte a byte. Un test fija que la marca y el interruptor van a la par.
6. **Nada al visor ni a la evaluación.** La señal no entra en `site/`, en `confidence`, en `huella_indicio@1`, en `revision-indicios` ni en el kit de campo. Sin LLM.

## Alternativas descartadas
- **Bajar la confianza o sacar el tramo de la cola**: lo descartó el fundador. Reescribe un número determinista y un vado o un puente reales desaparecerían sin que nadie los viera.
- **Calcular sobre `tramos-indicio`** (EPSG:25830, ids `ti-…`): los ids no llegan al backoffice y los tramos publicados ya están recortados y unidos. Habría que reproducir la tubería de retirada.
- **Escribirlo en `publicar-discrepancias` y transportarlo por el repo privado como los cruces (ADR 0131 §1 y §4)**: añade otra fuente, otro catálogo, otra subida y un cambio de plantilla del privado, y se queda desfasado si no se sube. Aquí no hace falta porque la capa ya está publicada.
- **Una clave en `paquete_indicio@1` o en `indice.json`**: cambia todos los paquetes o el índice, y con ello el armado y el Worker de lo ya revisado (ADR 0131).
- **«Toca la franja» sin umbral**: los 5 m de margen dejarían marcados caminos legítimos que bordean el río.
- **Leer el derivado EPSG:25830 con un fichero transportado**: más precisión que no cambia ningún caso y un transporte más.

## Consecuencias
- Los municipios sin ningún cruce de cauce despliegan byte a byte lo de antes. Con alguno, la huella del despliegue cambia una vez.
- Un municipio sin capa de servidumbre publicada no tiene señal (`sin_capa`): se cuenta y se avisa. Publicar la capa es otra decisión (ADR 0072).
- El umbral se revisa con las primeras decisiones de la revisora sobre los tramos marcados (fuera de alcance).
- Coste 0 €. Unos KB por municipio y unos milisegundos de shapely por despliegue, sin dependencias ni proveedor nuevos.
- Riesgo residual: un camino real que va por la margen más de la mitad de su longitud se marcará como cruce. Se ve en la ficha y no se borra nada.

## Valores iniciales a revisar con el fundador
No bloquean el desarrollo. Son la marca de la PR de la hija C.
- `fraccion_minima` 0,5 y `metros_minimos` 50 m.
- Los textos de `TEXTOS_CRUCE_CAUCE`.

## Notas de la hija A (#1009)
- `WatercourseCrossingStore.write` recibe la lista de municipios y la fecha de cálculo, como `InfrastructureCrossingSink`, para que «todo o nada» valga entre municipios del mismo lote.
- En el fichero interno, `capa.estado` vale `publicada`; `longitud_m` va siempre (0 con `sin_linea`) y `cauce` solo en los `cruce_cauce` (null si el dominante no tiene nombre).
- Un municipio sin fichero publicado de indicios se cuenta como «sin indicios» y no escribe fichero; no es un fallo.


## Notas de la hija B (#1011)
- `cauces.json` sale de `BuildIndicioPackagesUseCase` con el mismo `AssessWatercourseCrossingsUseCase` de la hija A. `revision-tanda` lo monta igual y, además, publica `servidumbre_cauces` bajo `<salida>/datos/` y escribe el fichero interno de #1009 en `<salida>/cruces_cauce/`.
- El fundador aprobó el 2026-12-25, en sesión local, los textos de `TEXTOS_CRUCE_CAUCE` y los umbrales (0,5 y 50 m): `THRESHOLDS_VALIDATED` es `true` (`umbrales.validados` en el fichero interno y en `cauces.json`), `WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION` lleva su marca y `CONFIG.cauces.activo` es `true`. Un test exige que el interruptor y la marca vayan a la par y que la huella sea la de los textos de hoy. El método sigue siendo `cruce_cauce@1`: validar los umbrales no cambia la regla.
- La página del municipio del Worker no pasaba el interruptor a su cola de indicios (hueco de #1010): ahora pide `cauces.json`, ordena y rotula igual que la cola del ámbito.
