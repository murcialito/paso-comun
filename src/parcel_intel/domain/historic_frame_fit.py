"""Encaje de un fotograma histórico por puntos de control sobre PNOA (historia #627, hija B de
#621; ADR de #621 §4).

El recorte que prepara #626 viene del WMS de la Fototeca con la georreferencia del CNIG, que su
metadato declara aproximada (fotocentro interpolado, sin ortorrectificar). Una persona mide
pares (píxel del recorte, coordenada EPSG:25830 leída sobre PNOA) y aquí se ajusta una sola afín
píxel → EPSG:25830, sin descarte automático. Se reutilizan el ajuste, los residuos, la
envolvente y la comprobación independiente de las hojas de renovación (ADR 0079); cambian el
perfil de umbrales (`fotograma_aproximada@1`, mucho más laxo: relieve sin ortorrectificar) y la
huella. Los umbrales son valores iniciales, NO validados (`FRAME_UMBRALES_VALIDADOS`).

Convención de píxeles: la de `renovation_sheet` (origen arriba a la izquierda, la fila crece
hacia abajo). Ningún mensaje repite el valor rechazado.
"""

import hashlib
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.georeferencing import AffineTransform, Verdict
from parcel_intel.domain.historic_frame import (
    FRAME_CODE_RE,
    FRAME_FLIGHT_ORDER,
    FrameFlightId,
)
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import (
    ACCURACY_BY_METHOD,
    NOTE_MAX_CHARS,
    ApprovalState,
    CheckPoint,
    InvalidApprovalError,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    PixelPoint,
    is_reflected,
)
from parcel_intel.domain.renovation_sheet_points import (
    PointCheck,
    PointFit,
    SheetControlPoint,
    check_point_residuals,
    convex_hull,
    fit_control_points,
    quadrants_of,
    retained_points,
    spread_ratio,
)

FRAME_FIT_METHOD = "encaje_fotograma_puntos@1"  # entra en la huella: cambiar el cálculo caduca
FRAME_FIT_PROFILE = "fotograma_aproximada@1"  # entra en la huella; cambiar una cifra = @2
FRAME_FINGERPRINT_FORMAT = "huella_encaje_fotograma@1"
FRAME_FIT_FORMAT = "encaje_fotograma@1"  # formato del `encaje.json` de salida
FRAME_SPEC_FORMAT = "fotograma_puntos@1"  # `fotograma.json` curado
FRAME_APPROVAL_FORMAT = "aprobacion_encaje_fotograma@1"  # `aprobacion.json` curado

# Umbrales del perfil (ADR de #621 §4): valores iniciales, sin calibrar sobre fotogramas reales.
FRAME_MIN_RETAINED = 8
FRAME_MIN_QUADRANTS = 3
FRAME_MIN_SPREAD = 0.20
FRAME_MAX_DISCARDED_FRACTION = 0.25
FRAME_LOO_M = 10.0
FRAME_MAX_RESIDUAL_M = 15.0
FRAME_CHECK_RMSE_M = 10.0
FRAME_CHECK_MAX_M = 15.0
FRAME_MIN_CHECKS = 3
FRAME_CHECK_INDEPENDENCE_M = 5.0
FRAME_UMBRALES_VALIDADOS = False

MAX_FIT_BYTES = 200_000
MAX_EVIDENCE_BYTES = 2_000_000
EVIDENCE_MAX_SIDE_PX = 1600
EVIDENCE_QUALITY = 85
EVIDENCE_LINE_PX = 3

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_INE_RE = re.compile(r"[0-9]{5}")
_CANDIDATE_ID_RE = re.compile(r"[0-9a-f]{16}")


class InvalidFrameFitSpecError(ValueError):
    """`fotograma.json` no cumple sus invariantes. Nunca repite el valor."""


