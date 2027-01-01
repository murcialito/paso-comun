"""La vía pecuaria como objeto: unión de sus trozos municipales por `CD_VP` (historia #404,
ADR 0083).

Cada `CD_VP` es un único elemento de la capa regional de la IDEM; los trozos son ese
elemento recortado por la linde del IGN en cada municipio (#36). Se une por `CD_VP` exacto,
con su sufijo de tramo, nunca por nombre: el nombre solo sirve para informar de los grupos
con el mismo nombre y distinto código, que no se funden.

Un trozo es **astilla** si su anchura media (2 × área / perímetro, EPSG:25830, sumando todas
sus partes) es menor que `SLIVER_MAX_MEAN_WIDTH_M`: restos de la diferencia entre la linde del
IGN y la de la IDEM. Las astillas siguen en los trozos, pero no cuentan en `municipalities`.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from parcel_intel.domain.geometry import Geometry, polygon_area, ring_perimeter
from parcel_intel.domain.legal_width import normalize_trail_name
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_LICENSE, LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import (
    DuplicateLivestockTrailPieceIdError,
    MunicipalLivestockTrailLayer,
    livestock_trail_piece_ids,
)
from parcel_intel.domain.normative_citation import NormativeCitation
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_legal_status import LegalStatusNotes, PublishedLegalStatus
from parcel_intel.domain.published_legal_width import PublishedLegalWidth
from parcel_intel.domain.published_type_text import PublishedTypeText

if TYPE_CHECKING:  # strip_axis y published_axis importan este módulo (#1148)
    from parcel_intel.domain.published_axis import NoPublishedAxisReason, PublishedRouteAxis
    from parcel_intel.domain.strip_axis import SecondaryAxisSummary
    from parcel_intel.domain.trail_contacts import ContactSummary, TrailContact

ROUTE_METHOD = "via_por_cd_vp@1"
ROUTE_ID_PREFIX = "vp-"

# --- Umbral de producto: valor inicial, a revisar con el fundador (ADR 0083) ---------------
SLIVER_MAX_MEAN_WIDTH_M = 1.0
"""Anchura media por debajo de la cual (estricto) un trozo es astilla. Elegido en el hueco
medido entre las astillas (≤ 0,22 m) y la pieza real más estrecha (3,15 m)."""
SLIVER_MEASURE = "2 × superficie / perímetro de la pieza recortada, EPSG:25830"

TRAIL_CODE_RE = re.compile(r"[0-9]{5}[0-9A-Z]{2}(?:,[1-9][0-9]*)?")
"""`CD_VP` con su sufijo de tramo opcional; la base es `IDEM_TRAIL_CODE_RE` de #283."""
ROUTE_ID_RE = re.compile(r"vp-[0-9]{5}[0-9A-Z]{2}(?:-[1-9][0-9]*)?")


