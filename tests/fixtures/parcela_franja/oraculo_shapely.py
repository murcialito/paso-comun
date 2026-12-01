"""Oráculo de CA11 de la historia #443 (ADR 0087): script INDEPENDIENTE del código evaluado.

Solo usa `shapely` y las fixtures reales de #36; no importa `domain/parcel_strip.py` ni el
adapter `ShapelyParcelStripCover`. La pieza es la `2804303` de Colmenar de Oreja (28043): una
Vereda de dos anillos con curvas. Dos parcelas sintéticas la cortan en diagonal: una no camino
(`no_camino`, lado s <= +10 m de la diagonal del bbox) y una de camino (`camino`, lado s >= 0),
que se solapan en una banda de 10 m que va a camino por prioridad.

La erosión se calcula aquí de OTRA forma que en el adapter: en vez de `buffer(-t)` de la región
no camino, se le resta el `buffer(+t)` de su complemento dentro de una caja grande. Para una
región convexa como esta, las dos formas son exactas.

Uso: `uv run python tests/fixtures/parcela_franja/oraculo_shapely.py`
"""

import math
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shapely import box, unary_union  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

PIECE_CODE = "2804303"
TOLERANCE_M = 3.0
OVERLAP_M = 10.0
TODAY = date(2026, 11, 30)

Ring = tuple[tuple[float, float], ...]


def real_piece() -> tuple[Ring, ...]:
    """Anillos de la pieza `via` `2804303` de 28043 en las fixtures de #36."""
    from parcel_intel.domain.livestock_trail import livestock_trail_role
    from tests.municipal_layer_fixtures import prepare_cache

    with tempfile.TemporaryDirectory() as directory:
        layers = prepare_cache(Path(directory), TODAY)
    [layer] = [layer for layer in layers if layer.municipality.ine_code == "28043"]
    [piece] = [
        p
        for p in layer.trails
        if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
        and p.source.trail_code == PIECE_CODE
    ]
    return piece.geometry.rings


def diagonal_parcels(rings: tuple[Ring, ...]) -> tuple[Ring, Ring]:
    """(no camino, camino): dos cuadriláteros grandes a cada lado de la diagonal del bbox."""
    xs = [x for ring in rings for x, _ in ring]
    ys = [y for ring in rings for _, y in ring]
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    length = math.hypot(maxx - minx, maxy - miny)
    ux, uy = (maxx - minx) / length, (maxy - miny) / length
    nx, ny = -uy, ux
    far = 2 * length

    def quad(s0: float, s1: float) -> Ring:
        corners = [(-far, s0), (far, s0), (far, s1), (-far, s1), (-far, s0)]
        return tuple((cx + a * ux + s * nx, cy + a * uy + s * ny) for a, s in corners)

    return quad(-far, OVERLAP_M), quad(0.0, far)


def oracle(
    rings: tuple[Ring, ...], non_road: Ring, road: Ring, tolerance_m: float = TOLERANCE_M
) -> dict[str, float]:
    strip = unary_union([Polygon(ring) for ring in rings])
    n_shape = Polygon(non_road)
    r_shape = Polygon(road)
    road_in = strip.intersection(r_shape)
    non_road_region = n_shape.difference(r_shape)
    non_road_in = strip.intersection(non_road_region)
    frame = box(*non_road_region.buffer(10 * tolerance_m + 10).bounds)
    eroded = non_road_region.difference(frame.difference(non_road_region).buffer(tolerance_m))
    core = strip.intersection(eroded)
    parts = list(getattr(core, "geoms", [core]))
    return {
        "strip_area_m2": strip.area,
        "road_m2": road_in.area,
        "non_road_m2": non_road_in.area,
        "other_m2": 0.0,
        "core_m2": core.area,
        "largest_core_patch_m2": max((p.area for p in parts if not p.is_empty), default=0.0),
        "non_road_parcel_count": 1.0 if n_shape.intersection(core).area > 1e-6 else 0.0,
    }


def main() -> None:
    rings = real_piece()
    non_road, road = diagonal_parcels(rings)
    for key, value in oracle(rings, non_road, road).items():
        print(f"{key}|{value:.6f}")


if __name__ == "__main__":
    main()
