# 0144. Estado del inventario de caminos por municipio: dato curado, fichero global del visor y textos con marca

Fecha: 2026-12-15. Estado: aceptado. Historia #238 (feature #205).

## Contexto
Las asociaciones necesitan saber, antes de dirigirse a un ayuntamiento, si hay un inventario de caminos publicado. La búsqueda de `REGISTRY.md` (2026-11-25) no localizó ninguno en los 7 municipios del piloto, lo que no prueba que no exista. El fundador decidió (#205, 2026-11-27) publicarlo como dato curado a mano en git, con tres estados y redactado siempre como resultado de búsqueda. El Callejero de la Comunidad (#584) es un callejero postal, no un inventario, y no entra en este dato.

## Decisión
1. Entidad de dominio `MunicipalInventoryStatus` con tres estados cerrados (`sin_localizar`, `publicado`, `solicitado`) y sus invariantes: `publicado` exige fecha y enlace https; los otros dos, fecha y ningún enlace.
2. Entrada humana en `curated/inventario/estado.json` (formato `inventario_caminos@1`, claves cerradas), leída con la stdlib y validación estricta, bajo la guardia de `curated/**`. Todo o nada: el ámbito debe estar completo.
3. Publicación en `site/datos/inventario.json`, un fichero global sin geometría que el visor localiza por configuración. `indice.json` no cambia: sigue siendo el índice de capas geográficas por municipio.
4. Textos públicos (título, una plantilla por estado, rótulo del enlace y aviso) fijos en el dominio, con marca por huella del fundador (`INVENTORY_TEXT_VALIDATION`). Sin marca vigente no se publica. El visor no tiene textos propios en esta sección.
5. El visor carga el fichero solo si `CONFIG.inventario.publicado` está encendido, de forma perezosa, y lo muestra en el bloque del municipio elegido.
6. Sin proveedor nuevo, sin red y sin dependencias de terceros. Los ports `InventoryStatusSource` e `InventoryStatusSink` son nuevos y mínimos.

## Consecuencias
- Cambiar un estado es una PR sobre `curated/` que fusiona el fundador, más volver a ejecutar `publicar-inventario`.
- Cambiar un texto deja caducada la marca y para la publicación hasta un visto bueno nuevo.
- Un cuarto estado o un texto nuevo exige ADR o enmienda y marca nueva.
- El modelo de solicitud (#249) podrá enlazarse desde esta sección cuando tenga revisión jurídica, en su propia historia.

## Decisiones del fundador (2026-12-15)
- Textos: aprobados tal cual los propuso el arquitecto en la issue. La marca `INVENTORY_TEXT_VALIDATION` lleva la fecha 2026-12-15, la URL de la PR de la historia y la huella de esos textos exactos.
- Callejero de la Comunidad: opción A, no se mezcla con esta sección. Algo del callejero por municipio sería otra historia.
- Estado: los 7 municipios del piloto en `sin_localizar` con fecha 2026-11-25 (búsqueda de `REGISTRY.md`), publicado ya. El recorrido del BOCM 1983–2008 no encontró aprobaciones de inventario en los 7; si el BOCM posterior encuentra algo, se cambia por PR.

## Enmienda (2026-12-31, historia #1129)
El visor solo muestra el bloque para un municipio con inventario `publicado` (o con modelo de solicitud publicado). El resultado «sin localizar» se cuenta, con su fecha, en la sección «Inventario de caminos» de `site/metodologia/`; un test la compara con `inventario.json` (punto 5).