class RouteBuildError(ValueError):
    """No se puede construir la unión. `reason` nombra el `CD_VP` (público) y el municipio,
    nunca un texto libre de la fuente."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RouteLegalWidthError(ValueError):
    """No se puede publicar la anchura legal (historia #469, ADR 0093). `municipality_code`
    es el municipio del fichero curado o del tramo (None si fallan los textos); `reason`, el
    campo y el motivo, nunca el valor."""

    def __init__(self, municipality_code: str | None, reason: str) -> None:
        super().__init__(f"{municipality_code or 'textos'}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class RouteLegalStatusError(ValueError):
    """No se puede publicar el estado jurídico (historia #523, ADR 0103). `municipality_code`
    es el del fichero curado o del tramo (None si fallan los textos); `reason`, un motivo
    fijo, nunca el valor."""

    def __init__(self, municipality_code: str | None, reason: str) -> None:
        super().__init__(f"{municipality_code or 'textos'}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class RouteTypeTextError(ValueError):
    """No se puede publicar la divulgación del tipo (historia #522, ADR 0100): textos sin
    aprobar o catálogo normativo ausente, no válido o sin la línea literal del art. 4. `reason`
    nombra el campo y el motivo, nunca el valor (no hay municipio)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RouteConsistencyError(ValueError):
    """La capa publicada de un municipio no corresponde a la caché."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"{municipality_code}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


def route_id(trail_code: str) -> str:
    """`vp-<CD_VP>` con la coma del tramo cambiada por guion (`2805203,2` → `vp-2805203-2`)."""
    if not TRAIL_CODE_RE.fullmatch(trail_code):
        raise RouteBuildError("CD_VP sin la forma admitida")
    return ROUTE_ID_PREFIX + trail_code.replace(",", "-")


def mean_width_m(geometry: Geometry) -> float:
    """2 × área / perímetro, sumando el área y el perímetro de todas las partes; 0.0 si el
    perímetro es 0 (incluido `rings=()`)."""
    perimeter = sum(ring_perimeter(ring) for ring in geometry.rings)
    if perimeter == 0.0:
        return 0.0
    return 2.0 * polygon_area(geometry) / perimeter


def is_sliver(geometry: Geometry) -> bool:
    """Anchura media estrictamente menor que `SLIVER_MAX_MEAN_WIDTH_M`."""
    return mean_width_m(geometry) < SLIVER_MAX_MEAN_WIDTH_M


# --- Astilla del límite como sujeto de discrepancia (#792): elegidas sobre datos del
# piloto, NO validadas
BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M = 8.0
BOUNDARY_SLIVER_MAX_WIDTH_RATIO = 0.35
SliverKind = Literal["absoluta", "relativa"]


def sliver_kind(piece_mean_width_m: float, source_mean_width_m: float | None) -> SliverKind | None:
    """`absoluta` si piece < SLIVER_MAX_MEAN_WIDTH_M; `relativa` si source no es None y
    piece < BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M y piece < RATIO × source; si no, None. Estricto."""
    if piece_mean_width_m < SLIVER_MAX_MEAN_WIDTH_M:
        return "absoluta"
    if (
        source_mean_width_m is not None
        and piece_mean_width_m < BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M
        and piece_mean_width_m < BOUNDARY_SLIVER_MAX_WIDTH_RATIO * source_mean_width_m
    ):
        return "relativa"
    return None


@dataclass(frozen=True)
class RoutePiece:
    """Un trozo: la pieza de una vía en un municipio, tal como se publicó en
    `site/datos/vias_pecuarias/<ine>.geojson` (`piece_id` es el `id` de su feature)."""

    municipality_code: str
    piece_id: str
    name: str  # para la comprobación con lo publicado; no se escribe en el trozo
    trail_type: str
    area_m2: float
    share_of_source: float
    sliver: bool
    provenance: Provenance  # la de la pieza (IDEM)


@dataclass(frozen=True)
class LivestockTrailRoute:
    route_id: str
    trail_code: str
    name: str
    trail_type: str
    idem_length_m: float  # NM_LONG del elemento completo de la IDEM
    share_in_scope: float  # min(1.0, Σ share_of_source)
    municipalities: tuple[str, ...]  # con algún trozo no astilla, ascendente, sin repetir
    pieces: tuple[RoutePiece, ...]  # por municipio ascendente
    idem_municipality_code: str  # CD_MUNI del elemento de la IDEM; no se publica
    legal_width: PublishedLegalWidth | None = None  # la rellena el caso de uso (#469)
    legal_status: tuple[PublishedLegalStatus, ...] | None = None  # la rellena el caso de uso (#523)
    type_text: PublishedTypeText | None = None  # la rellena el caso de uso (#522)
    axis_length_m: float | None = None  # eje principal; lo rellena el caso de uso (#1148)
    secondary_axes: tuple["SecondaryAxisSummary", ...] = ()  # por número (#1148)
    # #1156: por número de eje (0 = principal), los km (m) fuera de la zona analizada
    out_of_scope_km_m: tuple[tuple[int, tuple[tuple[float, float], ...]], ...] = ()


@dataclass(frozen=True)
class SameNameGroup:
    normalized_name: str
    trail_codes: tuple[str, ...]
    municipalities: tuple[str, ...]


@dataclass(frozen=True)
class RouteSet:
    routes: tuple[LivestockTrailRoute, ...]  # por trail_code ascendente
    same_name_groups: tuple[SameNameGroup, ...]
    municipality_codes: tuple[str, ...]  # los leídos, ascendente
    boundary_provenances: tuple[tuple[str, Provenance], ...]  # (ine, límite del IGN)
    method: str = ROUTE_METHOD
    sliver_max_mean_width_m: float = SLIVER_MAX_MEAN_WIDTH_M
    municipalities_with_order: tuple[str, ...] = ()  # con anchuras.json (#469), ascendente
    municipalities_with_legal_status: tuple[str, ...] = ()  # con estado_juridico.json (#523)
    legal_status_notes: LegalStatusNotes | None = None  # bloque de procedencia (#523)
    type_text_source: NormativeCitation | None = None  # cita del art. 4 (#522), procedencia
    axes: tuple["PublishedRouteAxis", ...] = ()  # ejes publicables por vía (#1148)
    axis_failures: tuple[tuple[str, "NoPublishedAxisReason"], ...] = ()  # (vía, motivo)
    contacts: tuple["TrailContact", ...] = ()  # contactos entre vías con eje (#1151)
    contact_summary: "ContactSummary | None" = None  # recuentos para la procedencia (#1151)


@dataclass(frozen=True)
class PublishedRouteFile:
    path: str  # relativo a la salida: "vias.json"
    size_bytes: int


@dataclass(frozen=True)
class PublishedAxisFile:
    """`ejes.json` escrito (historia #1148)."""

    path: str  # relativo a la salida: "ejes.json"
    size_bytes: int
    axes: int  # vías con eje
    lines: int  # líneas (principal y secundarias)
    contacts: int = 0  # contactos entre vías (#1151)


def build_routes(layers: Sequence[MunicipalLivestockTrailLayer]) -> RouteSet:
    """Une los trozos de las capas municipales por `CD_VP` exacto (ADR 0083)."""
    seen_codes: set[str] = set()
    for layer in layers:
        code = layer.municipality.ine_code
        if code in seen_codes:
            raise RouteBuildError(f"municipio {code} repetido")
        seen_codes.add(code)

    by_code: dict[str, list[tuple[RoutePiece, LivestockTrail]]] = defaultdict(list)
    for layer in layers:
        ine = layer.municipality.ine_code
        for position, piece in enumerate(layer.trails):
            if not TRAIL_CODE_RE.fullmatch(piece.source.trail_code):
                raise RouteBuildError(
                    f"municipio {ine}, pieza {position}: CD_VP sin la forma admitida"
                )
        try:
            ids = livestock_trail_piece_ids(layer.trails)
        except DuplicateLivestockTrailPieceIdError as error:
            raise RouteBuildError(f"municipio {ine}: {error}") from error
        for piece, piece_id in zip(layer.trails, ids, strict=True):
            if piece.provenance.license != LIVESTOCK_TRAIL_LICENSE:
                raise RouteBuildError(
                    f"CD_VP {piece.source.trail_code} en {ine}: licencia distinta de "
                    f"{LIVESTOCK_TRAIL_LICENSE}"
                )
            route_piece = RoutePiece(
                municipality_code=ine,
                piece_id=piece_id,
                name=piece.source.name,
                trail_type=piece.source.trail_type,
                area_m2=piece.area_m2,
                share_of_source=piece.share_of_source,
                sliver=is_sliver(piece.geometry),
                provenance=piece.provenance,
            )
            by_code[piece.source.trail_code].append((route_piece, piece.source))

    routes: list[LivestockTrailRoute] = []
    for trail_code in sorted(by_code):
        entries = by_code[trail_code]
        first_piece, first_source = entries[0]
        reference = (
            first_source.name,
            first_source.trail_type,
            first_source.length_m,
            first_source.area_m2,
            first_source.municipality_code,
        )
        for other, source in entries[1:]:
            if (
                source.name,
                source.trail_type,
                source.length_m,
                source.area_m2,
                source.municipality_code,
            ) != reference:
                raise RouteBuildError(
                    f"CD_VP {trail_code}: datos de la IDEM distintos entre "
                    f"{first_piece.municipality_code} y {other.municipality_code}; "
                    "vuelve a descargar con vias-pecuarias-municipios"
                )
        pieces = tuple(
            sorted((entry[0] for entry in entries), key=lambda p: (p.municipality_code, p.piece_id))
        )
        routes.append(
            LivestockTrailRoute(
                route_id=route_id(trail_code),
                trail_code=trail_code,
                name=first_source.name,
                trail_type=first_source.trail_type,
                idem_length_m=first_source.length_m,
                share_in_scope=min(1.0, sum(p.share_of_source for p in pieces)),
                municipalities=tuple(sorted({p.municipality_code for p in pieces if not p.sliver})),
                pieces=pieces,
                idem_municipality_code=first_source.municipality_code,
            )
        )

    by_name: dict[str, set[str]] = defaultdict(set)
    for route in routes:
        by_name[normalize_trail_name(route.name)].add(route.trail_code)
    route_by_code = {route.trail_code: route for route in routes}
    groups = tuple(
        SameNameGroup(
            normalized_name=name,
            trail_codes=tuple(sorted(codes)),
            municipalities=tuple(
                sorted({p.municipality_code for code in codes for p in route_by_code[code].pieces})
            ),
        )
        for name, codes in sorted(by_name.items())
        if len(codes) > 1
    )

    boundaries = sorted(
        ((layer.municipality.ine_code, layer.municipality.provenance) for layer in layers),
        key=lambda item: item[0],
    )
    return RouteSet(
        routes=tuple(routes),
        same_name_groups=groups,
        municipality_codes=tuple(code for code, _ in boundaries),
        boundary_provenances=tuple(boundaries),
    )
