"""Señales por muestra de los candidatos a corte (historia #127, ADR 0039 §6 y §8).

`CutSignalProvider` es un `Protocol` de aplicación, no un port: lo implementan
clases de `application/` que usan ports. Una señal nueva es un proveedor más y
el caso de uso no cambia.
"""

from collections.abc import Callable, Sequence
from typing import Protocol

from parcel_intel.domain.cadastral_road import is_road_parcel_number, parse_rural_reference
from parcel_intel.domain.cadastral_zoning import CadastralZone
from parcel_intel.domain.cut_candidate import SignalReading, SignalRef, SignalRunSummary
from parcel_intel.domain.cut_method import CORROBORATION_CONTEXT_M
from parcel_intel.domain.cut_signal_parcel import (
    PARCEL_SIGNAL,
    FootprintKind,
    ParcelFootprint,
    index_footprints,
    read_parcel_signal,
)
from parcel_intel.domain.cut_signal_zoning import (
    ZONING_SIGNAL,
    BoundarySegment,
    boundary_segments,
    index_boundary_segments,
    read_zoning_signal,
)
from parcel_intel.domain.discrepancy import TrailRef, TrailSample
from parcel_intel.domain.discrepancy_criterion import SourceKind, pair_tolerance_m
from parcel_intel.domain.geometry import (
    BBox,
    TrailShape,
    expand_bbox,
    municipality_tiles,
    shape_bbox,
    shape_segments,
)
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.ports.cadastral_parcels import ParcelsInAreaPort
from parcel_intel.ports.cadastral_zoning import CadastralZoningPort
from parcel_intel.ports.errors import (
    AreaQueryLimitExceededError,
    CadastralServiceError,
    TruncatedAreaQueryError,
)
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort

PARCEL_SIGNAL_SOURCES: frozenset[SourceKind] = frozenset(
    {
        "via_pecuaria_oficial",
        "planimetria_historica",
        "mtn50_historico",
        "minuta_mtn50_historica",  # ADR 0066: CUT_METHOD.version no sube
    }
)
"""Fuentes a las que se aplica `parcela_no_camino`. Nunca `catastro_vt`, que por
definición es una parcela de camino."""

ZONING_SIGNAL_SOURCES: frozenset[SourceKind] = PARCEL_SIGNAL_SOURCES
"""Fuentes a las que se aplica `limite_poligono_catastral` (ADR 0062 §2). Nunca
`catastro_vt`: corroborar Catastro con Catastro es circular."""

TILE_UNAVAILABLE = (AreaQueryLimitExceededError, TruncatedAreaQueryError, CadastralServiceError)
"""Errores de `ParcelsInAreaPort` (#37) que significan «no se pudo obtener la
tesela». Cualquier otro error se propaga."""


class CutSignalProvider(Protocol):
    """Una señal que da un veredicto por muestra de un trazado A.

    Se usa en secuencia por municipio: `prepare`, `read` por trazado y
    `run_summary`. No es seguro para hilos."""

    @property
    def signal(self) -> SignalRef: ...

    def applies_to(self, kind: SourceKind) -> bool: ...

    def prepare(self, municipality_code: str, zones: Sequence[TrailShape]) -> None:
        """Pide los datos que cubren las zonas base de los trazados a los que se aplica."""
        ...

    def read(
        self, municipality_code: str, subject: TrailRef, samples: Sequence[TrailSample]
    ) -> SignalReading: ...

    def run_summary(self) -> SignalRunSummary: ...


def footprint_kind(parcel: Parcel) -> FootprintKind:
    """Clase de la huella; la referencia catastral se usa aquí y se descarta."""
    reference = parse_rural_reference(parcel.cadastral_reference)
    if reference is None:
        return "otra"
    return "infraestructura" if is_road_parcel_number(reference) else "ordinaria"


def to_footprint(parcel: Parcel) -> ParcelFootprint:
    return ParcelFootprint(geometry=parcel.geometry, kind=footprint_kind(parcel))


