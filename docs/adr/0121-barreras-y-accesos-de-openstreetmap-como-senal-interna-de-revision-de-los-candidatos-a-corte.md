# ADR 0121 — Barreras y accesos de OpenStreetMap como señal interna de revisión de los candidatos a corte: descarga local por Overpass sin etiquetas, distancia al borde de la franja y confianza de revisión aparte

- Estado: aceptada
- Fecha: 2026-12-05
- Historia: #622 (hijas #643, #644, #645). Verificación de fuente: #589. H6 del ADR 0039.
- Ampliado por el ADR 0171 (viales de OSM como señal interna por tramo, descarga local por clase en `data/raw/osm_viales/`).
- Amplía el ADR 0039 sin cambiarlo. Respeta los ADR 0035 (ODbL fuera del mapa), 0047 (huella de revisión), 0062 (corroboración) y 0065 (prioridad aparte de la confianza).

## Contexto

El ADR 0039 preveía como H6 una señal de barreras y `access=private` de OpenStreetMap. #589 verificó la fuente: licencia ODbL, Overpass saturado desde CI y Geofabrik inaccesible. El 2026-12-05 el fundador pasó en local los recuentos y las distancias de los 7 municipios y decidió: señal **interna**, comando **local** contra Overpass por término, con pausa, `User-Agent` genérico y caché cruda inmutable en `data/raw/osm/`, sin PBF. Decidió también que `access=private|no` pesa menos que `gate` y `fence` y que la señal solo corrobora un candidato que ya existe.

La `confidence` del candidato se publica en palabras (ADR 0048) y entra en la huella de revisión (ADR 0047). Una corroboración no crea, quita ni mueve tramos, así que no cambia cobertura ni precisión (ADR 0062 §7).

## Decisión

1. **Proveedor y canal.** Overpass API, `https://overpass-api.de/api/interpreter`, por GET. Solo desde el comando local `osm-barreras-municipios`, que se niega a pedir red si `CI` o `GITHUB_ACTIONS` están definidas. No se usa el espejo `overpass.kumi.systems` (200 con HTML de error), ni Geofabrik, ni un lector de PBF.
2. **Consulta sin etiquetas.** Una por municipio y tipo (`gate`, `fence`, `access_private`, `access_no`), con `node` y `way` dentro de la caja del límite del IGN ampliada 100 m, pasada a EPSG:4326 y redondeada hacia fuera a 5 decimales, y salida `out skel geom`. No se descarga ninguna etiqueta: el tipo lo da la consulta. No se consulta por `area`+`name`, por los nombres repetidos y porque la caja recoge las barreras del otro lado del límite.
3. **Validación antes de cachear.** JSON con `elements` y `osm3s.timestamp_osm_base`, sin `remark`, sin `tags` en ningún elemento y con geometrías completas. Lo que no valida no se cachea y cuenta como intento fallido: 3 intentos con 60 s de pausa y 10 s mínimos entre peticiones. Un tipo que falla es un fallo, nunca un cero.
4. **Caché y procedencia.** Caché cruda inmutable en `data/raw/osm/`. Procedencia: fuente, URL canónica, fecha de descarga, `ODbL 1.0` y `solo_uso_interno`. La fecha del dato es `timestamp_osm_base`. Una edición nueva exige borrar a mano sus entradas.
5. **Dominio.** `PhysicalBarrier(kind, points)` en EPSG:25830, sin id de OSM ni etiquetas.
6. **Señal aparte del método de candidatos.** `barrera_osm` no es una señal de `build_cut_candidates`. `CUT_METHOD` sigue en `candidato_corte@2`, y ni `confidence`, ni la huella, ni el fichero de candidatos, ni la medición, ni la publicación cambian. Se calcula después, por candidato, en un fichero interno propio, como la prioridad de red (ADR 0065). Motivos: (a) si la confianza que se publica dependiera de OSM, lo publicado sería una obra derivada de ODbL, contra el ADR 0035 y la decisión «Interno»; (b) meterla en `confidence` haría caducar todas las revisiones y cambiaría los ids públicos (nota del ADR 0062) sin mover ningún tramo; (c) dentro del método no se puede medir, porque una corroboración no cambia la precisión.
7. **Lectura por candidato (`barrera_osm@1`).** Distancia = `max(0, d − h)`: `d` es la distancia mínima entre la barrera y el tramo, y `h` la semianchura del sujeto (`max |área|/perímetro` de sus anillos; 0 en líneas). Así se mide al borde de la franja, como los números de #589. Bandas: cerca ≤ 10 m, banda (10, 25] m. Pesos: `gate`/`fence` 0,30 cerca y 0,15 en banda; `access_private`/`access_no` 0,10 cerca y 0 en banda. Se aplica solo el mayor peso. `confianza_revision = min(d_b, round(d_b · (1 − (1 − c/d_b) · (1 − w)), 3))`, con `c` = `confidence` y `d_b` = `confianza_base`; si `d_b = 0`, `c`. Cumple `c ≤ confianza_revision ≤ d_b`, y sin barrera es igual a `c`.
8. **Estados.** `con_barrera` (peso > 0); `sin_barrera`, solo con las 4 descargas y el tramo, ampliado 25 m + h, dentro de la caja; `sin_datos` con motivo en cualquier otro caso. Nunca «sin barrera» sin datos.
9. **Fichero interno.** `data/derived/barreras_osm/interno/<ine>.json` (`barreras_osm@1`). Por candidato: `candidate_id`, estado, motivo, confianza, confianza base, confianza de revisión, peso y barreras [{tipo, distancia_m}] a ≤ 25 m. En la colección, umbrales con `umbral_validado: false`, `solo_uso_interno` y procedencias. Sin geometría ni ids de OSM. Nunca se publica: no lo leen `publicar-*`, el kit, QField, `paquete-evidencia`, `armar-backoffice`, `dossier` ni `site/`.
10. **Activación.** `BARRIER_SIGNAL_ACTIVE = False` en `domain/barrier_signal.py`. Solo `revision-candidatos` la usa si está encendida: muestra la lectura y ordena con `confianza_revision` en lugar de `confidence`. El backoffice y los paquetes siguen con `confidence`. Encenderla es una línea en una PR del fundador, tras `medir-barreras-osm` con `mejora: true`.
11. **Medición.** `medir-barreras-osm` compara, con el arnés de #110 y el conjunto congelado, la precisión (cota inferior) de todos los candidatos con la de los `con_barrera`. Informe propio en `data/derived/validacion/barreras_osm.json`; `medicion.json` no se toca.

