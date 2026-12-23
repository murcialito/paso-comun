"""Resto de una unión por casi igualdad (historia #930, ADR 0163).

La unión por casi igualdad (ADR 0140) publica la geometría, los km y el id del primer origen en
`CONTRAST_ORDER`. Con tramos sobre el eje, los orígenes son trozos del mismo eje entre sus km
(`IndicioStretch.line`), así que lo que un origen absorbido deja fuera de la feature unida es una
resta de intervalos de km:

- `union_rests(members)`: por cada origen absorbido, en orden, su intervalo de km menos el de la
  feature unida y el de los restos ya publicados del grupo (0, 1 o 2 trozos). Su línea es la del
  origen cortada en la proyección del extremo de lo publicado, así que linda con ella. Es
  candidato si algún punto suyo queda a más de `NEAR_TOLERANCE_M` de lo publicado; se publica si
  mide `REST_MIN_LENGTH_M` o más;
- `rest_feature(...)`: la feature del resto, la del origen absorbido con sus km, su línea, el id
  `tramo_resto@1` y el contexto calculado sobre su línea (imágenes, recorrido, callejero y
  planeamiento);
- `uncovered_m(origin, published)`: longitud de `origin` a más de `NEAR_TOLERANCE_M` de
  `published` (grupos sin eje, CA8, y el informe de CA3).

Solo stdlib y `domain`; nunca importa `indicio_union` (que lo usa).
"""

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from parcel_intel.domain.geometry import MultiLineGeometry, Point
from parcel_intel.domain.indicio_images import IndicioImages
from parcel_intel.domain.indicio_planning_context import PublishedPlanningContext
from parcel_intel.domain.indicio_stretches import AxisProjector, line_between
from parcel_intel.domain.indicio_union_types import (
    NEAR_STEP_M,
    NEAR_TOLERANCE_M,
    REST_ID_METHOD,
    REST_MIN_LENGTH_M,
    UnionOrigin,
)
from parcel_intel.domain.line_similarity import overlap_fraction
from parcel_intel.domain.published_discrepancy import PublishedDiscrepancy
from parcel_intel.domain.published_series import PublishedRecorrido
from parcel_intel.domain.published_stretches import PublishedStretch, rest_placement
from parcel_intel.domain.street_directory_citation import PublishedStreetCitation

RestKey = tuple[str, int, int]
"""(id de tramo del origen absorbido, km de inicio, km de fin) de un resto."""


@dataclass(frozen=True)
class UnionRest:
    """Un trozo de un origen absorbido que sobresale de lo publicado de su grupo (candidato)."""

    origin: PublishedDiscrepancy  # el origen absorbido del que sale (members[i], i >= 1)
    km_start_m: int
    km_end_m: int
    line: MultiLineGeometry  # EPSG:25830, una parte: la del origen entre esos km
    published: bool  # mide >= REST_MIN_LENGTH_M

    @property
    def key(self) -> RestKey:
        return (self.origin.public_id, self.km_start_m, self.km_end_m)


@dataclass(frozen=True)
class RestContext:
    """Lo que se calcula por feature fuera del dominio puro (caso de uso), sobre la línea del
    resto."""

    images: IndicioImages
    recorrido: PublishedRecorrido | None
    street_citation: PublishedStreetCitation | None
    planning_context: PublishedPlanningContext | None


def _single_line(item: PublishedDiscrepancy) -> tuple[Point, ...]:
    zone = item.zone
    if not isinstance(zone, MultiLineGeometry) or len(zone.lines) != 1 or len(zone.lines[0]) < 2:
        raise ValueError("union_rests: un tramo sobre eje debe ser una línea de una parte")
    return zone.lines[0]


