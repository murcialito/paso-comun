"""Hojas de renovación del Catastro de rústica (historias #307 y #308, ADR 0074).

#307 dejó el vocabulario que usan los ports de la lectura de la hoja: producto, sistema de
referencia declarado, puntos en píxeles y la medida de un cruce de cuadrícula. #308 añade
el encaje por la cuadrícula UTM impresa: la entrada humana (hoja, anclas, controles,
comprobación y aprobación), la semejanza desde dos anclas, la rejilla de nodos, el ajuste
con descarte, el veredicto, la comprobación de las dos hipótesis de datum y la huella.

Convención de píxeles (la de `ControlPoint`): el origen es la esquina superior izquierda
del píxel (0, 0); la columna crece hacia la derecha y la fila hacia abajo.

Ningún mensaje de error repite el valor rechazado (lección de #168): la entrada es humana
y vive en un repo público.
"""

import hashlib
import json
import math
import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Literal

from parcel_intel.domain.affine_fit import PixelTarget, fit_affine_pairs
from parcel_intel.domain.georeferencing import AffineTransform, Verdict, thresholds_m
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE

RenovationProduct = Literal["2R", "3R"]
DeclaredCrs = Literal["EPSG:23030", "EPSG:25830"]
# Método de encaje de una unidad (historia #384): lo fija el `formato` de `hoja.json`.
FitMethod = Literal["cuadricula", "puntos_control_pnoa"]
FIT_METHODS: tuple[FitMethod, ...] = ("cuadricula", "puntos_control_pnoa")

# Clase de exactitud de un encaje (historia #437, enmienda del ADR 0074): la fija el método,
# no el producto. La cuadrícula impresa se localiza casi al píxel (`precisa`); casar una linde
# con PNOA tiene ~3-4 m de error de lectura (`aproximada`).
AccuracyClass = Literal["precisa", "aproximada"]
ACCURACY_CLASSES: tuple[AccuracyClass, ...] = ("precisa", "aproximada")
ACCURACY_BY_METHOD: Mapping[FitMethod, AccuracyClass] = {
    "cuadricula": "precisa",
    "puntos_control_pnoa": "aproximada",
}

# Umbrales de «encaje aproximado» (ADR 0074, enmienda de #437; decisión del fundador del
# 2026-11-30). Metros sobre el terreno, no mm de papel: no se reescalan con la escala de la
# hoja. Más laxos que los de la 3.ª.
APPROXIMATE_LOO_M = 6.0
APPROXIMATE_MAX_RESIDUAL_M = 9.0
APPROXIMATE_CHECK_RMSE_M = 6.5
APPROXIMATE_CHECK_MAX_M = 9.0
APPROXIMATE_MIN_RETAINED = 8
APPROXIMATE_PROFILE_ID = "aproximada@1"  # entra en la huella de puntos: cambiar una cifra = @2
PRECISE_PROFILE_ID = "precisa@1"
APPROXIMATE_LABEL = "encaje aproximado"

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


# --- Encaje por la cuadrícula (historia #308) -----------------------------------------------

DECLARED_CRS_OPTIONS: tuple[DeclaredCrs, ...] = ("EPSG:23030", "EPSG:25830")
PRODUCTS: tuple[RenovationProduct, ...] = ("2R", "3R")

# Umbrales de producto (ADR 0074): valores iniciales, a revisar con el fundador.
MIN_RETAINED_CROSSES = 4
MIN_QUADRANTS = 3
MAX_DISCARDED_FRACTION = 0.25
DISCARD_FACTOR = 3.0  # × mediana de los LOO retenidos
DISCARD_FLOOR_MM_ON_PAPER = 0.3  # 1,5 m a 1:5000
MAX_GRID_NODES = 2500
DEFAULT_DPI = 200.0
MIN_CHECK_POINTS = 3
CHECK_TIE_M = 0.01
ANCHOR_SCALE_RANGE = (0.67, 1.5)  # escala implícita de las anclas frente a la nominal
_GRID_TOLERANCE_M = 1e-6

# Procedencia del encaje interno (#305 §4): la página verificada en #268.
SOURCE_NAME = "Dirección General del Catastro, cartografía histórica, Sede Electrónica"
SOURCE_URL = "https://www.catastro.hacienda.gob.es/ayuda/ayuda_descargas_carto_historica.htm"
SOURCE_LICENSE = "Resolución de la DGC de 23-03-2011: solo uso interno"

FINGERPRINT_FORMAT = "huella_encaje_hoja@1"
NOTE_MAX_CHARS = 200

