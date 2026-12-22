"""Escritor del informe INTERNO de cruces con la red asfaltada del IGN (historia #850, ADR 0150).

`<directorio>/<ine>.json`: UTF-8, claves ordenadas, `indent=1`, sin fecha de generación y con
`\\n` final; metros a 2 decimales. Escritura atómica. Solo intervalos y banderas por trozo y
la procedencia de la capa: ninguna geometría ni dato de la carretera. Lleva `record_id`:
**nunca se publica** (ADR 0057).
"""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_crossing import (
    MunicipalRoadCrossingReport,
    StretchRoadCrossing,
    road_crossing_thresholds,
)

USE = Redistribution.INTERNAL_ONLY.value
WARNING = "Informe interno por trozo de indicio (lleva record_id): no se publica."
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
    }


def _stretch(stretch: StretchRoadCrossing) -> dict[str, object]:
    return {
        "indicio": stretch.record_id,
        "trozo": stretch.piece_index,
        "longitud_m": _metres(stretch.length_m),
        "estado": stretch.status,
        "motivo": stretch.reason,
        "glorieta": [[_metres(a), _metres(b)] for a, b in stretch.island],
        "cruce_corto": stretch.short_crossing,
    }


def report_to_json_text(report: MunicipalRoadCrossingReport) -> str:
    stretches = report.stretches
    radius = dict(report.islands_by_radius)
    document = {
        "metodo": report.method,
        "municipio": report.municipality_code,
        "criterio_discrepancias": report.discrepancy_criterion_id,
        "uso": USE,
        "aviso": WARNING,
        "capa": {
            "sha256": report.layer_sha256,
            "procedencia": (
                _provenance(report.layer_provenance)
                if report.layer_provenance is not None
                else None
            ),
            "atribucion": report.layer_attribution,
        },
        "umbrales": road_crossing_thresholds(),
        "resumen": {
            "trozos": len(stretches),
            "con_glorieta": sum(1 for s in stretches if s.island),
            "cruce_corto": sum(1 for s in stretches if s.short_crossing),
            "sin_datos": sum(1 for s in stretches if s.status == "sin_datos"),
            "isletas": sum(radius.values()),
            "isletas_por_radio_m": radius,
        },
        "trozos": [_stretch(s) for s in stretches],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonRoadCrossingWriter:
    """Implementa `RoadCrossingSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalRoadCrossingReport) -> None:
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
