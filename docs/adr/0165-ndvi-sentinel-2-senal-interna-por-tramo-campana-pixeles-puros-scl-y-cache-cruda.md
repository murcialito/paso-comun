# ADR 0165 — NDVI de Sentinel-2 como señal interna por tramo de indicio: campaña agrícola, píxeles puros, máscara SCL, rejilla nativa del huso 30 y caché cruda por municipio y escena

- Estado: aceptada
- Fecha: 2026-12-24
- Historia: #949 (hijas #953, #954, #955). Amplía el ADR 0007 sin cambiar `NdviSeriesPort`. Sigue el patrón de señal interna del ADR 0121.

## Contexto
El PNOA del ámbito es de 2023 y una roturación posterior no se ve en la ortofoto. Sentinel-2 L2A (Earth Search, bucket `sentinel-cogs`, `REGISTRY.md`) da ~100 escenas por campaña sobre la tesela 30TVK, que cubre el ámbito, con licencia libre (citas en `REGISTRY.md` y `NOTICE`). El cliente del ADR 0007 lee por geometría, filtra nubes por escena, remuestrea por vecino más próximo y no tiene licencia: no sirve para un lote. Una vereda de ~20 m apenas tiene píxeles de 10 m enteros dentro.

## Decisión
1. **Unidad: el tramo de indicio** (`tramos_indicio@4`) sobre una vía pecuaria. Un tramo en varios indicios sale una vez con sus indicios. Candidatos e indicios de franja, fuera.
2. **Campaña agrícola** 1-oct → 30-sep, por el año en que acaba; por defecto 2026.
3. **Rejilla nativa, sin remuestrear.** Píxel `(i, j)` = cuadrado `[10i, 10i+10) × [10j, 10j+10)`; EPSG:32630 se trata como EPSG:25830 (diferencia < 1 m, comprobada con pyproj por escena). SCL de 20 m por el píxel que contiene el centro.
4. **Píxel puro**: su cuadrado entero dentro de la región (shapely, tras un port). Franja del tramo = franja IDEM de su vía ∩ pasillo plano de 50 m alrededor del tramo. Colindantes = parcelas rústicas no camino que tocan la franja (≤ 1 m), dentro de 110 m de ella y fuera de cualquier franja de vía pecuaria ampliada 10 m.
5. **Máscara por píxel**: solo SCL 4 y 5, sin nodata en `red`/`nir`. Escena válida para un tramo con ≥ 50 % de válidos en cada grupo. `eo:cloud_cover` solo como prefiltro de descarga (> 90 % se omite).
6. **Estados** `firma_como_colindantes`, `firma_distinta`, `no_concluyente`, `sin_datos` (motivos cerrados, en orden de prioridad) con los umbrales de `domain/sentinel_ndvi_signal.py`, `umbral_validado: false`; cada cambio sube `sentinel_ndvi@N`.
7. **Descarga local** `sentinel-ndvi-municipios`, con guarda de CI: búsqueda paginada, validación del item (L2A, línea base ≥ 04.00, huso 30, rejillas alineadas, `scale`/`offset`), una ventana por municipio, escena y banda, SCL primero (< 2 % válida → solo SCL), tope de disco y 3 intentos. Fallo nunca es cero.
8. **Caché cruda inmutable** `data/raw/sentinel2/` (búsquedas por fecha de consulta; escenas en `.npz` con sidecar y sha256).
9. **No publicación**: `data/derived/sentinel_ndvi/interno/<ine>.json`, sin geometría ni ids de parcela; no lo lee nada que publique. Activación (`SENTINEL_NDVI_SIGNAL_ACTIVE`) solo tras `medir-sentinel-ndvi` con `mejora: true`, en PR del fundador.

## Alternativas descartadas
- Ampliar `NdviSeriesPort` por geometría: una búsqueda y una reproyección por tramo, sin SCL ni píxel puro.
- Media de la caja o del centro de celda: mezcla camino, linde y cultivo.
- Reproyectar a una rejilla propia en EPSG:25830: remuestrear degrada el píxel puro y no aporta nada con < 1 m de diferencia.
- Año natural: parte el ciclo del cereal y la campaña en curso no es estable.
- Copernicus Data Space: exige cuenta y token.
- GDAL/rasterio: ADR 0007.

## Consecuencias
- Las veredas estrechas salen casi siempre `sin_datos`: es honesto y se cuenta.
- Coste recurrente cero; ~2,5-4 GB de caché y ~5-7 GB de descarga por campaña en el portátil.
- La geolocalización de Sentinel-2 no se compensa en `@1`.
- Nada de esto entra en `confidence`, en la huella de revisión ni en lo publicado.

