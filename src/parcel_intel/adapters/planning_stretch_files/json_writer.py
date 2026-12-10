"""Escritor del informe INTERNO de planeamiento por trozo (historia #415, ADR 0096).

`<directorio>/<ine>.json`, formato de «señal por trozo» del ADR 0084 §7: UTF-8, claves
ordenadas, `indent=1`, sin fecha de generación y con `\\n` final (escribir dos veces da los
mismos bytes); metros a 2 decimales. Escritura atómica (temporal en el mismo directorio +
`os.replace`). Solo categorías, metros y la procedencia de la capa: ninguna geometría, ningún
texto de clasificación ni de instrumento, ninguna titularidad (CA4). Desde #706 (ADR 0130,
`planeamiento_trozo@2`) cada trozo lleva sus intervalos en suelo de infraestructuras y
`reglas.infraestructura` la lista cerrada de clases y la nota interna: la lista es una
constante del método, no un dato por trozo. Lleva `record_id`:
**nunca se publica** (ADR 0057), aunque la capa sea CC BY 4.0.
"""

import json
import math
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.planning_stretch import (
    CATEGORY_ORDER,
    INFRASTRUCTURE_COMPARISON,
    INFRASTRUCTURE_CROSSING_NOTE,
    INFRASTRUCTURE_DETAIL_CLASSES,
    PLANNING_CATEGORY_SOURCE,
    PLANNING_CATEGORY_SOURCE_URL,
    PLANNING_OVERLAP_RULE,
    PLANNING_SUM_TOLERANCE_M,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    StretchPlanning,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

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


def _metres_block(values: dict[PlanningContextCategory, float]) -> dict[str, float]:
    return {category.value: _metres(values[category]) for category in CATEGORY_ORDER}


def _stretch(stretch: StretchPlanning) -> dict[str, object]:
    return {
        "indicio": stretch.record_id,
        "trozo": stretch.piece_index,
        "longitud_m": _metres(stretch.length_m),
        "planeamiento": stretch.status,
        "metros": _metres_block(dict(stretch.metres)) if stretch.metres is not None else None,
        "predominante": stretch.predominant.value if stretch.predominant is not None else None,
        "motivo": stretch.reason,
        "infraestructura": (
            [[_metres(a), _metres(b)] for a, b in stretch.infrastructure]
            if stretch.status == "calculado"
            else None
        ),
    }


def _infrastructure_metres(stretch: StretchPlanning) -> float:
    return math.fsum(b - a for a, b in stretch.infrastructure)


def _indicios(report: MunicipalPlanningStretchReport) -> list[dict[str, object]]:
    grouped: dict[str, list[StretchPlanning]] = {}
    for stretch in report.stretches:
        grouped.setdefault(stretch.record_id, []).append(stretch)
    result: list[dict[str, object]] = []
    for record_id, stretches in grouped.items():
        metres: dict[str, float] | None = None
        infrastructure: float | None = None
        if all(s.metres is not None for s in stretches):
            infrastructure = _metres(math.fsum(_infrastructure_metres(s) for s in stretches))
            metres = _metres_block(
                {
                    category: math.fsum(s.metres_of(category) for s in stretches)
                    for category in CATEGORY_ORDER
                }
            )
        result.append(
            {
                "indicio": record_id,
                "trozos": len(stretches),
                "longitud_m": _metres(math.fsum(s.length_m for s in stretches)),
                "metros": metres,
                "metros_infraestructura": infrastructure,
            }
        )
    return result


def report_to_json_text(report: MunicipalPlanningStretchReport) -> str:
    predominant = {category.value: 0 for category in CATEGORY_ORDER}
    for stretch in report.stretches:
        if stretch.predominant is not None:
            predominant[stretch.predominant.value] += 1
    document = {
        "municipio": report.municipality_code,
        "metodo": report.method,
        "uso": USE,
        "aviso": WARNING,
        "categorias": [category.value for category in CATEGORY_ORDER],
        "reglas": {
            "solape": PLANNING_OVERLAP_RULE,
            "fundamento_categorias": PLANNING_CATEGORY_SOURCE,
            "fundamento_url": PLANNING_CATEGORY_SOURCE_URL,
            "tolerancia_suma_m": PLANNING_SUM_TOLERANCE_M,
            "infraestructura": {
                "clases": list(INFRASTRUCTURE_DETAIL_CLASSES),
                "comparacion": INFRASTRUCTURE_COMPARISON,
                "categoria": PlanningContextCategory.NO_URBANIZABLE.value,
                "nota": INFRASTRUCTURE_CROSSING_NOTE,
            },
        },
        "informe_discrepancias": {
            "criterio": report.discrepancy_criterion_id,
            "indicios": report.indicio_count,
        },
        "capa_planeamiento": {
            "estado": report.layer_status,
            "motivo": report.layer_reason,
            "poligonos": report.layer_polygon_count,
            "poligonos_infraestructura": report.layer_infrastructure_polygon_count,
            "sha256": report.layer_sha256,
            "procedencia": (
                _provenance(report.layer_provenance)
                if report.layer_provenance is not None
                else None
            ),
        },
        "resumen": {
            "trozos": len(report.stretches),
            "sin_datos": sum(1 for s in report.stretches if s.status == "sin_datos"),
            "predominante": predominant,
            "trozos_con_infraestructura": sum(1 for s in report.stretches if s.infrastructure),
            "metros_infraestructura": _metres(
                math.fsum(_infrastructure_metres(s) for s in report.stretches)
            ),
        },
        "indicios": _indicios(report),
        "trozos": [_stretch(s) for s in report.stretches],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonPlanningStretchWriter:
    """Implementa `PlanningStretchSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalPlanningStretchReport) -> None:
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
