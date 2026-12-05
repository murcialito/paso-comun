# ¿El LiDAR del IGN deja ver la huella de un camino arado? (historia #583)

Spike interno. No publica nada, no toca el motor (`src/parcel_intel/`) y no añade dependencias del paquete.

**Estado: pendiente-local.** Las hojas del MDT02 con captcha las baja el fundador a mano (#531) y el análisis se pasa en su portátil. Este informe fija el método y deja las tablas por rellenar; la conclusión de CA3 es **provisional** hasta entonces.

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

1. Bajar las hojas del MDT02 que cubran los casos y dejarlas en `data/raw/lidar/` con su `.procedencia.json`.
2. Escribir el fichero de casos (`lidar_casos@1`, 3–4 casos `hubo_camino_arado` y 2–3 `control_vivo`, eje en EPSG:25830, sin referencias catastrales ni titularidad).
3. `uv run python scripts/lidar_huella.py --casos <casos.json>`
4. Pegar aquí las imágenes y las tablas, anotar en `REGISTRY.md` la resolución real y la licencia leída, y quitar la etiqueta `pendiente-local` de la PR.

## Resultados (por rellenar en local)

| Caso | Rol | Rastro (m) | Constancia | Nulidad máx. (m) | Razón |
|---|---|---|---|---|---|
| _pendiente_ | hubo camino arado | | | | |
| _pendiente_ | control vivo | | | | |

Imágenes: _pendientes_. ¿Distingue casos de controles?: _pendiente_.

## Conclusión (CA3, provisional)

**Recomendación: ayuda visual en el backoffice.**

- Con 5 m de celda (lo único que se baja sin captcha) la hipótesis no se puede probar; con 2 m el escalón se ve, pero cada hoja es una descarga manual con captcha, así que no se puede procesar por lotes todo el ámbito sin un cambio de acceso a los datos. Una **señal** automática (esbozo para el ADR 0039) exige ese acceso reproducible y umbrales validados contra casos reales: hoy no hay ninguna de las dos cosas.
- **Descartar** sería prematuro: el relieve local es barato de calcular (numpy, segundos por hoja) y, si el rastro se ve en las imágenes, ayuda al revisor humano sin entrar en el motor.
- Se confirma o se cambia con los números de la tabla: si `razon` > 1 y constancia ≥ 0,6 en todos los casos y los controles quedan por debajo, subir a «señal»; si no se distingue de la nulidad, «descartar».