@dataclass(frozen=True)
class FrameFitSpec:
    """`fotograma.json` (formato `fotograma_puntos@1`): qué recorte se encajó y quién."""

    municipality_code: str
    candidate_id: str
    flight_id: FrameFlightId
    frame_code: str
    image_sha256: str
    fitted_by: str
    fitted_at: datetime

    def __post_init__(self) -> None:
        if not _INE_RE.fullmatch(self.municipality_code):
            raise InvalidFrameFitSpecError("municipio_ine debe tener 5 dígitos")
        if not _CANDIDATE_ID_RE.fullmatch(self.candidate_id):
            raise InvalidFrameFitSpecError("candidato debe ser 16 hexadecimales en minúscula")
        if self.flight_id not in FRAME_FLIGHT_ORDER:
            raise InvalidFrameFitSpecError("vuelo no es un valor admitido")
        if not FRAME_CODE_RE.fullmatch(self.frame_code):
            raise InvalidFrameFitSpecError("fotograma no tiene la forma de un código de fotograma")
        if not _SHA256_RE.fullmatch(self.image_sha256):
            raise InvalidFrameFitSpecError("imagen_sha256 debe ser 64 hexadecimales en minúscula")
        if not is_github_user(self.fitted_by):
            raise InvalidFrameFitSpecError("encajado_por debe ser un usuario de GitHub")
        if not isinstance(self.fitted_at, datetime) or self.fitted_at.tzinfo is None:
            raise InvalidFrameFitSpecError("encajado_en debe ser un instante ISO 8601 con zona")

    @property
    def unit_key(self) -> str:
        return f"{self.candidate_id}-{self.flight_id}"


@dataclass(frozen=True)
class FrameApproval:
    """`aprobacion.json` (formato `aprobacion_encaje_fotograma@1`)."""

    status: Literal["aprobado", "rechazado"]
    fingerprint_sha256: str
    reviewed_by: str
    reviewed_at: datetime
    note: str | None = field(default=None, repr=False)  # nunca sale en ninguna salida

    def __post_init__(self) -> None:
        if self.status not in ("aprobado", "rechazado"):
            raise InvalidApprovalError("estado debe ser aprobado o rechazado")
        if not _SHA256_RE.fullmatch(self.fingerprint_sha256):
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
class FrameUnitInput:
    """Entrada humana de una unidad (candidato × vuelo) de `curated/fotogramas/`."""

    spec: FrameFitSpec
    control_points: tuple[SheetControlPoint, ...]
    check_points: tuple[CheckPoint, ...]
    approval: FrameApproval | None


@dataclass(frozen=True)
class FrameUnitRead:
    """Lo leído de un directorio `<candidate_id>/<vuelo>/` de `curated/fotogramas/<ine>/`: la
    unidad o el motivo (campo y fichero, sin valores) por el que no es válida."""

    candidate_dir: str
    flight_dir: str
    unit: FrameUnitInput | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if (self.unit is None) == (self.error is None):
            raise ValueError("una lectura lleva la unidad o el error, no ambos ni ninguno")


@dataclass(frozen=True)
class FrameFitReport:
    spec: FrameFitSpec
    window: OrthophotoWindow
    candidate_sha256: str
    control_points: tuple[SheetControlPoint, ...]
    check_points: tuple[CheckPoint, ...]
    fit: PointFit | None
    fit_issue: str | None
    check: PointCheck
    verdict: Verdict
    fingerprint: str
    approval: ApprovalState
    stretch_outside_hull: bool

    @property
    def margin_m(self) -> int | None:
        """Banda de la evidencia y del aviso del dossier: `ceil(LOO)` con mínimo de 1 m."""
        return None if self.fit is None else frame_margin_m(self.fit)


# --- funciones puras ------------------------------------------------------------------------


def frame_margin_m(fit: PointFit) -> int:
    return max(1, math.ceil(fit.loo_rmse_m))


def check_frame_independence(
    points: Sequence[SheetControlPoint], checks: Sequence[CheckPoint]
) -> None:
    """Un punto de comprobación a menos de 5 m de un punto de control, retenido o descartado,
    no es independiente: `InvalidCheckPointError` con los dos ids."""
    for check in sorted(checks, key=lambda c: c.point_id):
        for point in sorted(points, key=lambda p: p.point_id):
            distance = math.hypot(
                check.target_25830[0] - point.target_25830[0],
                check.target_25830[1] - point.target_25830[1],
            )
            if distance < FRAME_CHECK_INDEPENDENCE_M:
                raise InvalidCheckPointError(
                    f"{check.point_id}: no es independiente de {point.point_id} "
                    f"(a menos de {FRAME_CHECK_INDEPENDENCE_M:g} m)"
                )


