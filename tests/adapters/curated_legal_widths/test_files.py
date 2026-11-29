"""Lector de `curated/vias_pecuarias/<ine>/anchuras.json` (historia #283). Todas las
mutaciones parten del documento sintético de `tests/legal_width_support.py`."""

from collections.abc import Callable
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.domain.legal_width import LegalWidth
from parcel_intel.ports.errors import LegalWidthCatalogFileError
from tests.legal_width_support import SENTINEL, document, orders, trails, write_catalog

Doc = dict[str, object]


def _error(tmp_path: Path, doc: Doc | str) -> str:
    if isinstance(doc, str):
        path = tmp_path / "28180" / "anchuras.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(doc, encoding="utf-8")
    else:
        write_catalog(tmp_path, doc)
    with pytest.raises(LegalWidthCatalogFileError) as excinfo:
        CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    message = str(excinfo.value)
    assert SENTINEL not in message
    assert "anchuras.json" in message
    return message


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert CuratedLegalWidthCatalog(tmp_path).get_catalog("28043") is None


def test_fichero_valido(tmp_path: Path) -> None:
    write_catalog(tmp_path, document())
    catalog = CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    assert catalog is not None
    assert [t.name for t in catalog.trails] == [
        "Vereda del Cañuelo",
        "Vereda de las Asperillas",
        "Colada Toledana",
    ]
    assert catalog.trails[1].widths == (
        LegalWidth(1, "fijada_en_orden", 33.43),
        LegalWidth(2, "sin_anchura_en_orden"),
    )
    assert catalog.trails[2].widths == (LegalWidth(1, "variable_con_minimo", None, 6.0),)
    assert catalog.trails[0].idem_trail_code is None


def test_cd_vp_idem_opcional(tmp_path: Path) -> None:
    doc = document()
    trails(doc)[0]["cd_vp_idem"] = "2818001"
    write_catalog(tmp_path, doc)
    catalog = CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    assert catalog is not None and catalog.trails[0].idem_trail_code == "2818001"


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        CuratedLegalWidthCatalog(tmp_path).get_catalog("../x")


def _set(getter: Callable[[Doc], list[dict[str, object]]], i: int, key: str, value: object):  # type: ignore[no-untyped-def]
    def mutate(doc: Doc) -> None:
        getter(doc)[i][key] = value

    return mutate


def _drop(getter: Callable[[Doc], list[dict[str, object]]], i: int, key: str):  # type: ignore[no-untyped-def]
    def mutate(doc: Doc) -> None:
        getter(doc)[i].pop(key)

    return mutate


def _top(key: str, value: object):  # type: ignore[no-untyped-def]
    def mutate(doc: Doc) -> None:
        doc[key] = value

    return mutate


def _dup_first_order(doc: Doc) -> None:
    orders(doc)[1] = dict(orders(doc)[0])


