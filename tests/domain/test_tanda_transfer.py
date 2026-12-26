"""Mapa de traslados de una tanda en revisión — historia #1043, ADR 0175."""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.domain.indicio_package import (
    build_indicio_index,
    build_indicio_package,
    reviewable_indicios,
)
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer
from parcel_intel.domain.review_transfer_elements import indicio_element
from parcel_intel.domain.tanda_transfer import (
    TANDA_NO_TRANSFER_REASONS,
    TANDA_TRANSFER_MAX_BYTES,
    TANDA_TRANSFER_MAX_CHAIN,
    InvalidTandaTransferError,
    compose_tanda_transfers,
    compose_tanda_transfers_counted,
    package_criterion,
    package_transfer_elements,
    serialized_tanda_transfer,
    tanda_transfer_document,
    tanda_transfer_index_problems,
    tanda_transfer_problems,
)
from tests.fixtures import traslados_tanda as fx
from tests.fixtures.backoffice_indicios.generar import (
    ID_B,
    INE,
    discrepancias_document,
    write_published,
)

Document = dict[str, Any]

T_OLD = fx.tramo_id("T-old")
T_NEW = fx.tramo_id("T-new")
U_OLD = fx.tramo_id("U-old")
U_NEW = fx.tramo_id("U-new")
V_OLD = fx.tramo_id("V-old")
INDEX = fx.index(
    [
        fx.Tramo(T_NEW, fx.indicio("T"), fx.sha("T-new")),
        fx.Tramo(U_NEW, fx.indicio("U"), fx.sha("U-new")),
    ],
    code=fx.INE,
)


def _document() -> Document:
    return tanda_transfer_document(
        fx.INE,
        fx.BATCH,
        fx.OLD_CRITERION,
        fx.NEW_CRITERION,
        [
            ReviewTransfer(
                "indicios",
                T_OLD,
                fx.indicio("T"),
                fx.sha("T-old"),
                T_NEW,
                fx.indicio("T"),
                fx.sha("T-new"),
                0.873,
            ),
            ReviewTransfer(
                "indicios",
                U_NEW,
                fx.indicio("U"),
                fx.sha("U-old"),
                U_NEW,
                fx.indicio("U"),
                fx.sha("U-new"),
                1.0,
            ),
        ],
        [NoTransfer("indicios", V_OLD, "sin_pareja")],
    )


def test_el_documento_valido_pasa_las_dos_barreras() -> None:
    document = _document()
    assert tanda_transfer_problems(document) == ()
    assert tanda_transfer_index_problems(document, INDEX) == ()
    assert [p["destino"]["tramo_id"] for p in document["pares"]] == sorted([T_NEW, U_NEW])


def test_serializacion_determinista_y_sin_texto_libre() -> None:
    first = serialized_tanda_transfer(_document())
    assert first == serialized_tanda_transfer(copy.deepcopy(_document()))
    assert first.endswith("\n") and "\n" not in first[:-1]


# --- Elementos desde paquetes --------------------------------------------------------------


def test_elementos_desde_paquetes_del_escenario() -> None:
    package = fx.files(fx.new_tramos(), fx.NEW_CRITERION)
    assert package.index is not None
    elements = package_transfer_elements(package.index, package.documents)
    by_id = {e.element_id: e for e in elements}
    c2 = by_id[fx.tramo_id("C2")]
    assert c2.previous_ids == (fx.indicio("C"),)
    assert c2.interval_km == (0.0, 1.0) and c2.length_m == 1000.0
    assert c2.route == fx.VIA and c2.lines == () and c2.fingerprint == fx.sha("C-new")


def test_via_con_eje_secundario_y_tramo_sin_eje() -> None:
    tramos = [
        fx.Tramo(fx.tramo_id("P"), fx.indicio("P"), fx.sha("P"), axis=2),
        fx.Tramo(fx.tramo_id("Q"), fx.indicio("Q"), fx.sha("Q"), state="sin_eje", km=None),
        fx.Tramo(fx.tramo_id("R"), fx.indicio("R"), fx.sha("R"), axis=0),
    ]
    package = fx.files(tramos, fx.NEW_CRITERION)
    assert package.index is not None
    p, q, r = package_transfer_elements(package.index, package.documents)
    assert p.route == f"{fx.VIA}~2"
    assert (q.route, q.interval_km, q.length_m) == (fx.VIA, None, None)
    assert r.route == fx.VIA