### Ejemplo trabajado (oráculo de #644)

Candidato del ADR 0062 sin corroboración: `d_b = 0,691`, `c = 0,415`, sujeto línea.
- `gate` a 4 m: `w = 0,3` → `0,691 · (1 − 0,399421 · 0,7) = 0,4978` → **0,498**.
- `fence` a 18 m: `w = 0,15` → **0,456**.
- Solo `access_private` a 4 m: `w = 0,1` → **0,443**.
- Solo `access_no` a 18 m: `w = 0` → `sin_barrera`, **0,415**.
- `gate` a 4 m y diez `access_private` a 2 m: `w = 0,3` → **0,498**.

### Umbrales de producto (no validados; a revisar con el fundador)

10 m, 25 m y los pesos 0,30/0,15/0,10, el «mayor peso, sin sumar», el margen de 100 m de la caja y el descuento de la semianchura. Cada cambio sube `barrera_osm@N`.

## Alternativas descartadas

- **Corroboración dentro de `build_cut_candidates` (`candidato_corte@3`, como #218).** Haría que `confidence`, que se publica, dependiera de ODbL, haría caducar todas las revisiones y no se podría medir (ADR 0062 §7).
- **Señal de condición (ii).** Crearía candidatos a partir de barreras, contra la decisión del fundador.
- **Consulta por `area` y `name`.** Hay nombres ambiguos y deja fuera las barreras del otro lado del límite.
- **`out body` y filtrar las etiquetas al leer.** Los nombres y operadores quedarían en la caché cruda.
- **Extracto de Geofabrik con lector de PBF.** No conecta desde el runner y añade una dependencia; el fundador lo descartó.
- **Sumar pesos de todas las barreras.** Los accesos de fincas en masa dominarían.
- **Medir al pseudo-eje sin descontar la semianchura.** Una cancela en el borde de una cañada de 75 m quedaría a ~37 m y no contaría.

## Consecuencias

- Nada de OSM sale del repo ni del portátil: ni capa, ni kit, ni QField, ni paquetes, ni confianza publicada.
- La descarga es local. Sin la caché, la señal sale `sin_datos` y nada más cambia.
- La cola del backoffice y la de `revision-candidatos` pueden ordenarse distinto mientras la señal esté encendida.
- Límites conocidos: OSM es desigual y colaborativo. Una cancela puede estar abierta o cerrar otro camino que cruza, y `access=private` puede ser el acceso de una finca. Por eso la señal solo corrobora y pesa poco.
- Proveedor nuevo sin coste recurrente, sin dependencias nuevas y sin LLM.

## Nota de #643 (descarga local)

- Comando `osm-barreras-municipios` (`cli/main.py`), adapter `adapters/osm/`, dominio `domain/physical_barrier.py` y port `ports/physical_barrier.py`. Caché cruda inmutable en `data/raw/osm/` (sidecar con URL canónica, fecha y sha256).
- La URL canónica es `https://overpass-api.de/api/interpreter?data=<consulta>`; la consulta lleva la caja en EPSG:4326 redondeada hacia fuera a 5 decimales, así que es la misma byte a byte para el mismo límite del IGN.
- `BarrierDownload.bbox` es la caja del término ampliada 100 m en EPSG:25830 (la que se pidió); la caja realmente consultada en EPSG:4326 la contiene.
- Un elemento con `tags` hace fallar la validación (no se cachea); el parser, aun así, ignora las etiquetas si llegaran, como defensa en profundidad.
- Obligaciones de la licencia: atribución «© OpenStreetMap contributors, ODbL 1.0» (NOTICE) y «compartir igual» si se publicara una base derivada; por eso nada de OSM sale de `data/`.

## Nota de #644 (señal por candidato)

- Comando `barreras-osm-candidatos`, dominio `domain/barrier_signal.py`, caso de uso `application/barrier_signal.py`, adapter `adapters/barrier_signal_files/` (escritor y lector con lista blanca) y puertos `barrier_signal_sink` y `barrier_signal_source`. Siempre sin red: no tiene `--sin-red` ni guarda de `CI`, porque solo lee cachés.
- El caso de uso recibe también el puerto del límite municipal (`MunicipalBoundaryPort`): la clave de la caché de OSM es la consulta, que depende de la caja del límite del IGN, así que sin límite no hay descarga que leer (el municipio sale `sin_datos` con su motivo).
- Los cuatro números del ejemplo trabajado (0,498, 0,443, 0,456 y 0,415) se comprobaron a mano contra la fórmula del §7 antes de fijarlos en los tests: cuadran sin ajustar nada.
- Un tramo cuya caja ampliada sale de las cajas descargadas es `sin_datos` salvo que ya haya una barrera con peso (`con_barrera`): la presencia es evidencia positiva aunque la ausencia no lo sea (§8).
- `BarrierIndex` (rejilla de `GridIndex` sobre las barreras) se construye una vez por municipio; `read_barriers` lo acepta como argumento opcional.
- Sin informe interno de discrepancias, los candidatos salen `sin_datos` («sin informe interno de discrepancias»); un registro base ausente solo afecta a su candidato.
- La no-publicación se vigila con un test estático: ningún módulo de `src/` fuera del conjunto de la señal y del composition root menciona `barrera_osm`/`barreras_osm`/`barrier_signal`, ninguna función de `cli/main.py` ajena a la señal las nombra, y `site/` y `curated/` no las contienen.

## Nota de #645 (medición y uso en la revisión)

- Comando `medir-barreras-osm`, caso de uso `application/measure_barrier_signal.py`, informe `data/derived/validacion/barreras_osm.json` (solo agregados) y puerto `barrier_measurement_sink`. Compara, con el arnés de #110, la precisión (cota inferior) de todos los candidatos con la de los `con_barrera`. `medicion.json` y `medir-candidatos` no se tocan.
- `revision-candidatos --barreras` solo lee la señal si `BARRIER_SIGNAL_ACTIVE` (`domain/barrier_signal.py`) está encendido, y entonces ordena con `confianza_revision`. Apagado, no lee el directorio y la salida es idéntica byte a byte. `paquete-evidencia` y su índice no cambian en ningún caso.
- **Medición (pasada local del 2026-12-07, a petición del fundador).** Caché de OSM de los 7 municipios con base OSM entre 2026-12-07T09:49Z y 10:25Z, tras repetir las descargas que dieron 502 en Overpass. Señal: 104 candidatos, `con_barrera` = 10, `sin_barrera` = 94, `sin_datos` = 0. `medir-barreras-osm` con el conjunto de 6 casos: **0 evaluables**, tanto en `todos` como en `con_barrera`, así que la precisión no es calculable y `mejora` = `false`. Es la misma situación que `medicion.json` (0 casos evaluables): falta un conjunto de validación que solape con los candidatos, no es un defecto de la señal. **La señal queda desactivada** (`BARRIER_SIGNAL_ACTIVE = False`) hasta que haya casos evaluables y se repita la medición.
- Si `mejora` es `false` (o `con_barrera` no tiene candidatos evaluables), la señal queda desactivada: `BARRIER_SIGNAL_ACTIVE` sigue en `False`. Activarla es una línea en una PR del fundador, solo con `mejora: true`.
- Con pocos casos de validación la cifra es orientativa: el informe da los recuentos para juzgarlo.
