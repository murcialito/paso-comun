"""Isletas y cruces cortos con la red asfaltada del IGN, por trozo de indicio (historia #850,
ADR 0150).

Una glorieta cierra un anillo de la red asfaltada: la cara cerrada de radio equivalente
pequeño y forma compacta es una «isleta», y la parte de un trozo que cae dentro es un
artefacto del cruce. Un trozo corto que atraviesa una carretera casi en perpendicular es un
«cruce corto». Funciones puras y deterministas, sin red ni LLM. Solo stdlib. Los umbrales son
valores iniciales no validados (`ROAD_CROSSING_THRESHOLDS_NOTE`).
"""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain.built_zone import line_length
from parcel_intel.domain.geometry import Line, Point, PolygonPart, polygon_part_area, ring_perimeter
from parcel_intel.domain.indicio_stretches import point_along
from parcel_intel.domain.provenance import Provenance

ROAD_CROSSING_METHOD: Final = "red_ign_trozo@1"
ROAD_ISLAND_MAX_RADIUS_M: Final = 60.0
"""Radio equivalente √(A/π) máximo de una isleta (casos reales: 24, 27 y 46 m)."""
ROAD_ISLAND_MIN_COMPACTNESS: Final = 0.6
"""Compacidad 4πA/P² mínima: círculo 1, semicírculo 0,75, cuadrado 0,785."""
ROAD_CROSSING_DISTANCE_M: Final = 10.0
ROAD_CROSSING_MAX_M: Final = 40.0
ROAD_CROSSING_MIN_ANGLE_DEG: Final = 45.0
ROAD_SAMPLE_STEP_M: Final = 1.0
ROAD_CROSSING_THRESHOLDS_NOTE: Final = "valores iniciales no validados"
ROAD_LAYER_MISSING_REASON: Final = "capa camino_asfaltado ausente"
ROAD_RADIUS_BUCKETS: Final[tuple[tuple[str, float, float], ...]] = (
    ("0-20", 0.0, 20.0),
    ("20-40", 20.0, 40.0),
    ("40-60", 40.0, 60.0),
)
_DECIMALS = 2
_CELL_M = 50.0

RoadCrossingStatus = Literal["calculado", "sin_datos"]


@dataclass(frozen=True)
class RoadIsland:
    part: PolygonPart
    area_m2: float
    radius_m: float
    compactness: float


def road_islands(faces: Sequence[PolygonPart]) -> tuple[RoadIsland, ...]:
    """Caras con área > 0, radio equivalente ≤ máximo y compacidad ≥ mínima, en el orden de
    entrada."""
    result: list[RoadIsland] = []
    for part in faces:
        area = polygon_part_area(part)
        if area <= 0.0:
            continue
        perimeter = ring_perimeter(part.exterior)
        if perimeter <= 0.0:
            continue
        radius = math.sqrt(area / math.pi)
        compactness = 4.0 * math.pi * area / (perimeter * perimeter)
        if radius <= ROAD_ISLAND_MAX_RADIUS_M and compactness >= ROAD_ISLAND_MIN_COMPACTNESS:
            result.append(RoadIsland(part, area, radius, compactness))
    return tuple(result)


def island_radius_buckets(islands: Sequence[RoadIsland]) -> tuple[tuple[str, int], ...]:
    """Reparto por radio: [0, 20), [20, 40) y [40, 60]."""
    counts = {label: 0 for label, _, _ in ROAD_RADIUS_BUCKETS}
    last = ROAD_RADIUS_BUCKETS[-1][0]
    for island in islands:
        for label, low, high in ROAD_RADIUS_BUCKETS:
            if low <= island.radius_m < high or (label == last and island.radius_m == high):
                counts[label] += 1
                break
    return tuple(counts.items())


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = dx * dx + dy * dy
    t = 0.0 if span == 0.0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / span))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


class RoadSegmentIndex:
    """Rejilla de celdas de 50 m sobre los segmentos de las líneas."""

    def __init__(self, segments: Sequence[tuple[Point, Point]]) -> None:
        self._segments = tuple(segments)
        self._cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, (a, b) in enumerate(self._segments):
            for cx in range(self._cell(min(a[0], b[0])), self._cell(max(a[0], b[0])) + 1):
                for cy in range(self._cell(min(a[1], b[1])), self._cell(max(a[1], b[1])) + 1):
                    self._cells[(cx, cy)].append(i)

    @staticmethod
    def _cell(value: float) -> int:
        return math.floor(value / _CELL_M)

    @classmethod
    def from_lines(cls, lines: Sequence[Line]) -> "RoadSegmentIndex":
        return cls(
            [(a, b) for line in lines for a, b in zip(line, line[1:], strict=False) if a != b]
        )

    def nearest(self, point: Point, max_distance_m: float) -> tuple[float, Point, Point] | None:
        """El segmento más cercano a `point` a `max_distance_m` o menos (desempate: el
        primero en el orden de entrada), con su distancia; `None` si no hay."""
        seen: set[int] = set()
        for cx in range(
            self._cell(point[0] - max_distance_m), self._cell(point[0] + max_distance_m) + 1
        ):
            for cy in range(
                self._cell(point[1] - max_distance_m), self._cell(point[1] + max_distance_m) + 1
            ):
                seen.update(self._cells.get((cx, cy), ()))
        best: tuple[float, int] | None = None
        for i in sorted(seen):
            a, b = self._segments[i]
            d = _point_segment_distance(point, a, b)
            if d <= max_distance_m and (best is None or d < best[0]):
                best = (d, i)
        if best is None:
            return None
        a, b = self._segments[best[1]]
        return best[0], a, b


