"""Recorrido publicable de un tramo: la serie completa de vuelos del manifiesto v3 (historia
#879, ADR 0155). Solo stdlib.

El manifiesto v3 (`comparison_series.py`, ADR 0152) trae, por ventana, todos los vuelos de la
serie del municipio. Aquí se deja de él solo lo que se publica, en forma compacta: una tabla
de vuelos por fichero (`RecorridoNotes`) y, por ventana, los índices de los vuelos que tienen
imagen (`RecorridoWindow`). No hay estado por vuelo ni se lee ninguna observación: cada vuelo
sale con su imagen y nada más.

La ventana *k* del recorrido es la ventana *k* de `imagenes_comparacion` (v2): este módulo
comprueba que el v3 coincide con el v2 (estado, ventanas y trazo en píxeles). La URL de cada
imagen es la canónica que pidió la caché; la comprueba el adapter, que conoce los servidores.
"""

from dataclasses import dataclass
from datetime import date
from typing import Final

from parcel_intel.domain.comparison_image import (
    DECLARED_GAPS,
    FLIGHTS,
    StretchComparison,
    attribution_for,
)
from parcel_intel.domain.comparison_series import SERIES_POLICY, SeriesManifest, StretchSeries
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.published_comparison import (
    COMPARISON_LICENSE,
    ComparisonManifestNotUsableError,
    ComparisonNotPublishableError,
)

RERUN_SERIES: Final = "vuelve a ejecutar imagenes-serie"
SERIES_NOT_IN_MANIFEST: Final = (
    "no está en el manifiesto de la serie de vuelos; ejecuta imagenes-serie"
)
SERIES_INCOHERENT: Final = (
    "el manifiesto de la serie de vuelos no corresponde al de imágenes de comparación; "
    "ejecuta imagenes-serie"
)
SERIES_IMAGE_NOT_PUBLISHABLE: Final = (
    "una imagen de la serie de vuelos no es publicable (fuente, licencia o redistribución); "
    "ejecuta imagenes-serie"
)


@dataclass(frozen=True)
class RecorridoFlight:
    """Un vuelo de la tabla del fichero."""

    vintage: HistoricalVintage
    period: str
    resolution_m: float
    attribution: str  # «Obra derivada de …» (ADR 0042 §5)
    alt_text: str
    source: str  # la fuente del vuelo (`FLIGHTS`); solo para la procedencia
    notice: str | None  # aviso obligatorio de la fuente; sale como `aviso_fuente`


@dataclass(frozen=True)
class RecorridoImage:
    flight_index: int  # índice en `RecorridoNotes.flights`
    url: str  # la URL canónica de la caché; el sink la compara con la plantilla
    retrieved_at: date  # solo para la procedencia; no sale en la feature


@dataclass(frozen=True)
class RecorridoWindow:
    window: OrthophotoWindow
    images: tuple[RecorridoImage, ...]  # índices estrictamente crecientes

    def __post_init__(self) -> None:
        indexes = [image.flight_index for image in self.images]
        if any(b <= a for a, b in zip(indexes, indexes[1:], strict=False)):
            raise ValueError(
                "los índices de vuelo de una ventana deben ser estrictamente crecientes"
            )


@dataclass(frozen=True)
class PublishedRecorrido:
    windows: tuple[RecorridoWindow, ...]  # la ventana k es la k de `imagenes_comparacion`

    def images(self) -> tuple[RecorridoImage, ...]:
        return tuple(image for window in self.windows for image in window.images)


@dataclass(frozen=True)
class ExcludedFlightNote:
    period: str
    reason: str
    windows_probed: int


@dataclass(frozen=True)
class RecorridoNotes:
    """Tabla de vuelos de la colección y vuelos excluidos del `.procedencia.json`."""

    policy: str  # "imagenes_comparacion v3"
    flights: tuple[RecorridoFlight, ...]  # `serie.vuelos`, en su orden
    excluded: tuple[ExcludedFlightNote, ...]


