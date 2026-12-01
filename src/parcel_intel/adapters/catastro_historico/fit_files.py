"""Informe interno del encaje de una hoja de renovación (historias #308, #384 y #437; ADR 0074 y
0079).

`<root>/<ine>/<unit_id>.encaje.json`, formato `encaje_hoja_renovacion@2` (cuadrícula) o
`encaje_hoja_puntos@2` (puntos de control sobre PNOA, con las claves comunes), los dos con el
bloque obligatorio `exactitud` (clase, perfil y RMSE LOO; historia #437). Uso interno: nunca va
a `site/` ni a `curated/`. Sin imagen, sin recortes y sin texto libre de la entrada (la `nota`
de la aprobación no sale). Escritura atómica; más de 200 000 bytes no escribe nada.

`FittedSheetFiles` lee lo que escribe `SheetFitFiles` para #306 y rechaza los formatos `@1`.
"""

import json
import math
import os
import re
from pathlib import Path

from parcel_intel.adapters.catastro_historico.curated import UNIT_ID_RE
from parcel_intel.domain.georeferencing import AffineTransform, thresholds_m
from parcel_intel.domain.renovation_sheet import (
    ACCURACY_BY_METHOD,
    ACCURACY_CLASSES,
    APPROXIMATE_PROFILE_ID,
    PRECISE_PROFILE_ID,
    PRODUCT_PERIOD,
    SOURCE_LICENSE,
    SOURCE_NAME,
    SOURCE_URL,
    AccuracyClass,
    ApprovalState,
    FitMethod,
    FittedApproval,
    FittedSheet,
    GridCross,
    InvalidFittedSheetError,
    PixelPoint,
    RenovationProduct,
    SheetFit,
    SheetFitReport,
    accuracy_profile,
    other_crs,
)
from parcel_intel.domain.renovation_sheet_points import MIN_SPREAD, PointFitReport
from parcel_intel.ports.errors import (
    FittedSheetFormatError,
    FittedSheetNotFoundError,
    SheetFitSinkError,
)

FIT_FORMAT = "encaje_hoja_renovacion@2"
POINT_FIT_FORMAT = "encaje_hoja_puntos@2"
LEGACY_FORMATS = ("encaje_hoja_renovacion@1", "encaje_hoja_puntos@1")
COORDINATES_REFERENCE = "PNOA, CC BY 4.0 (scne.es)"
MAX_BYTES = 200_000

_APPROVAL_OUT: dict[ApprovalState, str] = {
    "aprobada": "aprobado",
    "pendiente": "pendiente",
    "rechazada": "rechazado",
    "caducada": "caducado",  # no se escribe nunca: el caso de uso no llama al sink
}


def _transform(t: AffineTransform | None) -> dict[str, float] | None:
    if t is None:
        return None
    return {"a": t.a, "b": t.b, "c": t.c, "d": t.d, "e": t.e, "f": t.f}


def _metrics(fit: SheetFit | None) -> dict[str, object] | None:
    if fit is None:
        return None
    return {
        "cuadrantes": fit.quadrants,
        "giro_grados": round(fit.rotation_deg, 4),
        "n": fit.n_retained,
        "operacion_datum": {"nombre": fit.datum.name, "precision_m": fit.datum.accuracy_m},
        "resolucion_m_px": [round(fit.resolution_m_px[0], 6), round(fit.resolution_m_px[1], 6)],
        "residuo_max_m": round(fit.max_residual_m, 4),
        "rmse_loo_m": round(fit.loo_rmse_m, 4),
        "rmse_m": round(fit.rmse_m, 4),
    }


def _cross(cross: GridCross) -> dict[str, object]:
    position = cross.measurement.position if cross.measurement is not None else None
    return {
        "col": round(position.col, 2) if position is not None else None,
        "estado": cross.status,
        "i": cross.node.i,
        "id": cross.label,
        "j": cross.node.j,
        "motivo": cross.discard_reason,
        "origen": cross.source,
        "residuo_loo_m": None if cross.loo_residual_m is None else round(cross.loo_residual_m, 4),
        "residuo_m": None if cross.residual_m is None else round(cross.residual_m, 4),
        "row": round(position.row, 2) if position is not None else None,
        "x": cross.node.declared[0],
        "y": cross.node.declared[1],
    }


