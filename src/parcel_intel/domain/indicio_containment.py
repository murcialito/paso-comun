"""Regla `tramo_contenido@1`: un tramo de indicio casi entero dentro de otro de la misma vía
(historia #1024, hija A de #1018, ADR 0171).

La unión por casi igualdad (ADR 0140) solo junta pares con Hausdorff <= 100 m; un tramo corto que
queda dentro de uno largo de otra fuente se revisa dos veces. Esta regla los reconoce SOLO para la
cola del backoffice: no cambia ids, `huella_indicio@1` ni lo publicado.

Dos tramos de la colección revisable forman un par si tienen la misma `tramo.via` no nula, solo
líneas, conjuntos de contraparte disjuntos y no vacíos, el corto mide >= 50 m y >= 50 % del largo
y >= 90 % del corto está a <= 10 m del largo (EPSG:25830, `overlap_fraction` a 1 m). Los grupos
son siempre pares: un tramo que cumple con más de uno no se agrupa y se cuenta como ambiguo.
Solo stdlib y `domain`.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry, multiline_length
from parcel_intel.domain.indicio_package import ReviewableIndicio
from parcel_intel.domain.line_similarity import overlap_fraction

CONTAINMENT_METHOD: Final = "tramo_contenido@1"
CONTAINMENT_MIN_FRACTION: Final = 0.9  # del corto a <= tolerancia del largo
CONTAINMENT_TOLERANCE_M: Final = 10.0
CONTAINMENT_MIN_SHORT_M: Final = 50.0  # tramo significativo, ADR 0091
CONTAINMENT_MIN_RATIO: Final = 0.5  # corto / largo
CONTAINMENT_STEP_M: Final = 1.0  # muestreo de overlap_fraction (ADR 0038 y 0140)

_COUNTERPART_ROLE: Final = "contraparte"
_Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class ContainedPair:
    long_id: str
    short_id: str
    fraction: float  # del corto a <= 10 m del largo
    long_m: float
    short_m: float


@dataclass(frozen=True)
class ContainmentAssessment:
    municipality_code: str
    pairs: tuple[ContainedPair, ...]  # en el orden del índice del largo
    ambiguous: int  # tramos en más de un par que cumple (sus pares no se agrupan)


def contrast_counterparts(item: ReviewableIndicio) -> frozenset[str]:
    """`origen` de las entradas de `evidence` con papel «contraparte» (una unión trae las dos)."""
    return frozenset(
        origin for role, origin, _year in item.evidence if role == _COUNTERPART_ROLE and origin
    )


def _box(shape: MultiLineGeometry) -> _Box | None:
    points = [p for line in shape.lines if len(line) >= 2 for p in line]
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _near(a: _Box, b: _Box, margin: float) -> bool:
    return not (
        a[0] > b[2] + margin or b[0] > a[2] + margin or a[1] > b[3] + margin or b[1] > a[3] + margin
    )


def _via(item: ReviewableIndicio) -> str | None:
    via = item.stretch.get("via")
    return via if isinstance(via, str) and via else None


def contained_pairs(
    code: str,
    items: Sequence[ReviewableIndicio],
    metric: Sequence[MultiLineGeometry | None],
) -> ContainmentAssessment:
    """Los pares (largo, corto) de `items`, con `metric[i]` la geometría de `items[i]` en
    EPSG:25830 (`None` si trae polígono o no tiene línea). Un `metric` de otro tamaño es un error
    de programación."""
    if len(metric) != len(items):
        raise ValueError("debe haber una geometría métrica por tramo")
    by_via: dict[str, list[int]] = defaultdict(list)
    for position, item in enumerate(items):
        via = _via(item)
        if via is not None and metric[position] is not None and not item.polygons:
            by_via[via].append(position)
    counterparts = {p: contrast_counterparts(items[p]) for ps in by_via.values() for p in ps}
    lengths = {
        p: multiline_length(shape)
        for ps in by_via.values()
        for p in ps
        if (shape := metric[p]) is not None
    }
    boxes = {
        p: _box(shape) for ps in by_via.values() for p in ps if (shape := metric[p]) is not None
    }
    found: list[tuple[int, int, ContainedPair]] = []
    for positions in by_via.values():
        for n, i in enumerate(positions):
            for j in positions[n + 1 :]:
                if not counterparts[i] or not counterparts[j] or counterparts[i] & counterparts[j]:
                    continue
                # Largo = el de mayor longitud; si empatan, el que va antes en el índice.
                long_p, short_p = (i, j) if lengths[i] >= lengths[j] else (j, i)
                short_m, long_m = lengths[short_p], lengths[long_p]
                if short_m < CONTAINMENT_MIN_SHORT_M or short_m < CONTAINMENT_MIN_RATIO * long_m:
                    continue
                box_long, box_short = boxes[long_p], boxes[short_p]
                if box_long is None or box_short is None:
                    continue
                if not _near(box_long, box_short, CONTAINMENT_TOLERANCE_M):
                    continue
                long_shape, short_shape = metric[long_p], metric[short_p]
                assert long_shape is not None and short_shape is not None
                fraction = overlap_fraction(
                    short_shape, long_shape, CONTAINMENT_TOLERANCE_M, CONTAINMENT_STEP_M
                )
                if fraction < CONTAINMENT_MIN_FRACTION:
                    continue
                pair = ContainedPair(
                    items[long_p].tramo_id, items[short_p].tramo_id, fraction, long_m, short_m
                )
                found.append((long_p, short_p, pair))
    appearances: dict[int, int] = defaultdict(int)
    for long_p, short_p, _pair in found:
        appearances[long_p] += 1
        appearances[short_p] += 1
    ambiguous = {p for p, count in appearances.items() if count > 1}
    kept = [
        (long_p, short_p, pair)
        for long_p, short_p, pair in found
        if long_p not in ambiguous and short_p not in ambiguous
    ]
    kept.sort(key=lambda entry: (entry[0], entry[1]))
    return ContainmentAssessment(code, tuple(pair for _l, _s, pair in kept), len(ambiguous))
