"""SIGPAC SINTÉTICO para la señal de ocupación de la franja (historia #241, ADR 0071).

El SIGPAC real no puede ir al repo público (licencia `asumido`, solo uso interno), así que
se genera una rejilla de recintos inventados sobre las piezas reales de vías pecuarias de
#36 (fixtures de IDEM). Ninguna geometría ni ningún uso es real.

Celdas cuadradas de lado `SIDE_M` alineadas al origen (`i = floor(x / S)`, `j = floor(y /
S)`), solo las que tocan el bbox de alguna pieza. Uso de la celda: `USES[(i + 3 * j) % 10]`
(incluye el desconocido `FF`, CA11). Casos no triviales (lección de 0001):

- `i % 4 == 0`: un recinto **multiparte** con la celda `i` y la `i + 2` (si está en el
  conjunto; entonces la `i + 2` no emite recinto propio), con el uso de la celda `i`;
- `i % 4 == 2` cuya `i - 2` no está: recinto propio de una parte;
- `i % 4 == 1 and j % 2 == 0`: recinto con **hueco** cuadrado centrado de `HOLE_M` y, justo
  después, una **isla** `PR` que lo llena;
- `i % 4 == 3 and j % 3 == 1`: **sin recinto** (franja sin cubrir);
- `i % 4 == 3 and j % 3 == 0`: recinto normal y, al final de todos, un **duplicado** `TA`
  de la celda (solape: no debe sumar).

Orden de emisión: `j` asc, `i` asc; los duplicados al final en el mismo orden;
`record_number` 1..n. Exteriores horarios y huecos antihorarios (convención Shapefile).

`build_zip_sintetico()` da el ZIP (vértices a EPSG:4258 con `pyproj`, 9 decimales) con el
señuelo `TITULAR` de #239. Uso: `uv run python tests/fixtures/ocupacion/sigpac_sintetico.py`
reescribe `recintos_ocupacion.zip`; un test lo regenera en memoria y lo compara byte a byte.
"""

import math
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:  # ejecutado como script
    sys.path.insert(0, str(ROOT))

from pyproj import Transformer  # noqa: E402

from parcel_intel.domain.geometry import Geometry, Ring, shape_bbox  # noqa: E402
from parcel_intel.domain.sigpac_enclosure import EnclosurePart, SigpacEnclosure  # noqa: E402
from tests.fixtures.sigpac.generar_zip_sintetico import SyntheticRecord, build_zip  # noqa: E402

DIRECTORY = Path(__file__).parent
ZIP_PATH = DIRECTORY / "recintos_ocupacion.zip"
TODAY = date(2026, 11, 29)

SIDE_M = 700.0  # el diseño proponía 400; ver ADR 0071, «Oráculo de CA8»
HOLE_M = 200.0
USES = ("TA", "PR", "OV", "CA", "VI", "FO", "TA", "PS", "FF", "OV")

type Cell = tuple[int, int]


@dataclass(frozen=True)
class SyntheticEnclosure:
    record_number: int
    use: str
    parts: tuple[tuple[Ring, tuple[Ring, ...]], ...]  # (exterior, huecos) en EPSG:25830


def _square(x0: float, y0: float, side: float, clockwise: bool) -> Ring:
    a, b, c, d = (x0, y0), (x0, y0 + side), (x0 + side, y0 + side), (x0 + side, y0)
    ring = (a, b, c, d, a)  # horario con x hacia el este e y hacia el norte
    return ring if clockwise else tuple(reversed(ring))


def _cell_square(cell: Cell) -> Ring:
    return _square(cell[0] * SIDE_M, cell[1] * SIDE_M, SIDE_M, clockwise=True)


def _hole(cell: Cell, clockwise: bool) -> Ring:
    margin = (SIDE_M - HOLE_M) / 2
    return _square(cell[0] * SIDE_M + margin, cell[1] * SIDE_M + margin, HOLE_M, clockwise)


