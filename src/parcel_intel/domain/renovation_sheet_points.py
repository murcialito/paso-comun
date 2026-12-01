"""Encaje de hojas de renovación sin cuadrícula por puntos de control sobre PNOA (historia #384,
ADR 0079, que enmienda el ADR 0074).

Los pares (píxel de la hoja, coordenada EPSG:25830 leída sobre PNOA) los mide una persona, así
que el ajuste va directamente de píxel a EPSG:25830: el datum no entra en el ajuste y hay una
sola afín. El datum solo sirve para interpretar las coordenadas escritas en el margen, que se
comparan con el ajuste y nunca lo alimentan. La comprobación independiente (≥ 3 puntos sobre
PNOA) es obligatoria y usa los umbrales de #308.

Convención de píxeles: la de `renovation_sheet` (origen en la esquina superior izquierda, la
columna crece hacia la derecha y la fila hacia abajo). Ningún mensaje repite el valor rechazado.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from parcel_intel.domain.affine_fit import DegenerateAffineError, PixelTarget, fit_affine_pairs
from parcel_intel.domain.georeferencing import AffineTransform, PointResidual, Verdict
from parcel_intel.domain.renovation_sheet import (
    ACCURACY_BY_METHOD,
    DECLARED_CRS_OPTIONS,
    MAX_DISCARDED_FRACTION,
    MIN_CHECK_POINTS,
    PNOA_SOURCE_RE,
    X_RANGE_25830,
    Y_RANGE_25830,
    AccuracyClass,
    ApprovalState,
    CheckPoint,
    DatumOperation,
    DeclaredCrs,
    InvalidCheckPointError,
    PixelPoint,
    RenovationProduct,
    SheetImageInfo,
    UndeclaredCrsError,
    accuracy_profile,
    check_sheet_header,
    is_finite_number,
    is_reflected,
    other_crs,
    rotation_deg,
)

ControlDetail = Literal[
    "cruce_caminos", "esquina_edificio", "vertice_parcela", "puente", "hito", "otro"
]
ControlStatus = Literal["retenido", "descartado"]
ControlDiscardReason = Literal["detalle_cambiado", "dudoso_en_hoja", "dudoso_en_pnoa"]
MarginAxis = Literal["E", "N"]
MarginState = Literal["confirmada", "contradicha", "incompatible", "no_comprobada"]

CONTROL_DETAILS: tuple[ControlDetail, ...] = (
    "cruce_caminos",
    "esquina_edificio",
    "vertice_parcela",
    "puente",
    "hito",
    "otro",
)
CONTROL_STATUSES: tuple[ControlStatus, ...] = ("retenido", "descartado")
DISCARD_REASONS: tuple[ControlDiscardReason, ...] = (
    "detalle_cambiado",
    "dudoso_en_hoja",
    "dudoso_en_pnoa",
)
MARGIN_AXES: tuple[MarginAxis, ...] = ("E", "N")

POINT_FIT_METHOD = "encaje_puntos_control@1"  # entra en la huella: cambiar el cálculo caduca
# @2 (historia #437): la huella lleva la clase de exactitud y el perfil de umbrales.
POINT_FINGERPRINT_FORMAT = "huella_encaje_hoja_puntos@2"

# Umbrales de producto (ADR 0079): valores iniciales, sin calibrar sobre hojas reales. Los de
# RMSE, residuo, comprobación y retenidos del veredicto son los del perfil `aproximada` (#437).
MIN_CONTROL_POINTS = 6  # ADR 0043: mínimo del ajuste, no del veredicto
MIN_SPREAD = 0.20  # sqrt(λmin/λmax) de los píxeles retenidos
CHECK_INDEPENDENCE_MM_ON_PAPER = 1.0  # 5 m a 1:5000
MARGIN_TOLERANCE_MM_ON_PAPER = 10.0  # 50 m a 1:5000

_CONTROL_ID_RE = re.compile(r"P[0-9]{2}")
_READING_ID_RE = re.compile(r"M[0-9]{2}")
_MARGIN_RANGE: Mapping[MarginAxis, tuple[float, float]] = {
    "E": (100_000.0, 900_000.0),
    "N": (3_000_000.0, 5_000_000.0),
}


class InvalidControlPointError(ValueError):
    """Un punto de control no cumple sus invariantes o cae fuera de la imagen."""


class InvalidMarginReadingError(ValueError):
    """Una lectura del margen no cumple sus invariantes o cae fuera de la imagen."""


@dataclass(frozen=True)
class PointSheetSpec:
    """`hoja.json` (formato `hoja_renovacion_puntos@1`). `declared_crs` es la hipótesis de las
    coordenadas escritas en el margen: obligatoria, pero no entra en el ajuste."""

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


def _pixel_ok(pixel: PixelPoint) -> bool:
    return all(is_finite_number(v) and v >= 0 for v in (pixel.col, pixel.row))


@dataclass(frozen=True)
class SheetControlPoint:
    """Una fila de `puntos_control.csv`: un detalle reconocible en la hoja y en PNOA, con su
    coordenada EPSG:25830 leída sobre PNOA (nunca sobre Catastro)."""

    point_id: str
    pixel: PixelPoint
    target_25830: tuple[float, float]
    coordinate_source: str
    detail: ControlDetail
    status: ControlStatus
    discard_reason: ControlDiscardReason | None

    def __post_init__(self) -> None:
        if not isinstance(self.point_id, str) or not _CONTROL_ID_RE.fullmatch(self.point_id):
            raise InvalidControlPointError("punto_id debe cumplir ^P[0-9]{2}$")
        if not _pixel_ok(self.pixel):
            raise InvalidControlPointError(f"{self.point_id}: col y row deben ser finitos y >= 0")
        x, y = self.target_25830
        if not (is_finite_number(x) and is_finite_number(y)) or not (
            X_RANGE_25830[0] <= x <= X_RANGE_25830[1] and Y_RANGE_25830[0] <= y <= Y_RANGE_25830[1]
        ):
            raise InvalidControlPointError(
                f"{self.point_id}: x_25830, y_25830 fuera del rango de EPSG:25830"
            )
        if not isinstance(self.coordinate_source, str) or not PNOA_SOURCE_RE.fullmatch(
            self.coordinate_source
        ):
            raise InvalidControlPointError(
                f"{self.point_id}: fuente_coordenada debe ser «PNOA <año>» o «PNOA AMS 1956-1957»"
            )
        if self.detail not in CONTROL_DETAILS:
            raise InvalidControlPointError(f"{self.point_id}: detalle no es un valor admitido")
        if self.status not in CONTROL_STATUSES:
            raise InvalidControlPointError(
                f"{self.point_id}: estado debe ser retenido o descartado"
            )
        if self.status == "descartado" and self.discard_reason not in DISCARD_REASONS:
            raise InvalidControlPointError(
                f"{self.point_id}: motivo_descarte obligatorio si el estado es descartado"
            )
        if self.status == "retenido" and self.discard_reason is not None:
            raise InvalidControlPointError(
                f"{self.point_id}: motivo_descarte debe ir vacío si el estado es retenido"
            )


@dataclass(frozen=True)
class MarginReading:
    """Una fila de `margen.csv`. Eje E: el rótulo da la easting de una vertical; eje N, la
    northing de una horizontal. `pixel` es el punto del borde del mapa al que apunta el rótulo
    (su centro proyectado al borde); `value`, la coordenada en el CRS declarado."""

    reading_id: str
    axis: MarginAxis
    pixel: PixelPoint
    value: float

    def __post_init__(self) -> None:
        if not isinstance(self.reading_id, str) or not _READING_ID_RE.fullmatch(self.reading_id):
            raise InvalidMarginReadingError("lectura_id debe cumplir ^M[0-9]{2}$")
        if self.axis not in MARGIN_AXES:
            raise InvalidMarginReadingError(f"{self.reading_id}: eje debe ser E o N")
        if not _pixel_ok(self.pixel):
            raise InvalidMarginReadingError(
                f"{self.reading_id}: col y row deben ser finitos y >= 0"
            )
        low, high = _MARGIN_RANGE[self.axis]
        if not is_finite_number(self.value) or not low <= self.value <= high:
            raise InvalidMarginReadingError(
                f"{self.reading_id}: valor fuera de rango para el eje {self.axis}"
            )


@dataclass(frozen=True)
class PointFit:
    transform: AffineTransform  # píxel continuo -> EPSG:25830
    n_retained: int
    quadrants: int
    spread: float
    rmse_m: float
    max_residual_m: float
    loo_rmse_m: float
    rotation_deg: float
    resolution_m_px: tuple[float, float]
    residuals: tuple[PointResidual, ...]  # uno por retenido, en orden de point_id


@dataclass(frozen=True)
class CheckPointResidual:
    point_id: str
    residual_m: float


@dataclass(frozen=True)
class PointCheck:
    n: int
    rmse_m: float | None  # None sin ajuste o sin puntos
    max_m: float | None
    residuals: tuple[CheckPointResidual, ...]


@dataclass(frozen=True)
class MarginResidual:
    reading_id: str
    axis: MarginAxis
    declared_m: float  # con signo: componente del eje de (ajuste − rótulo)
    alternative_m: float


@dataclass(frozen=True)
class MarginCheck:
    declared_crs: DeclaredCrs
    state: MarginState
    reason: str | None
    tolerance_m: float
    residuals: tuple[MarginResidual, ...]
    outside: tuple[str, ...] = ()  # lecturas fuera de tolerancia con las dos hipótesis


@dataclass(frozen=True)
class PointFitReport:
    spec: PointSheetSpec
    control_points: tuple[SheetControlPoint, ...]
    check_points: tuple[CheckPoint, ...]
    margin_readings: tuple[MarginReading, ...]
    fit: PointFit | None
    fit_issue: str | None
    check: PointCheck
    margin: MarginCheck
    hull_px: tuple[PixelPoint, ...]  # envolvente convexa de los retenidos
    verdict: Verdict
    fingerprint: str
    approval: ApprovalState
    approved_fingerprint: str | None
    image: SheetImageInfo
    datum: DatumOperation  # la del CRS declarado (la que entra en la huella)

    @property
    def retained(self) -> tuple[SheetControlPoint, ...]:
        return retained_points(self.control_points)

    @property
    def discarded(self) -> int:
        return sum(1 for p in self.control_points if p.status == "descartado")

    @property
    def quadrants(self) -> int:
        return quadrants_of(
            [p.pixel for p in self.retained], self.spec.image_width_px, self.spec.image_height_px
        )

    @property
    def spread(self) -> float:
        return spread_ratio([p.pixel for p in self.retained])

    @property
    def accuracy(self) -> AccuracyClass:
        """Siempre `aproximada`: la fija el método por puntos de control (#437)."""
        return ACCURACY_BY_METHOD["puntos_control_pnoa"]


# --- funciones puras ------------------------------------------------------------------------


def retained_points(points: Sequence[SheetControlPoint]) -> tuple[SheetControlPoint, ...]:
    """Los retenidos, en orden de `point_id`."""
    return tuple(sorted((p for p in points if p.status == "retenido"), key=lambda p: p.point_id))


def quadrants_of(pixels: Sequence[PixelPoint], width: int, height: int) -> int:
    """Cuadrantes de la imagen (mitades por `ancho/2` y `alto/2`) con algún píxel."""
    return len({(p.col >= width / 2, p.row >= height / 2) for p in pixels})


def spread_ratio(pixels: Sequence[PixelPoint]) -> float:
    """`sqrt(λmin/λmax)` de la covarianza 2×2 de los píxeles centrados (forma cerrada); 0 si
    `λmax = 0` o hay menos de dos píxeles. Una hoja bien cubierta da ~0,7; una banda, ~0."""
    n = len(pixels)
    if n < 2:
        return 0.0
    mean_col = math.fsum(p.col for p in pixels) / n
    mean_row = math.fsum(p.row for p in pixels) / n
    us = [p.col - mean_col for p in pixels]
    vs = [p.row - mean_row for p in pixels]
    suu = math.fsum(u * u for u in us) / n
    svv = math.fsum(v * v for v in vs) / n
    suv = math.fsum(u * v for u, v in zip(us, vs, strict=True)) / n
    half_trace = (suu + svv) / 2
    root = math.hypot((suu - svv) / 2, suv)
    largest = half_trace + root
    smallest = max(half_trace - root, 0.0)
    if largest <= 0:
        return 0.0
    return math.sqrt(smallest / largest)


def fit_control_points(
    points: Sequence[SheetControlPoint], width: int, height: int
) -> tuple[PointFit | None, str | None]:
    """Afín de los retenidos (en orden de `point_id`) con `fit_affine_pairs`. Sin descarte
    automático: los descarta una persona con motivo cerrado (ADR 0043; lección de #308). Una
    degeneración no lanza: devuelve `(None, "sin ajuste: <motivo>")`."""
    retained = retained_points(points)
    pairs = [
        PixelTarget(point_id=p.point_id, col=p.pixel.col, row=p.pixel.row, target=p.target_25830)
        for p in retained
    ]
    try:
        fit = fit_affine_pairs(pairs, MIN_CONTROL_POINTS)
    except DegenerateAffineError as error:
        return None, f"sin ajuste: {error}"
    t = fit.transform
    pixels = [p.pixel for p in retained]
    return (
        PointFit(
            transform=t,
            n_retained=fit.n,
            quadrants=quadrants_of(pixels, width, height),
            spread=spread_ratio(pixels),
            rmse_m=fit.rmse_m,
            max_residual_m=fit.max_residual_m,
            loo_rmse_m=fit.loo_rmse_m,
            rotation_deg=rotation_deg(t),
            resolution_m_px=(math.hypot(t.b, t.e), math.hypot(t.c, t.f)),
            residuals=fit.residuals,
        ),
        None,
    )


def check_independence(
    points: Sequence[SheetControlPoint], checks: Sequence[CheckPoint], scale: int
) -> None:
    """Un punto de comprobación a menos de 1 mm de papel (5 m a 1:5000) de un punto de control,
    retenido o descartado, no es independiente: `InvalidCheckPointError` con los dos ids."""
    limit = CHECK_INDEPENDENCE_MM_ON_PAPER * scale / 1000
    for check in sorted(checks, key=lambda c: c.point_id):
        for point in sorted(points, key=lambda p: p.point_id):
            distance = math.hypot(
                check.target_25830[0] - point.target_25830[0],
                check.target_25830[1] - point.target_25830[1],
            )
            if distance < limit:
                raise InvalidCheckPointError(
                    f"{check.point_id}: no es independiente de {point.point_id} "
                    "(a menos de 1 mm de papel)"
                )


def check_point_residuals(fit: PointFit | None, checks: Sequence[CheckPoint]) -> PointCheck:
    """Residuo de cada punto de comprobación con la afín, en orden de `point_id`."""
    if fit is None or not checks:
        return PointCheck(n=len(checks), rmse_m=None, max_m=None, residuals=())
    residuals: list[CheckPointResidual] = []
    for point in sorted(checks, key=lambda c: c.point_id):
        x, y = fit.transform.apply(point.pixel.col, point.pixel.row)
        residuals.append(
            CheckPointResidual(
                point.point_id, math.hypot(x - point.target_25830[0], y - point.target_25830[1])
            )
        )
    values = [r.residual_m for r in residuals]
    return PointCheck(
        n=len(checks),
        rmse_m=math.sqrt(math.fsum(v * v for v in values) / len(values)),
        max_m=max(values),
        residuals=tuple(residuals),
    )


def margin_query_points(
    transform: AffineTransform, readings: Sequence[MarginReading]
) -> tuple[tuple[float, float], ...]:
    """Punto del rótulo de cada lectura, en coordenadas de la hipótesis: con `P` el píxel
    llevado a EPSG:25830 por el ajuste, `(valor, P.N)` si el eje es E y `(P.E, valor)` si es N.

    La coordenada que acompaña al valor sale del ajuste (EPSG:25830) y se trata como si fuera
    de la hipótesis: entre ED50 y ETRS89 difiere ~208 m en N y ~109 m en E, y el gradiente de la
    Helmert en esa distancia es de milímetros, así que la componente que se compara no cambia."""
    out: list[tuple[float, float]] = []
    for reading in readings:
        east, north = transform.apply(reading.pixel.col, reading.pixel.row)
        out.append((reading.value, north) if reading.axis == "E" else (east, reading.value))
    return tuple(out)


def _component(axis: MarginAxis, point: tuple[float, float]) -> float:
    return point[0] if axis == "E" else point[1]


def classify_margin(
    transform: AffineTransform | None,
    readings: Sequence[MarginReading],
    query_25830: Mapping[DeclaredCrs, Sequence[tuple[float, float]]],
    declared: DeclaredCrs,
    scale: int,
) -> MarginCheck:
    """Estado de la hipótesis de datum según las lecturas del margen. `query_25830[crs]` son los
    puntos de `margin_query_points` llevados a EPSG:25830 bajo cada hipótesis. Una hipótesis es
    compatible si todas las lecturas quedan a `|r| ≤ T` (T = 10 mm de papel). El margen nunca
    entra en el ajuste: esto solo lo compara."""
    tolerance = MARGIN_TOLERANCE_MM_ON_PAPER * scale / 1000
    alternative = other_crs(declared)

    def no_check(reason: str) -> MarginCheck:
        return MarginCheck(declared, "no_comprobada", reason, tolerance, ())

    if transform is None:
        return no_check("sin ajuste")
    if not readings:
        return no_check("sin lecturas del margen")
    residuals: list[MarginResidual] = []
    for index, reading in enumerate(readings):
        fitted = _component(reading.axis, transform.apply(reading.pixel.col, reading.pixel.row))
        residuals.append(
            MarginResidual(
                reading_id=reading.reading_id,
                axis=reading.axis,
                declared_m=fitted - _component(reading.axis, query_25830[declared][index]),
                alternative_m=fitted - _component(reading.axis, query_25830[alternative][index]),
            )
        )
    ordered = tuple(sorted(residuals, key=lambda r: r.reading_id))
    for axis in MARGIN_AXES:
        if not any(r.axis == axis for r in ordered):
            return MarginCheck(
                declared, "no_comprobada", f"falta una lectura del eje {axis}", tolerance, ordered
            )
    declared_ok = all(abs(r.declared_m) <= tolerance for r in ordered)
    alternative_ok = all(abs(r.alternative_m) <= tolerance for r in ordered)
    if declared_ok and not alternative_ok:
        return MarginCheck(declared, "confirmada", None, tolerance, ordered)
    if alternative_ok and not declared_ok:
        return MarginCheck(declared, "contradicha", None, tolerance, ordered)
    if declared_ok and alternative_ok:
        return MarginCheck(
            declared, "incompatible", "compatible con las dos hipótesis", tolerance, ordered
        )
    outside = tuple(
        r.reading_id
        for r in ordered
        if abs(r.declared_m) > tolerance and abs(r.alternative_m) > tolerance
    ) or tuple(r.reading_id for r in ordered if abs(r.declared_m) > tolerance)
    return MarginCheck(
        declared,
        "incompatible",
        "fuera de tolerancia: " + ", ".join(outside),
        tolerance,
        ordered,
        outside,
    )


def _cross(o: PixelPoint, a: PixelPoint, b: PixelPoint) -> float:
    return (a.col - o.col) * (b.row - o.row) - (a.row - o.row) * (b.col - o.col)


def convex_hull(pixels: Sequence[PixelPoint]) -> tuple[PixelPoint, ...]:
    """Envolvente convexa (cadena monótona de Andrew), sin puntos alineados en los lados,
    empezando por el menor `(col, row)`. Es antihoraria con (col, row) tomados como (x, y); vista
    sobre la imagen, con la fila hacia abajo, gira en sentido horario. Fuera de ella la afín
    extrapola (ADR 0043)."""
    unique = sorted({(p.col, p.row) for p in pixels})
    points = [PixelPoint(col, row) for col, row in unique]
    if len(points) < 3:
        return tuple(points)
    lower: list[PixelPoint] = []
    for p in points:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[PixelPoint] = []
    for p in reversed(points):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return tuple(lower[:-1] + upper[:-1])


def check_point_sheet_acceptable(
    spec: PointSheetSpec,
    points: Sequence[SheetControlPoint],
    fit: PointFit | None,
    fit_issue: str | None,
    check: PointCheck,
    margin: MarginCheck,
) -> Verdict:
    """Acumula todos los motivos del veredicto, con 2 decimales y su umbral, en el orden del
    diseño de #384, con los umbrales del perfil `aproximada` (enmienda #437 del ADR 0074)."""
    profile = accuracy_profile(ACCURACY_BY_METHOD["puntos_control_pnoa"], spec.scale_denominator)
    loo_limit, max_limit = profile.loo_m, profile.max_residual_m
    check_rmse_limit = profile.check_rmse_m if profile.check_rmse_m is not None else loo_limit
    check_max_limit = profile.check_max_m if profile.check_max_m is not None else max_limit
    label = profile.label
    reasons: list[str] = []
    retained = retained_points(points)
    pixels = [p.pixel for p in retained]
    if fit_issue is not None:
        reasons.append(fit_issue)
    if len(retained) < profile.min_retained:
        reasons.append(f"retenidos {len(retained)} < {profile.min_retained}")
    quadrants = quadrants_of(pixels, spec.image_width_px, spec.image_height_px)
    if quadrants < profile.min_quadrants:
        reasons.append(f"cuadrantes ocupados {quadrants} < mínimo {profile.min_quadrants}")
    spread = spread_ratio(pixels)
    if spread < MIN_SPREAD:
        reasons.append(f"puntos casi alineados: reparto {spread:.2f} < mínimo {MIN_SPREAD:.2f}")
    if fit is not None:
        if fit.loo_rmse_m > loo_limit:
            reasons.append(f"rmse_loo {fit.loo_rmse_m:.2f} m > umbral {loo_limit:.2f} m ({label})")
        if fit.max_residual_m > max_limit:
            reasons.append(
                f"residuo_max {fit.max_residual_m:.2f} m > umbral {max_limit:.2f} m ({label})"
            )
    discarded = sum(1 for p in points if p.status == "descartado")
    if points:
        fraction = discarded / len(points)
        if fraction > MAX_DISCARDED_FRACTION:
            reasons.append(
                f"descartados {fraction * 100:.2f} % > umbral {MAX_DISCARDED_FRACTION * 100:.2f} %"
            )
    if fit is not None and is_reflected(fit.transform):
        reasons.append("hoja reflejada: revisa los puntos")
    if check.n < MIN_CHECK_POINTS:
        reasons.append(f"comprobación insuficiente: {check.n} puntos < {MIN_CHECK_POINTS}")
    elif check.rmse_m is not None and check.max_m is not None:
        if check.rmse_m > check_rmse_limit:
            reasons.append(
                f"comprobación rmse {check.rmse_m:.2f} m > umbral {check_rmse_limit:.2f} m "
                f"({label})"
            )
        if check.max_m > check_max_limit:
            reasons.append(
                f"comprobación máximo {check.max_m:.2f} m > umbral {check_max_limit:.2f} m "
                f"({label})"
            )
    if margin.state == "contradicha":
        reasons.append(
            f"el margen contradice {margin.declared_crs}: compatible con "
            f"{other_crs(margin.declared_crs)}"
        )
    elif margin.state == "incompatible":
        if margin.outside:
            reasons.append(
                "las lecturas del margen no casan con el ajuste con ninguna hipótesis "
                f"(tolerancia {margin.tolerance_m:.2f} m): {', '.join(margin.outside)}"
            )
        else:
            reasons.append(
                "las lecturas del margen no distinguen las hipótesis "
                f"(tolerancia {margin.tolerance_m:.2f} m): compatible con las dos"
            )
    return Verdict(ok=not reasons, reasons=tuple(reasons))


def point_sheet_json(spec: PointSheetSpec) -> dict[str, object]:
    """Los campos de `hoja.json` que entran en la huella (todos salvo `encajado_por/en`)."""
    return {
        "crs_declarado": spec.declared_crs,
        "escala": spec.scale_denominator,
        "fecha_acceso": spec.accessed_at.isoformat(),
        "hoja": spec.sheet_label,
        "imagen_alto_px": spec.image_height_px,
        "imagen_ancho_px": spec.image_width_px,
        "imagen_sha256": spec.image_sha256,
        "municipio_ine": spec.municipality_code,
        "pdf": spec.pdf,
        "pdf_sha256": spec.pdf_sha256,
        "poligono": spec.polygon,
        "procedencia": spec.provenance_file,
        "producto": spec.product,
        "unit_id": spec.unit_id,
    }


def point_sheet_fingerprint(
    spec: PointSheetSpec,
    points: Sequence[SheetControlPoint],
    checks: Sequence[CheckPoint],
    readings: Sequence[MarginReading],
    datum: DatumOperation,
) -> str:
    """sha256 del JSON canónico de lo que se vio. A diferencia de #308, la comprobación y el
    margen entran en la huella: aquí sostienen el veredicto. La imagen entra por sus sha256, el
    cálculo por `POINT_FIT_METHOD` y, desde #437, la clase de exactitud y su perfil de umbrales
    (`huella_encaje_hoja_puntos@2`): cambiar una cifra del perfil caduca las aprobaciones."""
    accuracy = ACCURACY_BY_METHOD["puntos_control_pnoa"]
    profile = accuracy_profile(accuracy, spec.scale_denominator)
    document = {
        "comprobacion": [
            {
                "col": c.pixel.col,
                "fuente": c.coordinate_source,
                "punto_id": c.point_id,
                "row": c.pixel.row,
                "x": c.target_25830[0],
                "y": c.target_25830[1],
            }
            for c in sorted(checks, key=lambda c: c.point_id)
        ],
        "datum": datum.name,
        "exactitud": {"clase": accuracy, "perfil": profile.profile_id},
        "formato": POINT_FINGERPRINT_FORMAT,
        "hoja": point_sheet_json(spec),
        "margen": [
            {
                "col": r.pixel.col,
                "eje": r.axis,
                "lectura_id": r.reading_id,
                "row": r.pixel.row,
                "valor": r.value,
            }
            for r in sorted(readings, key=lambda r: r.reading_id)
        ],
        "metodo": POINT_FIT_METHOD,
        "puntos": [
            {
                "col": p.pixel.col,
                "detalle": p.detail,
                "estado": p.status,
                "fuente": p.coordinate_source,
                "motivo": p.discard_reason,
                "punto_id": p.point_id,
                "row": p.pixel.row,
                "x": p.target_25830[0],
                "y": p.target_25830[1],
            }
            for p in sorted(points, key=lambda p: p.point_id)
        ],
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