_SHEET_LABEL_RE = re.compile(r"[A-Za-z0-9_]{1,40}")
_INE_RE = re.compile(r"[0-9]{5}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_CROSS_ID_RE = re.compile(r"C[0-9]{2}")
_CHECK_ID_RE = re.compile(r"K[0-9]{2}")
_PNOA_SOURCE_RE = re.compile(r"PNOA [0-9]{4}|PNOA AMS 1956-1957")
_X_RANGE = (0.0, 1_000_000.0)
_Y_RANGE = (3_000_000.0, 5_000_000.0)
# Los mismos, para los puntos de control de #384 (`renovation_sheet_points`).
PNOA_SOURCE_RE = _PNOA_SOURCE_RE
X_RANGE_25830 = _X_RANGE
Y_RANGE_25830 = _Y_RANGE


def is_finite_number(value: object) -> bool:
    """Número finito que no es un `bool`."""
    return _finite(value)


class InvalidSheetSpecError(ValueError):
    """`hoja.json` (o lo que se deduce de ella) no cumple sus invariantes."""


class UndeclaredCrsError(ValueError):
    """Sin `crs_declarado` admitido: el sistema no asume ninguno (CA3 de #308)."""

    MESSAGE = (
        "crs_declarado obligatorio: el sistema no asume ningún sistema de referencia "
        "(EPSG:23030 o EPSG:25830)"
    )

    def __init__(self) -> None:
        super().__init__(self.MESSAGE)


class InvalidAnchorsError(ValueError):
    """Las dos anclas no permiten encajar la hoja (número, rejilla, escala o no encontradas)."""


class ReflectedSheetError(ValueError):
    """La afín final invierte la orientación: la hoja saldría espejada."""


class InvalidCheckPointError(ValueError):
    """Un punto de comprobación no cumple sus invariantes o cae fuera de la imagen."""


class InvalidApprovalError(ValueError):
    """`aprobacion.json` no cumple sus invariantes."""


class InvalidFittedSheetError(ValueError):
    """Un encaje leído no cumple sus invariantes (clase fuera del conjunto o que no corresponde
    al método, LOO no finito o negativo...). Nunca repite el valor (historia #437)."""


def _finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _relative_path_ok(path: object) -> bool:
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    return ".." not in path.split("/")


@dataclass(frozen=True)
class DetectionParams:
    anchor_radius_px: float = 60.0
    search_radius_px: float = 25.0
    arm_px: float = 24.0
    min_score: float = 0.5

    def __post_init__(self) -> None:
        for name in ("anchor_radius_px", "search_radius_px", "arm_px"):
            value = getattr(self, name)
            if not _finite(value) or not 1.0 <= value <= 500.0:
                raise InvalidSheetSpecError(f"deteccion.{name} fuera de rango (1 a 500 px)")
        if not _finite(self.min_score) or not 0.0 < self.min_score <= 1.0:
            raise InvalidSheetSpecError("deteccion.min_score fuera de rango (0 a 1]")

    def as_json(self) -> dict[str, float]:
        return {
            "brazo_px": float(self.arm_px),
            "puntuacion_minima": float(self.min_score),
            "radio_ancla_px": float(self.anchor_radius_px),
            "radio_busqueda_px": float(self.search_radius_px),
        }


@dataclass(frozen=True)
class SheetSpec:
    """`hoja.json` (formato `hoja_renovacion@1`)."""

    unit_id: str
    municipality_code: str
    product: RenovationProduct
    polygon: int
    sheet_label: str
    pdf: str
    pdf_sha256: str
    image_sha256: str
    image_width_px: int
    image_height_px: int
    provenance_file: str
    accessed_at: date
    scale_denominator: int
    declared_crs: DeclaredCrs
    grid_step_m: int
    detection: DetectionParams
    fitted_by: str
    fitted_at: datetime

    def __post_init__(self) -> None:
        if self.declared_crs not in DECLARED_CRS_OPTIONS:
            raise UndeclaredCrsError()
        check_sheet_header(
            unit_id=self.unit_id,
            municipality_code=self.municipality_code,
            product=self.product,
            polygon=self.polygon,
            sheet_label=self.sheet_label,
            pdf=self.pdf,
            pdf_sha256=self.pdf_sha256,
            image_sha256=self.image_sha256,
            image_width_px=self.image_width_px,
            image_height_px=self.image_height_px,
            provenance_file=self.provenance_file,
            accessed_at=self.accessed_at,
            scale_denominator=self.scale_denominator,
            fitted_by=self.fitted_by,
            fitted_at=self.fitted_at,
        )
        _integer_in("paso_rejilla_m", self.grid_step_m, 100, 2000)
        if not isinstance(self.detection, DetectionParams):
            raise InvalidSheetSpecError("deteccion no válida")


def _integer_in(name: str, value: object, low: int, high: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise InvalidSheetSpecError(f"{name} debe ser un entero de {low} a {high}")


def check_sheet_header(
    *,
    unit_id: str,
    municipality_code: str,
    product: str,
    polygon: int,
    sheet_label: str,
    pdf: str,
    pdf_sha256: str,
    image_sha256: str,
    image_width_px: int,
    image_height_px: int,
    provenance_file: str,
    accessed_at: date,
    scale_denominator: int,
    fitted_by: str,
    fitted_at: datetime,
) -> None:
    """Comprobaciones comunes de la declaración de una hoja, por cuadrícula (#308) o por puntos
    de control (#384), con los mismos mensajes y en el mismo orden que tenía `SheetSpec`. Lanza
    `InvalidSheetSpecError` sin repetir el valor."""
    if not isinstance(municipality_code, str) or not _INE_RE.fullmatch(municipality_code):
        raise InvalidSheetSpecError("municipio_ine debe ser un código de cinco dígitos")
    if product not in PRODUCTS:
        raise InvalidSheetSpecError("producto debe ser 2R o 3R")
    if not isinstance(sheet_label, str) or not _SHEET_LABEL_RE.fullmatch(sheet_label):
        raise InvalidSheetSpecError("hoja debe cumplir ^[A-Za-z0-9_]{1,40}$")
    if unit_id != f"{municipality_code}-{product}-{sheet_label}":
        raise InvalidSheetSpecError("unit_id debe ser <municipio_ine>-<producto>-<hoja>")
    _integer_in("poligono", polygon, 1, 999)
    _integer_in("escala", scale_denominator, 1000, 10_000)
    _integer_in("imagen_ancho_px", image_width_px, 1, 100_000)
    _integer_in("imagen_alto_px", image_height_px, 1, 100_000)
    for name, value in (("pdf_sha256", pdf_sha256), ("imagen_sha256", image_sha256)):
        if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
            raise InvalidSheetSpecError(f"{name} debe ser 64 hexadecimales en minúscula")
    for name, value in (("pdf", pdf), ("procedencia", provenance_file)):
        if not _relative_path_ok(value):
            raise InvalidSheetSpecError(f"{name} debe ser una ruta relativa y sin «..»")
    if not isinstance(accessed_at, date) or isinstance(accessed_at, datetime):
        raise InvalidSheetSpecError("fecha_acceso debe ser una fecha")
    if not is_github_user(fitted_by):
        raise InvalidSheetSpecError("encajado_por debe ser un usuario de GitHub")
    if not isinstance(fitted_at, datetime) or fitted_at.tzinfo is None:
        raise InvalidSheetSpecError("encajado_en debe ser un instante ISO 8601 con zona")


CrossKind = Literal["ancla", "control"]


@dataclass(frozen=True)
class DeclaredCross:
    """Una fila de `cruces.csv`: píxel aproximado y coordenada leída del margen (en el CRS
    declarado, múltiplo del paso)."""

    cross_id: str
    kind: CrossKind
    approx: PixelPoint
    coordinate: tuple[float, float]

    def __post_init__(self) -> None:
        if not isinstance(self.cross_id, str) or not _CROSS_ID_RE.fullmatch(self.cross_id):
            raise InvalidAnchorsError("cruce_id debe cumplir ^C[0-9]{2}$")
        if self.kind not in ("ancla", "control"):
            raise InvalidAnchorsError(f"{self.cross_id}: tipo debe ser ancla o control")
        if not all(_finite(v) and v >= 0 for v in (self.approx.col, self.approx.row)):
            raise InvalidAnchorsError(f"{self.cross_id}: col y row deben ser finitos y >= 0")
        if not all(_finite(v) for v in self.coordinate):
            raise InvalidAnchorsError(f"{self.cross_id}: x e y deben ser finitos")


@dataclass(frozen=True)
class CheckPoint:
    """Una fila de `comprobacion.csv`: coordenada leída sobre PNOA, nunca sobre Catastro."""

    point_id: str
    pixel: PixelPoint
    target_25830: tuple[float, float]
    coordinate_source: str

    def __post_init__(self) -> None:
        if not isinstance(self.point_id, str) or not _CHECK_ID_RE.fullmatch(self.point_id):
            raise InvalidCheckPointError("punto_id debe cumplir ^K[0-9]{2}$")
        if not all(_finite(v) and v >= 0 for v in (self.pixel.col, self.pixel.row)):
            raise InvalidCheckPointError(f"{self.point_id}: col y row deben ser finitos y >= 0")
        x, y = self.target_25830
        if not (_finite(x) and _finite(y)) or not (
            _X_RANGE[0] <= x <= _X_RANGE[1] and _Y_RANGE[0] <= y <= _Y_RANGE[1]
        ):
            raise InvalidCheckPointError(
                f"{self.point_id}: x_25830, y_25830 fuera del rango de EPSG:25830"
            )
        if not isinstance(self.coordinate_source, str) or not _PNOA_SOURCE_RE.fullmatch(
            self.coordinate_source
        ):
            raise InvalidCheckPointError(
                f"{self.point_id}: fuente_coordenada debe ser «PNOA <año>» o «PNOA AMS 1956-1957»"
            )


@dataclass(frozen=True)
class GridNode:
    i: int  # índices de la rejilla respecto al ancla 1
    j: int
    declared: tuple[float, float]  # (E, N) en el CRS declarado


CrossStatus = Literal["retenido", "descartado", "no_encontrado"]
CrossSource = Literal["ancla", "control", "detectado"]


@dataclass(frozen=True)
class GridCross:
    node: GridNode
    source: CrossSource
    cross_id: str | None
    measurement: CrossMeasurement | None
    status: CrossStatus
    discard_reason: str | None = None
    residual_m: float | None = None
    loo_residual_m: float | None = None

    @property
    def label(self) -> str:
        return self.cross_id or f"N({self.node.i},{self.node.j})"


@dataclass(frozen=True)
class CrossSet:
    """Resultado de la propagación, en el CRS declarado: lo comparten las dos hipótesis."""

    crosses: tuple[GridCross, ...]  # orden canónico
    anchor_issue: str | None = None

    @property
    def retained(self) -> tuple[GridCross, ...]:
        return tuple(c for c in self.crosses if c.status == "retenido")

    def count(self, status: CrossStatus) -> int:
        return sum(1 for c in self.crosses if c.status == status)


@dataclass(frozen=True)
class SheetFit:
    transform: AffineTransform  # píxel continuo (convención de raster.py) -> EPSG:25830
    n_retained: int
    quadrants: int
    rmse_m: float
    max_residual_m: float
    loo_rmse_m: float
    rotation_deg: float  # degrees(atan2(e, b)), en (-180, 180]
    resolution_m_px: tuple[float, float]  # (hypot(b, e), hypot(c, f))
    datum: DatumOperation


@dataclass(frozen=True)
class CheckResult:
    crs: DeclaredCrs
    declared: bool
    n: int
    rmse_m: float | None  # None sin puntos o sin ajuste
    max_m: float | None


ApprovalState = Literal["pendiente", "aprobada", "rechazada", "caducada"]
ApprovalStatus = Literal["aprobado", "rechazado"]


@dataclass(frozen=True)
class SheetApproval:
    """`aprobacion.json` (formato `aprobacion_encaje@1`)."""

    unit_id: str
    status: ApprovalStatus
    fingerprint_sha256: str
    reviewed_by: str
    reviewed_at: datetime
    note: str | None = field(default=None, repr=False)  # nunca sale en ninguna salida

    def __post_init__(self) -> None:
        if self.status not in ("aprobado", "rechazado"):
            raise InvalidApprovalError("estado debe ser aprobado o rechazado")
        if not isinstance(self.fingerprint_sha256, str) or not _SHA256_RE.fullmatch(
            self.fingerprint_sha256
        ):
            raise InvalidApprovalError("huella_sha256 debe ser 64 hexadecimales en minúscula")
        if not is_github_user(self.reviewed_by):
            raise InvalidApprovalError("revisado_por debe ser un usuario de GitHub")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            raise InvalidApprovalError("revisado_en debe ser un instante ISO 8601 con zona")
        if self.note is not None:
            if not isinstance(self.note, str) or not self.note.strip():
                raise InvalidApprovalError("nota no puede estar vacía")
            if len(self.note) > NOTE_MAX_CHARS:
                raise InvalidApprovalError(f"nota de más de {NOTE_MAX_CHARS} caracteres")
            if CADASTRAL_REFERENCE_RE.search(self.note):
                raise InvalidApprovalError("nota no puede llevar una referencia catastral")
        elif self.status == "rechazado":
            raise InvalidApprovalError("nota obligatoria si el estado es rechazado")


@dataclass(frozen=True)
class SheetFitReport:
    spec: SheetSpec
    cross_set: CrossSet
    fit: SheetFit | None
    alternative_fit: SheetFit | None
    verdict: Verdict
    checks: tuple[CheckResult, ...]
    preferred: DeclaredCrs | None
    fingerprint: str
    approval: ApprovalState
    approved_fingerprint: str | None
    predicted: int  # nodos previstos
    image: SheetImageInfo

    @property
    def found(self) -> int:
        """Nodos con cruce medido (un control descartado no lleva medida propia)."""
        return sum(1 for c in self.cross_set.crosses if c.measurement is not None)

    @property
    def quadrants(self) -> int:
        return occupied_quadrants(
            self.cross_set, self.spec.image_width_px, self.spec.image_height_px
        )

    @property
    def accuracy(self) -> AccuracyClass:
        """Siempre `precisa`: la fija el método por cuadrícula (#437)."""
        return ACCURACY_BY_METHOD["cuadricula"]


# --- Clase de exactitud (historia #437) ------------------------------------------------------


@dataclass(frozen=True)
class AccuracyProfile:
    """Umbrales del veredicto de una clase de exactitud, en metros sobre el terreno."""

    accuracy: AccuracyClass
    profile_id: str
    loo_m: float
    max_residual_m: float
    # None en `precisa` por cuadrícula: allí la comprobación elige la hipótesis de datum
    # (ADR 0074 §7) y no tiene umbral propio.
    check_rmse_m: float | None
    check_max_m: float | None
    min_retained: int
    min_quadrants: int
    label: str  # sufijo de los motivos: "1:5000" o "encaje aproximado"


def accuracy_profile(accuracy: AccuracyClass, scale_denominator: int) -> AccuracyProfile:
    """`precisa`: `thresholds_m(escala)` (0,6 y 1,4 mm de papel), sin umbral de comprobación,
    `MIN_RETAINED_CROSSES` y `MIN_QUADRANTS`. `aproximada`: las constantes `APPROXIMATE_*`
    (absolutas, no se reescalan). Una clase fuera del conjunto: `ValueError`."""
    if accuracy == "precisa":
        loo_limit, max_limit = thresholds_m(scale_denominator)
        return AccuracyProfile(
            accuracy="precisa",
            profile_id=PRECISE_PROFILE_ID,
            loo_m=loo_limit,
            max_residual_m=max_limit,
            check_rmse_m=None,
            check_max_m=None,
            min_retained=MIN_RETAINED_CROSSES,
            min_quadrants=MIN_QUADRANTS,
            label=f"1:{scale_denominator}",
        )
    if accuracy == "aproximada":
        return AccuracyProfile(
            accuracy="aproximada",
            profile_id=APPROXIMATE_PROFILE_ID,
            loo_m=APPROXIMATE_LOO_M,
            max_residual_m=APPROXIMATE_MAX_RESIDUAL_M,
            check_rmse_m=APPROXIMATE_CHECK_RMSE_M,
            check_max_m=APPROXIMATE_CHECK_MAX_M,
            min_retained=APPROXIMATE_MIN_RETAINED,
            min_quadrants=MIN_QUADRANTS,
            label=APPROXIMATE_LABEL,
        )
    raise ValueError("clase de exactitud no admitida")


FittedApproval = Literal["aprobado", "pendiente"]
FITTED_APPROVALS: tuple[FittedApproval, ...] = ("aprobado", "pendiente")


@dataclass(frozen=True)
class FittedSheet:
    """Lo que #306 necesita de un `encaje.json` aceptable (historia #437): la clase de exactitud
    y el RMSE LOO (el halo de un encaje `aproximada`), la afín píxel continuo -> EPSG:25830 y la
    envolvente de los puntos (`()` en cuadrícula)."""

    unit_id: str
    municipality_code: str
    product: RenovationProduct
    polygon: int
    sheet_label: str
    period: tuple[int, int]
    method: FitMethod
    accuracy: AccuracyClass
    loo_rmse_m: float
    transform: AffineTransform
    hull_px: tuple[PixelPoint, ...]
    fingerprint: str
    approved_fingerprint: str | None
    approval: FittedApproval

    def __post_init__(self) -> None:
        if self.method not in FIT_METHODS:
            raise InvalidFittedSheetError("metodo no admitido")
        if self.accuracy not in ACCURACY_CLASSES:
            raise InvalidFittedSheetError("exactitud.clase falta o no es precisa ni aproximada")
        if self.accuracy != ACCURACY_BY_METHOD[self.method]:
            raise InvalidFittedSheetError("exactitud.clase no corresponde al método")
        if not _finite(self.loo_rmse_m) or self.loo_rmse_m < 0:
            raise InvalidFittedSheetError("exactitud.rmse_loo_m debe ser un número finito >= 0")
        if self.product not in PRODUCTS:
            raise InvalidFittedSheetError("producto no admitido")
        if self.approval not in FITTED_APPROVALS:
            raise InvalidFittedSheetError("aprobacion debe ser aprobado o pendiente")
        if not isinstance(self.fingerprint, str) or not _SHA256_RE.fullmatch(self.fingerprint):
            raise InvalidFittedSheetError("huella debe ser 64 hexadecimales en minúscula")
        if self.approved_fingerprint is not None and (
            not isinstance(self.approved_fingerprint, str)
            or not _SHA256_RE.fullmatch(self.approved_fingerprint)
        ):
            raise InvalidFittedSheetError("huella_aprobada debe ser 64 hexadecimales o null")
        if self.approval == "aprobado" and self.approved_fingerprint != self.fingerprint:
            raise InvalidFittedSheetError("huella_aprobada no coincide con huella")
        if not all(
            _finite(v)
            for v in (
                self.transform.a,
                self.transform.b,
                self.transform.c,
                self.transform.d,
                self.transform.e,
                self.transform.f,
            )
        ):
            raise InvalidFittedSheetError("transformacion debe llevar a..f finitos")
        if not all(_finite(p.col) and _finite(p.row) for p in self.hull_px):
            raise InvalidFittedSheetError("envolvente_px debe llevar pares finitos")


# --- funciones puras ------------------------------------------------------------------------


def other_crs(crs: DeclaredCrs) -> DeclaredCrs:
    return "EPSG:25830" if crs == "EPSG:23030" else "EPSG:23030"


def nominal_m_per_px(spec: SheetSpec, dpi: tuple[float, float] | None) -> float:
    """`escala × 0,0254 / ppp`, con la media de los ppp del JPEG o 200 si no los declara."""
    ppp = (dpi[0] + dpi[1]) / 2 if dpi is not None else DEFAULT_DPI
    return spec.scale_denominator * 0.0254 / ppp


def similarity_from_anchors(
    a: tuple[PixelPoint, tuple[float, float]], b: tuple[PixelPoint, tuple[float, float]]
) -> AffineTransform:
    """Semejanza `z = α·w + β`, con `w = col − i·row` y `z = E + i·N`. No puede reflejar:
    `b = Re α`, `c = Im α`, `e = Im α`, `f = −Re α`, y `b·f − c·e = −|α|² < 0`."""
    w1 = complex(a[0].col, -a[0].row)
    w2 = complex(b[0].col, -b[0].row)
    z1 = complex(a[1][0], a[1][1])
    z2 = complex(b[1][0], b[1][1])
    if w1 == w2:
        raise InvalidAnchorsError("las dos anclas tienen el mismo píxel")
    alpha = (z2 - z1) / (w2 - w1)
    beta = z1 - alpha * w1
    return AffineTransform(
        a=beta.real, b=alpha.real, c=alpha.imag, d=beta.imag, e=alpha.imag, f=-alpha.real
    )


def _grid_index(value: float, origin: float, step: int) -> int | None:
    k = (value - origin) / step
    nearest = round(k)
    if abs(value - (origin + nearest * step)) > _GRID_TOLERANCE_M:
        return None
    return int(nearest)


def _on_grid(coordinate: tuple[float, float], step: int) -> bool:
    return all(_grid_index(v, 0.0, step) is not None for v in coordinate)


def check_anchors(
    spec: SheetSpec, declared: Sequence[DeclaredCross], dpi: tuple[float, float] | None
) -> tuple[DeclaredCross, DeclaredCross]:
    """Las dos anclas, ordenadas por `cross_id`, si permiten encajar la hoja."""
    anchors = sorted((c for c in declared if c.kind == "ancla"), key=lambda c: c.cross_id)
    if len(anchors) != 2:
        raise InvalidAnchorsError(f"hacen falta exactamente dos anclas; hay {len(anchors)}")
    first, second = anchors
    if (first.approx.col, first.approx.row) == (second.approx.col, second.approx.row):
        raise InvalidAnchorsError("las dos anclas tienen el mismo píxel")
    if first.coordinate == second.coordinate:
        raise InvalidAnchorsError("las dos anclas tienen la misma coordenada")
    for anchor in anchors:
        if not _on_grid(anchor.coordinate, spec.grid_step_m):
            raise InvalidAnchorsError(
                f"ancla {anchor.cross_id}: la coordenada no es múltiplo de paso_rejilla_m"
            )
    dx = second.coordinate[0] - first.coordinate[0]
    dy = second.coordinate[1] - first.coordinate[1]
    if max(abs(dx), abs(dy)) < spec.grid_step_m - _GRID_TOLERANCE_M:
        raise InvalidAnchorsError("las anclas deben estar separadas al menos un paso")
    pixels = math.hypot(second.approx.col - first.approx.col, second.approx.row - first.approx.row)
    implied = math.hypot(dx, dy) / pixels
    nominal = nominal_m_per_px(spec, dpi)
    low, high = ANCHOR_SCALE_RANGE
    if not low * nominal <= implied <= high * nominal:
        raise InvalidAnchorsError(
            f"la escala implícita de las anclas está fuera de [{low}; {high}] × la nominal"
        )
    return first, second


def axes_of(transform: AffineTransform) -> GridAxes:
    """Direcciones unitarias en píxeles de +E y +N: columnas de la jacobiana inversa."""
    det = transform.b * transform.f - transform.c * transform.e
    if det == 0:
        raise InvalidAnchorsError("transformación degenerada")
    east = (transform.f / det, -transform.e / det)
    north = (-transform.c / det, transform.b / det)
    return GridAxes(east=_normalize(east), north=_normalize(north))


def _normalize(vector: tuple[float, float]) -> tuple[float, float]:
    norm = math.hypot(*vector)
    return (vector[0] / norm, vector[1] / norm)


def pixel_of(transform: AffineTransform, x: float, y: float) -> PixelPoint:
    """Píxel continuo que la afín lleva a `(x, y)`."""
    det = transform.b * transform.f - transform.c * transform.e
    if det == 0:
        raise InvalidAnchorsError("transformación degenerada")
    dx, dy = x - transform.a, y - transform.d
    return PixelPoint(
        col=(transform.f * dx - transform.c * dy) / det,
        row=(-transform.e * dx + transform.b * dy) / det,
    )


def ring(node: tuple[int, int]) -> int:
    return max(abs(node[0]), abs(node[1]))


def canonical_key(node: tuple[int, int]) -> tuple[int, int, int]:
    """Anillo de Chebyshev desde el ancla 1 y luego `(i, j)`."""
    return (ring(node), node[0], node[1])


def node_index(
    anchor1: DeclaredCross, step: int, coordinate: tuple[float, float]
) -> tuple[int, int] | None:
    """`(i, j)` del nodo de `coordinate` respecto al ancla 1, o `None` si no es un nodo."""
    i = _grid_index(coordinate[0], anchor1.coordinate[0], step)
    j = _grid_index(coordinate[1], anchor1.coordinate[1], step)
    if i is None or j is None:
        return None
    return (i, j)


def node_coordinate(
    anchor1: DeclaredCross, step: int, node: tuple[int, int]
) -> tuple[float, float]:
    return (anchor1.coordinate[0] + node[0] * step, anchor1.coordinate[1] + node[1] * step)


def grid_nodes(
    anchor1: DeclaredCross,
    step: int,
    transform: AffineTransform,
    width: int,
    height: int,
    margin_px: float,
) -> tuple[tuple[int, int], ...]:
    """Nodos cuyo píxel previsto cae en `[margin, ancho − margin] × [margin, alto − margin]`,
    en orden canónico."""
    corners = [transform.apply(c, r) for c in (0.0, float(width)) for r in (0.0, float(height))]
    e0, n0 = anchor1.coordinate
    i_values = [(x - e0) / step for x, _ in corners]
    j_values = [(y - n0) / step for _, y in corners]
    i_low, i_high = math.floor(min(i_values)), math.ceil(max(i_values))
    j_low, j_high = math.floor(min(j_values)), math.ceil(max(j_values))
    if (i_high - i_low + 1) * (j_high - j_low + 1) > 4 * MAX_GRID_NODES:
        raise InvalidSheetSpecError("rejilla demasiado densa")
    nodes: list[tuple[int, int]] = []
    for i in range(i_low, i_high + 1):
        for j in range(j_low, j_high + 1):
            pixel = pixel_of(transform, *node_coordinate(anchor1, step, (i, j)))
            if (
                margin_px <= pixel.col <= width - margin_px
                and margin_px <= pixel.row <= height - margin_px
            ):
                nodes.append((i, j))
    if len(nodes) > MAX_GRID_NODES:
        raise InvalidSheetSpecError("rejilla demasiado densa")
    return tuple(sorted(nodes, key=canonical_key))


def discard_threshold_m(retained_loo: Sequence[float], scale: int) -> float:
    """`max(3 × mediana de los LOO retenidos, 0,3 mm × escala)`."""
    floor = DISCARD_FLOOR_MM_ON_PAPER * scale / 1000
    if not retained_loo:
        return floor
    return max(DISCARD_FACTOR * statistics.median(retained_loo), floor)


def occupied_quadrants(cross_set: CrossSet, width: int, height: int) -> int:
    """Cuadrantes de la imagen (mitades por `ancho/2` y `alto/2`) con algún retenido."""
    return len(
        {
            (c.measurement.position.col >= width / 2, c.measurement.position.row >= height / 2)
            for c in cross_set.retained
            if c.measurement is not None
        }
    )


def rotation_deg(transform: AffineTransform) -> float:
    """Giro de la afín, `degrees(atan2(e, b))`, en (−180, 180]."""
    value = math.degrees(math.atan2(transform.e, transform.b))
    return 180.0 if value <= -180.0 else value


def is_reflected(transform: AffineTransform) -> bool:
    return transform.b * transform.f - transform.c * transform.e > 0


def _pairs(
    crosses: Sequence[GridCross], targets: Mapping[tuple[int, int], tuple[float, float]]
) -> list[PixelTarget]:
    points: list[PixelTarget] = []
    for index, cross in enumerate(crosses):
        if cross.measurement is None:
            raise ValueError("un cruce retenido necesita su medida")
        points.append(
            PixelTarget(
                point_id=str(index),
                col=cross.measurement.position.col,
                row=cross.measurement.position.row,
                target=targets[(cross.node.i, cross.node.j)],
            )
        )
    return points


def _sheet_fit(
    crosses: Sequence[GridCross],
    targets: Mapping[tuple[int, int], tuple[float, float]],
    datum: DatumOperation,
    width: int,
    height: int,
) -> tuple[SheetFit, tuple[GridCross, ...]]:
    """Ajusta con los retenidos y devuelve el ajuste y los cruces con sus residuos."""
    retained = [c for c in crosses if c.status == "retenido"]
    fit = fit_affine_pairs(_pairs(retained, targets), MIN_RETAINED_CROSSES)
    by_id = {id(c): r for c, r in zip(retained, fit.residuals, strict=True)}
    updated: list[GridCross] = []
    for cross in crosses:
        residual = by_id.get(id(cross))
        if residual is None:
            updated.append(replace(cross, residual_m=None, loo_residual_m=None))
        else:
            updated.append(
                replace(
                    cross, residual_m=residual.residual_m, loo_residual_m=residual.loo_residual_m
                )
            )
    t = fit.transform
    cross_set = CrossSet(crosses=tuple(updated))
    sheet_fit = SheetFit(
        transform=t,
        n_retained=fit.n,
        quadrants=occupied_quadrants(cross_set, width, height),
        rmse_m=fit.rmse_m,
        max_residual_m=fit.max_residual_m,
        loo_rmse_m=fit.loo_rmse_m,
        rotation_deg=rotation_deg(t),
        resolution_m_px=(math.hypot(t.b, t.e), math.hypot(t.c, t.f)),
        datum=datum,
    )
    return sheet_fit, tuple(updated)


def fit_and_discard(
    crosses: Sequence[GridCross],
    targets: Mapping[tuple[int, int], tuple[float, float]],
    datum: DatumOperation,
    width: int,
    height: int,
    scale: int,
) -> tuple[SheetFit | None, CrossSet]:
    """Ajuste con descarte por LOO. Con menos de 4 retenidos no hay afín (`None`)."""
    current = list(crosses)
    anchor_issue: str | None = None
    while True:
        retained = [c for c in current if c.status == "retenido"]
        if len(retained) < MIN_RETAINED_CROSSES:
            return None, CrossSet(crosses=tuple(current))
        _, updated = _sheet_fit(current, targets, datum, width, height)
        current = list(updated)
        retained = [c for c in current if c.status == "retenido"]
        loo = [c.loo_residual_m or 0.0 for c in retained]
        threshold = discard_threshold_m(loo, scale)
        # Mayor LOO; en empate, el primero en orden canónico (el de `current`).
        worst_index = max(range(len(retained)), key=lambda k: (loo[k], -k))
        worst = retained[worst_index]
        if loo[worst_index] <= threshold:
            break
        if worst.source == "ancla":
            anchor_issue = f"ancla {worst.cross_id} inconsistente con la rejilla"
            break
        if len(retained) <= MIN_RETAINED_CROSSES:
            break
        reason = (
            f"inconsistente con la rejilla: residuo LOO {loo[worst_index]:.2f} m "
            f"> {threshold:.2f} m"
        )
        current = [
            replace(
                c, status="descartado", discard_reason=reason, residual_m=None, loo_residual_m=None
            )
            if c is worst
            else c
            for c in current
        ]
    fit, final = _sheet_fit(current, targets, datum, width, height)
    if is_reflected(fit.transform):
        raise ReflectedSheetError("hoja reflejada: revisa las anclas")
    return fit, CrossSet(crosses=final, anchor_issue=anchor_issue)


def refit(
    cross_set: CrossSet,
    targets: Mapping[tuple[int, int], tuple[float, float]],
    datum: DatumOperation,
    width: int,
    height: int,
) -> SheetFit | None:
    """La hipótesis alternativa: los mismos retenidos, sin descartar."""
    if len(cross_set.retained) < MIN_RETAINED_CROSSES:
        return None
    fit, _ = _sheet_fit(cross_set.crosses, targets, datum, width, height)
    return fit


def check_residuals(
    fits: Mapping[DeclaredCrs, SheetFit | None],
    declared: DeclaredCrs,
    checks: Sequence[CheckPoint],
) -> tuple[CheckResult, ...]:
    """Residuo de los puntos de comprobación con cada hipótesis: la declarada primero."""
    results: list[CheckResult] = []
    for crs in (declared, other_crs(declared)):
        fit = fits.get(crs)
        if fit is None or not checks:
            results.append(
                CheckResult(
                    crs=crs, declared=crs == declared, n=len(checks), rmse_m=None, max_m=None
                )
            )
            continue
        residuals = []
        for point in checks:
            x, y = fit.transform.apply(point.pixel.col, point.pixel.row)
            residuals.append(math.hypot(x - point.target_25830[0], y - point.target_25830[1]))
        results.append(
            CheckResult(
                crs=crs,
                declared=crs == declared,
                n=len(checks),
                rmse_m=math.sqrt(math.fsum(r * r for r in residuals) / len(residuals)),
                max_m=max(residuals),
            )
        )
    return tuple(results)


def preferred_hypothesis(results: Sequence[CheckResult]) -> DeclaredCrs | None:
    """La hipótesis de menor RMSE, solo si las dos tienen ≥ 3 puntos; empate a 0,01 m: None."""
    usable = [r for r in results if r.n >= MIN_CHECK_POINTS and r.rmse_m is not None]
    if len(usable) != 2:
        return None
    first, second = usable
    assert first.rmse_m is not None and second.rmse_m is not None
    if abs(first.rmse_m - second.rmse_m) <= CHECK_TIE_M:
        return None
    return first.crs if first.rmse_m < second.rmse_m else second.crs


def check_sheet_acceptable(
    fit: SheetFit | None,
    cross_set: CrossSet,
    spec: SheetSpec,
    checks: Sequence[CheckResult],
    preferred: DeclaredCrs | None,
) -> Verdict:
    """Acumula todos los motivos del veredicto, con 2 decimales y su umbral (perfil `precisa`,
    historia #437: las mismas cifras y los mismos textos que #308)."""
    profile = accuracy_profile(ACCURACY_BY_METHOD["cuadricula"], spec.scale_denominator)
    loo_limit, max_limit = profile.loo_m, profile.max_residual_m
    scale = profile.label
    reasons: list[str] = []
    retained = len(cross_set.retained)
    if fit is None:
        reasons.append("sin ajuste (menos de 4 cruces)")
    if retained < MIN_RETAINED_CROSSES:
        reasons.append(f"retenidos {retained} < {MIN_RETAINED_CROSSES}")
    quadrants = occupied_quadrants(cross_set, spec.image_width_px, spec.image_height_px)
    if quadrants < MIN_QUADRANTS:
        reasons.append(f"cuadrantes ocupados {quadrants} < mínimo {MIN_QUADRANTS}")
    if fit is not None:
        if fit.loo_rmse_m > loo_limit:
            reasons.append(f"rmse_loo {fit.loo_rmse_m:.2f} m > umbral {loo_limit:.2f} m ({scale})")
        if fit.max_residual_m > max_limit:
            reasons.append(
                f"residuo_max {fit.max_residual_m:.2f} m > umbral {max_limit:.2f} m ({scale})"
            )
    discarded = cross_set.count("descartado")
    if retained + discarded:
        fraction = discarded / (retained + discarded)
        if fraction > MAX_DISCARDED_FRACTION:
            reasons.append(
                f"descartados {fraction * 100:.2f} % > umbral {MAX_DISCARDED_FRACTION * 100:.2f} %"
            )
    if cross_set.anchor_issue is not None:
        reasons.append(cross_set.anchor_issue)
    if preferred is not None and preferred != spec.declared_crs:
        by_crs = {r.crs: r for r in checks}
        alternative = by_crs[preferred].rmse_m
        declared = by_crs[spec.declared_crs].rmse_m
        reasons.append(
            f"la comprobación prefiere {preferred}: rmse {alternative:.2f} m "
            f"frente a {declared:.2f} m del declarado"
        )
    return Verdict(ok=not reasons, reasons=tuple(reasons))


def _spec_json(spec: SheetSpec) -> dict[str, object]:
    return {
        "crs_declarado": spec.declared_crs,
        "deteccion": spec.detection.as_json(),
        "escala": spec.scale_denominator,
        "fecha_acceso": spec.accessed_at.isoformat(),
        "hoja": spec.sheet_label,
        "imagen_alto_px": spec.image_height_px,
        "imagen_ancho_px": spec.image_width_px,
        "imagen_sha256": spec.image_sha256,
        "municipio_ine": spec.municipality_code,
        "paso_rejilla_m": spec.grid_step_m,
        "pdf": spec.pdf,
        "pdf_sha256": spec.pdf_sha256,
        "poligono": spec.polygon,
        "procedencia": spec.provenance_file,
        "producto": spec.product,
        "unit_id": spec.unit_id,
    }


def sheet_fingerprint(
    spec: SheetSpec,
    declared: Sequence[DeclaredCross],
    cross_set: CrossSet,
    datum: DatumOperation,
) -> str:
    """sha256 del JSON canónico de lo que se vio. No entran `encajado_por`, `encajado_en`, la
    comprobación ni los residuos. Los píxeles medidos van como cadenas a 2 decimales."""
    crosses = []
    for cross in cross_set.crosses:
        position = cross.measurement.position if cross.measurement is not None else None
        crosses.append(
            {
                "col": f"{position.col:.2f}" if position is not None else None,
                "cruce_id": cross.cross_id,
                "i": cross.node.i,
                "j": cross.node.j,
                "row": f"{position.row:.2f}" if position is not None else None,
                "source": cross.source,
                "status": cross.status,
            }
        )
    document = {
        "cruces": crosses,
        "datum": datum.name,
        "declarados": [
            {
                "col": c.approx.col,
                "cruce_id": c.cross_id,
                "row": c.approx.row,
                "tipo": c.kind,
                "x": c.coordinate[0],
                "y": c.coordinate[1],
            }
            for c in sorted(declared, key=lambda c: c.cross_id)
        ],
        "formato": FINGERPRINT_FORMAT,
        "hoja": _spec_json(spec),
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def approval_state(approval: SheetApproval | None, fingerprint: str) -> ApprovalState:
    if approval is None:
        return "pendiente"
    if approval.fingerprint_sha256 != fingerprint:
        return "caducada"
    return "aprobada" if approval.status == "aprobado" else "rechazada"
