"""Bloques de la unión por casi igualdad en el sink (historia #804, ADR 0140). SINTÉTICO."""

import dataclasses

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    UNION_COUNT_KEYS,
    UNION_COUNT_KEYS_V2,
    GeoJsonPublishedDiscrepancySink,
    union_document,
    union_sidecar,
)
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain import indicio_union_texts as texts
from parcel_intel.domain.indicio_union_types import PublishedUnion, UnionNotes, UnionOrigin

ORIGINS = (UnionOrigin("a" * 16, "b" * 16, "c" * 64), UnionOrigin("d" * 16, "e" * 16, "f" * 64))


def test_metodo_del_bloque_union_por_casi_igualdad() -> None:
    assert union_document(PublishedUnion(("x", "y"), ORIGINS))["metodo"] == "union_contraste@1"
    near = PublishedUnion(("x", "y"), ORIGINS, near=True)
    assert union_document(near)["metodo"] == "union_casi_igual@1"


def test_procedencia_1_sin_candidatos_y_2_con_ellos() -> None:
    old = union_sidecar(UnionNotes(2, 2, 1))
    assert old["metodo"] == "union_contraste@1"
    assert old["regla"] == texts.UNION_RULE_TEXT
    assert tuple(old["recuento"]) == UNION_COUNT_KEYS  # type: ignore[arg-type]
    # Con alguna unión casi igual pasa a @3 (#930, ADR 0163 §7); @2 queda para los municipios
    # con candidatos casi iguales y ninguno unido.
    new = union_sidecar(UnionNotes(3, 3, 1, merged_near=0, near_not_merged=2))
    assert new["metodo"] == "union_contraste@2"
    assert new["regla"] == texts.UNION_RULE_TEXT_V2
    assert new["recuento"] == {
        "tramos_unidos": 3,
        "tramos_unidos_casi_iguales": 0,
        "tramos_absorbidos": 3,
        "pares_no_unidos": 1,
        "pares_casi_iguales_no_unidos": 2,
    }
    assert tuple(new["recuento"]) == UNION_COUNT_KEYS_V2
    only_not_merged = union_sidecar(UnionNotes(0, 0, 0, near_not_merged=1))
    assert only_not_merged["metodo"] == "union_contraste@2"


def test_la_regla_2_amplia_la_1() -> None:
    assert texts.UNION_RULE_TEXT_V2.startswith(texts.UNION_RULE_TEXT)
    for number in ("10 m", "0,8", "100 m"):
        assert number in texts.UNION_RULE_TEXT_V2


def test_un_metodo_desconocido_no_se_escribe(monkeypatch: pytest.MonkeyPatch) -> None:
    from parcel_intel.adapters.published_layers import discrepancy_sink

    monkeypatch.setattr(discrepancy_sink, "UNION_FEATURE_METHODS", ("otro@1",))
    item = dataclasses.make_dataclass("I", ["union", "public_id", "indicio_id", "card"])(
        PublishedUnion(("x", "y"), ORIGINS), "a" * 16, "b" * 16, None
    )
    with pytest.raises(PublishedLayerError):
        GeoJsonPublishedDiscrepancySink._check_union("discrepancias/28000", item)
