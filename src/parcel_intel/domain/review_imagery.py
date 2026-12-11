"""Imágenes de revisión de un indicio sin ventana publicada (historia #760, ADR 0134 §4).

Extiende el ADR 0092 solo en el backoffice: cuando la feature publicada de un indicio no trae
ninguna ventana de comparación, el paquete interno lleva un bloque `imagenes_revision` con las
ventanas del tramo (`comparison_windows`, en EPSG:25830) y, por ventana, una imagen por franja de
`COMPARISON_SLOTS` con el primer vuelo de la franja. Las URL las construye el adapter con la
forma canónica del manifiesto; nada se descarga al construir. Si el tramo es largo, las
`MAX_REVIEW_WINDOWS` primeras y `truncated`. Solo stdlib.
"""

from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.comparison_image import (
    MAX_WINDOWS_PER_STRETCH,
    _chunk_windows,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow

REVIEW_IMAGERY_METHOD: Final = "imagenes_revision@1"
REVIEW_IMAGERY_KEY: Final = "imagenes_revision"
MAX_REVIEW_WINDOWS: Final = MAX_WINDOWS_PER_STRETCH  # 4


@dataclass(frozen=True)
class ReviewImage:
    slot: str  # nombre de COMPARISON_SLOTS
    vintage: HistoricalVintage  # el primero de slot.vintages
    period: str  # FLIGHTS[vintage].period
    resolution_m: float
    url: str
    attribution: str  # attribution_for(vintage), sin copia
    notice: str | None  # FLIGHTS[vintage].notice (aviso de la IDEM)


@dataclass(frozen=True)
class ReviewWindow:
    width_px: int
    height_px: int
    stroke_px: tuple[tuple[tuple[float, float], ...], ...]  # stretch_pixels(...)
    images: tuple[ReviewImage, ...]  # una por franja, en el orden de COMPARISON_SLOTS


@dataclass(frozen=True)
class ReviewImagery:
    windows: tuple[ReviewWindow, ...]
    truncated: bool  # el tramo pedía más de MAX_REVIEW_WINDOWS ventanas


def review_windows(stretch: MultiLineGeometry) -> tuple[tuple[OrthophotoWindow, ...], bool]:
    """Las de comparison_windows; si da None (tramo largo), las MAX_REVIEW_WINDOWS primeras y
    True. DegenerateStretchError como comparison_windows."""
    return _chunk_windows(stretch, MAX_REVIEW_WINDOWS)
