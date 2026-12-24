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
- Fecha de las cifras: 2026-12-24, sobre `main` en el commit `1ea0412d`, con la caché local.

## Precisión por municipio y colección

<!-- cierre-piloto:tabla:inicio -->
| Municipio | Colección | Total | Propuestos | Aprobados | Rechazados | Caducados | En disputa | Precisión revisada |
|---|---|---|---|---|---|---|---|---|
| 28043 | tramos | 79 | 26 | 44 | 9 | 0 | 0 | 83.0 % |
| 28043 | candidatos | 19 | 0 | 17 | 2 | 0 | 0 | 89.5 % |
| 28013 | tramos | 71 | 40 | 20 | 11 | 0 | 0 | 64.5 % |
| 28013 | candidatos | 12 | 0 | 12 | 0 | 0 | 0 | 100.0 % |
| 28052 | tramos | 58 | 22 | 34 | 2 | 0 | 0 | 94.4 % |
| 28052 | candidatos | 34 | 1 | 32 | 1 | 0 | 0 | 97.0 % |
| 28019 | tramos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |
| 28019 | candidatos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |
| 28170 | tramos | 6 | 5 | 0 | 1 | 0 | 0 | 0.0 % |
| 28170 | candidatos | 8 | 0 | 5 | 3 | 0 | 0 | 62.5 % |
| 28180 | tramos | 8 | 6 | 2 | 0 | 0 | 0 | 100.0 % |
| 28180 | candidatos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |
| 28157 | tramos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |
| 28157 | candidatos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |
| total | tramos | 222 | 99 | 100 | 23 | 0 | 0 | 81.3 % |
| total | candidatos | 73 | 1 | 66 | 6 | 0 | 0 | 91.7 % |
<!-- cierre-piloto:tabla:fin -->

Lectura (2026-12-24): en tramos de indicios hay 100 aprobados y 23 rechazados sobre 123 revisados (81,3 %), con 99 aún propuestos; en candidatos, 66 aprobados y 6 rechazados sobre 72 (91,7 %), con 1 propuesto. Belmonte de Tajo y Villaconejos no tienen tramos ni candidatos publicados, y en Valdelaguna y Villarejo de Salvanés los revisados son tan pocos que su porcentaje no es representativo.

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
- Revisar los 99 tramos de indicios y el candidato aún propuestos.

## Estado de la validación

El conjunto vigente es `validacion-v1` (congelado el 2026-11-26): seis casos, de los cuales cuatro quedaron fuera del ámbito y dos de Aranjuez sin trazado cuando se midió. Medido de nuevo con `medir-candidatos` el 2026-12-24, tras cerrarse #540: el resultado no cambia, porque los dos tramos de Aranjuez siguen sin geometría curada en `curated/validacion/geometrias`. No hay medida independiente de cobertura hasta que se dibujen o entren casos nuevos (validacion-v2).

<!-- cierre-piloto:validacion:inicio -->
- Etiqueta del conjunto: validacion-v1
- Casos totales: 6
- Evaluables: 0
- Fuera de ámbito: 4
- Sin trazado: 2
- Aciertos (candidatos): 0
<!-- cierre-piloto:validacion:fin -->