@pytest.mark.parametrize(
    "broken",
    ["sin_documento", "documento_ilegible", "sin_propiedades", "huella_mala", "indice_sin_lista"],
)
def test_paquetes_incompletos_fallan_con_mensaje_fijo(broken: str) -> None:
    package = fx.files(fx.new_tramos(), fx.NEW_CRITERION)
    assert package.index is not None
    index: dict[str, Any] = copy.deepcopy(dict(package.index))
    documents = dict(package.documents)
    first = fx.new_tramos()[0]
    if broken == "sin_documento":
        del documents[f"{first.id}.json"]
    elif broken == "documento_ilegible":
        documents[f"{first.id}.json"] = None
    elif broken == "sin_propiedades":
        documents[f"{first.id}.json"] = {"esquema": "paquete_indicio@1"}
    elif broken == "huella_mala":
        index["indicios"][0]["tramo_sha256"] = "no-es-una-huella"
    else:
        index["indicios"] = {}
    with pytest.raises(InvalidTandaTransferError) as raised:
        package_transfer_elements(index, documents)
    assert first.id not in str(raised.value)


def test_ca2_elementos_de_paquetes_iguales_a_los_del_revisable(tmp_path: Path) -> None:
    """Los paquetes construidos desde un fichero revisable con un eje secundario y un tramo sin
    eje dan los mismos `TransferElement` que `indicio_element` sobre ese fichero."""
    document: Any = discrepancias_document()
    features = document["features"]
    block = features[1]["properties"]["tramo"]
    block["eje"] = {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 12.0}
    write_published(tmp_path, document)
    file = PublishedIndicioFileReader(tmp_path).read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    index = build_indicio_index(file, items)
    packages = {f"{i.tramo_id}.json": build_indicio_package(file, i, {}) for i in items}
    from_packages = package_transfer_elements(index, packages)
    from_revisable = tuple(indicio_element(i) for i in items)
    assert from_packages == from_revisable
    routes = {e.element_id: e.route for e in from_packages}
    assert str(routes[ID_B]).endswith("~1")
    assert any(e.interval_km is None for e in from_packages)  # el tramo sin eje
    assert any(e.previous_ids for e in from_packages)  # un `ids_anteriores`


def test_criterio_de_los_paquetes() -> None:
    package = fx.files(fx.new_tramos(), fx.NEW_CRITERION)
    assert package_criterion(package.documents) == fx.NEW_CRITERION
    assert package_criterion({}) == "sin_criterio"


# --- Barrera: una prueba por regla ----------------------------------------------------------


def _mutated(change: Callable[[Document], None]) -> Document:
    document = copy.deepcopy(_document())
    change(document)
    return document


def _first_pair(document: Document) -> Document:
    pair: Document = document["pares"][0]
    return pair


