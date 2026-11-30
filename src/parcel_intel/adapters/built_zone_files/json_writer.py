"""Escritor del informe INTERNO de zona edificada de un municipio (historia #414, ADR 0084).

`<directorio>/<ine>.json`, UTF-8, claves ordenadas, sin fecha de generación y con `\\n` final:
escribir dos veces da los mismos bytes. Escritura atómica (temporal en el mismo directorio +
`os.replace`). Formato cerrado de «señal por trozo» (lo reutiliza #415): sin geometría, sin
referencias catastrales, sin identificadores de construcción y sin titularidad. Deriva de
Catastro (licencia INSPIRE): **nunca se publica**.
"""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.built_zone import (
    BUILT_ZONE_COMPLETENESS_NOTE,
    BUILT_ZONE_DISTANCE_M,
    BUILT_ZONE_MIN_RUN_M,
    BUILT_ZONE_STEP_M,
    BUILT_ZONE_THRESHOLDS_NOTE,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

USE = Redistribution.INTERNAL_ONLY.value
WARNING = "Marca interna derivada de Catastro (licencia INSPIRE): no se publica."
_DECIMALS = 2


def _metres(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
        "completitud": BUILT_ZONE_COMPLETENESS_NOTE,
    }


def _stretch(stretch: StretchBuiltZone) -> dict[str, object]:
    assessment = stretch.assessment
    return {
        "indicio": stretch.record_id,
        "trozo": stretch.piece_index,
        "longitud_m": _metres(assessment.length_m),
        "zona_edificada": assessment.mark,
        "metros_continuos_max_m": (
            _metres(assessment.longest_run_m) if assessment.longest_run_m is not None else None
        ),
        "distancia_m": BUILT_ZONE_DISTANCE_M,
        "longitud_minima_m": BUILT_ZONE_MIN_RUN_M,
        "motivo": assessment.reason,
    }


def report_to_json_text(report: MunicipalBuiltZoneReport) -> str:
    marks = [s.assessment.mark for s in report.stretches]
    document = {
        "municipio": report.municipality_code,
        "metodo": report.method,
        "uso": USE,
        "aviso": WARNING,
        "umbrales": {
            "distancia_m": BUILT_ZONE_DISTANCE_M,
            "longitud_minima_m": BUILT_ZONE_MIN_RUN_M,
            "paso_m": BUILT_ZONE_STEP_M,
            "nota": BUILT_ZONE_THRESHOLDS_NOTE,
        },
        "informe_discrepancias": {
            "criterio": report.discrepancy_criterion_id,
            "indicios": report.indicio_count,
        },
        "procedencia_construcciones": [_provenance(p) for p in report.construction_provenance],
        "teselas": {"pedidas": report.tiles_requested, "sin_datos": report.tiles_failed},
        "resumen": {key: marks.count(key) for key in ("si", "no", "sin_datos")},
        "trozos": [_stretch(s) for s in report.stretches],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonBuiltZoneWriter:
    """Implementa `BuiltZoneSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalBuiltZoneReport) -> None:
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
