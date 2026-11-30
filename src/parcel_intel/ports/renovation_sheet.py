"""Ports de las hojas de renovación del Catastro (historias #307 y #308, ADR 0074)."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    CrossMeasurement,
    DatumOperation,
    DeclaredCross,
    DeclaredCrs,
    GridAxes,
    PixelPoint,
    SheetApproval,
    SheetFitReport,
    SheetImageInfo,
    SheetSpec,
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
    cruces. Lanza SheetSourceUnavailableError, RawImageMismatchError o SheetPdfFormatError.
    `min_score` es la respuesta mínima del localizador para esta hoja (enmienda #308 del ADR
    0074): el umbral sigue dentro del localizador."""

    def open(
        self, pdf: str, pdf_sha256: str, image_sha256: str, min_score: float
    ) -> SheetRaster: ...


class DatumTransformPort(Protocol):
    def to_etrs89(
        self, points: Sequence[tuple[float, float]], crs: DeclaredCrs
    ) -> tuple[tuple[float, float], ...]: ...

    def operation(self, crs: DeclaredCrs) -> DatumOperation: ...


class RenovationSheetInputPort(Protocol):
    """Entrada humana de una unidad (`curated/catastro_historico/<unit_id>/`). Lanza
    CuratedSheetNotFoundError, CuratedSheetFormatError o los errores de dominio; ningún
    mensaje repite el valor rechazado."""

    def list_units(self) -> tuple[str, ...]: ...

    def read_sheet(self, unit_id: str) -> SheetSpec: ...

    def read_declared_crosses(self, unit_id: str) -> tuple[DeclaredCross, ...]: ...

    def read_check_points(self, unit_id: str) -> tuple[CheckPoint, ...]:
        """`()` si la unidad no tiene `comprobacion.csv`."""
        ...

    def read_approval(self, unit_id: str) -> SheetApproval | None: ...

    def check_provenance(self, spec: SheetSpec) -> None:
        """El `.procedencia.json` existe y lleva `"publicable": false`."""
        ...


class RenovationFitSinkPort(Protocol):
    """Escribe el informe interno de encaje; lanza SheetFitSinkError."""

    def write(self, report: SheetFitReport) -> str:
        """Devuelve la ruta escrita."""
        ...