def short_crossing(piece: Line, roads: RoadSegmentIndex) -> bool:
    """Trozo de 0 a `ROAD_CROSSING_MAX_M` m con todos sus puntos (cada `ROAD_SAMPLE_STEP_M`,
    extremos incluidos) a `ROAD_CROSSING_DISTANCE_M` o menos de la red y cuya cuerda forma con
    el segmento más cercano a su punto medio un ángulo agudo ≥ `ROAD_CROSSING_MIN_ANGLE_DEG`."""
    length = line_length(piece)
    if length <= 0.0 or length > ROAD_CROSSING_MAX_M:
        return False
    steps = math.ceil(length / ROAD_SAMPLE_STEP_M)
    positions = [min(i * ROAD_SAMPLE_STEP_M, length) for i in range(steps)] + [length]
    for m in positions:
        if roads.nearest(point_along(piece, m), ROAD_CROSSING_DISTANCE_M) is None:
            return False
    start, end = point_along(piece, 0.0), point_along(piece, length)
    chord = (end[0] - start[0], end[1] - start[1])
    chord_length = math.hypot(*chord)
    if chord_length == 0.0:
        return False
    found = roads.nearest(point_along(piece, length / 2.0), ROAD_CROSSING_DISTANCE_M)
    if found is None:
        return False
    _, a, b = found
    segment = (b[0] - a[0], b[1] - a[1])
    cosine = abs(chord[0] * segment[0] + chord[1] * segment[1]) / (
        chord_length * math.hypot(*segment)
    )
    angle = math.degrees(math.acos(min(1.0, cosine)))
    return angle >= ROAD_CROSSING_MIN_ANGLE_DEG


@dataclass(frozen=True)
class StretchRoadCrossing:
    record_id: str
    piece_index: int
    length_m: float
    status: RoadCrossingStatus
    reason: str | None
    island: tuple[tuple[float, float], ...]
    short_crossing: bool


def stretch_road_crossing(
    record_id: str,
    piece_index: int,
    length_m: float,
    island: Sequence[tuple[float, float]],
    short: bool,
) -> StretchRoadCrossing:
    """Trozo calculado; los intervalos se redondean a 2 decimales y se descartan los vacíos."""
    rounded = tuple(
        (round(a, _DECIMALS) + 0.0, round(b, _DECIMALS) + 0.0)
        for a, b in island
        if round(b, _DECIMALS) > round(a, _DECIMALS)
    )
    return StretchRoadCrossing(record_id, piece_index, length_m, "calculado", None, rounded, short)


def stretch_road_crossing_unavailable(
    record_id: str, piece_index: int, length_m: float, reason: str
) -> StretchRoadCrossing:
    return StretchRoadCrossing(record_id, piece_index, length_m, "sin_datos", reason, (), False)


@dataclass(frozen=True)
class PavedRoadLayerSnapshot:
    lines: tuple[Line, ...]
    provenance: Provenance
    sha256: str
    attribution: str | None = None


@dataclass(frozen=True)
class MunicipalRoadCrossingReport:
    method: str
    municipality_code: str
    discrepancy_criterion_id: str
    layer_sha256: str | None
    layer_provenance: Provenance | None
    islands_by_radius: tuple[tuple[str, int], ...]
    stretches: tuple[StretchRoadCrossing, ...]
    layer_attribution: str | None = None


def road_crossing_thresholds() -> dict[str, float | str]:
    return {
        "radio_maximo_isleta_m": ROAD_ISLAND_MAX_RADIUS_M,
        "compacidad_minima_isleta": ROAD_ISLAND_MIN_COMPACTNESS,
        "distancia_cruce_m": ROAD_CROSSING_DISTANCE_M,
        "longitud_maxima_cruce_m": ROAD_CROSSING_MAX_M,
        "angulo_minimo_cruce_grados": ROAD_CROSSING_MIN_ANGLE_DEG,
        "paso_muestreo_m": ROAD_SAMPLE_STEP_M,
        "nota": ROAD_CROSSING_THRESHOLDS_NOTE,
    }
