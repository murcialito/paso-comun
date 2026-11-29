"""Vocabulario de las hojas de renovación del Catastro de rústica (historia #307, ADR 0074).

Solo las piezas que usan los ports de la lectura de la hoja: producto, sistema de
referencia declarado, puntos en píxeles y la medida de un cruce de cuadrícula. El
encaje y el veredicto llegan en la historia hermana (#308).

Convención de píxeles (la de `ControlPoint`): el origen es la esquina superior izquierda
del píxel (0, 0); la columna crece hacia la derecha y la fila hacia abajo.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

RenovationProduct = Literal["2R", "3R"]
DeclaredCrs = Literal["EPSG:23030", "EPSG:25830"]

# Años de levantamiento de cada producto (REGISTRY.md, historia #287).
PRODUCT_PERIOD: Mapping[RenovationProduct, tuple[int, int]] = {
    "2R": (1994, 2005),
    "3R": (2005, 2006),
}


@dataclass(frozen=True)
class PixelPoint:
    col: float
    row: float


@dataclass(frozen=True)
class GridAxes:
    """Direcciones unitarias, en píxeles (col, fila), de +E y +N de la rejilla."""

    east: tuple[float, float]
    north: tuple[float, float]


@dataclass(frozen=True)
class CrossMeasurement:
    position: PixelPoint
    score: float  # 0..1: oscuridad media del semibrazo más débil menos el fondo


@dataclass(frozen=True)
class SheetImageInfo:
    pdf_sha256: str
    image_sha256: str  # del flujo JPEG embebido, tal cual
    width_px: int
    height_px: int
    page_rotate: int  # /Rotate de la página (0, 90, 180, 270); solo informativo
    jpeg_dpi: tuple[float, float] | None


@dataclass(frozen=True)
class DatumOperation:
    name: str  # "ED50 to ETRS89 (7) (EPSG:1632)" o "identidad (EPSG:25830)"
    accuracy_m: float | None
