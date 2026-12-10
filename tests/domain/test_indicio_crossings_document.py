"""`cruces_backoffice@1` (historia #746): documento y barrera."""

from typing import Any

from parcel_intel.domain.indicio_crossings_document import (
    crossings_index_problems,
    indicio_crossings_problems,
)

CRUCE: dict[str, Any] = {
    "indicio": "a1b2c3d4e5f60718",
    "via": None,
    "km": [],
    "metros": 40,
    "punto": [-3.4, 40.1],
    "tramos": [],
}
GOOD: dict[str, Any] = {
    "esquema": "cruces_backoffice@1",
    "municipio": "28043",
    "nombre_municipio": "Colmenar de Oreja",
    "regla": {"metodo": "retirada_trozos@2", "umbral_m": 25.0, "clases_planeamiento": ["x"]},
    "cruces": [CRUCE],
}
INDEX: dict[str, Any] = {"municipio": "28043", "indicios": []}


def test_documento_valido_y_casado_con_su_indice() -> None:
    assert indicio_crossings_problems(GOOD) == []
    assert crossings_index_problems(GOOD, INDEX) == []


def test_no_objeto_y_claves_que_faltan_o_sobran() -> None:
    assert indicio_crossings_problems([]) == ["documento: debe ser un objeto"]
    bad = {**GOOD, "extra": 1}
    del bad["regla"]
    assert indicio_crossings_problems(bad) == [
        "extra: clave fuera de la lista blanca",
        "regla: falta",
    ]


def test_bool_no_es_entero_ni_numero() -> None:
    cruce = {**CRUCE, "metros": True, "punto": [True, 40.1]}
    assert len(indicio_crossings_problems({**GOOD, "cruces": [cruce]})) == 2


def test_tramo_fuera_del_indice() -> None:
    cruce = {**CRUCE, "tramos": ["ffffffffffffffff"]}
    found = crossings_index_problems({**GOOD, "cruces": [cruce]}, INDEX)
    assert found == ["cruces.json: cruces[0].tramos[0]: no está en el índice"]
