"""Serie completa de vuelos de las imágenes de comparación de un municipio: política
`imagenes_comparacion` v3 -- historia #860, ADR 0152. Solo stdlib.

La v2 (ADR 0042 §3, ADR 0052) elige un vuelo por franja; la v3 pide **todos** los vuelos de
`SERIES_CANDIDATES` en cada ventana y calcula en el lote, por municipio, cuáles forman su
serie: entra un vuelo con imagen en al menos una ventana del municipio. Es un manifiesto
aparte del v2: las ventanas, los ids y el trazo son los mismos (`comparison_windows`,
`stretch_pixels`), pero ningún consumidor del v2 lo lee."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain.comparison_image import DeclaredGap
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance

SERIES_POLICY: Final = CriterionRef("imagenes_comparacion", 3)


# Las claves de `FLIGHTS` ordenadas por (año inicial, año final) del periodo (test).
SERIES_CANDIDATES: Final[tuple[HistoricalVintage, ...]] = (
    "AMS_1956-1957",
    "CM_1975",
    "CM_1991",
    "OLISTAT",
    "SIGPAC",
    2006,
    2009,
    2011,
    2012,
    2014,
    2015,
    2017,
    2018,
    2020,
    2021,
    2023,
    2024,
)
MAX_SERIES_REQUESTS_PER_MUNICIPALITY: Final = 7_000  # 400 ventanas x 17, redondeado

ExclusionReason = Literal["sin_imagen_en_el_municipio", "sin_ventanas"]


@dataclass(frozen=True)
class SeriesImage:
    sha256: str
    byte_size: int
    provenance: Provenance


@dataclass(frozen=True)
class SeriesFlight:
    """Una entrada por vuelo de la serie en una ventana."""

    vintage: HistoricalVintage
    period: str  # FLIGHTS[v].period
    resolution_m: float  # FLIGHTS[v].resolution_m
    attribution: str  # attribution_for(v), con «Obra derivada de»
    image: SeriesImage | None  # None = sin cobertura de ese vuelo en esta ventana


@dataclass(frozen=True)
class SeriesWindow:
    window: OrthophotoWindow
    stretch_px: tuple[tuple[tuple[float, float], ...], ...]
    flights: tuple[SeriesFlight, ...]  # exactamente los de la serie, en su orden


@dataclass(frozen=True)
class StretchSeries:
    stretch_id: str
    status: Literal["generada", "tramo_demasiado_largo"]
    windows: tuple[SeriesWindow, ...]


@dataclass(frozen=True)
class ExcludedFlight:
    vintage: HistoricalVintage
    reason: ExclusionReason
    windows_probed: int


@dataclass(frozen=True)
class FlightSeries:
    flights: tuple[HistoricalVintage, ...]  # subsecuencia de SERIES_CANDIDATES
    excluded: tuple[ExcludedFlight, ...]  # el resto, en el mismo orden

    def __post_init__(self) -> None:
        in_series = set(self.flights)
        excluded = [flight.vintage for flight in self.excluded]
        if in_series & set(excluded):
            raise ValueError("un vuelo no puede estar a la vez en la serie y en los excluidos")
        if [v for v in SERIES_CANDIDATES if v in in_series] != list(self.flights):
            raise ValueError("la serie debe ser una subsecuencia de SERIES_CANDIDATES")
        if [v for v in SERIES_CANDIDATES if v not in in_series] != excluded:
            raise ValueError("los excluidos deben ser el resto de SERIES_CANDIDATES, en su orden")


@dataclass(frozen=True)
class SeriesManifest:
    """El manifiesto interno v3 de un municipio (historia #860; lo consume #861)."""

    municipality_code: str
    policy: CriterionRef
    series: FlightSeries
    gaps: tuple[DeclaredGap, ...]  # DECLARED_GAPS, sin cambios
    stretches: tuple[StretchSeries, ...]  # ordenados por id, ids únicos

    def __post_init__(self) -> None:
        ids = [stretch.stretch_id for stretch in self.stretches]
        if len(set(ids)) != len(ids):
            raise ValueError("el manifiesto tiene ids de tramo repetidos")
        if ids != sorted(ids):
            raise ValueError("los tramos deben ir ordenados por id")
        for stretch in self.stretches:
            for window in stretch.windows:
                if tuple(f.vintage for f in window.flights) != self.series.flights:
                    raise ValueError(
                        f"tramo {stretch.stretch_id}: las entradas de una ventana deben ser "
                        "exactamente los vuelos de la serie, en su orden"
                    )

    @property
    def window_count(self) -> int:
        return sum(len(stretch.windows) for stretch in self.stretches)

    def stretch(self, stretch_id: str) -> StretchSeries | None:
        for series in self.stretches:
            if series.stretch_id == stretch_id:
                return series
        return None


def flight_series(covered: Mapping[HistoricalVintage, int], windows_probed: int) -> FlightSeries:
    """Pura. `covered[v]` = ventanas del municipio en que el vuelo `v` dio imagen. Entra un
    vuelo con al menos una; si no, sale excluido (`sin_ventanas` si `windows_probed` es 0)."""
    flights: list[HistoricalVintage] = []
    excluded: list[ExcludedFlight] = []
    for vintage in SERIES_CANDIDATES:
        if windows_probed == 0:
            excluded.append(ExcludedFlight(vintage, "sin_ventanas", 0))
        elif covered.get(vintage, 0) > 0:
            flights.append(vintage)
        else:
            excluded.append(ExcludedFlight(vintage, "sin_imagen_en_el_municipio", windows_probed))
    return FlightSeries(tuple(flights), tuple(excluded))
