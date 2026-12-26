"""`cruces_backoffice@2` (historia #746): documento y barrera."""

from typing import Any

from parcel_intel.domain.indicio_crossings_document import (
    crossings_index_problems,
    indicio_crossings_problems,
)

CRUCE: dict[str, Any] = {
    "indicio": "a1b2c3d4e5f60718",
    "origen": "planeamiento",
    "via": None,
    "km": [],
    "metros": 40,
    "punto": [-3.4, 40.1],
    "tramos": [],
}
GOOD: dict[str, Any] = {
    "esquema": "cruces_backoffice@2",
    "municipio": "28043",
    "nombre_municipio": "Colmenar de Oreja",
    "regla": {
        "metodo": "retirada_trozos@3",
        "umbral_m": 25.0,
        "umbral_red_ign_m": 5.0,
        "clases_planeamiento": ["x"],
    },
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


# --- Historia #759 (ADR 0133, Diseño §5): cruces de un indicio absorbido por una unión ---


def test_759_el_indicio_absorbido_apunta_al_tramo_unido_y_no_duplica() -> None:
    from parcel_intel.domain.indicio_crossings_document import build_indicio_crossings
    from parcel_intel.domain.infrastructure_crossing import (
        StoredInfrastructureCrossing,
        StoredInfrastructureCrossings,
    )
    from tests.fixtures.indicios_revision import ID_D, INDICIO_D, published_file, reviewables
    from tests.union_support import ABSORBED_INDICIO, united_document

    document = united_document()
    file = published_file(document)
    items = reviewables(document)

    def crossing(indicio: str, km: float = 100.0) -> StoredInfrastructureCrossing:
        return StoredInfrastructureCrossing(
            indicio, "vp-28043001", ((km, km + 40.0),), 40.0, (-3.4, 40.1)
        )

    stored = StoredInfrastructureCrossings(
        "28043",
        "retirada_trozos@2",
        "a" * 64,
        0,
        (
            crossing(INDICIO_D),
            crossing(ABSORBED_INDICIO),  # mismo cruce visto desde la otra fuente: no se repite
            crossing(ABSORBED_INDICIO, km=300.0),  # cruce solo del absorbido: va al tramo unido
            crossing("ffffffffffffffff"),  # indicio retirado entero: sigue con []
        ),
    )
    built = build_indicio_crossings(file, items, stored)
    assert built is not None
    rows = built["cruces"]
    assert isinstance(rows, list)
    assert [(r["indicio"], r["km"], r["tramos"]) for r in rows] == [
        (INDICIO_D, [[100, 140]], [ID_D]),
        (ABSORBED_INDICIO, [[300, 340]], [ID_D]),
        ("ffffffffffffffff", [[100, 140]], []),
    ]
    assert indicio_crossings_problems(built) == []


def test_852_origen_cerrado_y_esquema_arriba() -> None:
    mixto = {**GOOD, "cruces": [CRUCE, {**CRUCE, "origen": "red_ign"}]}
    assert indicio_crossings_problems(mixto) == []
    desconocido = {**GOOD, "cruces": [{**CRUCE, "origen": "otro"}]}
    assert indicio_crossings_problems(desconocido) == ["cruces[0].origen: origen desconocido"]
    assert indicio_crossings_problems({**GOOD, "esquema": "cruces_backoffice@1"}) != []
    sin_origen = {k: v for k, v in CRUCE.items() if k != "origen"}
    assert indicio_crossings_problems({**GOOD, "cruces": [sin_origen]}) == [
        "cruces[0].origen: falta"
    ]


def test_852_el_documento_lleva_el_origen_y_no_filtra_red_ign() -> None:
    from parcel_intel.domain.indicio_crossings_document import build_indicio_crossings
    from parcel_intel.domain.infrastructure_crossing import (
        StoredInfrastructureCrossing,
        StoredInfrastructureCrossings,
    )
    from tests.fixtures.indicios_revision import ID_D, INDICIO_D, published_file, reviewables
    from tests.union_support import united_document

    document = united_document()
    stored = StoredInfrastructureCrossings(
        "28043",
        "retirada_trozos@3",
        "a" * 64,
        0,
        tuple(
            StoredInfrastructureCrossing(
                INDICIO_D, "vp-28043001", ((100.0, 140.0),), 40.0, (-3.4, 40.1), origin=origin
            )
            for origin in ("planeamiento", "red_ign")
        ),
    )
    built = build_indicio_crossings(published_file(document), reviewables(document), stored)
    assert built is not None
    rows = built["cruces"]
    assert isinstance(rows, list)
    assert [(r["origen"], r["tramos"]) for r in rows] == [
        ("planeamiento", [ID_D]),
        ("red_ign", [ID_D]),
    ]
    assert built["regla"]["umbral_red_ign_m"] == 5.0  # type: ignore[index]
    assert indicio_crossings_problems(built) == []


def test_cruce_de_menos_de_un_metro_sigue_siendo_un_intervalo_valido() -> None:
    from parcel_intel.domain.indicio_crossings_document import build_indicio_crossings
    from parcel_intel.domain.infrastructure_crossing import (
        StoredInfrastructureCrossing,
        StoredInfrastructureCrossings,
    )
    from tests.fixtures.indicios_revision import INDICIO_D, published_file, reviewables
    from tests.union_support import united_document

    document = united_document()
    stored = StoredInfrastructureCrossings(
        "28043",
        "retirada_trozos@3",
        "a" * 64,
        0,
        (
            StoredInfrastructureCrossing(
                INDICIO_D, "vp-28043001", ((100.84, 101.12),), 2.98, (-3.4, 40.1), origin="red_ign"
            ),
            StoredInfrastructureCrossing(
                INDICIO_D, "vp-28043001", ((200.0, 240.4),), 40.4, (-3.4, 40.1), origin="red_ign"
            ),
        ),
    )
    built = build_indicio_crossings(published_file(document), reviewables(document), stored)
    assert built is not None
    rows = built["cruces"]
    assert isinstance(rows, list)
    assert [r["km"] for r in rows] == [[[100, 102]], [[200, 240]]]
    assert indicio_crossings_problems(built) == []
