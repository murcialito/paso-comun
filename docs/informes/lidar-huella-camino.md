# ¿El LiDAR del IGN deja ver la huella de un camino arado? (historia #583)

Spike interno. No publica nada, no toca el motor (`src/parcel_intel/`) y no añade dependencias del paquete.

**Estado: pasado en local el 2026-12-05** (era `pendiente-local`). El fundador bajó a mano la hoja MDT02 0605-4 (#531); los casos los propuso Claude comparando las ortofotos de 1956 y 2023 y los aprobó el fundador; el análisis se pasó en su portátil. La recomendación de CA3 la decidió el fundador a la vista de los resultados.

## Qué se ha comprobado desde Actions (2026-12-05)

- El WCS del IGN (`servicios.idee.es/wcs-inspire/mdt`) responde sin captcha, pero solo da mosaicos de 25, 200, 500 y 1000 m y de 5 m (`Elevacion25830_5`). Con 5 m de celda no se resuelve un escalón o una caja de pocos metros: vale para probar la tubería, no la hipótesis.
- MDT02 (2 m), MDT01 y la nube LAZ salen del Centro de Descargas del CNIG, con reCAPTCHA. Ningún agente puede bajarlos.
- `docs/validacion/casos.json` **no** trae todavía ninguna geometría de tramo (`tramo_linea`) y sus casos no están en Colmenar de Oreja. Los casos de este spike son, por tanto, ejes digitalizados a mano por el fundador (o con su visto bueno) sobre las comparaciones 1956 frente a 2023 ya publicadas; el agente no los inventa.

## Método (`scripts/lidar_huella.py`)

1. Lee las hojas `*.asc` (ESRI ASCII, EPSG:25830) de `data/raw/lidar/`, cada una con `<hoja>.asc.procedencia.json` (`url`, `fecha_descarga`, `licencia` literal). Si falta algo, sale con 1 nombrándolo; nunca descarga.
2. Calcula el **sombreado** y el **relieve local** (MDT menos su media en un entorno de 25 m).
3. Por estaciones cada 5 m a lo largo del eje de cada caso, perfil perpendicular de ±15 m. **Contraste** = relieve local a ≤ 1,5 m del eje menos el de 4–8 m. **Rastro** = mediana del contraste en valor absoluto; **constancia** = fracción de estaciones con el mismo signo y ≥ 0,05 m.
4. **Nulidad**: lo mismo sobre copias del eje desplazadas ±20, ±40 y ±60 m (suelo sin camino). `razon` = rastro / máximo de la nulidad.
5. «Distingue» solo si todos los casos «hubo camino» tienen `razon` > 1 y constancia ≥ 0,6, y su mediana de `razon` supera la de los controles. Umbrales iniciales, **no validados**.

Salida (fuera de git): `data/derived/lidar_huella/<id>.png` (sombreado y relieve local con el eje) y `medidas.json`.

### Cómo pasarlo en local

1. Bajar las hojas del MDT02 que cubran los casos. El CNIG las sirve en GeoTIFF (`MDT02-ETRS89-HU30-<hoja>-COB2.tif`): el original va a `data/raw/lidar/originales/` y a `data/raw/lidar/` un recorte en ESRI ASCII sin remuestrear, cada uno con su `.procedencia.json`.
2. Escribir el fichero de casos (`lidar_casos@1`, 3–4 casos `hubo_camino_arado` y 2–3 `control_vivo`, eje en EPSG:25830, sin referencias catastrales ni titularidad).
3. `uv run python scripts/lidar_huella.py --casos <casos.json>`
4. Pegar aquí las imágenes y las tablas, anotar en `REGISTRY.md` la resolución real y la licencia leída, y quitar la etiqueta `pendiente-local` de la PR.

## Casos (hoja MDT02 0605-4, EPSG:25830)

Los ejes de los casos «hubo camino arado» son tramos publicados (`site/datos/discrepancias/`, formato `indicios_por_tramo@1`): vía pecuaria oficial sin camino actual del IGN ni camino de Catastro, con rastro de camino en la ortofoto de 1956 (AMS) y sin él en la de 2023 (PNOA). Los controles son caminos vivos, visibles en ambas: un tramo publicado y dos tramos de la red del IGN sin asfaltar en el mismo olivar que los casos, recortados a más de 100 m de cualquier caso para que no entren en su nulidad. Se descartaron tramos urbanizados, junto a la A-4 o por una vaguada (el relieve ajeno al camino falsearía la medida), y tramos que se solapan en km con otro caso. Fichero de casos (fuera de git): `data/derived/lidar_huella/casos.json`.

| Caso | Vía o camino | Rol |
|---|---|---|
| `98cc80fb8a8022c6` | Cañada de los Lanchares (2804304), km 3,6–4,8, Colmenar de Oreja | hubo camino arado |
| `ebb865a270301054` | Cañada de los Lanchares (2804304), km 1,5–3,1, Colmenar de Oreja | hubo camino arado |
| `d98fe38ea51076b0` | Cordel de Titulcia o de la Senda Galiana (2801301), km 0,0–0,8, Aranjuez | hubo camino arado |
| `7bdf718f248e72b7` | Cañada de Carabaña (2804305), km 1,0–1,8, Colmenar de Oreja | control vivo |
| `ign-280430225634` | Camino sin asfaltar del IGN (725 m tras el recorte) | control vivo |
| `ign-280430230923` | Camino sin asfaltar del IGN (600 m tras el recorte) | control vivo |

## Resultados

| Caso | Rol | Rastro (m) | Constancia | Nulidad máx. (m) | Razón |
|---|---|---|---|---|---|
| `98cc80fb8a8022c6` | hubo camino arado | 0,041 | 0,226 | 0,042 | 0,976 |
| `ebb865a270301054` | hubo camino arado | 0,037 | 0,211 | 0,050 | 0,746 |
| `d98fe38ea51076b0` | hubo camino arado | 0,047 | 0,340 | 0,052 | 0,904 |
| `7bdf718f248e72b7` | control vivo | 0,079 | 0,416 | 0,132 | 0,598 |
| `ign-280430225634` | control vivo | 0,156 | 0,607 | 0,069 | 2,256 |
| `ign-280430230923` | control vivo | 0,078 | 0,450 | 0,032 | 2,458 |

Mediana de la razón: casos 0,904; controles 2,256. **¿Distingue casos de controles?: no.** En los tres caminos arados el rastro a lo largo del eje no se separa del suelo sin camino (razón < 1, constancia ≤ 0,34). Los caminos vivos del IGN sí se ven (razón > 2), así que el método y la malla de 2 m detectan un camino que existe; el control de la Cañada de Carabaña queda por debajo porque su nulidad recoge el relieve de edificios y parcelas junto a la cañada.

Imágenes (sombreado a la izquierda, relieve local a la derecha, eje en rojo; obra derivada de MDT02-cob2 2015-2021 CC-BY 4.0 scne.es):

- `98cc80fb8a8022c6`: ![98cc80fb8a8022c6](lidar-huella-camino/98cc80fb8a8022c6.png)
- `ebb865a270301054`: ![ebb865a270301054](lidar-huella-camino/ebb865a270301054.png)
- `d98fe38ea51076b0`: ![d98fe38ea51076b0](lidar-huella-camino/d98fe38ea51076b0.png) — el hueco alargado junto al eje es el borde de la franja del cordel que sigue sin cultivar, no la huella del camino.
- `7bdf718f248e72b7`: ![7bdf718f248e72b7](lidar-huella-camino/7bdf718f248e72b7.png)
- `ign-280430225634`: ![ign-280430225634](lidar-huella-camino/ign-280430225634.png)
- `ign-280430230923`: ![ign-280430230923](lidar-huella-camino/ign-280430230923.png)

A ojo tampoco se ve el camino arado en el relieve de `98cc…` ni de `ebb865…`; el de los controles del IGN sí.

## Conclusión (CA3)

**Recomendación: ayuda visual en el backoffice.**

- Decisión del fundador (2026-12-05), a la vista de los resultados. Por la regla fijada antes de medir («si no se distingue de la nulidad, descartar»), los números apuntaban a **descartar** como señal: en la hoja 0605-4 el MDT02 no deja ver la huella de los tres caminos arados.
- Lo que sí queda probado es que el relieve local de 2 m marca con claridad los caminos vivos. Como ayuda visual, junto a las ortofotos, puede servir al revisor para confirmar que un camino existe o reconocer un resto de franja, sin que el motor lo use como señal.
- **Señal** automática: descartada con estos datos. Exigiría además un acceso reproducible al MDT02 (hoy, descarga manual con captcha por hoja) y umbrales validados con más casos.
- Límites de la medida: una sola hoja, tres casos y tres controles, todos en olivar o labor de secano; el eje es el de la cartografía de la IDEM, que puede ir desplazado unos metros respecto al camino antiguo (el contraste se mide a ≤ 1,5 m del eje). Calcular el relieve es barato (numpy, segundos por hoja).
