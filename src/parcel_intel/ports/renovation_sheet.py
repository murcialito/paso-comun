"""Ports de las hojas de renovación del Catastro (historias #307, #308, #384 y #437; ADR 0074 y
0079)."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    CrossMeasurement,
    DatumOperation,
    DeclaredCross,
    DeclaredCrs,
    FitMethod,
    FittedSheet,
    GridAxes,
    PixelPoint,
    SheetApproval,
    SheetFitReport,
    SheetImageInfo,
    SheetSpec,
)
from parcel_intel.domain.renovation_sheet_points import (
    MarginReading,
    PointFitReport,
    PointSheetSpec,
    SheetControlPoint,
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

    def read_method(self, unit_id: str) -> FitMethod:
        """Por el `formato` de `hoja.json`. Lanza CuratedSheetFormatError si hay ficheros del
        otro método (`cruces.csv` en una unidad por puntos; `puntos_control.csv` o `margen.csv`
        en una por cuadrícula)."""
        ...

    def read_sheet(self, unit_id: str) -> SheetSpec: ...

    def read_declared_crosses(self, unit_id: str) -> tuple[DeclaredCross, ...]: ...

    def read_check_points(self, unit_id: str) -> tuple[CheckPoint, ...]:
        """`()` si la unidad no tiene `comprobacion.csv`."""
        ...

    def read_approval(self, unit_id: str) -> SheetApproval | None: ...

    def read_point_sheet(self, unit_id: str) -> PointSheetSpec: ...

    def read_control_points(self, unit_id: str) -> tuple[SheetControlPoint, ...]: ...

    def read_margin_readings(self, unit_id: str) -> tuple[MarginReading, ...]:
        """`()` si la unidad no tiene `margen.csv`."""
        ...

    def check_provenance(self, spec: SheetSpec | PointSheetSpec) -> None:
        """El `.procedencia.json` existe y lleva `"publicable": false`."""
        ...


class RenovationFitSinkPort(Protocol):
    """Escribe el informe interno de encaje; lanza SheetFitSinkError."""

    def write(self, report: SheetFitReport) -> str:
        """Devuelve la ruta escrita."""
        ...

    def write_points(self, report: PointFitReport) -> str:
        """El informe de una unidad por puntos de control (`encaje_hoja_puntos@2`)."""
        ...


class FittedSheetSourcePort(Protocol):
    """Lee los `encaje.json` aceptables de `data/derived/catastro_historico/` (historia #437; lo
    consume #306). Lanza FittedSheetNotFoundError o FittedSheetFormatError; ningún mensaje
    repite el valor rechazado."""

    def list_units(self, municipality_code: str) -> tuple[str, ...]:
        """`unit_id` con `<unit_id>.encaje.json` en `<raíz>/<ine>/`, ordenados; `()` si no hay
        directorio. Ignora los temporales `.<unit_id>.encaje.json.tmp`."""
        ...

    def read(self, municipality_code: str, unit_id: str) -> FittedSheet: ...