def _zone_tiles(
    tiles: Sequence[BBox], zones: Sequence[TrailShape], side_m: float, pad_m: float = 0.0
) -> list[BBox]:
    """Teselas que tocan alguna zona (cada segmento ampliado `pad_m`), sin repetir y en el
    orden de `tiles`."""
    index = GridIndex.build([(tile, tile) for tile in tiles], side_m)
    touched: set[BBox] = set()
    for zone in zones:
        for (x1, y1), (x2, y2) in shape_segments(zone):
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            touched.update(index.query(expand_bbox(box, pad_m)))
    return [tile for tile in tiles if tile in touched]


def _sorted_provenance(items: set[Provenance]) -> tuple[Provenance, ...]:
    return tuple(sorted(items, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or "")))


class CadastralParcelSignalProvider:
    """`parcela_no_camino` con las parcelas del WFS de Catastro (#37), en teselas
    de `tile_side_m` sobre el bbox del término del IGN. Solo pide las teselas que
    tocan alguna zona base y cada una una sola vez."""

    def __init__(
        self,
        parcels_for: Callable[[str], ParcelsInAreaPort],
        boundaries: MunicipalBoundaryPort,
        tile_side_m: float,
    ) -> None:
        self._parcels_for = parcels_for
        self._boundaries = boundaries
        self._tile_side_m = tile_side_m
        self._reset()

    def _reset(self) -> None:
        self._index: GridIndex[ParcelFootprint] = index_footprints(())
        self._obtained: GridIndex[BBox] = GridIndex.build((), self._tile_side_m)
        self._provenance: tuple[Provenance, ...] = ()
        self._requested = 0
        self._failures: list[str] = []

    @property
    def signal(self) -> SignalRef:
        return PARCEL_SIGNAL

    def applies_to(self, kind: SourceKind) -> bool:
        return kind in PARCEL_SIGNAL_SOURCES

    def prepare(self, municipality_code: str, zones: Sequence[TrailShape]) -> None:
        self._reset()
        if not zones:
            return
        [boundary] = self._boundaries.get_municipal_boundaries([municipality_code])
        tiles = municipality_tiles(shape_bbox(boundary.geometry), self._tile_side_m)
        needed = _zone_tiles(tiles, zones, self._tile_side_m)
        port = self._parcels_for(municipality_code)
        by_reference: dict[str, Parcel] = {}
        obtained: list[BBox] = []
        for tile in needed:
            self._requested += 1
            try:
                parcels = port.get_parcels_in_bbox(tile)
            except TILE_UNAVAILABLE as error:
                self._failures.append(str(error))
                continue
            obtained.append(tile)
            for parcel in parcels:
                by_reference.setdefault(parcel.cadastral_reference, parcel)
        self._obtained = GridIndex.build([(tile, tile) for tile in obtained], self._tile_side_m)
        self._index = index_footprints(
            [to_footprint(by_reference[r]) for r in sorted(by_reference)]
        )
        self._provenance = _sorted_provenance({p.provenance for p in by_reference.values()})

    def read(
        self, municipality_code: str, subject: TrailRef, samples: Sequence[TrailSample]
    ) -> SignalReading:
        margin = pair_tolerance_m(subject.source.kind, "catastro_vt")
        no_data = [not self._obtained.query((x, y, x, y)) for x, y in (s.point for s in samples)]
        return read_parcel_signal(samples, self._index, margin, no_data, self._provenance)

    def run_summary(self) -> SignalRunSummary:
        if self._requested and len(self._failures) == self._requested:
            return SignalRunSummary(
                signal=PARCEL_SIGNAL,
                status="sin_datos",
                reason=f"{self._requested} teselas sin datos: {self._failures[0]}",
                provenance=(),
            )
        return SignalRunSummary(
            signal=PARCEL_SIGNAL, status="ejecutada", reason=None, provenance=self._provenance
        )


