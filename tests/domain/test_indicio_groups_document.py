"""`grupos.json` (`grupos_tramos_backoffice@1`, historia #1024, ADR 0170): documento y barreras."""

import copy
from typing import Any

import pytest

from parcel_intel.domain.indicio_containment import ContainedPair, ContainmentAssessment
from parcel_intel.domain.indicio_groups_document import (
    INDICIO_GROUPS_SCHEMA,
    build_indicio_groups,
    indicio_groups_index_problems,
    indicio_groups_problems,
)
from tests.indicio_containment_support import reviewable, tramo_id


def _assessment(*pairs: ContainedPair, ambiguous: int = 0) -> ContainmentAssessment:
    return ContainmentAssessment("28043", tuple(pairs), ambiguous)


def _pair(long: int, short: int, fraction: float = 0.9567, long_m: float = 376.4) -> ContainedPair:
    return ContainedPair(tramo_id(long), tramo_id(short), fraction, long_m, 260.5)


def _document() -> dict[str, Any]:
    items = [reviewable(n) for n in range(1, 5)]
    built = build_indicio_groups(_assessment(_pair(3, 4), _pair(1, 2), ambiguous=2), items)
    assert built is not None
    return built


def test_sin_pares_no_hay_documento() -> None:
    assert build_indicio_groups(_assessment(), [reviewable(1)]) is None


def test_el_documento_lleva_las_claves_del_diseno_en_el_orden_del_indice() -> None:
    document = _document()
    assert list(document) == [
        "esquema",
        "municipio",
        "metodo",
        "umbrales",
        "tramos_ambiguos",
        "grupos",
    ]
    assert document["esquema"] == INDICIO_GROUPS_SCHEMA
    assert document["metodo"] == "tramo_contenido@1"
    assert document["umbrales"] == {
        "fraccion_minima": 0.9,
        "tolerancia_m": 10,
        "longitud_minima_m": 50,
        "proporcion_minima": 0.5,
    }
    assert document["tramos_ambiguos"] == 2
    assert [g["largo"] for g in document["grupos"]] == [tramo_id(1), tramo_id(3)]
    first = document["grupos"][0]
    assert first == {
        "largo": tramo_id(1),
        "corto": tramo_id(2),
        "fraccion": 0.96,
        "longitud_largo_m": 376,
        "longitud_corto_m": 261,
    }


def test_el_documento_es_determinista_y_no_lleva_fecha() -> None:
    assert _document() == _document()
    assert "fecha" not in str(_document())


def test_un_tramo_que_no_esta_en_el_indice_es_un_error_de_programacion() -> None:
    with pytest.raises(ValueError):
        build_indicio_groups(_assessment(_pair(1, 2)), [reviewable(1)])


def test_un_documento_valido_no_da_problemas() -> None:
    assert indicio_groups_problems(_document()) == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(extra=1),
        lambda d: d.pop("umbrales"),
        lambda d: d.update(esquema="otro@1"),
        lambda d: d.update(municipio="2804"),
        lambda d: d.update(metodo="otro@1"),
        lambda d: d["umbrales"].update(tolerancia_m=20),
        lambda d: d["umbrales"].update(extra=1),
        lambda d: d.update(tramos_ambiguos=-1),
        lambda d: d.update(tramos_ambiguos=True),
        lambda d: d.update(grupos=[]),
        lambda d: d.update(grupos={}),
        lambda d: d["grupos"][0].update(largo="no-es-un-id"),
        lambda d: d["grupos"][0].update(corto=d["grupos"][0]["largo"]),
        lambda d: d["grupos"][0].update(fraccion=0.5),
        lambda d: d["grupos"][0].update(fraccion=0.951),
        lambda d: d["grupos"][0].update(longitud_largo_m=0),
        lambda d: d["grupos"][0].update(longitud_corto_m=1.5),
        lambda d: d["grupos"][0].update(nombre="x"),
        lambda d: d["grupos"][1].update(corto=d["grupos"][0]["largo"]),
        lambda d: d["grupos"].append("no es un objeto"),
    ],
)
def test_la_barrera_rechaza_lo_que_se_sale_de_la_lista_blanca(mutate: Any) -> None:
    document = copy.deepcopy(_document())
    mutate(document)
    assert indicio_groups_problems(document) != []


def test_un_documento_que_no_es_un_objeto_se_rechaza() -> None:
    assert indicio_groups_problems([]) == ["documento: debe ser un objeto"]


def test_los_mensajes_no_llevan_valores_ni_claves_colgadas() -> None:
    document = _document()
    document["secreto: 12345"] = "valor-secreto"
    document["grupos"][0]["largo"] = "valor-secreto"
    text = " ".join(indicio_groups_problems(document))
    assert "valor-secreto" not in text and "12345" not in text
    assert "(clave no válida)" in text


def test_casacion_con_el_indice() -> None:
    index: dict[str, Any] = {
        "municipio": "28043",
        "indicios": [{"tramo_id": tramo_id(n)} for n in range(1, 5)],
    }
    assert indicio_groups_index_problems(_document(), index) == []
    other = {**index, "municipio": "28001"}
    assert indicio_groups_index_problems(_document(), other) == [
        "grupos.json: municipio: no casa con el del índice"
    ]
    short = {**index, "indicios": index["indicios"][:3]}
    assert indicio_groups_index_problems(_document(), short) == [
        "grupos.json: grupos[1].corto: no está en el índice"
    ]
