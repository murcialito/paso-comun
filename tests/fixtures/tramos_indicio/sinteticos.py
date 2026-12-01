"""Dobles y franjas SINTÉTICAS de la historia #458 (EPSG:25830, X ≈ 460 000).

Ninguna geometría ni procedencia es real. Las franjas se construyen como polígonos de
anchura fija a lo largo de una polilínea (ejes rectos y en L), o a mano (Y, dos partes).
"""

import math
from collections.abc import Sequence
from datetime import date

from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.application.compute_indicio_stretches import ComputeIndicioStretchesUseCase
from parcel_intel.domain.discrepancy import Discrepancy, DiscrepancyKind, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION, SourceKind
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    MunicipalDiscrepancyReport,
)
from parcel_intel.domain.geometry import Geometry, Line, MultiLineGeometry, Ring, TrailShape
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_LICENSE, LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import LivestockTrailCacheUnavailableError
from parcel_intel.ports.strip_skeleton import StripSkeletonPort
from tests.cut_signal_support import ReportSource

INE = "28043"
X, Y = 460000.0, 4436000.0
TODAY = date(2026, 12, 1)
IDEM = Provenance(
    "idem (sintético)",
    "https://example.invalid/idem",
    TODAY,
    LIVESTOCK_TRAIL_LICENSE,
    Redistribution.PUBLIC,
)


def strip_along(axis: Line, half_width: float) -> Ring:
    """Franja de semianchura fija alrededor de una polilínea (inglete en los codos),
    antihoraria, cerrada."""
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(axis):
        normals = []
        if i > 0:
            normals.append(_normal(axis[i - 1], axis[i]))
        if i < len(axis) - 1:
            normals.append(_normal(axis[i], axis[i + 1]))
        nx = sum(n[0] for n in normals)
        ny = sum(n[1] for n in normals)
        norm = math.hypot(nx, ny)
        nx, ny = nx / norm, ny / norm
        cos = nx * normals[0][0] + ny * normals[0][1]
        scale = half_width / cos
        left.append((x + nx * scale, y + ny * scale))
        right.append((x - nx * scale, y - ny * scale))
    ring = [*right, *reversed(left)]
    return (*ring, ring[0])


def _normal(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    return (-dy / length, dx / length)


def rotate_ring(ring: Ring, start: int) -> Ring:
    """El mismo anillo cerrado, empezando en el vértice `start`."""
    open_ring = ring[:-1]
    rotated = (*open_ring[start:], *open_ring[:start])
    return (*rotated, rotated[0])


def trail(
    code: str,
    rings: Sequence[Ring],
    trail_type: str = "Vereda",
    clipped: Geometry | None = None,
) -> ClippedLivestockTrail:
    geometry = Geometry(tuple(rings), 25830)
    source = LivestockTrail(
        trail_type=trail_type,
        name=f"Vía sintética {code}",
        municipality_code=INE,
        municipality_name="Sintético",
        trail_code=code,
        length_m=1000.0,
        area_m2=1000.0,
        geometry=geometry,
        provenance=IDEM,
    )
    piece = clipped if clipped is not None else geometry
    return ClippedLivestockTrail(source, piece, 1000.0, 1.0)


def layer(*trails: ClippedLivestockTrail, code: str = INE) -> MunicipalLivestockTrailLayer:
    boundary = MunicipalBoundary(
        code,
        "Sintético",
        Geometry((((X - 5000, Y - 5000), (X + 5000, Y - 5000), (X + 5000, Y + 5000)),), 25830),
        IDEM,
    )
    ordered = tuple(sorted(trails, key=lambda t: (t.source.trail_code, t.source.name)))
    return MunicipalLivestockTrailLayer(boundary, ordered)


class FakeLayers:
    """`MunicipalLivestockTrailLayerPort`; un municipio ausente es una caché que falta."""

    def __init__(self, *layers: MunicipalLivestockTrailLayer) -> None:
        self._layers = {item.municipality.ine_code: item for item in layers}
        self.requests: list[str] = []

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        self.requests.append(municipality_code)
        if municipality_code not in self._layers:
            raise LivestockTrailCacheUnavailableError(municipality_code, "RawCacheMissError")
        return self._layers[municipality_code]


class MemorySink:
    def __init__(self) -> None:
        self.written: list[MunicipalIndicioStretchReport] = []

    def write(self, report: MunicipalIndicioStretchReport) -> None:
        self.written.append(report)


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(kind, Provenance(kind, f"https://example.invalid/{kind}", TODAY), None)


def record(
    record_id: str,
    zone: TrailShape,
    trail_id: str,
    kind: DiscrepancyKind = "AUSENTE_EN_FUENTE",
    subject: SourceKind = "via_pecuaria_oficial",
    counterpart: SourceKind = "ign_red_transporte",
) -> DiscrepancyRecord:
    ref = TrailRef(trail_id, _source(subject))
    discrepancy = Discrepancy(kind, zone, ref, _source(counterpart), (), 0.5, (), CRITERION)
    return DiscrepancyRecord(record_id, discrepancy, (), False)


def lines(*parts: Line) -> MultiLineGeometry:
    return MultiLineGeometry(tuple(parts), 25830)


def report(*records: DiscrepancyRecord, code: str = INE) -> MunicipalDiscrepancyReport:
    return MunicipalDiscrepancyReport(code, CRITERION.identifier, (), records, False, "Sint")


def use_case(
    discrepancies: MunicipalDiscrepancyReport | None,
    layers: FakeLayers,
    sink: MemorySink | None = None,
    scope: tuple[str, ...] = (INE,),
    skeleton: StripSkeletonPort | None = None,
) -> tuple[ComputeIndicioStretchesUseCase, MemorySink]:
    sink = sink if sink is not None else MemorySink()
    return (
        ComputeIndicioStretchesUseCase(
            reports=ReportSource(discrepancies),
            layers=layers,
            skeleton=skeleton if skeleton is not None else ShapelyStripSkeleton(),
            sink=sink,
            scope=scope,
        ),
        sink,
    )
