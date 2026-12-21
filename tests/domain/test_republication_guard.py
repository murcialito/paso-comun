"""Guarda de la republicación `check_republication` (historia #831, ADR 0146 §4)."""

import copy
import json
from typing import Any

import pytest

from parcel_intel.domain.republication import (
    INDEX_PROVENANCE_PATH,
    PublishedChange,
    check_republication,
    count_published,
    normalize_published,
    published_fingerprint,
)
from tests.fixtures.backoffice_indicios.generar import INE, mutated

DISC = f"discrepancias/{INE}.geojson"
SIDE = f"{DISC}.procedencia.json"
CAND = f"candidatos/{INE}.geojson"
CAND_SIDE = f"{CAND}.procedencia.json"
OTHER = "28001"


def raw(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False, sort_keys=True).encode()


def disc(**review: object) -> dict[str, Any]:
    document = mutated(["type"], "FeatureCollection")
    if review:
        document["features"][0]["properties"].update(review)  # type: ignore[index]
    return document


def change(path: str, before: object | None, after: object | None) -> PublishedChange:
    return PublishedChange(
        path, None if before is None else raw(before), None if after is None else raw(after)
    )


def cand_doc(ids: tuple[str, ...], revision: str = "simple") -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "id": i, "geometry": None, "properties": {"revision": revision}}
            for i in ids
        ],
        "properties": {"capa": "candidatos", "revision": {"revision_simple": len(ids)}},
    }


def index(*, bbox: list[int], candidates: bool, other: str = "o") -> dict[str, Any]:
    capas = {"discrepancias": "d", "planeamiento": "p"}
    if candidates:
        capas["candidatos"] = "c"
    return {
        "municipios": [
            {"ine": OTHER, "nombre": "Otro", "bbox": [0, 0, 1, 1], "capas": {"x": other}},
            {"ine": INE, "nombre": "S", "bbox": bbox, "capas": capas},
        ]
    }


def test_marca_de_revision_campo_e_informativo_pasa() -> None:
    verdict = check_republication(
        INE,
        [
            change(
                DISC,
                disc(),
                disc(revision={"estado": "revisado"}, campo={"resultado": "x"}, informativo=True),
            )
        ],
        False,
    )
    assert verdict.allowed and verdict.reason is None


def test_bloques_de_revision_de_la_procedencia_pasan() -> None:
    before = {"fuente": "x", "convergencia": {"fuentes": [{"fecha_consulta": "2026-12-01"}]}}
    after = {**before, "revision_indicios": {"recuento": {"revisados": 1}}}
    after["indicios_informativos"] = {"recuento": 1}
    assert check_republication(INE, [change(SIDE, before, after)], False).allowed


def test_fecha_consulta_de_una_fuente_en_la_procedencia_es_el_caso_de_829() -> None:
    before = {"convergencia": {"fuentes": [{"fecha_consulta": "2026-12-01"}]}}
    after = {"convergencia": {"fuentes": [{"fecha_consulta": "2026-12-15"}]}}
    verdict = check_republication(INE, [change(SIDE, before, after)], False)
    assert (verdict.allowed, verdict.reason) == (False, "fecha_consulta")


def test_fecha_consulta_en_una_feature_tambien() -> None:
    before = disc()
    after = copy.deepcopy(before)
    after["features"][0]["properties"]["convergencia"]["filas"][0]["fecha_consulta"] = "2031-01-01"
    verdict = check_republication(INE, [change(DISC, before, after)], False)
    assert verdict.reason == "fecha_consulta"


def test_geometria_distinta_es_fuera_de_lista_blanca() -> None:
    before = disc()
    after = copy.deepcopy(before)
    after["features"][0]["geometry"]["coordinates"][0][0] += 0.5
    assert check_republication(INE, [change(DISC, before, after)], False).reason in {
        "huella_distinta",
        "fuera_de_lista_blanca",
    }


def test_huella_de_indicio_distinta_se_mira_antes() -> None:
    before = disc()
    after = copy.deepcopy(before)
    after["features"][0]["properties"]["tramo"]["longitud_m"] = 5
    after["features"][0]["properties"]["convergencia"]["filas"][0]["valor"] = "no_aparece"
    assert check_republication(INE, [change(DISC, before, after)], False).reason == (
        "huella_distinta"
    )


def test_aviso_de_imagenes_solo_entre_sus_dos_textos() -> None:
    before = disc()
    after = copy.deepcopy(before)
    after["features"][0]["properties"]["imagenes_comparacion"] = {"aviso": "texto libre"}
    before["features"][0]["properties"]["imagenes_comparacion"] = {"aviso": "otro texto libre"}
    assert check_republication(INE, [change(DISC, before, after)], False).reason == (
        "fuera_de_lista_blanca"
    )


def test_fichero_fuera_de_la_lista_es_fuera_de_lista_blanca() -> None:
    verdict = check_republication(
        INE, [PublishedChange("vias_pecuarias/28043.geojson", b"{}", b"[]")], False
    )
    assert verdict.reason == "fuera_de_lista_blanca"


def test_discrepancias_no_se_crea_ni_se_borra() -> None:
    assert not check_republication(INE, [change(DISC, None, disc())], False).allowed
    assert not check_republication(INE, [change(DISC, disc(), None)], False).allowed


def test_altas_y_bajas_de_tramos_son_libres_y_el_resto_igual() -> None:
    assert check_republication(
        INE, [change(CAND, cand_doc(("a", "b")), cand_doc(("b", "c")))], False
    ).allowed