def cells_for(pieces: Sequence[Geometry]) -> set[Cell]:
    cells: set[Cell] = set()
    for geometry in pieces:
        minx, miny, maxx, maxy = shape_bbox(geometry)
        for i in range(math.floor(minx / SIDE_M), math.floor(maxx / SIDE_M) + 1):
            for j in range(math.floor(miny / SIDE_M), math.floor(maxy / SIDE_M) + 1):
                cells.add((i, j))
    return cells


def cell_use(cell: Cell) -> str:
    return USES[(cell[0] + 3 * cell[1]) % 10]


def synthetic_records(pieces: Sequence[Geometry]) -> list[SyntheticEnclosure]:
    cells = cells_for(pieces)
    emitted: list[tuple[str, tuple[tuple[Ring, tuple[Ring, ...]], ...]]] = []
    duplicates: list[Cell] = []
    for cell in sorted(cells, key=lambda c: (c[1], c[0])):
        i, j = cell
        use = cell_use(cell)
        if i % 4 == 0:
            parts: list[tuple[Ring, tuple[Ring, ...]]] = [(_cell_square(cell), ())]
            if (i + 2, j) in cells:
                parts.append((_cell_square((i + 2, j)), ()))
            emitted.append((use, tuple(parts)))
        elif i % 4 == 2:
            if (i - 2, j) not in cells:
                emitted.append((use, ((_cell_square(cell), ()),)))
        elif i % 4 == 1 and j % 2 == 0:
            emitted.append((use, ((_cell_square(cell), (_hole(cell, clockwise=False),)),)))
            emitted.append(("PR", ((_hole(cell, clockwise=True), ()),)))
        elif i % 4 == 3 and j % 3 == 1:
            continue
        else:
            emitted.append((use, ((_cell_square(cell), ()),)))
            if i % 4 == 3 and j % 3 == 0:
                duplicates.append(cell)
    emitted.extend(("TA", ((_cell_square(cell), ()),)) for cell in duplicates)
    return [
        SyntheticEnclosure(number, use, parts)
        for number, (use, parts) in enumerate(emitted, start=1)
    ]


def to_enclosures(records: Sequence[SyntheticEnclosure]) -> tuple[SigpacEnclosure, ...]:
    """Recintos de dominio sin reproyectar (exactos, para CA8)."""
    return tuple(
        SigpacEnclosure(
            record_number=record.record_number,
            use_code=record.use,
            parts=tuple(EnclosurePart(exterior, holes) for exterior, holes in record.parts),
            srid=25830,
        )
        for record in records
    )


_TO_ETRS89 = Transformer.from_crs("EPSG:25830", "EPSG:4258", always_xy=True)


def _geographic(ring: Ring) -> Ring:
    return tuple(
        (round(lon, 9), round(lat, 9)) for lon, lat in (_TO_ETRS89.transform(x, y) for x, y in ring)
    )


def to_zip_records(records: Sequence[SyntheticEnclosure]) -> list[SyntheticRecord]:
    return [
        SyntheticRecord(
            tuple(
                _geographic(ring) for exterior, holes in record.parts for ring in (exterior, *holes)
            ),
            record.use,
        )
        for record in records
    ]


def colmenar_pieces() -> list[Geometry]:
    """Geometrías de las piezas `via` de 28043 de las fixtures de #36, en su orden."""
    from parcel_intel.domain.livestock_trail import livestock_trail_role
    from tests.municipal_layer_fixtures import prepare_cache

    with tempfile.TemporaryDirectory() as directory:
        layers = prepare_cache(Path(directory), TODAY)
    [layer] = [layer for layer in layers if layer.municipality.ine_code == "28043"]
    return [
        p.geometry
        for p in layer.trails
        if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
    ]


def build_zip_sintetico(pieces: Sequence[Geometry] | None = None) -> bytes:
    found = colmenar_pieces() if pieces is None else pieces
    return build_zip(to_zip_records(synthetic_records(found)))


def main() -> None:
    ZIP_PATH.write_bytes(build_zip_sintetico())


if __name__ == "__main__":
    main()
