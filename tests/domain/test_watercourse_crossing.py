"""Tests unitarios de la señal `cruce_cauce@2` (historias #1009 y #1021, ADR 0169 y 0170)."""

from datetime import date

import pytest

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.line_area_traversal import LineAreaTraversal
from parcel_intel.domain.watercourse_crossing import (
    MIN_INSIDE_FRACTION,
    MIN_INSIDE_M,
    THRESHOLDS_VALIDATED,
    TRANSVERSAL_BAND_M,
    TRANSVERSAL_MAX_LENGTH_M,
    TRANSVERSAL_MIN_BAND_FRACTION,
    TRANSVERSAL_MIN_LENGTH_M,
    WATERCOURSE_CROSSING_METHOD,
    InvalidWatercourseCrossingError,
    StretchWatercourseCrossing,
    WatercourseCrossingAssessment,
    WatercourseZone,
    WatercourseZones,
    classify_stretch,
    dominant_watercourse,
    is_transversal_crossing,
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
    assert WATERCOURSE_CROSSING_METHOD == "cruce_cauce@2"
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
        StretchWatercourseCrossing("t1", "no", "sin_capa", 10.0, 1.0, 0.1, None, None, 1.0)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "sin_datos", "sin_capa", 10.0, 1.0, 0.1, None, None, None)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", None, 10.0, 1.0, 0.1, "Río A", None, 1.0)


def test_recuento_con_las_tres_claves() -> None:
    stretches = (
        classify_stretch("a", 100.0, _lengths(100.0, 100.0), _zones("Río A")),
        classify_stretch("b", 100.0, _lengths(0.0, 0.0), _zones("Río A")),
    )
    assessment = WatercourseCrossingAssessment("28043", _zones("Río A"), SHA, stretches)
    assert assessment.counts() == {"cruce_cauce": 1, "no": 1, "sin_datos": 0}
    with pytest.raises(InvalidWatercourseCrossingError):
        WatercourseCrossingAssessment("28001", _zones("Río A"), SHA, stretches)


def test_umbrales_transversales_del_fundador() -> None:
    assert (TRANSVERSAL_BAND_M, TRANSVERSAL_MIN_BAND_FRACTION) == (150.0, 0.9)
    assert (TRANSVERSAL_MIN_LENGTH_M, TRANSVERSAL_MAX_LENGTH_M) == (100.0, 1000.0)


@pytest.mark.parametrize(
    ("length", "band", "crosses", "expected"),
    [
        (100.0, 100.0, True, True),  # 100 m y fracción 1
        (99.9, 99.9, True, False),  # por debajo de 100 m
        (1000.0, 900.0, True, True),  # 1 km y 0,9 exactos
        (1000.1, 1000.1, True, False),  # por encima de 1 km
        (500.0, 449.9, True, False),  # por debajo de 0,9
        (500.0, 500.0, False, False),  # no cruza
    ],
)
def test_is_transversal_crossing_bordes_inclusivos(
    length: float, band: float, crosses: bool, expected: bool
) -> None:
    assert is_transversal_crossing(length, band, crosses) is expected


def test_classify_transversal_con_cauce_dominante_y_metros_de_banda() -> None:
    zones = _zones("Río A", "Río B")
    result = classify_stretch(
        "t1", 260.0, _lengths(30.0, 10.0, 20.0), zones, LineAreaTraversal(260.0, True)
    )
    assert (result.status, result.kind, result.watercourse) == (
        "cruce_cauce",
        "transversal",
        "Río B",
    )
    assert result.band_m == 260.0 and result.inside_m == 30.0


def test_classify_gana_a_lo_largo_sobre_transversal() -> None:
    result = classify_stretch(
        "t1", 100.0, _lengths(60.0, 60.0), _zones("Río A"), LineAreaTraversal(100.0, True)
    )
    assert (result.kind, result.inside_m, result.fraction) == ("a_lo_largo", 60.0, 0.6)


def test_classify_sin_cruce_o_sin_traversal_es_no() -> None:
    zones = _zones("Río A")
    no_cross = classify_stretch(
        "t1", 260.0, _lengths(30.0, 30.0), zones, LineAreaTraversal(260.0, False)
    )
    assert (no_cross.status, no_cross.kind, no_cross.band_m) == ("no", None, 260.0)
    assert classify_stretch("t1", 260.0, _lengths(30.0, 30.0), zones).kind is None


def test_classify_recorta_banda_a_los_limites() -> None:
    zones = _zones("Río A")
    over = classify_stretch(
        "t1", 200.0, _lengths(30.0, 30.0), zones, LineAreaTraversal(250.0, True)
    )
    assert over.band_m == 200.0
    under = classify_stretch("t1", 200.0, _lengths(30.0, 30.0), zones, LineAreaTraversal(5.0, True))
    assert under.band_m == 30.0 and under.kind is None


def test_invariantes_de_tipo_y_banda() -> None:
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", None, 10.0, 1.0, 0.1, None, "transversal", 1.0)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "cruce_cauce", None, 10.0, 1.0, 0.1, None, None, 1.0)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", None, 10.0, 5.0, 0.5, None, None, 4.0)
    with pytest.raises(InvalidWatercourseCrossingError):
        StretchWatercourseCrossing("t1", "no", None, 10.0, 5.0, 0.5, None, None, 11.0)
    with pytest.raises(ValueError):
        LineAreaTraversal(-1.0, False)
