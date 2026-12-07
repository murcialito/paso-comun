"""Fábricas sintéticas de la señal `barrera_osm` (historia #644). Todo es inventado."""

from collections.abc import Sequence
from datetime import date

from parcel_intel.domain.cut_candidate import CutCandidate, SignalRef, SignalSupport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import Measurement, SourceRef, TrailRef
from parcel_intel.domain.geometry import BBox, MultiLineGeometry, Point
from parcel_intel.domain.physical_barrier import (
    OSM_LICENSE,
    OSM_SOURCE,
    BarrierDownload,
    BarrierKind,
    PhysicalBarrier,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

CODE = "28043"
BASE = 0.691
CONF = 0.415
DAY = date(2026, 12, 6)
BOX: BBox = (0.0, -2000.0, 4000.0, 2000.0)
"""Caja de las descargas sintéticas (ya ampliada); el tramo de los tests queda dentro."""


def line(*points: Point) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(tuple(points),), srid=25830)


def candidate(
    stretch: MultiLineGeometry,
    candidate_id: str = "0123456789abcdef",
    confidence: float = CONF,
    base: float | None = BASE,
    discrepancy_id: str = "r1",
) -> CutCandidate:
    support = SignalSupport(
        signal=SignalRef("parcela_no_camino", 1, "no_se_distingue"),
        support_fraction=1.0,
        no_data_fraction=0.0,
        provenance=(),
    )
    provenance = Provenance("sintético", "https://example.invalid/x", DAY)
    return CutCandidate(
        candidate_id=candidate_id,
        municipality_code=CODE,
        subject=TrailRef("VP-1", SourceRef("via_pecuaria_oficial", provenance, None)),
        discrepancy_ids=(discrepancy_id,),
        stretch=stretch,
        conditions=("no_se_distingue",),
        signals=(support,),
        confidence=confidence,
        evidence=() if base is None else (Measurement("confianza_base", base, "fraccion"),),
        method=CUT_METHOD,
    )


def provenance(kind: BarrierKind) -> Provenance:
    return Provenance(
        source=OSM_SOURCE,
        url=f"https://overpass-api.de/api/interpreter?data={kind}",
        retrieved_at=DAY,
        license=OSM_LICENSE,
        redistribution=Redistribution.INTERNAL_ONLY,
    )


def barrier(kind: BarrierKind, *points: Point) -> PhysicalBarrier:
    return PhysicalBarrier(kind=kind, points=tuple(points))


def downloads(
    barriers: Sequence[PhysicalBarrier] = (),
    box: BBox = BOX,
    missing: Sequence[BarrierKind] = (),
) -> dict[BarrierKind, BarrierDownload]:
    kinds: tuple[BarrierKind, ...] = ("gate", "fence", "access_private", "access_no")
    return {
        kind: BarrierDownload(
            kind=kind,
            bbox=box,
            barriers=tuple(b for b in barriers if b.kind == kind),
            provenance=provenance(kind),
            data_timestamp="2026-12-05T20:00:00Z",
        )
        for kind in kinds
        if kind not in missing
    }
