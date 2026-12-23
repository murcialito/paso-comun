"""Bloque `resto_union` y `union_contraste@3` en el sink (historia #930, ADR 0163). SINTÉTICO."""

import dataclasses
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    UNION_COUNT_KEYS_V2,
    UNION_COUNT_KEYS_V3,
    GeoJsonPublishedDiscrepancySink,
    rest_document,
    union_sidecar,
)
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain import indicio_union_texts as texts
from parcel_intel.domain.indicio_package import (
    PACKAGE_EXCLUDED_KEYS,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_union import contrast_groups, merge_contrast_sources
from parcel_intel.domain.indicio_union_types import PublishedUnion, UnionNotes, UnionOrigin
from parcel_intel.domain.published_discrepancy import DiscrepancyLayerPublication
from tests.union_rest_support import axis_publication, plain_contexts
from tests.union_support import approve_union_texts, fingerprints

REPO = "https://example.invalid/repo"


@pytest.fixture
def merged(monkeypatch: pytest.MonkeyPatch) -> DiscrepancyLayerPublication:
    approve_union_texts(monkeypatch)
    pub = axis_publication([(100, 300)], [(40, 300)])
    groups = contrast_groups(pub)
    return merge_contrast_sources(
        pub, fingerprints(pub), groups, plain_contexts(groups)
    ).publication


def _sink(tmp_path: Path) -> GeoJsonPublishedDiscrepancySink:
    return GeoJsonPublishedDiscrepancySink(tmp_path, REPO)


def test_el_resto_lleva_su_bloque_y_la_union_no(
    tmp_path: Path, merged: DiscrepancyLayerPublication
) -> None:
    file = _sink(tmp_path).render(merged)
    rest = next(i for i in merged.content.items if i.rest_of is not None)
    by_id = {f.identifier: f.properties for f in file.features}
    assert by_id[rest.public_id]["resto_union"] == {
        "metodo": "resto_union@1",
        "origen": {
            "tramo": rest.rest_of.tramo_id,  # type: ignore[union-attr]
            "indicio": rest.indicio_id,
            "huella_sha256": rest.rest_of.fingerprint,  # type: ignore[union-attr]
        },
    }
    assert "union" not in by_id[rest.public_id]
    assert sum("resto_union" in p for p in by_id.values()) == 1


def test_el_paquete_lee_el_resto_como_una_union(
    tmp_path: Path, merged: DiscrepancyLayerPublication
) -> None:
    assert "resto_union" in PACKAGE_EXCLUDED_KEYS
    items = reviewable_indicios(_sink(tmp_path).render(merged))
    rest = next(i for i in items if "resto_union" in i.feature.properties)
    union = next(i for i in items if "union" in i.feature.properties)
    own, origin = rest.origins
    assert own == UnionOrigin(rest.tramo_id, rest.indicio, indicio_fingerprint(rest))
    assert origin in union.origins[1:]  # el mismo origen absorbido, en la unión y en su resto


def test_union_y_resto_a_la_vez_no_se_escribe(
    tmp_path: Path, merged: DiscrepancyLayerPublication
) -> None:
    rest = next(i for i in merged.content.items if i.rest_of is not None)
    origin = rest.rest_of
    assert origin is not None
    bad = dataclasses.replace(rest, union=PublishedUnion(("x", "y"), (origin, origin)))
    with pytest.raises(PublishedLayerError, match="resto de unión"):
        GeoJsonPublishedDiscrepancySink._check_rest("discrepancias/28170", bad)
    own = dataclasses.replace(rest, rest_of=dataclasses.replace(origin, tramo_id=rest.public_id))
    with pytest.raises(PublishedLayerError, match="resto de unión"):
        GeoJsonPublishedDiscrepancySink._check_rest("discrepancias/28170", own)
    short = dataclasses.replace(rest, rest_of=dataclasses.replace(origin, fingerprint="0" * 63))
    with pytest.raises(PublishedLayerError, match="resto de unión"):
        GeoJsonPublishedDiscrepancySink._check_rest("discrepancias/28170", short)


def test_procedencia_3_con_alguna_union_casi_igual() -> None:
    sidecar = union_sidecar(
        UnionNotes(
            2, 2, 0, merged_near=1, near_not_merged=1, rests_published=1, rests_not_published=2
        )
    )
    assert sidecar["metodo"] == "union_contraste@3"
    assert sidecar["regla"] == texts.UNION_RULE_TEXT_V3
    assert texts.UNION_RULE_TEXT_V3.startswith(texts.UNION_RULE_TEXT_V2)
    count = sidecar["recuento"]
    assert isinstance(count, dict) and tuple(count) == UNION_COUNT_KEYS_V3
    assert UNION_COUNT_KEYS_V3[: len(UNION_COUNT_KEYS_V2)] == UNION_COUNT_KEYS_V2
    assert (count["restos_publicados"], count["restos_no_publicados"]) == (1, 2)
    # Candidatos casi iguales sin ninguna unión: sigue @2.
    assert union_sidecar(UnionNotes(0, 0, 0, near_not_merged=1))["metodo"] == "union_contraste@2"


def test_documento_del_resto() -> None:
    block = rest_document(UnionOrigin("a" * 16, "b" * 16, "c" * 64))
    assert tuple(block) == ("metodo", "origen")
