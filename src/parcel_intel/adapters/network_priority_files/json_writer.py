"""Escritor del informe INTERNO de prioridad de red de un municipio (historia #212,
ADR 0064).

`<directorio>/<ine>.json`, UTF-8, orden de claves fijo, sin fecha de generación y con
`\\n` final: escribir dos veces da los mismos bytes. Escritura atómica (temporal en el
mismo directorio + `os.replace`). Lleva `candidate_id` (ADR 0039 §12) y deriva de
candidatos que usan Catastro: **nunca se publica**. Sin titularidad ni referencias de
finca: los únicos identificadores de trazado son de vías pecuarias y del IGN.
"""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_WEIGHTS,
    IsolatedPart,
    MunicipalNetworkPriorityReport,
    NetworkPriority,
)
from parcel_intel.domain.provenance import Provenance

FILE_TYPE = "prioridad_red_interna"
CRS = "EPSG:25830"
_VALUE_DECIMALS = 3
_POINT_DECIMALS = 2


def method_text(method: CriterionRef) -> str:
    return f"{method.identifier}/{method.version}"


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _value(value: float) -> float:
    return round(value, _VALUE_DECIMALS) + 0.0


def _measure(measurement: Measurement) -> dict[str, object]:
    return {
        "medida": measurement.name,
        "valor": _value(measurement.value),
        "unidad": measurement.unit,
    }


def _part(part: IsolatedPart) -> dict[str, object]:
    return {
        "longitud_m": _value(part.length_m),
        "tiene_salida": part.has_exit,
        "fondo_de_saco": part.dead_end,
        "tramos": [{"fuente": t.source, "id": t.trail_id} for t in part.trails],
        "nodos": [
            [round(x, _POINT_DECIMALS) + 0.0, round(y, _POINT_DECIMALS) + 0.0]
            for x, y in part.nodes
        ],
    }


def _priority(priority: NetworkPriority) -> dict[str, object]:
    return {
        "candidate_id": priority.candidate_id,
        "estado": priority.status,
        "resultado": priority.outcome,
        "puntuacion": priority.score,
        "pesos_aplicados": [
            {"clave": w.key, "peso": w.weight, "veces": w.count} for w in priority.weights
        ],
        "parte_principal_m": (
            _value(priority.main_part_length_m) if priority.main_part_length_m is not None else None
        ),
        "partes_aisladas": [_part(part) for part in priority.isolated_parts],
        "partes_descartadas": priority.discarded_parts,
        "evidencia": [_measure(m) for m in priority.evidence],
        "motivo": priority.reason,
    }


def report_to_json_text(report: MunicipalNetworkPriorityReport) -> str:
    document = {
        "tipo": FILE_TYPE,
        "crs": CRS,
        "municipio": report.municipality_code,
        "metodo": method_text(report.method),
        "metodo_candidatos": method_text(report.candidates_method),
        "estado": report.status,
        "motivo": report.reason,
        "pesos": dict(NETWORK_PRIORITY_WEIGHTS),
        "capas": [
            {
                "fuente": layer.source,
                "trazados": layer.trail_count,
                "procedencia": _provenance(layer.provenance),
            }
            for layer in report.layers
        ],
        "procedencia_limite": (
            _provenance(report.boundary_provenance)
            if report.boundary_provenance is not None
            else None
        ),
        "prioridades": [_priority(p) for p in report.priorities],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class JsonNetworkPriorityWriter:
    """Implementa `NetworkPrioritySink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalNetworkPriorityReport) -> None:
        data = report_to_json_text(report).encode("utf-8")
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._directory / f"{report.municipality_code}.json"
        fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(data)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
