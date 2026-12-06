# ADR 0114 — Callejero de la Comunidad de Madrid como capa interna de caminos: proveedor nuevo, CP850, criterio por tipo y nombre

- Estado: aceptado
- Fecha: 2026-12-05
- Historia: #624 (hija de #617; fuente verificada en #584)
- Numeración: el diseño de la issue proponía el 0112, pero en `main` ya existía (#623) y el 0113 lo ocupa la PR abierta de #618. El siguiente libre es el **0114**.

## Contexto

El Callejero de la Comunidad de Madrid (Instituto de Estadística, servido por la IDEM) es el callejero postal oficial: un eje con nombre por vial, que también incluye caminos rurales («Cmno», «Vreda», «Cñada»…). Es el primer dato del Instituto de Estadística que entra en el sistema: un proveedor nuevo. Licencia «CC BY 4.0 Comunidad de Madrid»; el propio metadato lo declara «meramente orientativo». #584 lo confirmó y decidió usarlo primero como capa interna.

Al diseñar se vio que el DBF no está en Latin-1, como anotó #584, sino en CP850 (DOS): 0xA4 = ñ, 0xA2 = ó, 0xA1 = í. Al implementar se confirmó en el fichero real: el byte de idioma de la cabecera del DBF (posición 29) vale `0x02`, la página de códigos 850.

## Decisión

1. **Proveedor**: Instituto de Estadística de la Comunidad de Madrid, por el servicio ATOM de la IDEM (`ds.cm_callejero.xml` → entrada `IDEM_GDIE_G_CALLES` → feed del dataset → `Callejero_CM.zip`). La URL del ZIP sale siempre del feed y debe empezar por `https://idem.comunidad.madrid/`. La licencia se lee del `<rights>` del feed del dataset y debe ser literalmente «CC BY 4.0 Comunidad de Madrid». Se usa siempre el ZIP de toda la Comunidad: tres ZIP municipales del ámbito no traen calles. En el feed real, el código de la entrada lleva un espacio final: se compara tras recortarlo.
2. **Lectura solo con la biblioteca estándar** (como SIGPAC, ADR 0069), sin dependencias nuevas; las piezas de SIGPAC se copian, no se importan (ningún adapter importa de otro). Del DBF, lista blanca: `CDMUNICIPI`, `CDVIAL`, `CDTVIA` y `DSVIAL`, descodificados en CP850; ningún otro campo se descodifica. Solo `PolyLine`; cualquier otra forma, una forma nula, un `.prj` distinto de ETRS89 / UTM 30N, coordenadas fuera de la Comunidad (x ∈ [300 000, 600 000], y ∈ [4 350 000, 4 600 000]), registros distintos en `.shp` y `.dbf` o un `CDVIAL` sin la forma `^\d{3}[0-9A-Z]\d{4}$` en un municipio pedido hacen fallar todo el lote. El `.prj` real se graba como fixture.
3. **Criterio «es camino»** (dominio, `road_name.py`): por tipo (`Cmno`, `Vreda`, `Cñada`, `Senda`, `Crril`, `Pista`) o por palabra entera del nombre, sin tildes ni mayúsculas (camino, vereda, cañada, cordel, colada, senda, carril, pista, azagador, trocha, abrevadero, descansadero). Cada vial anota `criterio` = `tipo` | `nombre` | `tipo_y_nombre`. Son valores iniciales no validados (`callejero_caminos@1`, `validado: false`).
4. **Por municipio manda `CDMUNICIPI`**: el vial se recorta, parte a parte, con el límite del IGN de su municipio y lo de fuera no pasa al vecino. Una parte de menos de 0,01 m tras recortar se descarta y se cuenta (`partes_degeneradas`); un vial sin nada dentro se descarta y se cuenta (`descartados_fuera_del_termino`).
5. **Capa interna**: `data/derived/callejero_caminos/<ine>.geojson` (EPSG:25830), con procedencia (sha256 del ZIP, fecha del dato, atribución, aviso «meramente orientativo» y el literal de la fuente) y `redistribucion: solo_uso_interno` explícita aunque la licencia permitiría publicar. Por feature, solo `cdvial`, `tipo_via`, `nombre`, `municipio` y `criterio`; geometría siempre `MultiLineString`. No entra en `publicar-capas`, en el kit ni en `site/`. Publicarla exige otra historia con su ADR.
6. **Uso**: el callejero prueba que el municipio nombra el vial, no su titularidad, anchura ni uso público. Nunca es por sí solo un indicio. La cita «consta en el callejero» en los indicios es la historia #625, con sus textos aprobados.
7. **Todo o nada por ejecución**: un municipio fuera de los 7 (antes de pedir nada), un feed o un ZIP incoherente, o un municipio sin ningún vial, hacen salir con 1 sin escribir nada. Un municipio con viales y sin caminos escribe una capa vacía.

## Consecuencias

- Hay un eje oficial con nombre (≈ 580 km de caminos en el ámbito tras recortar) para casar nombres con las vías pecuarias, Catastro y la red del IGN.
- La caché es inmutable y la URL no cambia entre ediciones (una o dos al año): para refrescarla hay que borrar a mano sus entradas de `data/raw/callejero_madrid/` (REGISTRY.md).
- La tabla de cobertura de #584 se recalculó con CP850: «por tipo» no cambia; «por nombre» sube en Chinchón (2 → 4) y Villaconejos (0 → 1), porque el filtro de entonces no veía «Ca¤ada». Hay 4 viales `tipo_y_nombre`. La fixture `calles_ambito_caminos.csv` de #584 conserva el filtrado en Latin-1 y no se regenera.
- Coste recurrente: cero (descarga pública por lotes; 32 MB en la caché local).
- NOTICE lo lista en «Fuentes no publicadas».
