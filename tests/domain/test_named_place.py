from datetime import date

import pytest

from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NAMED_PLACE_CARD,
    NAMED_PLACE_TEXT_VALIDATION,
    PROXIMITY_THRESHOLD_M,
    NamedPlaceClassError,
    NamedPlacePoint,
    classify,
    compute_named_place_text_hash,
    is_near_trails,
    leading_term,
    named_place_text_fingerprint,
    named_place_texts_approved,
    nearest_trail_distance,
)
from parcel_intel.domain.public_card import TextValidation
from tests.named_place_support import CONSTRUCCION, HIDRONIMO, record


@pytest.mark.parametrize(
    ("label", "clazz", "expected"),
    [
        ("Fuente de Arriba", HIDRONIMO, "fuente"),
        ("Manantial del Rey", HIDRONIMO, "manantial"),
        ("Pozo", HIDRONIMO, "pozo"),
        ("Puente de la Reina", CONSTRUCCION, "puente"),
        ("Pontón de Abajo", CONSTRUCCION, "puente"),
        ("Puentecillo Roto", CONSTRUCCION, "puente"),
        ("fuente de arriba", HIDRONIMO, "etiqueta_fuera_de_lista"),
        ("Ponton Viejo", CONSTRUCCION, "etiqueta_fuera_de_lista"),
        (" Fuente de Arriba", HIDRONIMO, "etiqueta_fuera_de_lista"),
        ("Pozos Nuevos", HIDRONIMO, "etiqueta_fuera_de_lista"),
        ("Fuentecilla", HIDRONIMO, "etiqueta_fuera_de_lista"),
        ("Puente de la Reina", HIDRONIMO, "etiqueta_fuera_de_lista"),
        ("Fuente de Arriba", CONSTRUCCION, "etiqueta_fuera_de_lista"),
        ("", HIDRONIMO, "etiqueta_fuera_de_lista"),
    ],
)
def test_clasifica_por_palabra_inicial_exacta(
    label: str, clazz: tuple[str, str], expected: str
) -> None:
    assert classify(record("1", label, 0.0, 0.0, clazz)) == expected


def test_una_clase_bien_formada_distinta_es_clase_no_admitida() -> None:
    assert classify(record("1", "Fuente X", 0, 0, ("3.3.2", "Camino y vía pecuaria"))) == (
        "clase_no_admitida"
    )


@pytest.mark.parametrize(
    "clazz",
    [
        ("5.", "Hidrónimo puntual"),
        ("abc", "Hidrónimo puntual"),
        ("", "Hidrónimo puntual"),
        ("5.5", ""),
        ("5.5", "   "),
        ("5.5", "Construcción/instalación abierta"),
        ("2.2.1", "Hidrónimo puntual"),
        ("3.3.2", "Hidrónimo puntual"),
        ("5.5", "Otra cosa"),
    ],
)
def test_codigo_mal_formado_tipo_vacio_o_pareja_incoherente_fallan(clazz: tuple[str, str]) -> None:
    with pytest.raises(NamedPlaceClassError) as error:
        classify(record("77", "Fuente del Tío Prueba", 0.0, 0.0, clazz))
    assert "Tío Prueba" not in str(error.value)
    assert "77" in str(error.value)


def test_leading_term() -> None:
    assert leading_term("Fuente de Arriba") == "Fuente"
    assert leading_term("Fuente") == "Fuente"
    assert leading_term(" Fuente") == ""


def test_el_registro_no_muestra_la_etiqueta() -> None:
    assert "Tío" not in repr(record("1", "Fuente del Tío Prueba", 0, 0))


def test_distancia_cero_dentro_de_la_franja_y_borde() -> None:
    strip = Geometry(
        rings=(((0.0, 0.0), (100.0, 0.0), (100.0, 10.0), (0.0, 10.0), (0.0, 0.0)),), srid=25830
    )
    assert nearest_trail_distance((50.0, 5.0), [strip]) == 0.0
    assert nearest_trail_distance((50.0, 20.0), [strip]) == pytest.approx(10.0)


def test_distancia_ignora_formas_sin_segmentos_y_none_sin_ninguna() -> None:
    empty = Geometry(rings=(), srid=25830)
    single = MultiLineGeometry(lines=(((1.0, 1.0),),), srid=25830)
    line = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    assert nearest_trail_distance((0.0, 5.0), [empty, single]) is None
    assert nearest_trail_distance((0.0, 5.0), []) is None
    assert nearest_trail_distance((0.0, 5.0), [empty, line]) == pytest.approx(5.0)


def test_prefiltro_por_caja_no_cambia_el_resultado_dentro_del_umbral() -> None:
    line = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    for y in (0.0, 150.0, 200.0, 201.0, 5000.0):
        plain = nearest_trail_distance((50.0, y), [line])
        filtered = nearest_trail_distance((50.0, y), [line], within_m=PROXIMITY_THRESHOLD_M)
        assert is_near_trails(plain) == is_near_trails(filtered)
        if is_near_trails(plain):
            assert plain == filtered


def test_umbral_incluye_exactamente_200_m() -> None:
    assert PROXIMITY_THRESHOLD_M == 200.0
    assert is_near_trails(0.0) and is_near_trails(200.0)
    assert not is_near_trails(200.01) and not is_near_trails(None)


def test_los_cuatro_motivos_de_descarte_en_orden() -> None:
    assert DISCARD_REASONS == (
        "fuera_del_termino",
        "clase_no_admitida",
        "etiqueta_fuera_de_lista",
        "lejos_de_trazados",
    )


def test_punto_publicable_valida_invariantes() -> None:
    base = {
        "identifier": "1",
        "subtype": "fuente",
        "class_code": "5.5",
        "source_tag": "MITMA.IGN.BTN25",
        "record_date": date(2023, 7, 5),
        "point": (1.0, 2.0),
        "distance_m": 0.0,
    }
    NamedPlacePoint(**base)  # type: ignore[arg-type]
    for change in (
        {"identifier": "a1"},
        {"subtype": "puente"},
        {"class_code": "3.3.2"},
        {"source_tag": " "},
        {"point": (float("nan"), 2.0)},
        {"distance_m": -1.0},
    ):
        with pytest.raises(ValueError, match="lugar|dígitos"):
            NamedPlacePoint(**{**base, **change})  # type: ignore[arg-type]


def test_la_marca_vigente_casa_con_la_ficha_aprobada() -> None:
    """#632: la huella es la de `FICHA|<texto>`; cambiar una letra de la ficha la rompe."""
    assert named_place_text_fingerprint() == f"FICHA|{NAMED_PLACE_CARD}"
    assert NAMED_PLACE_TEXT_VALIDATION.text_hash == compute_named_place_text_hash()
    assert named_place_texts_approved()
    stale = TextValidation(date(2026, 12, 5), "https://example.invalid", "0" * 64)
    assert not named_place_texts_approved(stale)
