"""Tramos publicados de un indicio (historia #459, ADR 0097)."""

import re
from dataclasses import replace

import pytest

from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain import published_stretches as ps
from parcel_intel.domain.public_card import KIND_LABEL
from tests.marcas import assert_referencia_aprobacion

X, Y = 460000.0, 4436000.0


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (3200, 3900, ("3,2", "3,9")),
        (3249, 3251, ("3,2", "3,3")),
        (0, 9670, ("0,0", "9,7")),
        (3210, 3240, ("3,21", "3,24")),
        (3250, 3349, ("3,25", "3,35")),
        (950, 1049, ("0,95", "1,05")),
        (3201, 3204, ("3,201", "3,204")),
    ],
)
def test_km_text_un_decimal_y_mas_solo_si_coinciden(
    start: int, end: int, expected: tuple[str, str]
) -> None:
    assert ps.km_text(start, end) == expected


def test_km_redondeo_half_up_sin_float() -> None:
    # 3250 m con 1 decimal es 3,3 (half-up), no 3,2 (redondeo bancario).
    assert ps.km_text(3250, 5000) == ("3,3", "5,0")
    assert ps.metres(3249.5) == 3250 and ps.metres(3249.49) == 3249
    assert ps.metres(0.5) == 1 and ps.metres(2.5) == 3


def test_rotulo_con_la_etiqueta_aprobada_de_16_tal_cual() -> None:
    label = ps.stretch_label(3200, 3900, "SOLAPE", "Colmenar de Oreja")
    assert label == f"km 3,2–3,9 · {KIND_LABEL['SOLAPE']} · Colmenar de Oreja"
    assert label == "km 3,2–3,9 · Cobertura parcial entre fuentes · Colmenar de Oreja"


def test_id_publico_de_tramo_determinista_y_solo_con_datos_publicos() -> None:
    first = ps.public_stretch_id("0123456789abcdef", "vp-2804399", 100, 900)
    assert re.fullmatch(r"[0-9a-f]{16}", first)
    assert first == ps.public_stretch_id("0123456789abcdef", "vp-2804399", 100, 900)
    assert first != ps.public_stretch_id("0123456789abcdef", "vp-2804399", 100, 901)
    assert first != ps.public_stretch_id("fedcba9876543210", "vp-2804399", 100, 900)
    assert first != ps.public_stretch_id("0123456789abcdef", "vp-2804398", 100, 900)


def test_textos_aprobados_y_huella() -> None:
    assert ps.stretch_texts_approved()
    assert ps.STRETCH_TEXT_VALIDATION.text_hash == ps.compute_stretch_text_hash()
    assert_referencia_aprobacion(ps.STRETCH_TEXT_VALIDATION.validation_url)


def test_publish_stretch_metros_enteros_y_muy_corto_tal_cual() -> None:
    stretch = st.IndicioStretch(
        stretch_id="ti-" + "a" * 16,
        km_start=3199.5,
        km_end=3230.2,
        length_m=30.7,
        too_short=True,
        municipality_code="28043",
        route_municipalities=("28043",),
        line=((X, Y), (X + 30, Y)),
    )
    published = ps.publish_stretch(stretch, "vp-2804399", "DESPLAZAMIENTO", "Colmenar de Oreja")
    assert (published.km_start_m, published.km_end_m, published.length_m) == (3200, 3230, 30)
    assert published.too_short is True
    assert published.warning == ps.STRETCH_KM_WARNING
    assert published.label.startswith("km 3,20–3,23 · ")
    assert published == replace(published)