FORMAT_CASES: list[tuple[str, Callable[[Document], None]]] = [
    ("clave_de_mas", lambda d: d.update({"extra": 1})),
    ("clave_de_mas_en_par", lambda d: _first_pair(d).update({"nota": "x"})),
    ("falta_clave", lambda d: d.pop("umbral")),
    ("esquema_distinto", lambda d: d.update({"esquema": "traslados_tanda@2"})),
    ("metodo_distinto", lambda d: d.update({"metodo": "otro@1"})),
    ("municipio_mal", lambda d: d.update({"municipio": "2890"})),
    ("tanda_mal", lambda d: d.update({"tanda": "Lote 1"})),
    ("criterio_con_texto_libre", lambda d: d.update({"criterio_origen": "x" * 200})),
    ("umbral_fuera", lambda d: d.update({"umbral": 3})),
    ("id_mal_formado", lambda d: _first_pair(d)["destino"].update({"tramo_id": "XYZ"})),
    (
        "id_de_origen_mal_formado",
        lambda d: _first_pair(d)["origenes"][0].update({"tramo_id": "12"}),
    ),
    ("huella_mal_formada", lambda d: _first_pair(d)["destino"].update({"tramo_sha256": "ab"})),
    ("motivo_no_vigente", lambda d: d["sin_traslado"][0].update({"motivo": "no_vigente"})),
    ("motivo_desconocido", lambda d: d["sin_traslado"][0].update({"motivo": "raro"})),
    ("solape_fuera", lambda d: _first_pair(d).update({"solape": 1.5})),
    ("solape_booleano", lambda d: _first_pair(d).update({"solape": True})),
    ("pares_no_lista", lambda d: d.update({"pares": {}})),
    (
        "cadena_de_mas",
        lambda d: _first_pair(d)["origenes"].extend(
            [{"tramo_id": fx.tramo_id("Z"), "tramo_sha256": fx.sha("Z")}]
            * (TANDA_TRANSFER_MAX_CHAIN)
        ),
    ),
    ("origenes_vacio", lambda d: _first_pair(d).update({"origenes": []})),
    (
        "documento_sobre_el_tope",
        lambda d: d.update(
            {
                "sin_traslado": [
                    {"tramo_id": fx.tramo_id(str(k)), "motivo": "sin_pareja"}
                    for k in range(TANDA_TRANSFER_MAX_BYTES // 30)
                ]
            }
        ),
    ),
    ("demasiados_elementos", lambda d: d.update({"sin_traslado": [{}] * 20_001})),
]


@pytest.mark.parametrize(("name", "change"), FORMAT_CASES)
def test_ca4_cada_regla_de_la_barrera_falla_sin_repetir_valores(
    name: str, change: Callable[[Document], None]
) -> None:
    document = _mutated(change)
    problems = tanda_transfer_problems(document)
    assert problems, name
    assert all(p.startswith("traslados_tanda.json: ") for p in problems)
    text = " ".join(problems)
    for value in ("XYZ", "extra", "nota", "Lote 1", "raro", "no_vigente", "otro@1", "x" * 10):
        assert value not in text, (name, value)


def test_ca4_documento_que_no_es_el_del_tope_no_se_queja_del_tope() -> None:
    assert all("pesa" not in p for p in tanda_transfer_problems(_document()))


def test_motivos_admitidos_sin_no_vigente() -> None:
    assert "no_vigente" not in TANDA_NO_TRANSFER_REASONS
    assert "sin_pareja" in TANDA_NO_TRANSFER_REASONS


INDEX_CASES: list[tuple[str, Callable[[Document], None]]] = [
    ("otro_municipio", lambda d: d.update({"municipio": "28901"})),
    (
        "destino_fuera_del_indice",
        lambda d: _first_pair(d)["destino"].update({"tramo_id": fx.tramo_id("W")}),
    ),
    (
        "destino_con_otra_huella",
        lambda d: _first_pair(d)["destino"].update({"tramo_sha256": fx.sha("otra")}),
    ),
    (
        "destino_repetido",
        lambda d: d["pares"].__setitem__(1, copy.deepcopy(_first_pair(d))),
    ),
    (
        "origen_repetido_entre_pares_y_sin_traslado",
        lambda d: d["sin_traslado"][0].update({"tramo_id": T_OLD}),
    ),
    (
        "origen_en_el_indice_sin_ser_su_destino",
        lambda d: _first_pair(d)["origenes"][0].update(
            {"tramo_id": U_NEW, "tramo_sha256": fx.sha("U-vieja")}
        ),
    ),
    (
        "origen_con_la_huella_del_indice",
        lambda d: d["pares"][1]["origenes"][0].update({"tramo_sha256": fx.sha("U-new")}),
    ),
]


@pytest.mark.parametrize(("name", "change"), INDEX_CASES)
def test_ca4_cada_regla_de_coherencia_con_el_indice(
    name: str, change: Callable[[Document], None]
) -> None:
    document = _mutated(change)
    assert tanda_transfer_problems(document) == (), name  # el formato es válido
    problems = tanda_transfer_index_problems(document, INDEX)
    assert problems, name
    assert all(p.startswith("traslados_tanda.json: ") for p in problems)
    text = " ".join(problems)
    for value in (T_NEW, T_OLD, U_NEW, "28901", fx.sha("otra"), fx.sha("U-new")):
        assert value not in text, (name, value)


def test_origen_repetido_dentro_de_los_pares() -> None:
    document = _mutated(lambda d: d["pares"][1]["origenes"][0].update({"tramo_id": T_OLD}))
    assert any("origen repetido" in p for p in tanda_transfer_index_problems(document, INDEX))


# --- Encadenar mapas (#1046) -------------------------------------------------------------------

A, B, C, X = (fx.tramo_id(k) for k in "ABCX")


def _transfer(origin: str, target: str, label: str = "") -> ReviewTransfer:
    return ReviewTransfer(
        "indicios",
        origin,
        fx.indicio(origin),
        fx.sha(f"o-{origin}{label}"),
        target,
        fx.indicio(target),
        fx.sha(f"d-{target}{label}"),
        0.9,
    )


def _map_ab() -> Document:
    return tanda_transfer_document(
        fx.INE, fx.BATCH, "c@3", "c@4", [_transfer(A, B)], [NoTransfer("indicios", X, "sin_pareja")]
    )


def _origins(pairs: list[dict[str, object]]) -> dict[str, list[str]]:
    found: Any = pairs
    return {p["destino"]["tramo_id"]: [o["tramo_id"] for o in p["origenes"]] for p in found}


def test_cadena_maxima_8() -> None:
    assert TANDA_TRANSFER_MAX_CHAIN == 8


def test_compone_origenes_del_mas_reciente_al_mas_antiguo() -> None:
    pairs, unmatched = compose_tanda_transfers(_map_ab(), [_transfer(B, C)], [], set())
    assert _origins(pairs) == {C: [B, A]}
    assert unmatched == [{"tramo_id": X, "motivo": "sin_pareja"}]
    assert pairs[0]["origenes"][1]["tramo_sha256"] == fx.sha(f"o-{A}")  # type: ignore[index]


def test_sin_mapa_anterior_es_el_documento_de_siempre() -> None:
    pairs, unmatched = compose_tanda_transfers(None, [_transfer(B, C)], [], set())
    assert _origins(pairs) == {C: [B]} and unmatched == []


def test_sin_cambios_conserva_pares_y_sin_traslado() -> None:
    previous = _map_ab()
    pairs, unmatched = compose_tanda_transfers(previous, [], [], {B})
    assert pairs == previous["pares"] and unmatched == previous["sin_traslado"]


def test_b_sin_pareja_lleva_sus_origenes_a_sin_traslado_con_el_mismo_motivo() -> None:
    no = [NoTransfer("indicios", B, "tipo_distinto")]
    pairs, unmatched = compose_tanda_transfers(_map_ab(), [], no, set())
    assert pairs == []
    assert {u["tramo_id"]: u["motivo"] for u in unmatched} == {
        A: "tipo_distinto",
        B: "tipo_distinto",
        X: "sin_pareja",
    }
    ids = [u["tramo_id"] for u in unmatched]
    assert len(ids) == len(set(ids))


def test_un_id_de_origen_sale_una_sola_vez() -> None:
    # B tiene el mismo id que A (misma id, otra huella): el origen se queda en una referencia.
    previous = tanda_transfer_document(fx.INE, fx.BATCH, "c@3", "c@4", [_transfer(A, A, "1")], [])
    pairs, _ = compose_tanda_transfers(previous, [_transfer(A, C)], [], set())
    assert _origins(pairs) == {C: [A]}


def test_cadena_por_encima_del_tope_falla_con_mensaje_fijo() -> None:
    previous = _map_ab()
    previous["pares"][0]["origenes"] = [
        {"tramo_id": fx.tramo_id(f"o{k}"), "tramo_sha256": fx.sha(f"o{k}")}
        for k in range(TANDA_TRANSFER_MAX_CHAIN)
    ]
    with pytest.raises(InvalidTandaTransferError, match="supera el máximo"):
        compose_tanda_transfers(previous, [_transfer(B, C)], [], set())


def test_el_documento_encadenado_pasa_la_barrera() -> None:
    new_index = fx.index([fx.Tramo(C, fx.indicio(C), fx.sha(f"d-{C}"))], code=fx.INE)
    document = tanda_transfer_document(
        fx.INE, fx.BATCH, "c@4", "c@5", [_transfer(B, C)], [], previous=_map_ab(), unchanged=()
    )
    assert tanda_transfer_problems(document) == ()
    assert tanda_transfer_index_problems(document, new_index) == ()


def test_mismo_id_otra_huella_se_cuenta_como_referencia_descartada() -> None:
    previous = tanda_transfer_document(fx.INE, fx.BATCH, "c@3", "c@4", [_transfer(A, A, "1")], [])
    pairs, _, dropped = compose_tanda_transfers_counted(previous, [_transfer(A, C)], [], set())
    assert _origins(pairs) == {C: [A]} and dropped == 1
    # Un id distinto no descarta nada.
    _, _, none = compose_tanda_transfers_counted(_map_ab(), [_transfer(B, C)], [], set())
    assert none == 0
