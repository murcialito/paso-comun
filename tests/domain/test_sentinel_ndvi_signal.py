"""Dominio de la señal de NDVI de Sentinel-2 por tramo (historia #954, ADR 0165)."""

import math
from datetime import date, timedelta

import pytest

from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sentinel_ndvi_signal import (
    NdviSceneRef,
    SceneReading,
    StretchFootprint,
    assess_stretch,
    no_data_reading,
    pixels_in_bbox,
    scene_reading,
    signature_status,
)

PROVENANCE = Provenance("sentinel-2-l2a (sintético)", "https://example.invalid/x", date(2026, 1, 1))
STRIP = frozenset((i, j) for i in range(10) for j in range(2))  # 20 píxeles
NEIGHBOUR = frozenset((i, j) for i in range(10) for j in range(-3, -1))  # 20 píxeles
FOOTPRINT = StretchFootprint(
    strip_area_m2=2000.0, strip_pixels=STRIP, neighbour_pixels=NEIGHBOUR, neighbour_parcels=1
)
LENGTH = 100.0  # anchura media 20 m


def _scene(k: int = 0) -> NdviSceneRef:
    return NdviSceneRef(f"S{k:02d}", date(2026, 1, 1) + timedelta(days=k), "28043", PROVENANCE)


def _series(neighbour: list[float], strip_offset: float = 0.0) -> list[SceneReading]:
    return [
        SceneReading(f"S{k:02d}", date(2026, 1, 1) + timedelta(days=k), n + strip_offset, n, 20, 20)
        for k, n in enumerate(neighbour)
    ]


# Sube y baja: p10 y p90 (inclusive) de estas 11 medianas son los valores de las posiciones 1 y 9.
def _curve(low: float, high: float) -> list[float]:
    middle = [low + (high - low) * t / 8 for t in range(1, 8)]
    return [0.0, low, *middle, high, 1.0]


def test_pixels_in_bbox_solo_cuadrados_enteros() -> None:
    pixels = frozenset({(0, 0), (1, 1), (-1, 0), (2, 0), (0, 3)})
    assert pixels_in_bbox(pixels, (0.0, 0.0, 20.0, 20.0)) == {(0, 0), (1, 1)}
    assert pixels_in_bbox(pixels, (0.0, 0.0, 19.9, 20.0)) == {(0, 0)}  # (1, 1) no cabe entero


def test_scene_reading_medianas_y_recuentos() -> None:
    values = {p: 0.4 for p in STRIP} | {p: 0.6 for p in NEIGHBOUR}
    values[(0, 0)] = 0.9  # un valor atípico no mueve la mediana
    reading = scene_reading(_scene(), values, FOOTPRINT)
    assert reading == SceneReading("S00", date(2026, 1, 1), 0.4, 0.6, 20, 20)
    assert reading is not None and math.isclose(reading.difference, -0.2)


@pytest.mark.parametrize(
    ("valid_strip", "valid_neighbour", "counts"),
    [(10, 20, True), (9, 20, False), (20, 10, True), (20, 9, False), (0, 20, False)],
)
def test_scene_reading_regla_del_50_por_ciento_en_cada_grupo(
    valid_strip: int, valid_neighbour: int, counts: bool
) -> None:
    values = {p: 0.4 for p in sorted(STRIP)[:valid_strip]}
    values |= {p: 0.6 for p in sorted(NEIGHBOUR)[:valid_neighbour]}
    assert (scene_reading(_scene(), values, FOOTPRINT) is not None) is counts


def test_scene_reading_sin_pixeles_en_el_grupo() -> None:
    empty = StretchFootprint(0.0, frozenset(), NEIGHBOUR, 1)
    assert scene_reading(_scene(), {p: 0.5 for p in NEIGHBOUR}, empty) is None


@pytest.mark.parametrize(
    ("footprint", "length", "reason"),
    [
        (StretchFootprint(1419.0, STRIP, NEIGHBOUR, 1), 100.0, "franja_estrecha"),  # 14,19 m
        (StretchFootprint(1420.0, STRIP, NEIGHBOUR, 1), 100.0, None),  # 14,2 m
        (
            StretchFootprint(2000.0, frozenset(sorted(STRIP)[:7]), NEIGHBOUR, 1),
            100.0,
            "pocos_pixeles_puros",
        ),
        (StretchFootprint(2000.0, frozenset(sorted(STRIP)[:8]), NEIGHBOUR, 1), 100.0, None),
        (StretchFootprint(2000.0, STRIP, frozenset(), 0), 100.0, "sin_parcelas_colindantes"),
        (
            StretchFootprint(2000.0, STRIP, frozenset(sorted(NEIGHBOUR)[:7]), 1),
            100.0,
            "pocos_pixeles_colindantes",
        ),
        (StretchFootprint(2000.0, STRIP, frozenset(sorted(NEIGHBOUR)[:8]), 1), 100.0, None),
        # prioridad: estrecha antes que pocos píxeles; pocos puros antes que sin parcelas
        (StretchFootprint(10.0, frozenset(), frozenset(), 0), 100.0, "franja_estrecha"),
        (StretchFootprint(2000.0, frozenset(), frozenset(), 0), 100.0, "pocos_pixeles_puros"),
        (StretchFootprint(2000.0, STRIP, NEIGHBOUR, 1), 0.0, "franja_estrecha"),  # sin longitud
    ],
)
def test_ca3_motivos_de_sin_datos_en_orden_de_prioridad(
    footprint: StretchFootprint, length: float, reason: str | None
) -> None:
    result = assess_stretch("ti-1", ("i",), "vp-1", length, footprint, _series(_curve(0.2, 0.6)))
    if reason is None:
        assert result.status != "sin_datos"
    else:
        assert (result.status, result.reason) == ("sin_datos", reason)
        assert result.series == () and result.amplitude is None


