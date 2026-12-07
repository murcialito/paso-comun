"""Escritor del informe AGREGADO de la medición de la señal `barrera_osm` (historia #645,
ADR 0121 §11). Un solo fichero JSON, UTF-8, con `\\n` final. Solo agregados: ningún
`candidate_id`, ningún id de caso ni geometría. Interno: nunca se publica."""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.adapters.barrier_signal_files.json_writer import method_text
from parcel_intel.domain.barrier_measurement import BarrierMeasurementReport, precision_improves
from parcel_intel.domain.barrier_signal import (
    BAND_M,
    BARRIER_SIGNAL_METHOD,
    BARRIER_WEIGHTS,
    NEAR_M,
)
from parcel_intel.domain.candidate_evaluation import EvaluationResult


def _block(result: EvaluationResult) -> dict[str, object]:
    return {
        "evaluables": result.evaluable_candidates,
        "aciertos": result.hit_candidates,
        "precision": result.precision,
        "cota": "inferior",
    }


def build_document(report: BarrierMeasurementReport) -> dict[str, object]:
    measurement = report.measurement
    criterion = measurement.everyone.criterion
    document: dict[str, object] = {
        "metodo": method_text(BARRIER_SIGNAL_METHOD),
        "metodo_candidatos": list(measurement.candidate_methods),
        "umbrales": {
            "cerca_m": NEAR_M,
            "banda_m": BAND_M,
            "pesos": {f"{kind}:{band}": w for (kind, band), w in sorted(BARRIER_WEIGHTS.items())},
            "validados": False,
        },
        "etiqueta": report.label,
        "sha256": report.sha256,
        "congelado": report.frozen,
        "fecha": report.run_date.isoformat(),
        "criterio_casamiento": {
            "identificador": criterion.identifier,
            "version": criterion.version,
            "distancia_max_m": criterion.max_distance_m,
            "solape_min": criterion.min_overlap,
            "paso_muestreo_m": measurement.everyone.sample_step_m,
        },
        "casos_total": report.total_cases,
        "casos_evaluables": len(measurement.everyone.evaluable_case_ids),
        "todos": _block(measurement.everyone),
        "con_barrera": _block(measurement.with_barrier),
        "estados": dict(measurement.status_counts),
        "municipios_sin_fichero": len(measurement.municipalities_without_file),
        "mejora": precision_improves(measurement),
    }
    if report.geometry_counts is not None:
        document["geometrias_casos"] = {
            "casos_json": report.geometry_counts[0],
            "curated_validacion": report.geometry_counts[1],
        }
    if report.notice is not None:
        document["aviso"] = report.notice
    return document


class JsonBarrierMeasurementWriter:
    """Implementa `BarrierMeasurementSink`: escribe `path` de forma atómica."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, report: BarrierMeasurementReport) -> None:
        text = json.dumps(build_document(report), ensure_ascii=False, indent=2) + "\n"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(text)
            os.replace(temporary, self._path)
        except BaseException:
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise
