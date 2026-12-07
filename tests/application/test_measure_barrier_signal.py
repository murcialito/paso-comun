"""Caso de uso de la medición de la señal `barrera_osm` (historia #645). Dobles en memoria."""

import dataclasses
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.barrier_signal_files import JsonBarrierMeasurementWriter
from parcel_intel.application.measure_barrier_signal import (
    BarrierSignalMismatchError,
    MeasureBarrierSignalUseCase,
)
from parcel_intel.domain.barrier_measurement import BarrierMeasurementReport, precision_improves
from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_METHOD,
    BarrierReading,
    MunicipalBarrierReport,
)
from parcel_intel.domain.candidate_evaluation import MATCH_CRITERION_V1, ValidationCase
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.geometry import LineGeometry
from tests import barrier_signal_support as s
from tests.adapters.cut_candidate_files.support import sample_report

HIT = "0123456789abcdef"
MISS = "abababababababab"
CASE_LINE = LineGeometry(points=((450000.0, 4435000.0), (450200.0, 4435000.0)), srid=25830)


class Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        return self._report if municipality_code == "28043" else None


class Signals:
    def __init__(self, report: MunicipalBarrierReport | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalBarrierReport | None:
        return self._report


def _candidates() -> MunicipalCutCandidateReport:
    base = sample_report("28043")
    hit = dataclasses.replace(
        base.candidates[0],
        candidate_id=HIT,
        stretch=s.line((450000.0, 4435005.0), (450200.0, 4435005.0)),
    )
    miss = dataclasses.replace(
        hit, candidate_id=MISS, stretch=s.line((455000.0, 4438000.0), (455200.0, 4438000.0))
    )
    return dataclasses.replace(base, candidates=(hit, miss))


def _case() -> ValidationCase:
    from parcel_intel.adapters.validation_cases.casos_json import parse_validation_cases

    (case,) = parse_validation_cases(
        {
            "casos": [
                {
                    "id": "c1",
                    "municipio": "Colmenar de Oreja",
                    "ambito": "hito",
                    "tramo_linea": [list(p) for p in CASE_LINE.points],
                    "fuente_url": "https://example.invalid/x",
                    "fuente_tipo": "prensa",
                    "fecha_consulta": "2026-11-26",
                    "tramo_descripcion": "x",
                    "cierre_fecha_aproximada": "2019",
                }
            ]
        }
    )
    return case


def _reading(candidate_id: str, status: str) -> BarrierReading:
    return BarrierReading(
        candidate_id=candidate_id,
        status=status,  # type: ignore[arg-type]
        reason=None,
        confidence=0.5,
        base_confidence=0.9,
        review_confidence=0.5,
        weight=0.0,
        barriers=(),
    )


def _signal(*readings: BarrierReading) -> MunicipalBarrierReport:
    return MunicipalBarrierReport("28043", BARRIER_SIGNAL_METHOD, tuple(readings), ())


def _run(signal: MunicipalBarrierReport | None):  # type: ignore[no-untyped-def]
    use_case = MeasureBarrierSignalUseCase(Candidates(_candidates()), Signals(signal))
    return use_case.execute([_case()], ["28043", "28043", "28004"], MATCH_CRITERION_V1)


def test_subconjunto_con_barrera_acierta_mas() -> None:
    result = _run(_signal(_reading(HIT, "con_barrera"), _reading(MISS, "sin_barrera")))
    assert result.everyone.evaluable_candidates == 2 and result.everyone.hit_candidates == 1
    assert result.with_barrier.evaluable_candidates == 1 and result.with_barrier.hit_candidates == 1
    assert dict(result.status_counts) == {"con_barrera": 1, "sin_barrera": 1, "sin_datos": 0}
    assert precision_improves(result) is True


def test_igual_precision_no_es_mejora() -> None:
    result = _run(_signal(_reading(HIT, "con_barrera"), _reading(MISS, "con_barrera")))
    assert result.with_barrier.precision == result.everyone.precision == 0.5
    assert precision_improves(result) is False


def test_sin_fichero_todo_sin_datos() -> None:
    result = _run(None)
    assert result.with_barrier.evaluable_candidates == 0
    assert result.with_barrier.precision is None
    assert dict(result.status_counts) == {"con_barrera": 0, "sin_barrera": 0, "sin_datos": 2}
    assert result.municipalities_without_file == ("28043",)
    assert precision_improves(result) is False


@pytest.mark.parametrize(
    "readings",
    [
        (_reading(HIT, "con_barrera"),),  # falta uno
        (_reading(HIT, "con_barrera"), _reading("ffffffffffffffff", "sin_barrera")),  # otro id
        (_reading(HIT, "con_barrera"), _reading(HIT, "con_barrera"), _reading(MISS, "sin_datos")),
    ],
)
def test_conjunto_distinto_falla(readings: tuple[BarrierReading, ...]) -> None:
    with pytest.raises(BarrierSignalMismatchError, match="regenera con barreras-osm-candidatos"):
        _run(_signal(*readings))


def test_el_escritor_solo_lleva_agregados_y_es_reproducible(tmp_path: Path) -> None:
    measurement = _run(_signal(_reading(HIT, "con_barrera"), _reading(MISS, "sin_barrera")))
    report = BarrierMeasurementReport(
        measurement, "v1", "a" * 64, True, date(2026, 12, 7), 1, None, None
    )
    path = tmp_path / "x" / "barreras_osm.json"
    JsonBarrierMeasurementWriter(path).write(report)
    first = path.read_bytes()
    JsonBarrierMeasurementWriter(path).write(report)
    assert path.read_bytes() == first
    text = first.decode("utf-8")
    assert HIT not in text and MISS not in text and "c1" not in text
    document = json.loads(text)
    assert set(document) == {
        "metodo",
        "metodo_candidatos",
        "umbrales",
        "etiqueta",
        "sha256",
        "congelado",
        "fecha",
        "criterio_casamiento",
        "casos_total",
        "casos_evaluables",
        "todos",
        "con_barrera",
        "estados",
        "municipios_sin_fichero",
        "mejora",
    }
    assert document["umbrales"]["validados"] is False
    assert [p.name for p in path.parent.iterdir()] == ["barreras_osm.json"]
