"""Escritor del informe INTERNO de la señal `barrera_osm` (historia #644, ADR 0121).

`<directorio>/<ine>.json`, UTF-8, orden de claves fijo, sin fecha de generación y con `\\n`
final: escribir dos veces da los mismos bytes. Escritura atómica. Lista blanca: por candidato
solo `candidate_id`, estado, motivo, confianzas, peso y [{tipo, distancia_m}]; nunca geometría,
id de OSM ni etiquetas. OSM es ODbL: **nunca se publica**."""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.barrier_signal import (
    BAND_M,
    BARRIER_WEIGHTS,
    NEAR_M,
    BarrierReading,
    MunicipalBarrierReport,
)
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.provenance import Provenance

FORMAT = "barreras_osm@1"
REDISTRIBUTION = "solo_uso_interno"
_DECIMALS = 3
_DISTANCE_DECIMALS = 2

READING_KEYS = (
    "candidate_id",
    "estado",
    "motivo",
    "confianza",
    "confianza_base",
    "confianza_revision",
    "peso",
    "barreras",
)
"""Lista blanca de claves por candidato."""


def method_text(method: CriterionRef) -> str:
    return f"{method.identifier}@{method.version}"


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _value(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _reading(reading: BarrierReading) -> dict[str, object]:
    return {
        "candidate_id": reading.candidate_id,
        "estado": reading.status,
        "motivo": reading.reason,
        "confianza": _value(reading.confidence),
        "confianza_base": _value(reading.base_confidence),
        "confianza_revision": _value(reading.review_confidence),
        "peso": _value(reading.weight),
        "barreras": [
            {"tipo": b.kind, "distancia_m": round(b.distance_m, _DISTANCE_DECIMALS) + 0.0}
            for b in reading.barriers
        ],
    }


def _thresholds() -> dict[str, object]:
    return {
        "cerca_m": NEAR_M,
        "banda_m": BAND_M,
        "pesos": {f"{kind}.{band}": weight for (kind, band), weight in BARRIER_WEIGHTS.items()},
        "umbral_validado": False,
    }


def report_to_json_text(report: MunicipalBarrierReport) -> str:
    document = {
        "formato": FORMAT,
        "metodo": method_text(report.method),
        "municipio": report.municipality_code,
        "umbrales": _thresholds(),
        "redistribucion": REDISTRIBUTION,
        "procedencia": [_provenance(p) for p in report.provenance],
        "candidatos": [_reading(r) for r in report.readings],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class JsonBarrierSignalWriter:
    """Implementa `BarrierSignalSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalBarrierReport) -> None:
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