def _accuracy_block(
    accuracy: AccuracyClass, scale: int, loo_rmse_m: float | None
) -> dict[str, object]:
    """`exactitud` (#437): clase, perfil de umbrales y RMSE LOO medido (el halo de #306)."""
    return {
        "clase": accuracy,
        "perfil": accuracy_profile(accuracy, scale).profile_id,
        "rmse_loo_m": None if loo_rmse_m is None else round(loo_rmse_m, 4),
    }


def fit_document(report: SheetFitReport) -> dict[str, object]:
    spec = report.spec
    loo_limit, max_limit = thresholds_m(spec.scale_denominator)
    cross_set = report.cross_set
    return {
        "aprobacion": _APPROVAL_OUT[report.approval],
        "comprobacion": [
            {
                "crs": r.crs,
                "declarado": r.declared,
                "max_m": None if r.max_m is None else round(r.max_m, 4),
                "n": r.n,
                "rmse_m": None if r.rmse_m is None else round(r.rmse_m, 4),
            }
            for r in report.checks
        ],
        "crs_alternativo": other_crs(spec.declared_crs),
        "crs_declarado": spec.declared_crs,
        "cruces": [_cross(c) for c in cross_set.crosses],
        "exactitud": _accuracy_block(
            report.accuracy,
            spec.scale_denominator,
            None if report.fit is None else report.fit.loo_rmse_m,
        ),
        "formato": FIT_FORMAT,
        "hipotesis_menor_residuo": report.preferred,
        "hoja": spec.sheet_label,
        "huella": report.fingerprint,
        "huella_aprobada": report.approved_fingerprint,
        "metricas": {
            "alternativa": _metrics(report.alternative_fit),
            "cuadrantes": report.quadrants,
            "declarada": _metrics(report.fit),
            "descartados": cross_set.count("descartado"),
            "encontrados": report.found,
            "no_encontrados": cross_set.count("no_encontrado"),
            "previstos": report.predicted,
            "retenidos": len(cross_set.retained),
            "umbral_loo_m": loo_limit,
            "umbral_residuo_m": max_limit,
        },
        "municipio_ine": spec.municipality_code,
        "periodo": list(PRODUCT_PERIOD[spec.product]),
        "poligono": spec.polygon,
        "procedencia": {
            "fecha_acceso": spec.accessed_at.isoformat(),
            "fuente": SOURCE_NAME,
            "licencia": SOURCE_LICENSE,
            "publicable": False,
            "url": SOURCE_URL,
        },
        "producto": spec.product,
        "transformacion": _transform(report.fit.transform if report.fit else None),
        "transformacion_alternativa": _transform(
            report.alternative_fit.transform if report.alternative_fit else None
        ),
        "unit_id": spec.unit_id,
        "veredicto": {"aceptable": report.verdict.ok, "motivos": list(report.verdict.reasons)},
    }


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def point_fit_document(report: PointFitReport) -> dict[str, object]:
    """`encaje_hoja_puntos@2` (#384 y #437, ADR 0079 y 0074). Las claves comunes con
    `encaje_hoja_renovacion@2` tienen el mismo significado (CA14 de #384). Los umbrales son los
    del perfil `aproximada`."""
    spec = report.spec
    fit = report.fit
    profile = accuracy_profile(report.accuracy, spec.scale_denominator)
    loo_limit, max_limit = profile.loo_m, profile.max_residual_m
    check_rmse_limit = profile.check_rmse_m if profile.check_rmse_m is not None else loo_limit
    check_max_limit = profile.check_max_m if profile.check_max_m is not None else max_limit
    residuals = {r.point_id: r for r in fit.residuals} if fit is not None else {}
    points: list[dict[str, object]] = []
    for point in report.control_points:
        residual = residuals.get(point.point_id)
        points.append(
            {
                "col": point.pixel.col,
                "detalle": point.detail,
                "estado": point.status,
                "fuente": point.coordinate_source,
                "id": point.point_id,
                "motivo": point.discard_reason,
                "residuo_loo_m": None if residual is None else _round(residual.loo_residual_m),
                "residuo_m": None if residual is None else _round(residual.residual_m),
                "row": point.pixel.row,
                "x": point.target_25830[0],
                "y": point.target_25830[1],
            }
        )
    sources = sorted(
        {p.coordinate_source for p in report.control_points}
        | {c.coordinate_source for c in report.check_points}
    )
    margin = report.margin
    readings = {r.reading_id: r for r in report.margin_readings}
    return {
        "aprobacion": _APPROVAL_OUT[report.approval],
        "comprobacion": {
            "max_m": _round(report.check.max_m),
            "n": report.check.n,
            "puntos": [
                {"id": r.point_id, "residuo_m": round(r.residual_m, 4)}
                for r in report.check.residuals
            ],
            "rmse_m": _round(report.check.rmse_m),
            "umbral_max_m": check_max_limit,
            "umbral_rmse_m": check_rmse_limit,
        },
        "crs_declarado": spec.declared_crs,
        "envolvente_px": [[p.col, p.row] for p in report.hull_px],
        "exactitud": _accuracy_block(
            report.accuracy, spec.scale_denominator, None if fit is None else fit.loo_rmse_m
        ),
        "formato": POINT_FIT_FORMAT,
        "hoja": spec.sheet_label,
        "huella": report.fingerprint,
        "huella_aprobada": report.approved_fingerprint,
        "margen": {
            "crs_alternativo": other_crs(margin.declared_crs),
            "crs_declarado": margin.declared_crs,
            "estado": margin.state,
            "lecturas": [
                {
                    "col": readings[r.reading_id].pixel.col,
                    "eje": r.axis,
                    "id": r.reading_id,
                    "residuo_alternativo_m": round(r.alternative_m, 4),
                    "residuo_declarado_m": round(r.declared_m, 4),
                    "row": readings[r.reading_id].pixel.row,
                    "valor": readings[r.reading_id].value,
                }
                for r in margin.residuals
            ],
            "motivo": margin.reason,
            "operacion_datum": {
                "nombre": report.datum.name,
                "precision_m": report.datum.accuracy_m,
            },
            "tolerancia_m": margin.tolerance_m,
        },
        "metodo": "puntos_control_pnoa",
        "metricas": {
            "cuadrantes": report.quadrants,
            "descartados": report.discarded,
            "giro_grados": None if fit is None else round(fit.rotation_deg, 4),
            "n": len(report.control_points),
            "reparto": round(report.spread, 4),
            "residuo_max_m": None if fit is None else round(fit.max_residual_m, 4),
            "resolucion_m_px": None
            if fit is None
            else [round(fit.resolution_m_px[0], 6), round(fit.resolution_m_px[1], 6)],
            "retenidos": len(report.retained),
            "rmse_loo_m": None if fit is None else round(fit.loo_rmse_m, 4),
            "rmse_m": None if fit is None else round(fit.rmse_m, 4),
            "umbral_loo_m": loo_limit,
            "umbral_reparto": MIN_SPREAD,
            "umbral_residuo_m": max_limit,
            "umbral_retenidos": profile.min_retained,
        },
        "municipio_ine": spec.municipality_code,
        "periodo": list(PRODUCT_PERIOD[spec.product]),
        "poligono": spec.polygon,
        "procedencia": {
            "fecha_acceso": spec.accessed_at.isoformat(),
            "fuente": SOURCE_NAME,
            "fuentes_coordenadas": sources,
            "licencia": SOURCE_LICENSE,
            "publicable": False,
            "referencia_coordenadas": COORDINATES_REFERENCE,
            "url": SOURCE_URL,
        },
        "producto": spec.product,
        "puntos_control": points,
        "transformacion": _transform(fit.transform if fit is not None else None),
        "unit_id": spec.unit_id,
        "veredicto": {"aceptable": report.verdict.ok, "motivos": list(report.verdict.reasons)},
    }


