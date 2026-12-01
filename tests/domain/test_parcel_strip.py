"""Dominio de la señal «parcela en la franja» (historia #443): contrato del port, veredicto,
bandas e histogramas."""

import math

import pytest

from parcel_intel.domain.parcel_strip import (
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    PARCEL_STRIP_THRESHOLD,
    MunicipalParcelStripReport,
    ParcelStripCover,
    PieceParcelStripResult,
    assess_parcel_strip,
    confidence_band,
    decile_histogram,
    no_data,
    too_small,
)
from tests.cut_signal_support import rect


def _cover(**overrides: float) -> ParcelStripCover:
    values: dict[str, float] = {
        "strip_area_m2": 10000.0,
        "road_m2": 6000.0,
        "non_road_m2": 4000.0,
        "other_m2": 0.0,
        "core_m2": 2500.0,
        "largest_core_patch_m2": 2500.0,
    }
    values.update(overrides)
    count = int(overrides.pop("non_road_parcel_count", 1))
    return ParcelStripCover(
        values["strip_area_m2"],
        values["road_m2"],
        values["non_road_m2"],
        values["other_m2"],
        values["core_m2"],
        values["largest_core_patch_m2"],
        count,
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"road_m2": -1.0},
        {"core_m2": math.nan},
        {"strip_area_m2": math.inf},
        {"road_m2": 7000.0},  # 7000 + 4000 > 10000
        {"core_m2": 4100.0},  # núcleo > no camino
        {"largest_core_patch_m2": 2600.0},  # mancha > núcleo
        {"non_road_parcel_count": 0},  # núcleo sin parcela
        {"non_road_parcel_count": -1},
    ],
)
def test_contrato_del_port_roto(overrides: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="contrato del port roto"):
        _cover(**overrides)


def test_el_contrato_admite_el_redondeo() -> None:
    _cover(road_m2=6000.0 + 1e-7)  # suma 10 000 + 1e-7 m²: dentro de la tolerancia


def test_veredicto_baja_con_las_cuatro_fracciones() -> None:
    a = assess_parcel_strip(_cover())
    assert a.outcome == "indicio" and a.confidence == "baja"
    assert a.road_fraction == pytest.approx(0.6)
    assert a.non_road_fraction == pytest.approx(0.4)
    assert a.other_fraction == 0.0 and a.unparcelled_fraction == pytest.approx(0.0)
    assert a.core_fraction == pytest.approx(0.25)
    assert a.piece_area_m2 == 10000.0 and a.reason is None


def test_umbral_inclusivo_y_bandas() -> None:
    at = _cover(core_m2=PARCEL_STRIP_THRESHOLD * 10000, largest_core_patch_m2=0.0)
    assert assess_parcel_strip(at).outcome == "indicio"
    below = _cover(core_m2=PARCEL_STRIP_THRESHOLD * 10000 - 1, largest_core_patch_m2=0.0)
    assessment = assess_parcel_strip(below)
    assert assessment.outcome == "sin_indicio" and assessment.confidence is None
    assert confidence_band(MEDIUM_CONFIDENCE_FRACTION) == "media"
    assert confidence_band(MEDIUM_CONFIDENCE_FRACTION - 1e-12) == "baja"
    assert confidence_band(HIGH_CONFIDENCE_FRACTION) == "alta"
    assert confidence_band(1.0) == "alta"


def test_renormaliza_solo_el_exceso_de_redondeo() -> None:
    a = assess_parcel_strip(_cover(road_m2=6000.0 + 5e-7))
    total = (a.road_fraction or 0) + (a.non_road_fraction or 0) + (a.other_fraction or 0)
    assert total == pytest.approx(1.0, abs=1e-12) and total <= 1.0
    assert a.unparcelled_fraction == 0.0


def test_sin_parcela_es_el_resto() -> None:
    a = assess_parcel_strip(
        _cover(
            road_m2=1000.0,
            non_road_m2=0.0,
            other_m2=500.0,
            core_m2=0.0,
            largest_core_patch_m2=0.0,
            non_road_parcel_count=0,
        )
    )
    assert a.unparcelled_fraction == pytest.approx(0.85)
    assert a.outcome == "sin_indicio"


def test_astilla_no_evaluable_incluso_cubierta() -> None:
    a = assess_parcel_strip(
        _cover(
            strip_area_m2=MIN_PIECE_AREA_M2 - 1,
            road_m2=0.0,
            non_road_m2=499.0,
            core_m2=499.0,
            largest_core_patch_m2=499.0,
        )
    )
    assert a.outcome == "no_evaluable" and a.reason and a.core_fraction is None
    assert too_small(0.0).outcome == "no_evaluable"
    data = no_data("tesela de Catastro sin datos: x")
    assert data.outcome == "sin_datos" and data.reason and data.core_fraction is None


def test_histograma_por_decimas() -> None:
    assert decile_histogram([0.0, 0.05, 0.1, 0.25, 0.999, 1.0, None]) == (
        2,
        1,
        1,
        0,
        0,
        0,
        0,
        0,
        0,
        2,
    )


def test_informe_cuenta_por_resultado_y_banda() -> None:
    pieces = tuple(
        PieceParcelStripResult(f"P{k}", "C", "N", rect(0, 0, 1, 1), a)
        for k, a in enumerate(
            [
                assess_parcel_strip(_cover()),
                assess_parcel_strip(_cover(core_m2=10000.0 * 0.0, largest_core_patch_m2=0.0)),
                no_data("x"),
                too_small(10.0),
            ]
        )
    )
    report = MunicipalParcelStripReport("28043", "evaluado", "m", "s", (), (), pieces)
    assert [report.count(o) for o in ("indicio", "sin_indicio", "sin_datos", "no_evaluable")] == [
        1,
        1,
        1,
        1,
    ]
    assert report.count_confidence("baja") == 1 and report.count_confidence("alta") == 0
    assert sum(report.core_histogram) == 2
    assert report.non_road_histogram[4] == 2  # 0,40 en las dos evaluables
