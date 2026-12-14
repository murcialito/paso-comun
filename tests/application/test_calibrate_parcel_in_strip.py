"""Caso de uso de calibración de «parcela en la franja» (historia #444), con una fuente falsa."""

import pytest

from parcel_intel.application.calibrate_parcel_in_strip import CalibrateParcelInStripUseCase
from parcel_intel.domain.candidate_evaluation import MATCH_CRITERION_V1, ValidationCase
from parcel_intel.domain.geometry import Geometry, LineGeometry
from parcel_intel.domain.parcel_strip_calibration import (
    CalibrationFile,
    CalibrationPiece,
    calibrate,
    candidate_id_for,
)
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError


def _piece(piece_id: str, outcome: str, y: float = 0.0) -> CalibrationPiece:
    ring = ((0.0, y - 10), (200.0, y - 10), (200.0, y + 10), (0.0, y + 10), (0.0, y - 10))
    has = outcome in ("indicio", "sin_indicio")
    return CalibrationPiece(
        piece_id=piece_id,
        outcome=outcome,  # type: ignore[arg-type]
        confidence="alta" if outcome == "indicio" else None,
        road_fraction=0.1 if has else None,
        non_road_fraction=0.7 if has else None,
        other_fraction=0.0 if has else None,
        unparcelled_fraction=0.2 if has else None,
        core_fraction=0.55 if has else None,
        geometry=Geometry(rings=(ring,), srid=25830),
    )


class _Source:
    def __init__(self, files: dict[str, CalibrationFile | Exception]) -> None:
        self._files = files

    def read(self, municipality_code: str) -> CalibrationFile:
        item = self._files.get(municipality_code, StripSignalUnavailableError())
        if isinstance(item, Exception):
            raise item
        return item


def _case() -> ValidationCase:
    return ValidationCase(
        "caso", "hito", "28043", LineGeometry(points=((10.0, 0.0), (190.0, 0.0)), srid=25830)
    )


def test_calibrate_cuenta_resultados_y_histogramas() -> None:
    pieces = [_piece("a", "indicio"), _piece("b", "sin_indicio"), _piece("c", "sin_datos")]
    result = calibrate(pieces)
    assert (result.indicio, result.sin_indicio, result.sin_datos, result.no_evaluable) == (
        1,
        1,
        1,
        0,
    )
    assert result.non_road_histogram[7] == 2
    assert sum(result.core_histogram) == 2  # los None no cuentan


def test_pieza_sin_datos_no_es_candidata() -> None:
    file = CalibrationFile("28043", "parcela_en_franja@1", 0.15, (_piece("c", "sin_datos"),))
    out = CalibrateParcelInStripUseCase(_Source({"28043": file})).execute(
        ["28043"], [_case()], MATCH_CRITERION_V1
    )
    assert out.evaluation.evaluable_candidates == 0
    assert out.evaluation.precision is None  # nunca 0 con denominador 0
    assert out.total.sin_datos == 1


def test_indicio_cubre_el_caso_y_estados_de_municipio() -> None:
    file = CalibrationFile("28043", "parcela_en_franja@1", 0.15, (_piece("a", "indicio"),))
    source = _Source(
        {"28043": file, "28044": StripSignalFileError(), "28045": StripSignalUnavailableError()}
    )
    out = CalibrateParcelInStripUseCase(source).execute(
        ["28043", "28044", "28045"], [_case()], MATCH_CRITERION_V1
    )
    assert out.evaluation.coverage == 1.0 and out.evaluation.precision == 1.0
    assert {m.municipality_code: m.status for m in out.municipalities} == {
        "28043": "calibrado",
        "28044": "fallo",
        "28045": "sin_fichero",
    }
    assert out.failed


def test_expone_los_ejes_de_las_piezas_con_indicio_como_metodo_medido() -> None:
    """#548: la precisión de campo de la franja se mide con estas piezas, no con candidatos."""
    pieces = (_piece("a", "indicio"), _piece("b", "sin_indicio", y=500.0))
    file = CalibrationFile("28043", "parcela_en_franja@1", 0.15, pieces)
    out = CalibrateParcelInStripUseCase(_Source({"28043": file})).execute(
        ["28043"], [_case()], MATCH_CRITERION_V1
    )
    assert [m.municipality_ine for m in out.measured] == ["28043"]
    assert out.measured[0].candidate_id == candidate_id_for("28043", "a")


def test_candidate_id_es_opaco_y_estable() -> None:
    first = candidate_id_for("28043", "2804301")
    assert first == candidate_id_for("28043", "2804301")
    assert len(first) == 16 and first != candidate_id_for("28043", "2804302")


def test_fraccion_fuera_de_rango_se_rechaza() -> None:
    with pytest.raises(ValueError):
        CalibrationPiece("x", "indicio", "alta", 1.5, 0, 0, 0, 0.5, Geometry((), 25830))
