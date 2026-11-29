"""Tests del dominio de la señal de ocupación de la franja (historia #241, ADR 0071)."""

import math

import pytest

from parcel_intel.domain.sigpac_enclosure import KNOWN_SIGPAC_USE_CODES
from parcel_intel.domain.strip_occupation import (
    AGRICULTURAL_USE_CODES,
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    NON_AGRICULTURAL_USE_CODES,
    NOTICE,
    OCCUPATION_TEXT,
    OCCUPATION_THRESHOLD,
    OccupationAssessment,
    StripCover,
    UseArea,
    assess_occupation,
    confidence_band,
    fraction_histogram,
    use_class,
)


def test_tablas_de_usos_disjuntas_y_cubren_los_codigos_conocidos() -> None:
    assert not AGRICULTURAL_USE_CODES & NON_AGRICULTURAL_USE_CODES
    assert AGRICULTURAL_USE_CODES | NON_AGRICULTURAL_USE_CODES == KNOWN_SIGPAC_USE_CODES
    assert len(AGRICULTURAL_USE_CODES | NON_AGRICULTURAL_USE_CODES) == 21


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("TA", "agricola"),
        ("IV", "agricola"),
        ("CA", "no_agricola"),
        ("PR", "no_agricola"),
        ("FF", "sin_clasificar"),
        ("", "sin_clasificar"),
        ("ta", "sin_clasificar"),
    ],
)
def test_use_class(code: str, expected: str) -> None:
    assert use_class(code) == expected


def test_umbrales_ordenados() -> None:
    assert 0 < OCCUPATION_THRESHOLD < MEDIUM_CONFIDENCE_FRACTION < HIGH_CONFIDENCE_FRACTION <= 1
    assert MIN_PIECE_AREA_M2 > 0


@pytest.mark.parametrize(
    ("fraction", "band"),
    [
        (0.50, "baja"),
        (0.6499, "baja"),
        (0.65, "media"),
        (0.7999, "media"),
        (0.80, "alta"),
        (1.0, "alta"),
    ],
)
def test_confidence_band_en_los_bordes(fraction: float, band: str) -> None:
    assert confidence_band(fraction) == band


@pytest.mark.parametrize(
    "kwargs",
    [
        {"strip_area_m2": -1.0, "by_use": ()},
        {"strip_area_m2": math.nan, "by_use": ()},
        {"strip_area_m2": 100.0, "by_use": (UseArea("TA", -1.0),)},
        {"strip_area_m2": 100.0, "by_use": (UseArea("TA", math.inf),)},
        {"strip_area_m2": 100.0, "by_use": (UseArea("TA", 60.0), UseArea("OV", 50.0))},
        {"strip_area_m2": 100.0, "by_use": (UseArea("TA", 10.0), UseArea("OV", 10.0))},
        {"strip_area_m2": 100.0, "by_use": (UseArea("TA", 10.0), UseArea("TA", 10.0))},
    ],
)
def test_strip_cover_rechaza_un_contrato_roto(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        StripCover(**kwargs)  # type: ignore[arg-type]


def test_strip_cover_admite_redondeo_dentro_de_la_tolerancia() -> None:
    cover = StripCover(1000.0, (UseArea("TA", 1000.0 + 1e-7),))
    result = assess_occupation(cover)
    assert result.agricultural_fraction == 1.0
    assert result.uncovered_fraction == 0.0


def test_astilla_no_evaluable_sin_fracciones() -> None:
    result = assess_occupation(StripCover(499.0, (UseArea("TA", 499.0),)))
    assert result.outcome == "no_evaluable"
    assert result.reason is not None and "499" in result.reason
    assert result.agricultural_fraction is None and result.confidence is None


def test_area_cero_no_evaluable() -> None:
    assert assess_occupation(StripCover(0.0, ())).outcome == "no_evaluable"


def test_area_minima_justa_es_evaluable() -> None:
    result = assess_occupation(StripCover(MIN_PIECE_AREA_M2, ()))
    assert result.outcome == "sin_indicio"
    assert result.uncovered_fraction == 1.0


def test_indicio_justo_en_el_umbral_con_usos_ordenados() -> None:
    cover = StripCover(
        1000.0,
        (UseArea("CA", 100.0), UseArea("FF", 50.0), UseArea("OV", 250.0), UseArea("TA", 250.0)),
    )
    result = assess_occupation(cover)
    assert result.outcome == "indicio"
    assert result.confidence == "baja"
    assert result.agricultural_fraction == pytest.approx(0.5)
    assert result.non_agricultural_fraction == pytest.approx(0.1)
    assert result.unclassified_fraction == pytest.approx(0.05)
    assert result.uncovered_fraction == pytest.approx(0.35)
    # Empate de fracción: por código asc; nunca aparecen usos no agrícolas.
    assert [s.use_code for s in result.agricultural_uses] == ["OV", "TA"]


def test_bajo_el_umbral_sin_indicio_con_fracciones() -> None:
    result = assess_occupation(StripCover(1000.0, (UseArea("PR", 501.0), UseArea("TA", 499.0))))
    assert result.outcome == "sin_indicio"
    assert result.confidence is None
    assert result.agricultural_fraction == pytest.approx(0.499)


def test_sin_clasificar_nunca_cuenta_como_agricola() -> None:
    result = assess_occupation(StripCover(1000.0, (UseArea("", 400.0), UseArea("FF", 600.0))))
    assert result.outcome == "sin_indicio"
    assert result.agricultural_fraction == 0.0
    assert result.unclassified_fraction == pytest.approx(1.0)
    assert result.agricultural_uses == ()


def test_fraction_histogram_incluye_el_uno_en_la_ultima_decima() -> None:
    assessments = (
        OccupationAssessment("sin_indicio", agricultural_fraction=0.0),
        OccupationAssessment("sin_indicio", agricultural_fraction=0.0999),
        OccupationAssessment("indicio", agricultural_fraction=0.5),
        OccupationAssessment("indicio", agricultural_fraction=1.0),
        OccupationAssessment("indicio", agricultural_fraction=0.95),
        OccupationAssessment("no_evaluable", reason="astilla"),
    )
    assert fraction_histogram(assessments) == (2, 0, 0, 0, 0, 1, 0, 0, 0, 2)


@pytest.mark.parametrize("text", [OCCUPATION_TEXT, NOTICE])
def test_textos_son_indicio_a_verificar_sin_palabras_vetadas(text: str) -> None:
    lowered = text.lower()
    assert "verificar" in lowered and "dictamen" in lowered
    for word in ("ilegal", "invasión", "usurpación", "ocupación ilegal"):
        assert word not in lowered