def _subtract(interval: tuple[int, int], taken: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """`interval` menos la unión de `taken`, en orden; sin trozos vacíos."""
    pieces = [interval]
    for start, end in sorted(taken):
        found: list[tuple[int, int]] = []
        for a, b in pieces:
            if end <= a or b <= start:
                found.append((a, b))
                continue
            if a < start:
                found.append((a, start))
            if end < b:
                found.append((end, b))
        pieces = found
    return [(a, b) for a, b in pieces if a < b]


def _merged(lines: Sequence[tuple[Point, ...]], srid: int) -> MultiLineGeometry:
    return MultiLineGeometry(lines=tuple(lines), srid=srid)


def _along(
    projector: AxisProjector,
    own: PublishedStretch,
    published: Sequence[tuple[int, int, tuple[Point, ...]]],
    km: int,
) -> float:
    """Distancia a lo largo de la línea del origen del km `km`: 0 o su longitud en sus propios
    extremos y, en un extremo de lo publicado, la proyección de ese punto sobre la línea."""
    if km == own.km_start_m:
        return 0.0
    if km == own.km_end_m:
        return projector.cumulative[-1]
    for start, end, points in published:
        for value, point in ((start, points[0]), (end, points[-1])):
            if value == km:
                m, distance = projector.project(point, NEAR_TOLERANCE_M)
                if distance > NEAR_TOLERANCE_M:
                    raise ValueError("union_rests: lo publicado no está sobre el eje del origen")
                return m
    raise ValueError("union_rests: km de corte sin extremo")  # pragma: no cover - invariante


def union_rests(members: Sequence[PublishedDiscrepancy]) -> tuple[UnionRest, ...]:
    """Restos de los orígenes absorbidos de un grupo unido por casi igualdad sobre eje (CA1).
    `members` en `CONTRAST_ORDER`: `members[0]` es la feature unida. () si no hay eje. Un
    extremo de lo publicado a más de `NEAR_TOLERANCE_M` de la línea del origen rompe el
    invariante de mismo eje: `ValueError`."""
    first = members[0]
    if not isinstance(first.placement, PublishedStretch):
        return ()
    srid = first.zone.srid
    first_line = _single_line(first)
    # Lo publicado del grupo: (km inicio, km fin, línea).
    published: list[tuple[int, int, tuple[Point, ...]]] = [
        (first.placement.km_start_m, first.placement.km_end_m, first_line)
    ]
    found: list[UnionRest] = []
    for origin in members[1:]:
        placement = origin.placement
        if not isinstance(placement, PublishedStretch):
            raise ValueError("union_rests: grupo con tramos con y sin eje")
        line = _single_line(origin)
        projector = AxisProjector(line)
        pieces = _subtract(
            (placement.km_start_m, placement.km_end_m), [(s, e) for s, e, _ in published]
        )
        for start, end in pieces:
            piece = line_between(
                line,
                _along(projector, placement, published, start),
                _along(projector, placement, published, end),
            )
            if len(piece) < 2:
                continue
            piece_shape = MultiLineGeometry(lines=(piece,), srid=srid)
            covered = overlap_fraction(
                piece_shape,
                _merged([p for _, _, p in published], srid),
                NEAR_TOLERANCE_M,
                NEAR_STEP_M,
            )
            if covered >= 1.0:
                continue  # todo a <= 10 m de lo publicado: no es candidato ni se cuenta
            is_published = end - start >= REST_MIN_LENGTH_M
            found.append(UnionRest(origin, start, end, piece_shape, is_published))
            if is_published:
                published.append((start, end, piece))
    return tuple(found)


def uncovered_m(origin: MultiLineGeometry, published: MultiLineGeometry) -> float:
    """Longitud de `origin` a más de `NEAR_TOLERANCE_M` de `published` (muestreo de
    `overlap_fraction` a `NEAR_STEP_M`)."""
    length = math.fsum(
        math.dist(a, b) for line in origin.lines for a, b in zip(line, line[1:], strict=False)
    )
    return (1.0 - overlap_fraction(origin, published, NEAR_TOLERANCE_M, NEAR_STEP_M)) * length


def rest_stretch_id(origin_tramo_id: str, km_start_m: int, km_end_m: int) -> str:
    """16 hex del sha256 de `tramo_resto@1|<tramo del origen>|<ini>|<fin>`. Solo datos ya
    públicos: el id del origen está en `union.origenes` (ADR 0163 §3)."""
    key = f"{REST_ID_METHOD}|{origin_tramo_id}|{km_start_m}|{km_end_m}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def rest_feature(
    rest: UnionRest,
    union: PublishedDiscrepancy,
    fingerprint: str,
    context: RestContext,
    municipality_name: str,
) -> PublishedDiscrepancy:
    """La feature de un resto publicado: la del origen absorbido con sus km, su línea, su rótulo
    y el contexto de su línea. `ids_anteriores`: los del origen que no lleva ya la unión
    (ADR 0102 §6). `fingerprint`: la huella del origen tal como se habría publicado sin unir."""
    origin = rest.origin
    placement = origin.placement
    if not isinstance(placement, PublishedStretch):
        raise ValueError("rest_feature: el origen de un resto va sobre eje")
    taken = {union.public_id, *union.previous_ids}
    public_id = rest_stretch_id(origin.public_id, rest.km_start_m, rest.km_end_m)
    return replace(
        origin,
        public_id=public_id,
        previous_ids=tuple(p for p in origin.previous_ids if p not in taken and p != public_id),
        placement=rest_placement(
            placement, rest.km_start_m, rest.km_end_m, origin.card.kind, municipality_name
        ),
        zone=rest.line,
        images=context.images,
        recorrido=context.recorrido,
        street_citation=context.street_citation,
        planning_context=context.planning_context,
        union=None,
        rest_of=UnionOrigin(origin.public_id, origin.indicio_id, fingerprint),
    )


__all__ = [
    "RestContext",
    "RestKey",
    "UnionRest",
    "rest_feature",
    "rest_stretch_id",
    "uncovered_m",
    "union_rests",
]
