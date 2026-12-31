"""Vías SINTÉTICAS con ejes secundarios para la regresión de la historia #1148 (CA8).

Ninguna geometría es real (EPSG:25830, X ≈ 460 000). Dos vías:

- `2804396`: un árbol en Y (principal y un ramal) y una segunda parte encadenada al principal
  por un hueco de 60 m.
- `2804397`: un principal de dos partes encadenadas (hueco de 40 m) y, a más de 250 m, una
  parte separada formada por otras dos partes encadenadas (hueco de 80 m), con un ramal.

El esqueleto es un doble fijo (`FixedSkeleton`), no el Voronoi: el oráculo no depende de la
plataforma ni de la versión de GEOS (lección de #904).

`con_ejes_secundarios_main.json` se generó con `golden_text()` con el código de `origin/main`
antes de #1148 y no se regenera: es el oráculo de que la historia solo añade los intervalos
de hueco (línea, longitud, huecos, ejes secundarios e ids de tramo idénticos).
"""

import json
from pathlib import Path

from parcel_intel.adapters.indicio_stretch_files.json_writer import report_to_json_text
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord
from parcel_intel.domain.geometry import Line, Ring
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.strip_axis import AxisFailure, StripAxis
from tests.fixtures.tramos_indicio import sinteticos as syn

GOLDEN = Path(__file__).with_name("con_ejes_secundarios_main.json")

X, Y = syn.X, syn.Y

Edges = tuple[tuple[tuple[float, float], tuple[float, float]], ...]


class FixedSkeleton:
    """`StripSkeletonPort` de prueba: a cada anillo le da las aristas fijadas."""

    def __init__(self) -> None:
        self._edges: dict[Ring, Edges] = {}

    def strip(self, axis: Line, *branches: Line, half_width: float = 10.0) -> Ring:
        ring = syn.strip_along(axis, half_width)
        edges = [*zip(axis, axis[1:], strict=False)]
        for branch in branches:
            edges.extend(zip(branch, branch[1:], strict=False))
        self._edges[ring] = tuple(edges)
        return ring

    def skeleton(self, part: Ring, step_m: float) -> Edges:
        return self._edges[part]


def _id(n: int) -> str:
    return f"{n:016x}"


def scenario() -> tuple[FixedSkeleton, syn.FakeLayers, tuple[DiscrepancyRecord, ...]]:
    x, y = X, Y
    skeleton = FixedSkeleton()
    # Vía 2804396: Y con ramal desde (x+600, y) hacia el norte, y otra parte tras 60 m.
    y_main: Line = ((x, y), (x + 600.0, y), (x + 1200.0, y + 5.0))
    y_branch: Line = ((x + 600.0, y), (x + 610.0, y + 200.0), (x + 620.0, y + 400.0))
    y_ring = skeleton.strip(y_main, y_branch)
    y_next = skeleton.strip(((x + 1260.0, y + 5.0), (x + 1900.0, y + 30.0)))
    # Vía 2804397: principal de dos partes (hueco 40 m) y parte separada de dos (hueco 80 m).
    yb = y - 2000.0
    p1 = skeleton.strip(((x + 1500.0, yb), (x + 800.0, yb + 20.0)))  # al revés
    p2 = skeleton.strip(((x + 1540.0, yb), (x + 2600.0, yb - 10.0)))
    s_branch: Line = ((x + 3300.0, yb + 300.0), (x + 3310.0, yb + 400.0))
    s1 = skeleton.strip(
        ((x + 3000.0, yb + 300.0), (x + 3300.0, yb + 300.0), (x + 3500.0, yb + 300.0)), s_branch
    )
    s2 = skeleton.strip(((x + 3580.0, yb + 300.0), (x + 3900.0, yb + 310.0)))
    records = (
        syn.record(_id(11), syn.lines(((x + 100.0, y), (x + 500.0, y))), "2804396"),
        syn.record(_id(12), syn.lines(((x + 605.0, y + 100.0), (x + 615.0, y + 300.0))), "2804396"),
        syn.record(_id(13), syn.lines(((x + 1300.0, y + 6.0), (x + 1800.0, y + 26.0))), "2804396"),
        syn.record(_id(14), syn.lines(((x + 900.0, yb + 15.0), (x + 2400.0, yb - 8.0))), "2804397"),
        syn.record(
            _id(15),
            syn.lines(((x + 3100.0, yb + 300.0), (x + 3800.0, yb + 307.0))),
            "2804397",
            kind="SOLAPE",
        ),
        syn.record(
            _id(16), syn.lines(((x + 3302.0, yb + 350.0), (x + 3308.0, yb + 390.0))), "2804397"
        ),
    )
    layers = syn.FakeLayers(
        syn.layer(
            syn.trail("2804396", [y_ring, y_next]),
            syn.trail("2804397", [p1, p2, s1, s2]),
        )
    )
    return skeleton, layers, records


def report() -> MunicipalIndicioStretchReport:
    skeleton, layers, records = scenario()
    uc, _ = syn.use_case(syn.report(*records), layers, skeleton=skeleton)
    result = uc.execute(syn.INE)
    assert result is not None
    return result


def _axis_document(axis: StripAxis | AxisFailure) -> dict[str, object]:
    if isinstance(axis, AxisFailure):
        return {"via": axis.route_id, "detalle": axis.detail}
    return {
        "via": axis.route_id,
        "line": [list(p) for p in axis.line],
        "length_m": axis.length_m,
        "gaps_m": list(axis.gaps_m),
        "secondary": [
            {
                "number": s.number,
                "kind": s.kind,
                "parent": s.parent,
                "junction_km_m": s.junction_km_m,
                "line": [list(p) for p in s.line],
                "length_m": s.length_m,
            }
            for s in axis.secondary
        ],
    }


def golden_text() -> str:
    """Salida interna de `tramos-indicio` (con los ids de tramo) y los ejes completos, sin los
    campos que añade #1148."""
    result = report()
    document = {
        "tramos_indicio": json.loads(report_to_json_text(result)),
        "ejes": [_axis_document(axis) for axis in result.axes],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
