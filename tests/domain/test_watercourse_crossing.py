"""Tests unitarios de la señal `cruce_cauce@1` (historia #1009, ADR 0169)."""

from datetime import date

import pytest

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.watercourse_crossing import (
    MIN_INSIDE_FRACTION,
    MIN_INSIDE_M,
    THRESHOLDS_VALIDATED,
    WATERCOURSE_CROSSING_METHOD,
    InvalidWatercourseCrossingError,
    StretchWatercourseCrossing,
    WatercourseCrossingAssessment,
    WatercourseZone,
    WatercourseZones,
    classify_stretch,
    dominant_watercourse,
    is_watercourse_crossing,
)

SQUARE = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
SHA = "a" * 64


def _zones(*names: str | None) -> WatercourseZones:
    return WatercourseZones(
        municipality_code="28043",
        zones=tuple(WatercourseZone(name, (SQUARE,)) for name in names),
        sha256=SHA,
        source="idee-watercourse",
        downloaded_on=date(2026, 11, 29),
        licence="CC BY 4.0",
    )


def _lengths(union: float, *per_zone: float) -> LineAreaLengths:
    return LineAreaLengths(per_zone=tuple(per_zone), union=union)


def test_metodo_y_umbrales_validados_por_el_fundador() -> None:
    assert WATERCOURSE_CROSSING_METHOD == "cruce_cauce@1"
    assert (MIN_INSIDE_FRACTION, MIN_INSIDE_M) == (0.5, 50.0)
    assert THRESHOLDS_VALIDATED is True  # los validó el fundador el 2026-12-25 (#1011)


@pytest.mark.parametrize(
    ("fraction", "inside", "expected"),
    [
        (0.5, 50.0, True),  # los dos exactos marcan
        (0.49, 60.0, False),
        (0.9, 49.9, False),
        (0.5, 49.9, False),
        (1.0, 50.0, True),
    ],
)
def test_bordes_de_los_umbrales(fraction: float, inside: float, expected: bool) -> None:
    assert is_watercourse_crossing(fraction, inside) is expected


def test_classify_en_los_bordes_con_longitudes_reales() -> None:
    zones = _zones("Río A")
    exact = classify_stretch("t1", 100.0, _lengths(50.0, 50.0), zones)
    assert (exact.status, exact.fraction, exact.inside_m) == ("cruce_cauce", 0.5, 50.0)
    assert classify_stretch("t1", 100.0, _lengths(49.9, 49.9), zones).status == "no"
    assert classify_stretch("t1", 1000.0, _lengths(490.0, 490.0), zones).status == "no"
    long_enough = classify_stretch("t1", 1000.0, _lengths(500.0, 500.0), zones)
    assert long_enough.status == "cruce_cauce"
    assert long_enough.watercourse == "Río A"


def test_lo_de_dentro_no_pasa_de_la_longitud() -> None:
    result = classify_stretch("t1", 100.0, _lengths(100.0000001, 100.0000001), _zones("Río A"))
    assert result.inside_m == 100.0
    assert result.fraction == 1.0


def test_un_tramo_corto_dentro_es_no() -> None:
    result = classify_stretch("t1", 30.0, _lengths(30.0, 30.0), _zones("Río A"))
    assert result.status == "no"
    assert result.fraction == 1.0
    assert result.watercourse is None


def test_sin_capa_y_sin_linea_son_sin_datos() -> None:
    without_layer = classify_stretch("t1", 120.0, None, None)
    assert (without_layer.status, without_layer.reason) == ("sin_datos", "sin_capa")
    assert without_layer.inside_m is None and without_layer.fraction is None
    assert without_layer.length_m == 120.0
    without_line = classify_stretch("t1", 0.0, _lengths(0.0, 0.0), _zones("Río A"))
    assert (without_line.status, without_line.reason) == ("sin_datos", "sin_linea")


def test_el_dominante_es_el_de_mas_metros() -> None:
    zones = _zones("Arroyo B", "Río A")
    assert dominant_watercourse((10.0, 80.0), zones.zones) == "Río A"
    assert dominant_watercourse((0.0, 0.0), zones.zones) is None


def test_empate_gana_el_nombre_menor_y_sin_nombre_va_despues() -> None:
    zones = _zones("Arroyo B", "Río A", None)
    assert dominant_watercourse((40.0, 40.0, 40.0), zones.zones) == "Arroyo B"
    assert dominant_watercourse((0.0, 40.0, 40.0), zones.zones) == "Río A"
    assert dominant_watercourse((0.0, 0.0, 40.0), zones.zones) is None  # sin nombre


def test_medidas_incoherentes_fallan() -> None:
    with pytest.raises(ValueError, match="una medida por zona"):
        classify_stretch("t1", 100.0, _lengths(10.0, 10.0, 0.0), _zones("Río A"))
    with pytest.raises(ValueError, match="negativa"):
        classify_stretch("t1", 100.0, _lengths(-1.0, 0.0), _zones("Río A"))


def test_las_zonas_van_ordenadas_y_sin_repetir() -> None:
    _zones("Arroyo B", "Río A", None)
    with pytest.raises(InvalidWatercourseCrossingError, match="fuera de orden"):
        _zones(None, "Río A")
    with pytest.raises(InvalidWatercourseCrossingError, match="mismo nombre"):
        _zones("Río A", "Río A")
    with pytest.raises(InvalidWatercourseCrossingError):
        WatercourseZone("   ", (SQUARE,))
    with pytest.raises(InvalidWatercourseCrossingError):
        WatercourseZone("Río A", ())


def test_invariantes_del_registro() -> None:
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", "sin_capa", 10.0, 1.0, 0.1, None)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "sin_datos", "sin_capa", 10.0, 1.0, 0.1, None)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", None, 10.0, 1.0, 0.1, "Río A")


def test_recuento_con_las_tres_claves() -> None:
    stretches = (
        classify_stretch("a", 100.0, _lengths(100.0, 100.0), _zones("Río A")),
        classify_stretch("b", 100.0, _lengths(0.0, 0.0), _zones("Río A")),
    )
    assessment = WatercourseCrossingAssessment("28043", _zones("Río A"), SHA, stretches)
    assert assessment.counts() == {"cruce_cauce": 1, "no": 1, "sin_datos": 0}
    with pytest.raises(InvalidWatercourseCrossingError):
        WatercourseCrossingAssessment("28001", _zones("Río A"), SHA, stretches)
