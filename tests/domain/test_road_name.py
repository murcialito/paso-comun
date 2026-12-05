import pytest

from parcel_intel.domain.road_name import (
    ROAD_FILTER_VALIDATED,
    ROAD_NAME_WORDS,
    ROAD_TYPE_NAMES,
    RoadCriterion,
    classify_road,
    is_road_by_name,
    is_road_by_type,
    normalize_road_text,
    normalize_street_type,
    road_name_words,
)


def test_normalize_quita_tildes_mayusculas_y_colapsa_espacios() -> None:
    assert normalize_road_text("  Cañada   MORENA ") == "canada morena"
    assert normalize_road_text("Chinchón") == "chinchon"
    # NFD de entrada (n + tilde combinante) da lo mismo que NFC.
    assert normalize_road_text("Cañada") == "canada"


def test_palabras_separadas_por_puntuacion() -> None:
    assert road_name_words("Camino (Cortijo), del-Monte") == (
        "camino",
        "cortijo",
        "del",
        "monte",
    )
    assert road_name_words("") == ()


@pytest.mark.parametrize(
    ("code", "expected"),
    [("Cmno", "Camino"), ("Cñada", "Cañada"), (" Vreda ", "Vereda"), ("Calle", "Calle")],
)
def test_normalize_street_type(code: str, expected: str) -> None:
    assert normalize_street_type(code) == expected


def test_tipos_de_camino() -> None:
    assert set(ROAD_TYPE_NAMES) == {"Cmno", "Vreda", "Cñada", "Senda", "Crril", "Pista"}
    assert is_road_by_type("Cñada")
    assert not is_road_by_type("C¤ada")  # el texto mal descodificado (Latin-1) no vale
    assert not is_road_by_type("Calle")


def test_palabras_del_nombre_enteras() -> None:
    assert len(ROAD_NAME_WORDS) == 12
    assert is_road_by_name("Camino del Cementerio")
    assert is_road_by_name("CAÑADA REAL")
    assert is_road_by_name("Abrevadero de la Fuente")
    assert not is_road_by_name("Caminos Nuevos")
    assert not is_road_by_name("Calle Mayor")
    assert not is_road_by_name("Senderos")


@pytest.mark.parametrize(
    ("code", "name", "expected"),
    [
        ("Cmno", "Huerta Vieja", RoadCriterion.TYPE),
        ("Cmno", "Cañada Morena", RoadCriterion.TYPE_AND_NAME),
        ("Calle", "Camino del Cementerio", RoadCriterion.NAME),
        ("Calle", "Calle Mayor", None),
        ("Calle", "Caminos Nuevos", None),
    ],
)
def test_classify_road(code: str, name: str, expected: RoadCriterion | None) -> None:
    assert classify_road(code, name) is expected


def test_valores_no_validados() -> None:
    assert ROAD_FILTER_VALIDATED is False