ZONING_PAD_M = CORROBORATION_CONTEXT_M + max(
    pair_tolerance_m(kind, "catastro_vt") for kind in sorted(ZONING_SIGNAL_SOURCES)
)
"""Ampliación de las zonas base al pedir teselas de polígonos: el entorno de la
corroboración más el mayor margen de los pares (ADR 0062 §3)."""


class CadastralZoningSignalProvider:
    """`limite_poligono_catastral` (corroboración, ADR 0062) con los polígonos del WFS de
    Catastro (#217), en la misma rejilla que las parcelas y `catastro-poligonos` (lección
    de #160). Pide las teselas que tocan las zonas base ampliadas en `ZONING_PAD_M`, cada
    una una sola vez. La etiqueta del polígono se descarta aquí: al dominio de la señal
    solo llegan segmentos de borde."""

    def __init__(
        self,
        zoning: CadastralZoningPort,
        boundaries: MunicipalBoundaryPort,
        tile_side_m: float,
    ) -> None:
        self._zoning = zoning
        self._boundaries = boundaries
        self._tile_side_m = tile_side_m
        self._reset()

    def _reset(self) -> None:
        self._index: GridIndex[BoundarySegment] = index_boundary_segments(())
        self._missing: GridIndex[BBox] = GridIndex.build((), self._tile_side_m)
        self._provenance: tuple[Provenance, ...] = ()
        self._requested = 0
        self._failures: list[str] = []

    @property
    def signal(self) -> SignalRef:
        return ZONING_SIGNAL

    def applies_to(self, kind: SourceKind) -> bool:
        return kind in ZONING_SIGNAL_SOURCES

    def prepare(self, municipality_code: str, zones: Sequence[TrailShape]) -> None:
        self._reset()
        if not zones:
            return
        [boundary] = self._boundaries.get_municipal_boundaries([municipality_code])
        tiles = municipality_tiles(shape_bbox(boundary.geometry), self._tile_side_m)
        needed = _zone_tiles(tiles, zones, self._tile_side_m, pad_m=ZONING_PAD_M)
        seen: dict[tuple[object, ...], CadastralZone] = {}
        missing: list[BBox] = []
        for tile in needed:
            self._requested += 1
            try:
                found = self._zoning.get_zones_in_bbox(tile)
            except TILE_UNAVAILABLE as error:
                self._failures.append(str(error))
                missing.append(tile)
                continue
            for zone in found:
                seen.setdefault((zone.label, zone.level, zone.geometry.rings), zone)
        # Toda tesela de la rejilla que no se obtuvo cuenta como hueco, se pidiera o no:
        # una muestra cuyo cuadrado del margen la toca queda `sin_dato` (CA1).
        obtained = set(needed) - set(missing)
        self._missing = GridIndex.build(
            [(tile, tile) for tile in tiles if tile not in obtained], self._tile_side_m
        )
        ordered = sorted(seen.values(), key=lambda z: (z.label, z.geometry.rings))
        self._index = index_boundary_segments(boundary_segments([z.geometry for z in ordered]))
        self._provenance = _sorted_provenance({zone.provenance for zone in ordered})

    def read(
        self, municipality_code: str, subject: TrailRef, samples: Sequence[TrailSample]
    ) -> SignalReading:
        margin = pair_tolerance_m(subject.source.kind, "catastro_vt")
        no_data = [
            bool(self._missing.query((x - margin, y - margin, x + margin, y + margin)))
            for x, y in (s.point for s in samples)
        ]
        return read_zoning_signal(samples, self._index, margin, no_data, self._provenance)

    def run_summary(self) -> SignalRunSummary:
        if self._requested and len(self._failures) == self._requested:
            return SignalRunSummary(
                signal=ZONING_SIGNAL,
                status="sin_datos",
                reason=f"{self._requested} teselas sin datos: {self._failures[0]}",
                provenance=(),
            )
        return SignalRunSummary(
            signal=ZONING_SIGNAL, status="ejecutada", reason=None, provenance=self._provenance
        )