def test_un_tramo_presente_antes_y_despues_solo_cambia_en_revision() -> None:
    before, after = cand_doc(("a",)), cand_doc(("a",))
    after["features"][0]["properties"]["revision"] = "doble"
    assert check_republication(INE, [change(CAND, before, after)], False).allowed
    after["features"][0]["properties"]["texto"] = "otro"
    assert not check_republication(INE, [change(CAND, before, after)], False).allowed


def test_primera_aprobacion_crea_la_capa() -> None:
    changes = [change(CAND, None, cand_doc(("a",))), change(CAND_SIDE, None, {"revision": 1})]
    assert check_republication(INE, changes, False).allowed


def test_borrar_candidatos_solo_con_no_approved() -> None:
    changes = [change(CAND, cand_doc(("a",)), None), change(CAND_SIDE, {"revision": 1}, None)]
    assert not check_republication(INE, changes, False).allowed
    assert check_republication(INE, changes, True).allowed


def test_el_indice_solo_cambia_en_las_capas_del_municipio() -> None:
    old = index(bbox=[1, 1, 2, 2], candidates=False)
    assert check_republication(
        INE, [change("indice.json", old, index(bbox=[1, 1, 2, 2], candidates=True))], False
    ).allowed
    other = index(bbox=[1, 1, 2, 2], candidates=False, other="distinto")
    assert not check_republication(INE, [change("indice.json", old, other)], False).allowed


def test_el_bbox_cambia_con_los_candidatos_sin_falsos_positivos() -> None:
    """Revisor de #833: el bbox del índice incluye los candidatos; no debe bloquear."""
    old = index(bbox=[1, 1, 2, 2], candidates=False)
    new = index(bbox=[0, 0, 5, 5], candidates=True)
    with_candidates = [
        change("indice.json", old, new),
        change(CAND, None, cand_doc(("a",))),
        change(CAND_SIDE, None, {"revision": 1}),
    ]
    assert check_republication(INE, with_candidates, False).allowed
    # Sin cambio de candidatos, un bbox distinto sí es una diferencia no prevista.
    assert not check_republication(INE, [change("indice.json", old, new)], False).allowed


def test_la_huella_publicada_ignora_el_bbox_del_municipio() -> None:
    files = {"indice.json": raw(index(bbox=[1, 1, 2, 2], candidates=False))}
    moved = {"indice.json": raw(index(bbox=[0, 0, 9, 9], candidates=False))}
    assert published_fingerprint(INE, files) == published_fingerprint(INE, moved)
    assert b"bbox" not in normalize_published("indice.json", INE, files["indice.json"])


def test_procedencia_del_indice_solo_cambia_su_fecha() -> None:
    old = {"fuente": "i", "fecha_descarga": "2026-12-01"}
    assert check_republication(
        INE, [change(INDEX_PROVENANCE_PATH, old, {**old, "fecha_descarga": "2026-12-09"})], False
    ).allowed
    assert not check_republication(
        INE, [change(INDEX_PROVENANCE_PATH, old, {**old, "licencia": "x"})], False
    ).allowed


def test_recuentos_de_lo_ensayado() -> None:
    side = {
        "revision_indicios": {
            "recuento": {"revisados": 3, "retirados_por_revision": 1, "comprobados_en_campo": 2}
        },
        "indicios_informativos": {"recuento": 4},
    }
    counts = count_published(INE, {SIDE: raw(side), CAND: raw(cand_doc(("a", "b")))})
    assert (counts.reviewed, counts.withdrawn, counts.informative) == (3, 1, 4)
    assert (counts.field_marks, counts.stretches) == (2, 2)
    assert count_published(INE, {}).stretches == 0


@pytest.mark.parametrize("code", ["1", "abcde"])
def test_codigo_no_valido(code: str) -> None:
    with pytest.raises(ValueError):
        check_republication(code, [], False)


# --- Retirada por revisión (historia #871, ADR 0153 §4) -------------------------------------


def test_871_withdrawn_count_lee_el_recuento_o_cero() -> None:
    from parcel_intel.domain.republication import withdrawn_count

    side = {"revision_indicios": {"recuento": {"retirados_por_revision": 3}}}
    assert withdrawn_count(raw(side)) == 3
    assert withdrawn_count(None) == 0
    assert withdrawn_count(b"no es json") == 0
    assert withdrawn_count(raw({"revision_indicios": {"recuento": {}}})) == 0


def test_871_sin_cambio_en_la_coleccion_el_recuento_no_puede_moverse() -> None:
    from parcel_intel.domain.republication import IndicioWithdrawalCheck

    check = IndicioWithdrawalCheck((), frozenset(), withdrawn_before=0, withdrawn_after=1)
    verdict = check_republication(INE, [], False, check)
    assert (verdict.allowed, verdict.reason) == (False, "huella_distinta")
    assert check_republication(INE, [], False, IndicioWithdrawalCheck((), frozenset())).allowed


def test_871_coleccion_ilegible_es_huella_distinta() -> None:
    from parcel_intel.domain.republication import IndicioWithdrawalCheck

    bad = PublishedChange(DISC, b'{"features": [{"id": "x"}]}', raw(disc()))
    verdict = check_republication(INE, [bad], False, IndicioWithdrawalCheck((), frozenset()))
    assert (verdict.allowed, verdict.reason) == (False, "huella_distinta")
