"""Recorte de una pieza de franja aprobada con los trozos retirados por #416 (historia #772,
ADR 0136, que precisa el ADR 0104 con el ADR 0128).

A la pieza se le resta la unión de los pasillos de `STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M` a
cada lado de cada trozo retirado (extremos planos; lo hace `CorridorSubtractionPort`). Aquí se
decide qué partes del resto se publican: una parte con hueco no (el pasillo quedaría dentro y su
contorno rodearía las casas) y tampoco una parte de menos de `WITHDRAWAL_SLIVER_M × anchura
media` de la pieza (`2·área/perímetro`), el análogo en superficie del residuo del ADR 0128. Solo
stdlib; la geometría va en EPSG:25830.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Line,
    PolygonPart,
    bbox_of,
    expand_bbox,
    polygon_area,
    polygon_part_area,
    ring_perimeter,
)
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_SLIVER_M

STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M: Final = 40.0
"""Semiancho del pasillo: la cañada mide 75,22 m, así que el pasillo cruza la franja entera
desde su eje. Valor inicial no validado."""
STRIP_CUT_METHOD: Final = "recorte_franja@1"


@dataclass(frozen=True)
class StripCutNotes:
    """Recuentos del recorte de un municipio: lo único que va a la procedencia."""

    file_method: str  # método del fichero de trozos retirados
    file_fingerprint: str  # `huella_publicacion` del fichero
    withdrawn_pieces: int  # trozos retirados del municipio
    cut: int = 0  # piezas publicadas con menos superficie que la entera
    removed: int = 0  # piezas sin resto: no se publican
    holed_parts: int = 0  # partes con hueco descartadas


@dataclass(frozen=True)
class StripCut:
    geometry: Geometry | None  # None: la pieza no tiene resto publicable
    holed_parts: int


def mean_width_m(piece: Geometry) -> float:
    """`2·área/perímetro` de la pieza entera (0 si no tiene perímetro)."""
    perimeter = sum(ring_perimeter(ring) for ring in piece.rings)
    return 2 * polygon_area(piece) / perimeter if perimeter > 0 else 0.0


def lines_near(
    piece: Geometry,
    lines: Sequence[Line],
    half_width_m: float = STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
) -> tuple[Line, ...]:
    """Las líneas cuyo pasillo puede tocar la pieza (cajas envolventes): las demás no cortan."""
    if not piece.rings or not any(piece.rings):
        return ()
    box = bbox_of(piece)
    return tuple(
        line for line in lines if line and _overlap(box, expand_bbox(_line_box(line), half_width_m))
    )


def _line_box(line: Line) -> BBox:
    xs = [x for x, _ in line]
    ys = [y for _, y in line]
    return (min(xs), min(ys), max(xs), max(ys))


def _overlap(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def strip_cut(piece: Geometry, parts: tuple[PolygonPart, ...]) -> StripCut:
    """Qué se publica del `piece` tras restarle los pasillos (`parts` es el resto). Si el resto
    es la pieza tal cual (nada que restar), se devuelve la misma pieza."""
    if tuple(p.exterior for p in parts) == piece.rings and not any(p.holes for p in parts):
        return StripCut(piece, 0)
    minimum = WITHDRAWAL_SLIVER_M * mean_width_m(piece)
    kept: list[PolygonPart] = []
    holed = 0
    for part in parts:
        if part.holes:
            holed += 1
        elif polygon_part_area(part) >= minimum:
            kept.append(part)
    if not kept:
        return StripCut(None, holed)
    return StripCut(Geometry(rings=tuple(p.exterior for p in kept), srid=piece.srid), holed)


def cut_strip_geometry(piece: Geometry, parts: tuple[PolygonPart, ...]) -> Geometry | None:
    """La geometría que se publica de `piece` dado su resto `parts`; `None` si no queda nada."""
    return strip_cut(piece, parts).geometry
