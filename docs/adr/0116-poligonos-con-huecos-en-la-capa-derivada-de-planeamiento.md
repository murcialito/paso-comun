# ADR 0116 — Polígonos con huecos en la capa derivada de planeamiento

- Estado: aceptada
- Fecha: 2026-12-06
- Historia: #494 (hija de #328; previa de #401 y #415); enmienda el diseño de #398

## Contexto

`planeamiento-municipios` (#398) descarta los anillos interiores de `UsoDelSuelo:VPLA_V_CLASIFICACION`, como montes y vías pecuarias (`domain.geometry.Geometry` no modela huecos). En planeamiento el hueco es información: el suelo no urbanizable de Colmenar rodea el casco urbano y la parcelación catalogada. Sin huecos, la capa publicada (#401) pondría dos clasificaciones en el mismo punto y el cruce por trozo (#415) contaría metros dos veces.

## Decisión

1. `PolygonPart` (exterior y huecos) y `polygon_part_area` en `domain/geometry.py`. `Geometry` no cambia.
2. `PlanningPolygon` y `ClippedPlanningPolygon` guardan `parts: tuple[PolygonPart, ...]`.
3. Port nuevo `PolygonPartClippingPort` con su adapter shapely `ShapelyPolygonPartClipper`: recorte con huecos, orientación RFC 7946 (exterior antihorario) y orden determinista. `PolygonClippingPort` no cambia.
4. El derivado escribe los huecos en GeoJSON y marca la colección con `formato: "planeamiento@2"`. Un derivado sin la marca es anterior y sus consumidores lo rechazan con la pista de regenerar (`planeamiento-municipios --sin-red`).
5. Un `gml:interior` fuera de un `gml:Polygon` hace fallar el parseo.
6. Un polígono sin geometría (sin anillos) lanza `PlanningDataError` en el adapter, en vez de descartarse en silencio al recortar como antes: es deliberado, para no perder polígonos sin aviso.

## Consecuencias

- Los derivados de #398 se regeneran desde la caché, sin red.
- `EnclosurePart` (SIGPAC) es el mismo modelo con otro nombre: unificarlos es deuda.
- Montes, servidumbre y vías pecuarias siguen sin huecos (ADR 0067): extenderlo cambiaría ficheros ya publicados y es otra historia.
- El lector de `planeamiento-trozos` (#415) exige `formato: "planeamiento@2"` y sigue rechazando polígonos con huecos (`area_geometry`): adaptarlo a huecos es parte de #415/#401, no de esta historia.
- Sin red, sin LLM y sin coste.
