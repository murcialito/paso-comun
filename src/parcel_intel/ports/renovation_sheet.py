"""Ports de la lectura de una hoja de renovación del Catastro (historia #307, ADR 0074)."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.renovation_sheet import (
    CrossMeasurement,
    DatumOperation,
    DeclaredCrs,
    GridAxes,
    PixelPoint,
    SheetImageInfo,
)


class SheetRaster(Protocol):
    @property
    def info(self) -> SheetImageInfo: ...

    def locate_cross(
        self, near: PixelPoint, radius_px: float, arm_px: float, axes: GridAxes
    ) -> CrossMeasurement | None:
        """Cruce de cuadrícula más claro a menos de `radius_px` de `near`, con precisión de
        subpíxel, o `None` si no hay ninguno (una línea sola, una «T» o una esquina no lo son)."""
        ...


class SheetRasterPort(Protocol):
    """Abre el PDF de una hoja, comprueba sus sha256 y deja la imagen lista para buscar
    cruces. Lanza SheetSourceUnavailableError, RawImageMismatchError o SheetPdfFormatError."""

    def open(self, pdf: str, pdf_sha256: str, image_sha256: str) -> SheetRaster: ...


class DatumTransformPort(Protocol):
    def to_etrs89(
        self, points: Sequence[tuple[float, float]], crs: DeclaredCrs
    ) -> tuple[tuple[float, float], ...]: ...

    def operation(self, crs: DeclaredCrs) -> DatumOperation: ...
