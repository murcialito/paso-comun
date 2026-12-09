"""Capa de planeamiento sintética con huecos (historia #697).

Tres polígonos en el marco de `planeamiento_trozos.escenario` (mismo municipio y origen):
- `nu-hueco` (no urbanizable): exterior 0..1000 x 0..1000 con un hueco 300..700 x 300..700.
- `urb-isla` (urbano): 400..600 x 400..600, dentro del hueco.
- `urb-multi` (urbano, multipolígono): 2000..2500 x 0..500 y 3000..3500 x 0..500 con un hueco
  3100..3300 x 100..300 en la segunda parte.
"""

from dataclasses import replace
from datetime import date
from pathlib import Path

from parcel_intel.domain.geometry import PolygonPart, Ring, polygon_part_area
from parcel_intel.domain.municipal_planning import ClippedPlanningPolygon
from parcel_intel.domain.planning_polygon import PlanningPolygon, classify_planning
from tests.fixtures.planeamiento_trozos import escenario as esc

Box = tuple[float, float, float, float]


def ring(box: Box) -> Ring:
    return esc.rect(*box).rings[0]


NU_HUECO = (PolygonPart(ring((0, 0, 1000, 1000)), (ring((300, 300, 700, 700)),)),)
URB_ISLA = (PolygonPart(ring((400, 400, 600, 600))),)
URB_MULTI = (
    PolygonPart(ring((2000, 0, 2500, 500))),
    PolygonPart(ring((3000, 0, 3500, 500)), (ring((3100, 100, 3300, 300)),)),
)

# (id, general, detalle, partes)
POLYGONS = (
    ("nu-hueco", "Suelo No Urbanizable Común", "Suelo no urbanizable común", NU_HUECO),
    ("urb-isla", "Suelo Urbano", "Suelo Urbano", URB_ISLA),
    ("urb-multi", "Suelo Urbano", "Suelo Urbano", URB_MULTI),
)


def write_layer(directory: Path) -> Path:
    """Escribe la capa con el escritor real de #398/#494 (que conserva los huecos)."""
    clipped = []
    for record_id, general, detail, parts in POLYGONS:
        source = PlanningPolygon(
            record_id=record_id,
            category=classify_planning(general, detail),
            general_classification=general,
            detailed_classification=detail,
            instrument=esc.INSTRUMENT,
            approval_date=date(1985, 3, 1),
            bocm_date=date(1985, 4, 2),
            parts=parts,
            srid=25830,
            provenance=esc.IDEM,
        )
        area = sum(polygon_part_area(part) for part in parts)
        clipped.append(ClippedPlanningPolygon(source, parts, area))
    return esc.write_layer(directory, replace(esc.planning_layer(()), polygons=tuple(clipped)))