def check_series_manifest(
    manifest: SeriesManifest, municipality_code: str, alt_text_template: str
) -> RecorridoNotes:
    """Notas publicables del manifiesto v3, o `ComparisonManifestNotUsableError` si es de otro
    municipio, de otra política o con otros huecos (ADR 0155 §6)."""
    if manifest.municipality_code != municipality_code:
        raise ComparisonManifestNotUsableError(
            f"el manifiesto de la serie de vuelos es del municipio {manifest.municipality_code}; "
            "ejecuta imagenes-serie"
        )
    if manifest.policy != SERIES_POLICY:
        raise ComparisonManifestNotUsableError(
            f"el manifiesto de la serie de vuelos es de otra política; {RERUN_SERIES}"
        )
    if manifest.gaps != DECLARED_GAPS:
        raise ComparisonManifestNotUsableError(
            f"el manifiesto de la serie de vuelos declara otros huecos que la política "
            f"vigente; {RERUN_SERIES}"
        )
    flights = tuple(
        RecorridoFlight(
            vintage=vintage,
            period=FLIGHTS[vintage].period,
            resolution_m=FLIGHTS[vintage].resolution_m,
            attribution=attribution_for(vintage),
            alt_text=alt_text_template.format(periodo=FLIGHTS[vintage].period),
            source=FLIGHTS[vintage].source,
            notice=FLIGHTS[vintage].notice,
        )
        for vintage in manifest.series.flights
    )
    excluded = tuple(
        ExcludedFlightNote(FLIGHTS[item.vintage].period, item.reason, item.windows_probed)
        for item in manifest.series.excluded
    )
    return RecorridoNotes(
        policy=f"{SERIES_POLICY.identifier} v{SERIES_POLICY.version}",
        flights=flights,
        excluded=excluded,
    )


def build_recorrido(
    comparison: StretchComparison, series: StretchSeries | None, notes: RecorridoNotes
) -> PublishedRecorrido:
    """Recorrido de un tramo, o `ComparisonNotPublishableError` con un motivo fijo: ausente en
    el v3 (`SERIES_NOT_IN_MANIFEST`) o incoherente con el v2 (`SERIES_INCOHERENT`: otro
    estado, otras ventanas, otro trazo o vuelos distintos de la tabla), o con una imagen que
    no es publicable. Un vuelo `sin_cobertura` en una ventana no figura en ella."""
    if series is None:
        raise ComparisonNotPublishableError(SERIES_NOT_IN_MANIFEST)
    if series.status != comparison.status or len(series.windows) != len(comparison.windows):
        raise ComparisonNotPublishableError(SERIES_INCOHERENT)
    table = tuple(flight.vintage for flight in notes.flights)
    windows: list[RecorridoWindow] = []
    for own, other in zip(comparison.windows, series.windows, strict=True):
        if own.window != other.window or own.stretch_px != other.stretch_px:
            raise ComparisonNotPublishableError(SERIES_INCOHERENT)
        if tuple(flight.vintage for flight in other.flights) != table:
            raise ComparisonNotPublishableError(SERIES_INCOHERENT)
        images: list[RecorridoImage] = []
        for index, entry in enumerate(other.flights):
            if entry.image is None:
                continue
            flight = FLIGHTS[entry.vintage]
            provenance = entry.image.provenance
            if (
                entry.period != flight.period
                or entry.resolution_m != flight.resolution_m
                or entry.attribution != attribution_for(entry.vintage)
                or provenance.source != flight.source
                or provenance.license != COMPARISON_LICENSE
                or provenance.redistribution is not Redistribution.PUBLIC
            ):
                raise ComparisonNotPublishableError(SERIES_IMAGE_NOT_PUBLISHABLE)
            images.append(RecorridoImage(index, provenance.url, provenance.retrieved_at))
        windows.append(RecorridoWindow(window=other.window, images=tuple(images)))
    return PublishedRecorrido(windows=tuple(windows))


def select_recorrido(recorrido: PublishedRecorrido, index: int | None) -> PublishedRecorrido:
    """Solo la ventana `index` del recorrido (`None`: ninguna). La usan los indicios, que
    publican una sola ventana (ADR 0155 §3)."""
    if index is None:
        return PublishedRecorrido(windows=())
    return PublishedRecorrido(windows=(recorrido.windows[index],))