class SheetFitFiles:
    """`RenovationFitSinkPort` sobre `root` (= `data/derived/catastro_historico/`)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write(self, report: SheetFitReport) -> str:
        spec = report.spec
        return self._write(spec.unit_id, spec.municipality_code, fit_document(report))

    def write_points(self, report: PointFitReport) -> str:
        """`encaje_hoja_puntos@2` (#384 y #437), en la misma ruta y con las mismas reglas."""
        spec = report.spec
        return self._write(spec.unit_id, spec.municipality_code, point_fit_document(report))

    def _write(self, unit_id: str, municipality_code: str, document: dict[str, object]) -> str:
        if not UNIT_ID_RE.fullmatch(unit_id) or not municipality_code.isdigit():
            raise SheetFitSinkError("ruta fuera de la raíz")
        directory = self._root / municipality_code
        target = directory / f"{unit_id}.encaje.json"
        root = self._root.resolve()
        if not target.resolve().is_relative_to(root):
            raise SheetFitSinkError("ruta fuera de la raíz")
        text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
        data = (text + "\n").encode("utf-8")
        if len(data) > MAX_BYTES:
            raise SheetFitSinkError(f"el fichero pasaría de {MAX_BYTES} bytes")
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f".{unit_id}.encaje.json.tmp"
        temporary.write_bytes(data)
        os.replace(temporary, target)
        return str(target)


# --- Lectura para #306 (historia #437) ------------------------------------------------------

_INE_RE = re.compile(r"[0-9]{5}")
_SUFFIX = ".encaje.json"
_PROFILE_BY_CLASS: dict[AccuracyClass, str] = {
    "precisa": PRECISE_PROFILE_ID,
    "aproximada": APPROXIMATE_PROFILE_ID,
}
_METHOD_BY_FORMAT: dict[str, FitMethod] = {
    FIT_FORMAT: "cuadricula",
    POINT_FIT_FORMAT: "puntos_control_pnoa",
}
LEGACY_MESSAGE = (
    "formato antiguo sin clase de exactitud: vuelve a ejecutar catastro-historico encaje"
)


def _number(value: object) -> float | None:
    """El valor como `float` si es un número finito (no `bool`); si no, `None`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


class FittedSheetFiles:
    """`FittedSheetSourcePort` sobre `root` (= `data/derived/catastro_historico/`): lee los
    `encaje.json` que escribe `SheetFitFiles`. Validación estricta; ningún mensaje repite el
    valor rechazado, solo el fichero (`<unit_id>.encaje.json`) y el campo."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def list_units(self, municipality_code: str) -> tuple[str, ...]:
        if not _INE_RE.fullmatch(municipality_code):
            raise FittedSheetFormatError("<ine>", "municipio debe ser un código de 5 dígitos")
        directory = self._root / municipality_code
        if not directory.is_dir():
            return ()
        units = [
            child.name[: -len(_SUFFIX)]
            for child in directory.iterdir()
            if child.is_file()
            and child.name.endswith(_SUFFIX)
            and UNIT_ID_RE.fullmatch(child.name[: -len(_SUFFIX)])
        ]
        return tuple(sorted(units))

    def read(self, municipality_code: str, unit_id: str) -> FittedSheet:
        if not UNIT_ID_RE.fullmatch(unit_id):
            raise FittedSheetFormatError(f"<unit_id>{_SUFFIX}", "ruta fuera de la raíz")
        name = f"{unit_id}{_SUFFIX}"
        if not _INE_RE.fullmatch(municipality_code):
            raise FittedSheetFormatError(name, "ruta fuera de la raíz")
        path = self._root / municipality_code / name
        if not path.resolve().is_relative_to(self._root.resolve()):
            raise FittedSheetFormatError(name, "ruta fuera de la raíz")
        if not path.is_file():
            raise FittedSheetNotFoundError(unit_id)
        try:
            document = json.loads(path.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise FittedSheetFormatError(name, "no es JSON válido en UTF-8") from None
        if not isinstance(document, dict):
            raise FittedSheetFormatError(name, "no es un objeto JSON")
        return _fitted_sheet(name, municipality_code, unit_id, document)


def _fitted_sheet(
    name: str, municipality_code: str, unit_id: str, document: dict[str, object]
) -> FittedSheet:
    def fail(detail: str) -> FittedSheetFormatError:
        return FittedSheetFormatError(name, detail)

    file_format = document.get("formato")
    if file_format in LEGACY_FORMATS:
        raise fail(LEGACY_MESSAGE)
    if not isinstance(file_format, str) or file_format not in _METHOD_BY_FORMAT:
        raise fail("formato no admitido")
    method = _METHOD_BY_FORMAT[file_format]
    if method == "puntos_control_pnoa" and document.get("metodo") != "puntos_control_pnoa":
        raise fail("metodo no corresponde al formato")

    accuracy = document.get("exactitud")
    if not isinstance(accuracy, dict):
        raise fail("exactitud falta o no es un objeto")
    raw_class = accuracy.get("clase")
    if raw_class not in ACCURACY_CLASSES:
        raise fail("exactitud.clase falta o no es precisa ni aproximada")
    accuracy_class: AccuracyClass = "precisa" if raw_class == "precisa" else "aproximada"
    if accuracy_class != ACCURACY_BY_METHOD[method]:
        raise fail("exactitud.clase no corresponde al método")
    if accuracy.get("perfil") != _PROFILE_BY_CLASS[accuracy_class]:
        raise fail("exactitud.perfil no es el de la clase")
    loo = _number(accuracy.get("rmse_loo_m"))
    if loo is None or loo < 0:
        raise fail("exactitud.rmse_loo_m debe ser un número finito >= 0")

    verdict = document.get("veredicto")
    if not isinstance(verdict, dict) or verdict.get("aceptable") is not True:
        raise fail("veredicto.aceptable debe ser true")
    provenance = document.get("procedencia")
    if not isinstance(provenance, dict) or provenance.get("publicable") is not False:
        raise fail("procedencia.publicable debe ser false")
    raw_approval = document.get("aprobacion")
    if raw_approval not in ("aprobado", "pendiente"):
        raise fail("aprobacion debe ser aprobado o pendiente")
    approval: FittedApproval = "aprobado" if raw_approval == "aprobado" else "pendiente"
    if document.get("unit_id") != unit_id:
        raise fail("unit_id no corresponde a la ruta")
    if document.get("municipio_ine") != municipality_code:
        raise fail("municipio_ine no corresponde a la ruta")

    raw_product = document.get("producto")
    if raw_product not in ("2R", "3R"):
        raise fail("producto no admitido")
    product: RenovationProduct = "2R" if raw_product == "2R" else "3R"
    polygon = document.get("poligono")
    if not isinstance(polygon, int) or isinstance(polygon, bool):
        raise fail("poligono debe ser un entero")
    label = document.get("hoja")
    if not isinstance(label, str) or not label:
        raise fail("hoja debe ser un texto")
    period = document.get("periodo")
    if not (
        isinstance(period, list)
        and len(period) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) for v in period)
    ):
        raise fail("periodo debe ser dos años enteros")
    fingerprint = document.get("huella")
    if not isinstance(fingerprint, str):
        raise fail("huella debe ser un texto")
    approved = document.get("huella_aprobada")
    if approved is not None and not isinstance(approved, str):
        raise fail("huella_aprobada debe ser un texto o null")

    raw_transform = document.get("transformacion")
    if not isinstance(raw_transform, dict) or set(raw_transform) != set("abcdef"):
        raise fail("transformacion debe llevar a..f")
    coefficients = [_number(raw_transform[k]) for k in "abcdef"]
    finite = [v for v in coefficients if v is not None]
    if len(finite) != 6:
        raise fail("transformacion debe llevar a..f finitos")
    a, b, c, d, e, f = finite
    hull: tuple[PixelPoint, ...] = ()
    if method == "puntos_control_pnoa":
        raw_hull = document.get("envolvente_px")
        if not isinstance(raw_hull, list):
            raise fail("envolvente_px debe ser una lista de pares finitos")
        pairs: list[PixelPoint] = []
        for item in raw_hull:
            values = [_number(v) for v in item] if isinstance(item, list) else []
            numbers = [v for v in values if v is not None]
            if len(values) != 2 or len(numbers) != 2:
                raise fail("envolvente_px debe ser una lista de pares finitos")
            pairs.append(PixelPoint(numbers[0], numbers[1]))
        hull = tuple(pairs)

    try:
        return FittedSheet(
            unit_id=unit_id,
            municipality_code=municipality_code,
            product=product,
            polygon=polygon,
            sheet_label=label,
            period=(period[0], period[1]),
            method=method,
            accuracy=accuracy_class,
            loo_rmse_m=loo,
            transform=AffineTransform(a, b, c, d, e, f),
            hull_px=hull,
            fingerprint=fingerprint,
            approved_fingerprint=approved,
            approval=approval,
        )
    except InvalidFittedSheetError as error:
        raise fail(str(error)) from None
