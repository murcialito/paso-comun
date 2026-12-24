# ADR 0167 — Copia de las descargas manuales en el repo privado: lote por directorio, comprobación de no titularidad por lista blanca, tar sin comprimir en partes de 1 GiB y registro local

- Estado: aceptada
- Fecha: 2026-12-24
- Historia: #967 (hijas #981, #982 y #983)
- Relacionados: ADR 0055 (repo privado; enmienda §4), ADR 0059 (sincronización), ADR 0075 (lector Shapefile stdlib), ADR 0122 (subida de paquetes), ADR 0118 (desarrollo local)

## Contexto

Dos descargas que solo puede hacer el fundador (Cl@ve, reCAPTCHA) viven solo en su portátil y en el disco TTT de casa: el Shapefile del Catastro (`data/raw/catastro_shapefile/`, dos lotes: `28_14082026`, 2,7 GB, y `historico_2026-01-23`, 165 MB) y el MDT02 del LiDAR (`data/raw/lidar/originales/`, 80 MB). `datos-privados` sube paquetes, cruces y entradas de publicación, pero ninguna fuente cruda. La única subida de un original (`catastro_historico`, #296) se hizo a mano.

Restricciones:
- Ningún dato de titularidad entra en el repo privado (ADR 0055 §6). El modelo de datos del Shapefile (v2.0, 2014) no tiene campos de titularidad, pero la descarga real trae dos capas que ese modelo no describe (`RUCULTIVO`, `RUSUBPARCELA`) y la de 2026-08 trae los volúmenes partidos (`.z01`…) que `zipfile` no lee.
- GitHub admite adjuntos de menos de 2 GiB. El disco TTT es FAT32: ningún fichero puede llegar a 4 GiB, ni el adjunto ni el tar que `sincronizar` reensambla.
- Solo en local y solo cuando el fundador lo pide en la sesión (ADR 0055 §5).

## Decisión

1. **Fuentes admitidas: tabla cerrada en el dominio** (`RAW_SOURCES`, `domain/raw_source.py`): `catastro_shapefile` (lote = cada subdirectorio de `data/raw/catastro_shapefile/`) y `lidar_mdt02` (lote único = `data/raw/lidar/originales/`). El `id` de cada fuente es el de `MANUAL_SOURCES` (#962) y la `fuente` de su catálogo. Cada una fija sus extensiones admitidas, licencia, restricciones de uso y si exige comprobación de campos. Una fuente nueva es una fila nueva con su ADR o enmienda. `sincronizar` no cambia: ya baja cualquier fuente del catálogo.
2. **Comprobación previa de no titularidad, todo o nada por lote** (`datos-privados comprobar-fuente`, y la repite `subir-fuente` antes de nada):
   - solo extensiones de la lista de la fuente; los ficheros ocultos (`.DS_Store`) se excluyen y se cuentan; un enlace simbólico es fallo;
   - en el Shapefile, cada `.dbf` a cualquier profundidad (también dentro de ZIP anidados): su capa debe estar en la lista blanca de capas y cada campo en la de su capa (exactamente los campos observados en los DBF reales por la inspección local del 2026-12-24, anotados en `REGISTRY.md`: el modelo v2.0 se quedó corto, pues casi todas las capas traen también `DELEGACIO`, `MUNICIPIO`, `REFCAT`, `EJERCICIO`, `NUM_EXP` y `CONTROL`, y están `RUCULTIVO` y `RUSUBPARCELA`); además, ningún nombre de campo puede contener `titular`, `propiet`, `duen`, `owner`, `nif`, `dni`, `nombre`, `apellid`, `razon` ni `domicil`;
   - un juego de volúmenes partidos solo es apto si el lote trae un ZIP legible con los mismos miembros (nombre, CRC-32 y tamaño) que el directorio central del último volumen. Los volúmenes pueden estar en disco o repartidos entre ZIP exteriores del mismo lote (el ZIP de petición de la Sede los trae así). Si no se puede leer ese directorio (está en otro volumen o es ZIP64), el juego es opaco y el lote no es apto;
   - el lote lleva al menos una procedencia (`procedencia.json` o `<fichero>.procedencia.json`) con `url` y `fecha_descarga`, y ninguna procedencia tiene claves de titularidad ni valores con forma de referencia catastral;
   - el tar resultante pesa menos de 4 GiB (FAT32).
   Si algo no se cumple, no se sube: no se filtra ni se reempaqueta el original. Filtrar sería otra historia. Los mensajes nombran rutas relativas al lote, capas y nombres de campo (esquema, no valores), y una ruta con forma de referencia catastral sale como `<ruta>`.
3. **Empaquetado: tar sin comprimir, reproducible y en partes.** Lleva los miembros ordenados por ruta relativa, `mtime` 0, modo 0644, uid y gid 0, formato GNU y solo ficheros regulares. Se escribe en flujo (bloques de 1 MiB, nunca un fichero entero en memoria) a partes de **1 GiB** (2^30 bytes), con un sha256 por parte y otro del total. No se comprime porque el contenido ya son ZIP y GeoTIFF. 1 GiB queda por debajo de los 2 GiB de GitHub y de los 4 GiB de FAT32, y si falla una subida se repite menos. Con una sola parte se sube `<id>.tar` sin `partes`.
4. **Catálogo** `catalogo/<fuente>.json` con una entrada por lote:
   - `formato: tar`, `destino: raw/<raíz>/<lote>`, `url` y `fecha_descarga` de la procedencia local (la más reciente si hay varias), y licencia y restricciones de la tabla;
   - `id` `<fuente-con-guiones>[-<lote>]-<AAAAMMDD de subida>-<sha8>`, que es también la etiqueta;
   - `partes` cuando hay más de una;
   - la entrada vigente anterior del mismo `destino` pasa a `sustituido_por`. Lo subido no se toca.
   Procedencia en `procedencia/<fuente>/<id>.procedencia.json`: comando, commit público, fecha de subida, sha256 y tamaño del tar, y `miembros` con la ruta, el sha256 y el tamaño de cada fichero (la procedencia por fichero), más las procedencias locales que van dentro del tar.
5. **Orden y reanudación.** Release (borrador, adjuntos, comprobación de nombres y tamaños, publicar), luego la procedencia y, al final, el catálogo. Si la etiqueta ya existe, en borrador o publicada, y sus adjuntos son exactamente los esperados (o un subconjunto con los tamaños correctos, si es un borrador), se reanuda: se suben los que faltan y se publica. Cualquier adjunto inesperado o con otro tamaño es un fallo, sin borrar nada. Si el tar tiene el sha256 de la entrada vigente, el resultado es «sin cambios».
6. **Registro local.** Tras subir (o con «sin cambios»), `subir-fuente` escribe `data/privados/<id>.json` con el mismo formato que `sincronizar` (`local_record` con `miembros`). Así `sincronizar` lo da por «ya estaba» y `descargas-pendientes` sabe, sin red ni `gh`, qué está subido: «subida al privado» si todos los ficheros locales del destino están en los miembros de algún registro con su tamaño, y «solo en este portátil» si no.
7. **Guardas.** `subir-fuente` se niega con `CI` o `GITHUB_ACTIONS` definidas, sin excepción y antes de `gh` o git, como `subir-paquetes`. Ningún workflow lo lanza. Una sesión de Claude Code solo lo lanza si el fundador lo pide en ella. `comprobar-fuente` no usa red ni `gh`.

**Enmienda del ADR 0055 §4.** Se añade a «Siempre» la copia de las descargas manuales de `RAW_SOURCES` (hoy, el Shapefile del Catastro y el MDT02 del CNIG). Es una excepción a «no se copian las fuentes públicas» para el MDT02: es público, pero ningún agente lo puede volver a bajar (reCAPTCHA). Siguen siendo `publicable: false`. §3 no cambia: el tar sin comprimir ya cabía en «formato `tar`» (`r:*`), y las partes, en `partes`.

## Consecuencias

- El Shapefile (2,7 GB, 3 partes) y el MDT02 quedan copiados sin coste y se pueden bajar en otra máquina con `datos-privados sincronizar --fuente catastro_shapefile`. Un `sincronizar` sin `--fuente` baja ahora también casi 3 GB.
- La garantía de no titularidad es por lista blanca de nombres de campo. No mira los valores: un rótulo (`ELEMTEX.ROTULO`) o una denominación de vía (`CARVIA.DENOMINA`) son toponimia catastral, no titularidad, y se aceptan como riesgo residual documentado.
- Un lote de 4 GiB o más no se puede subir. Habría que partirlo en lotes más pequeños (otra decisión).
- El lote de 2026-08 lleva dos veces el mismo contenido: los ZIP de petición originales y los ZIP unidos, que son los que se pueden comprobar. Duplicarlo no cuesta nada y conserva el original exacto.
- Se reutilizan `PrivateDataPublisher`, con un método nuevo de varios adjuntos, `catalog_record`, `parse_catalog`, `parse_provenance` y `local_record`. No se reutiliza `UploadKind` (lección de #776) porque la `url`, la fecha, las partes y la comprobación son distintas.