def frame_verdict(
    points: Sequence[SheetControlPoint],
    checks: Sequence[CheckPoint],
    fit: PointFit | None,
    fit_issue: str | None,
    check: PointCheck,
    width_px: int,
    height_px: int,
) -> Verdict:
    """Acumula todos los motivos, con 2 decimales y su umbral, con el perfil
    `fotograma_aproximada@1`. Sin motivos, el encaje es aceptable."""
    label = "encaje aproximado de fotograma"
    reasons: list[str] = []
    retained = retained_points(points)
    pixels = [p.pixel for p in retained]
    if fit_issue is not None:
        reasons.append(fit_issue)
    if len(retained) < FRAME_MIN_RETAINED:
        reasons.append(f"retenidos {len(retained)} < {FRAME_MIN_RETAINED}")
    quadrants = quadrants_of(pixels, width_px, height_px)
    if quadrants < FRAME_MIN_QUADRANTS:
        reasons.append(f"cuadrantes ocupados {quadrants} < mínimo {FRAME_MIN_QUADRANTS}")
    spread = spread_ratio(pixels)
    if spread < FRAME_MIN_SPREAD:
        reasons.append(
            f"puntos casi alineados: reparto {spread:.2f} < mínimo {FRAME_MIN_SPREAD:.2f}"
        )
    if fit is not None:
        if fit.loo_rmse_m > FRAME_LOO_M:
            reasons.append(
                f"rmse_loo {fit.loo_rmse_m:.2f} m > umbral {FRAME_LOO_M:.2f} m ({label})"
            )
        if fit.max_residual_m > FRAME_MAX_RESIDUAL_M:
            reasons.append(
                f"residuo_max {fit.max_residual_m:.2f} m > umbral "
                f"{FRAME_MAX_RESIDUAL_M:.2f} m ({label})"
            )
    discarded = sum(1 for p in points if p.status == "descartado")
    if points:
        fraction = discarded / len(points)
        if fraction > FRAME_MAX_DISCARDED_FRACTION:
            reasons.append(
                f"descartados {fraction * 100:.2f} % > umbral "
                f"{FRAME_MAX_DISCARDED_FRACTION * 100:.2f} %"
            )
    if fit is not None and is_reflected(fit.transform):
        reasons.append("fotograma reflejado: revisa los puntos")
    if check.n < FRAME_MIN_CHECKS:
        reasons.append(f"comprobación insuficiente: {check.n} puntos < {FRAME_MIN_CHECKS}")
    elif check.rmse_m is not None and check.max_m is not None:
        if check.rmse_m > FRAME_CHECK_RMSE_M:
            reasons.append(
                f"comprobación rmse {check.rmse_m:.2f} m > umbral "
                f"{FRAME_CHECK_RMSE_M:.2f} m ({label})"
            )
        if check.max_m > FRAME_CHECK_MAX_M:
            reasons.append(
                f"comprobación máximo {check.max_m:.2f} m > umbral "
                f"{FRAME_CHECK_MAX_M:.2f} m ({label})"
            )
    return Verdict(ok=not reasons, reasons=tuple(reasons))