## Nota de la hija A (#953, 2026-12-24): reflectancia sin `offset`
La decisión 7 pedía validar `scale`/`offset` del item y la verificación CA13 de la madre suponía que los DN conservaban el +1000. Con tres escenas reales de la tesela 30TVK (abril-mayo de 2026, línea base 05.12, `earthsearch:boa_offset_applied: true`) no es así: el p1 del DN de `red` en píxeles SCL 4/5 es 425, 433 y 736 (hasta el 25 % de los píxeles por debajo de 1 000, sin suelo en 1 000), y aplicar `offset: -0,1` recorta `red` a 0 y satura el NDVI en 1,0 en el p95. Decisión del fundador: **reflectancia = DN/10 000 sin aplicar el `offset` del item cuando `boa_offset_applied` es verdadero**. El adapter rechaza los items sin esa propiedad (CA12) y `scenes_reader.py` no aplica el `offset`; el CA13 pasa a comprobar que hay píxeles despejados con `red` < 1 000 y que el NDVI p95 es < 1 (`adapters/sentinel2/radiometry.py`; fixture real recortada y test `integration` sobre la caché local). La comprobación no se aplica escena a escena en la descarga: una escena de verano sobre suelo desnudo puede no tener ningún píxel de `red` < 1 000 sin estar mal, y se contaría como fallo. El cliente de la primera fase (`Sentinel2Adapter._reflectance`, ADR 0007) sigue aplicando el offset y sobrestima el NDVI: se corrige en la historia #956, fuera de #953.

Detalles de implementación que la madre dejaba abiertos: la búsqueda se reutiliza si ya hay una de la fecha de hoy; las escenas con `eo:cloud_cover` > 90 no cuentan como buscadas; un item no válido de cualquier tesela cuenta como buscado y fallido; el tope de disco se mide sobre `data/raw/sentinel2/` antes de cada escena nueva.

## Nota de la hija B (#954, 2026-12-24): la señal por tramo
Implementa el ADR sin cambios de decisión; lo que la madre dejaba abierto:
- **Capas de entrada, solo caché.** `sentinel-ndvi-indicios` no tiene red ni guarda: las franjas salen de las cachés crudas del IGN y de IDEM (`BuildMunicipalLivestockTrailLayersUseCase` en modo sin red), Catastro de su caché por teselas y las escenas de `<cache>/sentinel2/`. Una caché que falta no aborta el lote: es `sin_capa_vias` (capa), `sin_catastro` (tesela), `sin_cache_sentinel` o `sin_tesela`. Un fichero roto de la caché de Sentinel-2 sí falla el municipio. Se descartó la opción `--vias` del diseño de la madre: la capa no es un directorio derivado, sale de las cachés crudas con `--cache`.
- **Orden de motivos** (prioridad): `sin_capa_vias` (el municipio no tiene ninguna franja) → `tramo_sin_via` (la vía del tramo no tiene pieza) → `sin_cache_sentinel`/`sin_tesela` → `sin_catastro` → `franja_estrecha` → `pocos_pixeles_puros` → `sin_parcelas_colindantes` → `pocos_pixeles_colindantes` → `pocas_escenas`. Las comprobaciones de huella corren antes de pedir ningún píxel de escena: un tramo `sin_datos` por huella no entra en la unión de píxeles.
- **Colindantes por parcela.** Se cuenta como colindante una parcela `ordinaria` que toca la franja a <= 1 m **y** aporta área tras restar la exclusión (si toda ella cae dentro de la franja de otra vía ampliada 10 m, no cuenta). El adapter de huella recibe solo las franjas cuya caja toca la del tramo ampliada 160 m (pasillo 50 + exclusión 10 + banda 100): equivale a pasarle todas y evita unir cientos de polígonos por tramo.
- **Fichero.** Lista blanca por tramo y por escena (sin geometría, sin ids de parcela), `procedencia` con la búsqueda, cada escena usada, las vías de IDEM y las teselas de Catastro. Los valores se redondean a 4 decimales (anchura a 2) solo al escribir; el lector devuelve lo redondeado.
- **Umbrales.** Los de la madre, en `domain/sentinel_ndvi_signal.py`, con `umbral_validado: false`. `SENTINEL_NDVI_SIGNAL_ACTIVE` queda en `False`; la medición es la historia #955.