def _width(i: int, value: object):  # type: ignore[no-untyped-def]
    def mutate(doc: Doc) -> None:
        trails(doc)[i]["anchuras"] = value

    return mutate


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (_top("municipio", SENTINEL), "municipio no coincide"),
        (_top(SENTINEL, 1), "1 claves desconocidas"),
        (_top("ordenes", []), "ordenes debe ser una lista no vacía"),
        (_top("vias", SENTINEL), "vias debe ser una lista no vacía"),
        (_drop(orders, 0, "id"), "orden 1: falta id"),
        (_set(orders, 0, "id", SENTINEL), "orden 1: id no cumple"),
        (_dup_first_order, "orden 2: id repetido"),
        (_set(orders, 0, "tipo", SENTINEL), "orden 1: tipo no reconocido"),
        (_set(orders, 0, "fecha_orden", SENTINEL), "orden 1: fecha_orden no es una fecha ISO"),
        (_set(orders, 0, "fecha_descarga", "1960-01-01"), "orden 1: fecha_descarga es anterior"),
        (_set(orders, 0, "url_ficha", SENTINEL), "orden 1: url_ficha no es la ficha"),
        (_set(orders, 0, "url_pdf", SENTINEL), "orden 1: url_pdf no es un PDF"),
        (_set(orders, 0, "atribucion", SENTINEL), "orden 1: atribucion no es la del BOE"),
        (_set(orders, 0, "frase_deslinde", SENTINEL), "orden 1: frase_deslinde debe ser"),
        (_set(orders, 0, SENTINEL, 1), "orden 1: 1 claves desconocidas"),
        (_drop(trails, 1, "nombre"), "vía 2: falta nombre"),
        (_set(trails, 1, "nombre", "  "), "vía 2: nombre debe ser texto no vacío"),
        (_drop(trails, 1, "anchuras"), "vía 2: falta anchuras"),
        (_set(trails, 1, "cd_vp_idem", SENTINEL), "vía 2: cd_vp_idem no tiene la forma"),
        (_set(trails, 0, "nombre", "Vereda de las Esperillas"), None),
        (_width(0, []), "vía 1: anchuras debe ser una lista no vacía"),
        (
            _width(0, [{"tramo": 1, "estado": "pendiente_de_deslinde"}]),
            "vía 1, anchura 1: falta metros",
        ),
        (
            _width(0, [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": SENTINEL}]),
            "vía 1, anchura 1: metros debe ser un número",
        ),
        (
            _width(0, [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": True}]),
            "vía 1, anchura 1: metros debe ser un número",
        ),
        (
            _width(
                0,
                [
                    {
                        "tramo": 1,
                        "estado": "pendiente_de_deslinde",
                        "metros": 20.89,
                        "minimo_metros": 6,
                    }
                ],
            ),
            "vía 1, anchura 1: 1 claves desconocidas",
        ),
        (
            _width(0, [{"tramo": "1", "estado": "pendiente_de_deslinde", "metros": 20.89}]),
            "vía 1, anchura 1: tramo debe ser un entero",
        ),
        (
            _width(0, [{"tramo": 2, "estado": "pendiente_de_deslinde", "metros": 20.89}]),
            "vía 1: los tramos deben ser 1..n",
        ),
        (
            _width(0, [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": 20.891}]),
            "vía 1, anchura 1: metres lleva más de dos decimales",
        ),
        (
            _width(2, [{"tramo": 1, "estado": "variable_con_minimo", "metros": 6}]),
            "vía 3, anchura 1: falta minimo_metros; 1 claves desconocidas",
        ),
        (
            _width(1, [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": 33.43}]),
            "vía 2: pendiente_de_deslinde exige",
        ),
    ],
)
def test_rechazos_sin_repetir_valores(tmp_path: Path, mutate, expected: str | None) -> None:  # type: ignore[no-untyped-def]
    doc = document()
    mutate(doc)
    if expected is None:
        # Nombre repetido entre órdenes distintas: válido (la asociación dará `ambigua`).
        write_catalog(tmp_path, doc)
        assert CuratedLegalWidthCatalog(tmp_path).get_catalog("28180") is not None
        return
    assert expected in _error(tmp_path, doc)


def test_orden_que_ninguna_via_cita(tmp_path: Path) -> None:
    doc = document()
    for trail in trails(doc):
        trail["orden"] = "BOE-A-1974-44786"
    trails(doc)[0]["anchuras"] = [{"tramo": 1, "estado": "fijada_en_orden", "metros": 20.89}]
    assert "orden 1: ninguna vía la cita" in _error(tmp_path, doc)


def test_nombre_repetido_en_la_misma_orden(tmp_path: Path) -> None:
    doc = document()
    trails(doc)[2]["nombre"] = "VEREDA DE LAS ASPERILLAS"
    assert "mismo nombre normalizado" in _error(tmp_path, doc)


def test_json_roto_no_utf8_y_referencia_catastral(tmp_path: Path) -> None:
    assert "no es JSON válido (línea 1" in _error(tmp_path, "{" + SENTINEL)
    path = tmp_path / "28180" / "anchuras.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(LegalWidthCatalogFileError, match="no es UTF-8"):
        CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    doc = document()
    trails(doc)[0]["nombre"] = "Vereda 28043A00109101"
    message = _error(tmp_path, doc)
    assert "referencia catastral" in message and "28043A00109101" not in message