def test_ca3_nunca_no_concluyente_ni_sin_contraste_por_falta_de_datos() -> None:
    result = assess_stretch(
        "ti-1", ("i",), "vp-1", LENGTH, StretchFootprint(0.0, STRIP, NEIGHBOUR, 1), []
    )
    assert (result.status, result.reason) == ("sin_datos", "franja_estrecha")


def test_ca5_menos_de_seis_escenas_sin_datos_y_seis_basta() -> None:
    five = assess_stretch(
        "t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series([0.1, 0.9, 0.2, 0.8, 0.3])
    )
    assert (five.status, five.reason) == ("sin_datos", "pocas_escenas")
    assert len(five.series) == 5  # la serie se conserva aunque no baste
    six = assess_stretch(
        "t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series([0.1, 0.9, 0.2, 0.8, 0.3, 0.7])
    )
    assert six.reason is None and six.status != "sin_datos"


def test_ca5_cuatro_estados_con_series_sinteticas() -> None:
    neighbour = _curve(0.3, 0.8)  # p10 = 0,3, p90 = 0,8: amplitud 0,5
    follows = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series(neighbour, 0.05))
    assert follows.status == "firma_como_colindantes"
    assert follows.amplitude == pytest.approx(0.5)
    assert follows.median_abs_difference == pytest.approx(0.05)
    assert follows.correlation == pytest.approx(1.0)
    flat = _series(neighbour)
    flat = [SceneReading(r.scene_id, r.scene_date, 0.3, r.neighbour_median, 20, 20) for r in flat]
    constant = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, flat)
    assert (constant.status, constant.correlation) == ("firma_distinta", None)  # varianza nula
    inverse = [
        SceneReading(r.scene_id, r.scene_date, 1.0 - r.neighbour_median, r.neighbour_median, 20, 20)
        for r in _series(neighbour)
    ]
    assert (
        assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, inverse).status == "firma_distinta"
    )
    permanent = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series(_curve(0.4, 0.5)))
    assert (permanent.status, permanent.reason) == ("no_concluyente", None)


@pytest.mark.parametrize(
    ("low", "high", "status"),
    [(0.25, 0.5, "firma_como_colindantes"), (0.25, 0.4999, "no_concluyente")],
)
def test_ca5_borde_de_amplitud_en_una_serie(low: float, high: float, status: str) -> None:
    # 11 medianas: p10 = posición 1 y p90 = posición 9 (inclusive); 0,5 - 0,25 = 0,25 exacto.
    result = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series(_curve(low, high)))
    assert result.status == status


@pytest.mark.parametrize(
    ("amplitude", "difference", "correlation", "status"),
    [
        (0.25, 0.10, 0.7, "firma_como_colindantes"),
        (0.2499, 0.0, 1.0, "no_concluyente"),
        (0.25, 0.1001, 1.0, "firma_distinta"),
        (0.25, 0.0, 0.6999, "firma_distinta"),
        (0.25, 0.0, None, "firma_distinta"),
        (0.2499, 0.5, None, "no_concluyente"),
    ],
)
def test_ca5_bordes_de_cada_umbral(
    amplitude: float, difference: float, correlation: float | None, status: str
) -> None:
    assert signature_status(amplitude, difference, correlation) == status


def test_ca5_borde_de_la_diferencia_en_una_serie() -> None:
    neighbour = _curve(0.25, 0.5)
    inside = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series(neighbour, 0.0999))
    outside = assess_stretch("t", ("i",), "vp-1", LENGTH, FOOTPRINT, _series(neighbour, 0.1001))
    assert (inside.status, outside.status) == ("firma_como_colindantes", "firma_distinta")


def test_no_data_reading_vacio_y_con_motivo() -> None:
    reading = no_data_reading("ti-1", ("a", "b"), "vp-1", "sin_capa_vias")
    assert (reading.status, reading.reason, reading.series, reading.mean_width_m) == (
        "sin_datos",
        "sin_capa_vias",
        (),
        None,
    )
    assert reading.indicio_ids == ("a", "b")