def frame_fingerprint(
    spec: FrameFitSpec,
    window: OrthophotoWindow,
    candidate_sha256: str,
    points: Sequence[SheetControlPoint],
    checks: Sequence[CheckPoint],
) -> str:
    """sha256 del JSON canónico de lo que se vio: formato, método, perfil, municipio, candidato
    y su huella, vuelo, fotograma, imagen, ventana, puntos y comprobación. Cambiar uno cualquiera
    (o una cifra del perfil: `@2`) caduca las aprobaciones. No lleva quién ni cuándo."""
    document = {
        "candidato": spec.candidate_id,
        "candidato_sha256": candidate_sha256,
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
        "formato": FRAME_FINGERPRINT_FORMAT,
        "fotograma": spec.frame_code,
        "imagen_sha256": spec.image_sha256,
        "metodo": FRAME_FIT_METHOD,
        "municipio": spec.municipality_code,
        "perfil": FRAME_FIT_PROFILE,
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
        "ventana": [
            window.min_x,
            window.min_y,
            window.max_x,
            window.max_y,
            window.width_px,
            window.height_px,
        ],
        "vuelo": spec.flight_id,
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def frame_approval_state(approval: FrameApproval | None, fingerprint: str) -> ApprovalState:
    if approval is None:
        return "pendiente"
    if approval.fingerprint_sha256 != fingerprint:
        return "caducada"
    return "aprobada" if approval.status == "aprobado" else "rechazada"


def stretch_to_frame_pixels(
    transform: AffineTransform, stretch: MultiLineGeometry
) -> tuple[tuple[tuple[float, float], ...], ...]:
    """Cada línea del tramo (EPSG:25830) llevada a píxeles del recorte con la inversa 2×2 de la
    afín píxel → EPSG:25830. Una afín degenerada (determinante 0) es un error."""
    det = transform.b * transform.f - transform.c * transform.e
    if det == 0 or not math.isfinite(det):
        raise InvalidSheetSpecError("la afín del encaje no es invertible")
    lines: list[tuple[tuple[float, float], ...]] = []
    for line in stretch.lines:
        if len(line) < 2:
            continue
        converted: list[tuple[float, float]] = []
        for x, y in line:
            dx, dy = x - transform.a, y - transform.d
            col = (transform.f * dx - transform.c * dy) / det
            row = (-transform.e * dx + transform.b * dy) / det
            converted.append((col, row))
        lines.append(tuple(converted))
    return tuple(lines)


def _outside_hull(hull: Sequence[PixelPoint], pixels: Sequence[tuple[float, float]]) -> bool:
    """`True` si algún píxel cae fuera de la envolvente (con menos de 3 vértices, siempre)."""
    if len(hull) < 3:
        return True
    for col, row in pixels:
        for index, a in enumerate(hull):
            b = hull[(index + 1) % len(hull)]
            cross = (b.col - a.col) * (row - a.row) - (b.row - a.row) * (col - a.col)
            if cross < 0:  # la envolvente es antihoraria con (col, row) como (x, y)
                return True
    return False


def build_frame_fit_report(
    spec: FrameFitSpec,
    window: OrthophotoWindow,
    candidate_sha256: str,
    stretch: MultiLineGeometry,
    points: Sequence[SheetControlPoint],
    checks: Sequence[CheckPoint],
    approval: FrameApproval | None,
) -> FrameFitReport:
    """Independencia, ajuste, comprobación, veredicto, huella, aprobación y si el tramo queda
    fuera de la envolvente de los puntos retenidos (la afín extrapola, ADR 0043). Los puntos y
    lecturas deben estar ya dentro de la imagen (lo comprueba el caso de uso)."""
    check_frame_independence(points, checks)
    fit, fit_issue = fit_control_points(points, window.width_px, window.height_px)
    check = check_point_residuals(fit, checks)
    verdict = frame_verdict(
        points, checks, fit, fit_issue, check, window.width_px, window.height_px
    )
    fingerprint = frame_fingerprint(spec, window, candidate_sha256, points, checks)
    outside = True
    if fit is not None:
        hull = convex_hull([p.pixel for p in retained_points(points)])
        outside = _outside_hull(
            hull, [p for line in stretch_to_frame_pixels(fit.transform, stretch) for p in line]
        )
    return FrameFitReport(
        spec=spec,
        window=window,
        candidate_sha256=candidate_sha256,
        control_points=tuple(points),
        check_points=tuple(checks),
        fit=fit,
        fit_issue=fit_issue,
        check=check,
        verdict=verdict,
        fingerprint=fingerprint,
        approval=frame_approval_state(approval, fingerprint),
        stretch_outside_hull=outside,
    )


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def frame_fit_document(
    report: FrameFitReport, evidence_file: str | None, evidence_sha256: str | None
) -> dict[str, object]:
    """Contenido del `encaje.json` (`encaje_fotograma@1`): sin coordenadas de los puntos, sin
    notas, sin referencias catastrales ni titularidad. `evidence_file` es `None` si el
    veredicto no es aceptable (no hay evidencia)."""
    fit = report.fit
    check = report.check
    transform = None
    exactitud: dict[str, object] = {
        "clase": ACCURACY_BY_METHOD["puntos_control_pnoa"],
        "perfil": FRAME_FIT_PROFILE,
        "umbrales_validados": FRAME_UMBRALES_VALIDADOS,
        "umbrales": {
            "retenidos_min": FRAME_MIN_RETAINED,
            "cuadrantes_min": FRAME_MIN_QUADRANTS,
            "reparto_min": FRAME_MIN_SPREAD,
            "descartados_max_fraccion": FRAME_MAX_DISCARDED_FRACTION,
            "rmse_loo_max_m": FRAME_LOO_M,
            "residuo_max_m": FRAME_MAX_RESIDUAL_M,
            "comprobacion_rmse_max_m": FRAME_CHECK_RMSE_M,
            "comprobacion_max_m": FRAME_CHECK_MAX_M,
            "comprobacion_min_puntos": FRAME_MIN_CHECKS,
            "independencia_min_m": FRAME_CHECK_INDEPENDENCE_M,
        },
    }
    if fit is not None:
        t = fit.transform
        transform = {"a": t.a, "b": t.b, "c": t.c, "d": t.d, "e": t.e, "f": t.f}
        exactitud.update(
            {
                "rmse_m": _r(fit.rmse_m),
                "rmse_loo_m": _r(fit.loo_rmse_m),
                "residuo_max_m": _r(fit.max_residual_m),
                "margen_m": frame_margin_m(fit),
                "retenidos": fit.n_retained,
                "cuadrantes": fit.quadrants,
                "reparto": _r(fit.spread),
                "residuos": [
                    {"punto_id": r.point_id, "residuo_m": _r(r.residual_m)} for r in fit.residuals
                ],
            }
        )
    approval: dict[str, object] = {"estado": report.approval}
    return {
        "formato": FRAME_FIT_FORMAT,
        "metodo": FRAME_FIT_METHOD,
        "municipio": report.spec.municipality_code,
        "candidato": report.spec.candidate_id,
        "candidato_sha256": report.candidate_sha256,
        "vuelo": report.spec.flight_id,
        "fotograma": report.spec.frame_code,
        "imagen_sha256": report.spec.image_sha256,
        "ventana": {
            "bbox": [
                report.window.min_x,
                report.window.min_y,
                report.window.max_x,
                report.window.max_y,
            ],
            "srid": report.window.srid,
            "ancho_px": report.window.width_px,
            "alto_px": report.window.height_px,
        },
        "huella": {"formato": FRAME_FINGERPRINT_FORMAT, "sha256": report.fingerprint},
        "uso": "interno: fotograma sin ortorrectificar, encaje aproximado; nunca se publica",
        "afin": transform,
        "exactitud": exactitud,
        "comprobacion": {
            "n": check.n,
            "rmse_m": _r(check.rmse_m),
            "max_m": _r(check.max_m),
            "residuos": [
                {"punto_id": r.point_id, "residuo_m": _r(r.residual_m)} for r in check.residuals
            ],
        },
        "puntos": {
            "total": len(report.control_points),
            "retenidos": len(retained_points(report.control_points)),
            "descartados": sum(1 for p in report.control_points if p.status == "descartado"),
        },
        "tramo_fuera_de_envolvente": report.stretch_outside_hull,
        "veredicto": {"ok": report.verdict.ok, "motivos": list(report.verdict.reasons)},
        "aprobacion": approval,
        "evidencia": None
        if evidence_file is None
        else {"archivo": evidence_file, "sha256": evidence_sha256},
    }


def evidence_file_name(unit_key: str) -> str:
    return f"{unit_key}.evidencia.jpg"
