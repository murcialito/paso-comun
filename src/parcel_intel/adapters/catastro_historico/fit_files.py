"""Informe interno del encaje de una hoja de renovación (historia #308, ADR 0074).

`<root>/<ine>/<unit_id>.encaje.json`, formato `encaje_hoja_renovacion@1`. Uso interno: nunca va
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
from parcel_intel.ports.errors import SheetFitSinkError

FIT_FORMAT = "encaje_hoja_renovacion@1"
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


class SheetFitFiles:
    """`RenovationFitSinkPort` sobre `root` (= `data/derived/catastro_historico/`)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write(self, report: SheetFitReport) -> str:
        spec = report.spec
        if not UNIT_ID_RE.fullmatch(spec.unit_id) or not spec.municipality_code.isdigit():
            raise SheetFitSinkError("ruta fuera de la raíz")
        directory = self._root / spec.municipality_code
        target = directory / f"{spec.unit_id}.encaje.json"
        root = self._root.resolve()
        if not target.resolve().is_relative_to(root):
            raise SheetFitSinkError("ruta fuera de la raíz")
        text = json.dumps(fit_document(report), ensure_ascii=False, indent=2, sort_keys=True)
        data = (text + "\n").encode("utf-8")
        if len(data) > MAX_BYTES:
            raise SheetFitSinkError(f"el fichero pasaría de {MAX_BYTES} bytes")
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f".{spec.unit_id}.encaje.json.tmp"
        temporary.write_bytes(data)
        os.replace(temporary, target)
        return str(target)
