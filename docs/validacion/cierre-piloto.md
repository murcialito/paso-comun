# Cierre del piloto: precisión, fuentes y límites

Documento interno (no se publica en `site/` ni se enlaza desde el visor). Historia #960. Deja constancia de qué precisión alcanza el método en los siete municipios del ADR 0021 (28043, 28013, 28052, 28019, 28157, 28170 y 28180), con qué fuentes y con qué límites, antes de ampliar a otros (#961).

Dos advertencias que valen para todo el documento:

- **La precisión revisada no es precisión contra una verdad independiente.** Mide cuántos de los elementos que señaló el propio sistema y que una persona ha revisado se aprobaron. Sale de lo que el sistema señaló, no de un conjunto de casos conocidos de antemano.
- **Ningún candidato ni indicio es un dictamen.** Son indicios a verificar, con su confianza y su evidencia. El documento no nombra propietarios, vías ni fincas, y no lleva ids, huellas, coordenadas ni revisoras.

## Método y fecha de las cifras

Las cifras salen de un único comando de solo lectura, sin red ni LLM, que reutiliza los lectores y el recuento de `revision-indicios` y `revision-candidatos`:

```
uv run python -m parcel_intel.cli.main cierre-piloto --salida <fichero.md>
```

- Revisión: aprobados, rechazados, propuestos (sin decisión efectiva), caducados (la huella cambió desde la aprobación) y en disputa (dos revisoras en desacuerdo sin desempate) por municipio y colección (tramos de indicios y candidatos a corte). Precisión revisada = aprobados / (aprobados + rechazados); `n/d` si no hay revisados.
- Validación: el bloque del conjunto vigente se lee del informe de `medir-candidatos` (`data/derived/validacion/medicion.json`).
- Fecha y commit de las cifras: pendiente de la pasada con la caché local (CA7 de #960). Se anotan aquí al pasarla.

## Precisión por municipio y colección

<!-- cierre-piloto:tabla:inicio -->
Pendiente de la pasada real de `cierre-piloto` sobre el repo con su caché local (#960, CA7). La tabla que imprime el comando se pega aquí tal cual.
<!-- cierre-piloto:tabla:fin -->

Estado de las revisiones al abrir la historia (2026-12-24, con los traslados): indicios, 100 aprobados y 23 rechazados (cerca del 81 %) y unos 99 pendientes; candidatos, 66 aprobados y 6 rechazados (cerca del 92 %). Son órdenes de magnitud previos: manda la tabla de arriba cuando se pegue.

## Fuentes por municipio

No se verifica ninguna fuente nueva en esta historia. Las del piloto están en `src/parcel_intel/sources/REGISTRY.md` (sección «Fuentes del primer hito de caminos públicos» y la de cada capa). Fecha de descarga de cada capa publicada, de la procedencia que lleva cada fichero de `site/datos/` (`-` = sin fichero para ese municipio):

| Municipio | Camino actual | Vías pecuarias | Montes de utilidad pública | Planeamiento | Servidumbre de cauces | Indicios | Tramos a verificar |
|---|---|---|---|---|---|---|---|
| 28013 | 2026-11-27 | 2026-12-01 | 2026-11-29 | 2026-12-06 | 2026-11-29 | 2026-12-23 | 2026-12-23 |
| 28019 | 2026-11-27 | - | 2026-11-29 | 2026-12-06 | 2026-11-29 | - | - |
| 28043 | 2026-11-27 | 2026-11-27 | - | 2026-12-06 | 2026-11-29 | 2026-12-23 | 2026-12-23 |
| 28052 | 2026-11-27 | 2026-12-01 | 2026-11-29 | 2026-12-06 | 2026-11-29 | 2026-12-23 | 2026-12-23 |
| 28157 | 2026-11-27 | - | 2026-11-29 | 2026-12-06 | 2026-11-29 | - | - |
| 28170 | 2026-11-27 | 2026-12-01 | - | 2026-12-06 | 2026-11-29 | 2026-12-23 | 2026-12-23 |
| 28180 | 2026-11-27 | 2026-12-01 | - | 2026-12-06 | 2026-11-29 | 2026-12-23 | - |

Belmonte de Tajo (28019) y Valdelaguna (28157) no tienen vías pecuarias en el inventario de la Comunidad ni en la IDEM (REGISTRY.md, «Los 7 municipios del piloto»): sin vía no hay indicios ni candidatos, y su fila queda a cero.

| Fuente | Licencia | Uso |
|---|---|---|
| Red de transporte del IGN (`roadlink`) | CC BY 4.0 Instituto Geográfico Nacional, «Obra derivada de» | Publicada (camino actual) |
| Vías pecuarias, montes y planeamiento (IDEM) | CC BY 4.0 Comunidad de Madrid | Publicadas |
| Hidrografía del IGN (zona de servidumbre aproximada) | CC BY 4.0 del IGN, «Obra derivada de» | Publicada como contexto |
| Ortofotos del PNOA e histórico, planimetrías y límites municipales (IGN) | CC BY 4.0 del IGN | Publicables con atribución |
| Catastro (INSPIRE) | Licencia propia v1.0 de 2016, no CC BY | Interno: solo se publica un producto transformado |
| OpenStreetMap | ODbL | Interno, como señal |
| Sentinel-2 L2A (Earth Search, AWS) | Datos abiertos de Copernicus (verificada el 2026-12-24, #953) | Interno |
| Indicios y tramos a verificar de Paso Común | CC BY 4.0 | Publicados |

## Límites conocidos

- **Medida circular.** Los elementos revisados son los que el propio sistema señaló. Una revisión que aprueba mide si el indicio se sostiene a la vista de las imágenes y la documentación, no si el sistema se deja casos sin señalar. La cobertura (los casos conocidos que el sistema habría debido señalar) solo se puede medir con casos independientes, y no los hay evaluables.
- **Revisoras.** Hay pocas personas revisando, con doble revisión y desempate: la concordancia entre ellas (`revision-candidatos` imprime el acuerdo) es una señal de la calidad de la revisión, no de la del método. Las decisiones de una sola persona no se pueden contrastar.
- **Pendientes de segunda revisión.** Un tramo propuesto o en disputa no cuenta ni como acierto ni como fallo; la precisión revisada solo describe lo ya decidido y puede moverse al cerrarse la cola.
- **Conjunto de validación sin casos evaluables.** El conjunto congelado `validacion-v1` tiene seis casos y ninguno es evaluable con el método (ver «Estado de la validación»). Mientras no haya casos conocidos de caminos cerrados dentro del ámbito, no hay medida independiente de cobertura ni de precisión.
- **Señal de Sentinel-2.** La descarga por municipio y campaña ya existe (#953, ADR 0165); la señal por tramo (#954) y su medición con el arnés y los casos de campo (#955) no están fusionadas. Hasta entonces Sentinel-2 no aporta nada a las cifras. Cuando exista será una señal interna más, de 10 m de resolución: no ve un camino más estrecho que un píxel y no distingue un cierre de un abandono. No sustituye a la revisión humana.
- **Fuentes.** Las capas dependen de la fecha de su última descarga (tabla de arriba); el inventario de vías pecuarias de la Comunidad es de 2026 y varios municipios no tienen publicación de su clasificación localizada (REGISTRY.md). No hay inventario municipal de caminos publicado para el ámbito.
- **Unidad de recuento.** Los tramos de indicios y los candidatos son colecciones distintas con criterios distintos: no se suman ni se comparan entre sí.

## Pendiente

- #531: documentación de archivo y consultas que gestiona el fundador a mano. No bloquea el cierre; lo que llegue se incorpora después.
- #951: usar las ortofotos provisionales del PNOA en el visor y en la serie.
- #954: señal interna NDVI de Sentinel-2 por tramo de indicio.
- #955: medir esa señal con el arnés y los casos de campo (y #956, la corrección del cliente NDVI antiguo).
- #961: elegir y preparar el primer lote de ampliación de municipios, donde se ajustará el método.
- Pasada real de `cierre-piloto` con la caché local para rellenar la tabla y anotar la fecha y el commit (CA7 de #960).

## Estado de la validación

El conjunto vigente es `validacion-v1` (congelado el 2026-11-26): seis casos, de los cuales cuatro quedaron fuera del ámbito y dos de Aranjuez sin trazado cuando se midió. Desde entonces se cerró #540 (geometrías curadas de los casos), así que hay que volver a medir con `medir-candidatos` y decir qué dice hoy.

<!-- cierre-piloto:validacion:inicio -->
Pendiente de la pasada real: el bloque que imprime `cierre-piloto` (etiqueta, casos totales, evaluables, fuera de ámbito, sin trazado y aciertos) se pega aquí.
<!-- cierre-piloto:validacion:fin -->
