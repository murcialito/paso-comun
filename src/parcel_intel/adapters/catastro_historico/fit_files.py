"""Informe interno del encaje de una hoja de renovación (historias #308 y #384; ADR 0074 y 0079).

`<root>/<ine>/<unit_id>.encaje.json`, formato `encaje_hoja_renovacion@1` (cuadrícula) o
`encaje_hoja_puntos@1` (puntos de control sobre PNOA, con las claves comunes). Uso interno: nunca va
a `site/` ni a `curated/`. Sin imagen, sin recortes y sin texto libre de la entrada (la `nota`
de la aprobación no sale). Escritura atómica; más de 200 000 bytes no escribe nada.
"""

import json
import os
from pathlib import Path

from parcel_intel.adapters.catastro_historico.curated import UNIT_ID_RE
from parcel_intel.domain.georeferencing import AffineTransform, thresholds_m
from parcel_intel.domain.renovation_sheet import (
    PRODUCT_PERIOD,
    SOURCE_LICENSE,
    SOURCE_NAME,
    SOURCE_URL,
    ApprovalState,
    GridCross,
    SheetFit,
    SheetFitReport,
    other_crs,
)
from parcel_intel.domain.renovation_sheet_points import MIN_SPREAD, PointFitReport
from parcel_intel.ports.errors import SheetFitSinkError

FIT_FORMAT = "encaje_hoja_renovacion@1"
POINT_FIT_FORMAT = "encaje_hoja_puntos@1"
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
    """`encaje_hoja_puntos@1` (#384, ADR 0079). Las claves comunes con
    `encaje_hoja_renovacion@1` tienen el mismo significado (CA14)."""
    spec = report.spec
    fit = report.fit
    loo_limit, max_limit = thresholds_m(spec.scale_denominator)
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
            "umbral_max_m": max_limit,
            "umbral_rmse_m": loo_limit,
        },
        "crs_declarado": spec.declared_crs,
        "envolvente_px": [[p.col, p.row] for p in report.hull_px],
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
        """`encaje_hoja_puntos@1` (#384), en la misma ruta y con las mismas reglas."""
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
