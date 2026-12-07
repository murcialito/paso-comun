"""Señal interna `barrera_osm` de un candidato a corte (historia #644, ADR 0121 §6-§10).

Corrobora un candidato que ya existe con las cancelas, vallas y accesos cerrados de
OpenStreetMap que tiene cerca. NO es una señal de `build_cut_candidates`: no toca `confidence`,
ni la huella de revisión, ni el fichero de candidatos, porque OSM es ODbL y la confianza se
publica (ADR 0035). Solo produce una `confianza_revision` interna, en un fichero aparte.
Solo stdlib."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Point,
    TrailShape,
    expand_bbox,
    ring_perimeter,
    ring_signed_area,
    segment_distance,
    shape_segments,
)
from parcel_intel.domain.physical_barrier import (
    BARRIER_KINDS,
    BarrierDownload,
    BarrierKind,
    PhysicalBarrier,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex

BARRIER_SIGNAL_METHOD = CriterionRef("barrera_osm", 1)

NEAR_M = 10.0
BAND_M = 25.0
"""Umbrales iniciales NO validados (ADR 0121): cada cambio sube `barrera_osm@N`."""

Band = Literal["cerca", "banda"]

BARRIER_WEIGHTS: Mapping[tuple[BarrierKind, Band], float] = MappingProxyType(
    {
        ("gate", "cerca"): 0.30,
        ("gate", "banda"): 0.15,
        ("fence", "cerca"): 0.30,
        ("fence", "banda"): 0.15,
        ("access_private", "cerca"): 0.10,
        ("access_private", "banda"): 0.0,
        ("access_no", "cerca"): 0.10,
        ("access_no", "banda"): 0.0,
    }
)

BARRIER_SIGNAL_ACTIVE = False
"""Lo enciende el fundador en una PR tras medir (#645). #644 no la lee."""

BarrierStatus = Literal["con_barrera", "sin_barrera", "sin_datos"]

BASE_CONFIDENCE_MEASURE = "confianza_base"
_DECIMALS = 3
_DISTANCE_DECIMALS = 2


def strip_half_width(shape: TrailShape) -> float:
    """Semianchura aproximada del sujeto: 0 en líneas; en una franja, el máximo de
    `|área| / perímetro` de sus anillos válidos (el mismo cálculo que el pseudo-eje de
    `trail_samples`: distancia del pseudo-eje al borde)."""
    if not isinstance(shape, Geometry):
        return 0.0
    widths = [0.0]
    for ring in shape.rings:
        if len(ring) < 3:
            continue
        perimeter = ring_perimeter(ring)
        area = abs(ring_signed_area(ring))
        if perimeter > 0.0 and area > 0.0:
            widths.append(area / perimeter)
    return max(widths)


def _barrier_segments(barrier: PhysicalBarrier) -> list[tuple[Point, Point]]:
    points = barrier.points
    if len(points) == 1:
        return [(points[0], points[0])]
    return list(zip(points, points[1:], strict=False))


def _bbox_inside(inner: BBox, outer: BBox) -> bool:
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def barrier_distance(
    barrier: PhysicalBarrier, stretch: Sequence[tuple[Point, Point]], half_width: float
) -> float:
    """`max(0, d − h)`: `d` es la distancia mínima entre los segmentos de la barrera (un nodo es
    un segmento degenerado) y los del tramo; `h` la semianchura del sujeto. Se mide al borde de
    la franja, como los números de #589. Un tramo sin segmentos da infinito."""
    best = math.inf
    for b1, b2 in _barrier_segments(barrier):
        for s1, s2 in stretch:
            best = min(best, segment_distance(b1, b2, s1, s2))
    if math.isinf(best):
        return best
    return max(0.0, best - half_width)


def review_confidence(confidence: float, base_confidence: float, weight: float) -> float:
    """`min(d, round(d · (1 − (1 − c/d) · (1 − w)), 3))`, con `c` = confianza y `d` = confianza
    base. El «O ruidoso» del ADR 0062 §4 con la barrera como un factor más. Cumple
    `c ≤ resultado ≤ d` y, sin peso, igual a `c`. Con `d = 0` devuelve `c`."""
    if base_confidence <= 0.0 or weight <= 0.0:
        return confidence
    value = base_confidence * (1.0 - (1.0 - confidence / base_confidence) * (1.0 - weight))
    return min(base_confidence, round(value, _DECIMALS))


@dataclass(frozen=True)
class NearBarrier:
    kind: BarrierKind
    distance_m: float  # 2 decimales


@dataclass(frozen=True)
class BarrierReading:
    candidate_id: str
    status: BarrierStatus
    reason: str | None
    confidence: float
    base_confidence: float
    review_confidence: float
    weight: float
    barriers: tuple[NearBarrier, ...]  # <= BAND_M, por (distancia, tipo)


@dataclass(frozen=True)
class MunicipalBarrierReport:
    municipality_code: str
    method: CriterionRef
    readings: tuple[BarrierReading, ...]  # orden del fichero de candidatos
    provenance: tuple[Provenance, ...]  # las 4 descargas; vacío si no hubo datos


def base_confidence_of(candidate: CutCandidate) -> float | None:
    for measurement in candidate.evidence:
        if measurement.name == BASE_CONFIDENCE_MEASURE:
            return measurement.value
    return None


def no_data_reading(candidate: CutCandidate, reason: str) -> BarrierReading:
    """`sin_datos` con su motivo: la confianza de revisión es la confianza (nunca «sin barrera»)."""
    base = base_confidence_of(candidate)
    return BarrierReading(
        candidate_id=candidate.candidate_id,
        status="sin_datos",
        reason=reason,
        confidence=candidate.confidence,
        base_confidence=candidate.confidence if base is None else base,
        review_confidence=candidate.confidence,
        weight=0.0,
        barriers=(),
    )


class BarrierIndex:
    """Índice de rejilla (`GridIndex`) sobre las barreras de las descargas, construido una vez
    por municipio. Los tipos que faltan en `downloads` se reportan en `missing`."""

    def __init__(self, downloads: Mapping[BarrierKind, BarrierDownload]) -> None:
        self._downloads = dict(downloads)
        items: list[tuple[BBox, PhysicalBarrier]] = []
        for kind in BARRIER_KINDS:
            download = self._downloads.get(kind)
            if download is None:
                continue
            for barrier in download.barriers:
                xs = [x for x, _ in barrier.points]
                ys = [y for _, y in barrier.points]
                items.append(((min(xs), min(ys), max(xs), max(ys)), barrier))
        self._index: GridIndex[PhysicalBarrier] = GridIndex.build(items)

    @property
    def missing(self) -> tuple[BarrierKind, ...]:
        return tuple(kind for kind in BARRIER_KINDS if kind not in self._downloads)

    def covers(self, box: BBox) -> bool:
        return all(_bbox_inside(box, d.bbox) for d in self._downloads.values())

    def near(self, box: BBox) -> tuple[PhysicalBarrier, ...]:
        return self._index.query(box)


def _band(distance: float) -> Band | None:
    if distance <= NEAR_M:
        return "cerca"
    if distance <= BAND_M:
        return "banda"
    return None


def read_barriers(
    candidate: CutCandidate,
    half_width: float,
    downloads: Mapping[BarrierKind, BarrierDownload],
    index: BarrierIndex | None = None,
) -> BarrierReading:
    """Lectura de `barrera_osm@1` de un candidato. El peso es el MAYOR de las barreras a
    ≤ `BAND_M` (no se suman). `con_barrera` si peso > 0; `sin_barrera` solo con las 4 descargas
    y el tramo, ampliado `BAND_M + h`, dentro de sus cajas; `sin_datos` con motivo en otro caso."""
    base = base_confidence_of(candidate)
    if base is None:
        return no_data_reading(candidate, "el candidato no trae la confianza base")
    idx = index if index is not None else BarrierIndex(downloads)
    if idx.missing:
        return no_data_reading(
            candidate,
            f"sin caché de OSM de {idx.missing[0]}; ejecuta osm-barreras-municipios en local",
        )
    segments = shape_segments(candidate.stretch)
    if not segments:
        return no_data_reading(candidate, "el tramo no tiene segmentos")
    xs = [coordinate for (a, b) in segments for coordinate in (a[0], b[0])]
    ys = [coordinate for (a, b) in segments for coordinate in (a[1], b[1])]
    box = expand_bbox((min(xs), min(ys), max(xs), max(ys)), BAND_M + half_width)

    near: list[NearBarrier] = []
    weight = 0.0
    for barrier in idx.near(box):
        distance = barrier_distance(barrier, segments, half_width)
        band = _band(distance)
        if band is None:
            continue
        near.append(NearBarrier(barrier.kind, round(distance, _DISTANCE_DECIMALS)))
        weight = max(weight, BARRIER_WEIGHTS[(barrier.kind, band)])
    near.sort(key=lambda n: (n.distance_m, n.kind))

    if weight > 0.0:
        status: BarrierStatus = "con_barrera"
    elif idx.covers(box):
        status = "sin_barrera"
    else:
        return no_data_reading(
            candidate, f"el tramo, ampliado {BAND_M:g} m, sale de la caja de OSM descargada"
        )
    return BarrierReading(
        candidate_id=candidate.candidate_id,
        status=status,
        reason=None,
        confidence=candidate.confidence,
        base_confidence=base,
        review_confidence=review_confidence(candidate.confidence, base, weight),
        weight=weight,
        barriers=tuple(near),
    )
