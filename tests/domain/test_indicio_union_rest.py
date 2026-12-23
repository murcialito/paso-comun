"""Restos de una unión por casi igualdad (historia #930, ADR 0163). SINTÉTICO."""

import dataclasses
import hashlib

import pytest

from parcel_intel.domain import indicio_union
from parcel_intel.domain.indicio_union import contrast_groups, merge_contrast_sources
from parcel_intel.domain.indicio_union_rest import (
    RestContext,
    rest_stretch_id,
    uncovered_m,
    union_rests,
)
from parcel_intel.domain.indicio_union_types import REST_MIN_LENGTH_M, UnionNotes, UnionOrigin
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    check_feature_ids,
)
from parcel_intel.domain.published_stretches import (
    PublishedAxis,
    PublishedStretch,
    public_stretch_id,
    rest_placement,
)
from tests.union_rest_support import axis_publication, by_kind, plain_contexts
from tests.union_support import (
    NAME,
    approve_union_texts,
    fingerprints,
    near_pair,
    polyline,
    straight,
)


@pytest.fixture(autouse=True)
def _marca(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)


def _merge(
    catastro: list[tuple[int, int]], ign: list[tuple[int, int]]
) -> tuple[DiscrepancyLayerPublication, DiscrepancyLayerPublication]:
    pub = axis_publication(catastro, ign)
    groups = contrast_groups(pub)
    result = merge_contrast_sources(pub, fingerprints(pub), groups, plain_contexts(groups))
    return pub, result.publication


def _old_merge(
    pub: DiscrepancyLayerPublication, monkeypatch: pytest.MonkeyPatch
) -> DiscrepancyLayerPublication:
    """La unión tal como era antes de #930 (sin restos)."""
    with monkeypatch.context() as patch:
        patch.setattr(indicio_union, "union_rests", lambda members: ())
        return merge_contrast_sources(pub, fingerprints(pub)).publication


def test_resto_antes_de_la_union_se_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    pub, merged = _merge([(100, 300)], [(40, 300)])
    (ign,) = by_kind(pub, "ign_red_transporte")
    union, rest = sorted(merged.content.items, key=lambda i: i.union is None)
    assert union.union is not None and union.union.near and rest.union is None
    placement = rest.placement
    assert isinstance(placement, PublishedStretch)
    assert (placement.km_start_m, placement.km_end_m, placement.length_m) == (40, 100, 60)
    assert not placement.too_short
    assert rest.zone == straight(40, 100)  # linda con la unión: acaba en su primer punto
    assert rest.public_id == rest_stretch_id(ign.public_id, 40, 100)
    assert rest.rest_of == UnionOrigin(
        ign.public_id, ign.indicio_id, fingerprints(pub)[ign.public_id]
    )
    assert rest.card == ign.card and rest.indicio_id == ign.indicio_id
    # La unión no cambia: la misma feature que sin restos.
    old = _old_merge(pub, monkeypatch)
    assert union == next(i for i in old.content.items if i.union is not None)
    assert merged.union_notes == UnionNotes(
        1, 1, 0, merged_near=1, near_not_merged=0, rests_published=1, rests_not_published=0
    )
    check_feature_ids(merged.content.items)


def test_restos_a_los_dos_lados() -> None:
    _, merged = _merge([(100, 700)], [(40, 760)])
    rests = [i for i in merged.content.items if i.rest_of is not None]
    kms = [(r.placement.km_start_m, r.placement.km_end_m) for r in rests]  # type: ignore[union-attr]
    assert kms == [(40, 100), (700, 760)]
    assert rests[0].zone == straight(40, 100) and rests[1].zone == straight(700, 760)
    assert merged.union_notes is not None and merged.union_notes.rests_published == 2


def test_resto_corto_se_cuenta_y_no_se_publica() -> None:
    _, merged = _merge([(100, 300)], [(70, 300)])
    assert len(merged.content.items) == 1
    assert merged.union_notes is not None
    assert (merged.union_notes.rests_published, merged.union_notes.rests_not_published) == (0, 1)


def test_resto_a_menos_de_10_m_no_es_candidato_ni_se_cuenta() -> None:
    _, merged = _merge([(100, 300)], [(92, 300)])
    assert len(merged.content.items) == 1
    assert merged.union_notes is not None
    assert (merged.union_notes.rests_published, merged.union_notes.rests_not_published) == (0, 0)


def test_50_m_justos_se_publica_y_49_no() -> None:
    assert REST_MIN_LENGTH_M == 50.0
    _, merged = _merge([(100, 300)], [(50, 300)])
    assert merged.union_notes is not None and merged.union_notes.rests_published == 1
    _, merged = _merge([(100, 300)], [(51, 300)])
    assert merged.union_notes is not None
    assert (merged.union_notes.rests_published, merged.union_notes.rests_not_published) == (0, 1)


def test_indicio_absorbido_entero_el_resto_sale_sin_ids_anteriores() -> None:
    """El indicio del IGN solo tenía el tramo absorbido: su id ya va en la unión (ADR 0102 §6)."""
    pub, merged = _merge([(100, 300)], [(40, 300)])
    (ign,) = by_kind(pub, "ign_red_transporte")
    union = next(i for i in merged.content.items if i.union is not None)
    rest = next(i for i in merged.content.items if i.rest_of is not None)
    assert ign.indicio_id in union.previous_ids and ign.public_id in union.previous_ids
    assert rest.previous_ids == ()
    check_feature_ids(merged.content.items)


def test_indicio_absorbido_partido_el_resto_hereda_su_indicio() -> None:
    """El indicio del IGN conserva otro tramo: la unión no toma su id de indicio y el resto sí,
    sin repetir ninguno de la unión."""
    pub, merged = _merge([(100, 300)], [(40, 300), (2000, 2300)])
    ign_items = by_kind(pub, "ign_red_transporte")
    union = next(i for i in merged.content.items if i.union is not None)
    rest = next(i for i in merged.content.items if i.rest_of is not None)
    indicio = ign_items[0].indicio_id
    assert indicio not in union.previous_ids
    assert rest.previous_ids == (indicio,)
    assert not set(rest.previous_ids) & {union.public_id, *union.previous_ids}
    assert len(merged.content.items) == 3  # unión, resto y el otro tramo del IGN
    check_feature_ids(merged.content.items)


def test_el_resto_entra_en_el_orden_de_la_cola() -> None:
    _, merged = _merge([(100, 300)], [(40, 300)])
    kms = [i.placement.km_start_m for i in merged.content.items]  # type: ignore[union-attr]
    assert kms == sorted(kms)


def test_el_id_del_resto_es_estable_y_no_es_de_tramo_publico() -> None:
    a = rest_stretch_id("0123456789abcdef", 40, 100)
    assert a == rest_stretch_id("0123456789abcdef", 40, 100)
    key = "tramo_resto@1|0123456789abcdef|40|100"
    assert a == hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    assert a != public_stretch_id("0123456789abcdef", "vp-2817001", 40, 100)


def test_falta_el_contexto_de_un_resto_es_un_error() -> None:
    pub = axis_publication([(100, 300)], [(40, 300)])
    with pytest.raises(ValueError, match="contexto"):
        merge_contrast_sources(pub, fingerprints(pub))


def test_lo_publicado_fuera_del_eje_del_origen_es_un_error() -> None:
    pub = axis_publication([(100, 300)], [(40, 300)])
    (group,) = contrast_groups(pub)
    first, other = group.members
    moved = dataclasses.replace(first, zone=straight(100, 300, 30.0))
    with pytest.raises(ValueError, match="eje"):
        union_rests((moved, other))


def test_el_corte_sigue_la_linea_del_origen() -> None:
    """Con un eje quebrado, el resto es el trozo de la línea del origen hasta la proyección del
    extremo de lo publicado."""
    pub = axis_publication([(100, 300)], [(40, 300)])
    (group,) = contrast_groups(pub)
    first, other = group.members
    bent = polyline((40, -40), (100, 0), (300, 0))  # 72,1 m quebrados hasta x = 100
    bent_first = dataclasses.replace(first, zone=polyline((100, 0), (300, 0)))
    (rest,) = union_rests((bent_first, dataclasses.replace(other, zone=bent)))
    assert rest.line == polyline((40, -40), (100, 0))
    assert (rest.km_start_m, rest.km_end_m) == (40, 100)


def test_sin_eje_no_hay_restos() -> None:
    pub = near_pair(straight(0, 1000), straight(0, 990))
    (group,) = contrast_groups(pub)
    assert union_rests(group.members) == ()


def test_ca8_sin_eje_no_se_une_si_deja_50_m_y_se_une_si_deja_menos() -> None:
    pub = near_pair(straight(0, 1000), straight(-70, 1000))  # deja 60 m a más de 10 m
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert len(result.content.items) == 2
    assert result.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)
    pub = near_pair(straight(0, 1000), straight(-40, 1000))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert len(result.content.items) == 1
    assert result.union_notes == UnionNotes(
        1, 1, 0, merged_near=1, near_not_merged=0, rests_published=0, rests_not_published=1
    )


def test_uncovered_m() -> None:
    assert uncovered_m(straight(-40, 1000), straight(0, 1000)) == pytest.approx(30.0, abs=1.0)
    assert uncovered_m(straight(0, 1000), straight(0, 1000)) == 0.0


def test_rest_placement_rotulo_y_eje_secundario() -> None:
    origin = PublishedStretch(
        route_id="vp-2817001",
        km_start_m=40,
        km_end_m=300,
        length_m=260,
        too_short=False,
        label="x",
        warning="w",
        axis=PublishedAxis(number=2, kind="ramal", parent=0, junction_km_m=120),
    )
    placement = rest_placement(origin, 40, 100, "AUSENTE_EN_FUENTE", NAME)
    assert placement.label.startswith("ramal 2 · km 0,0–0,1 · ")
    assert placement.axis == origin.axis and placement.warning == "w"
    main = rest_placement(
        dataclasses.replace(origin, axis=None), 40, 100, "AUSENTE_EN_FUENTE", NAME
    )
    assert main.label.startswith("km 0,0–0,1 · ") and main.label.endswith(NAME)
    with pytest.raises(ValueError):
        rest_placement(origin, 100, 100, "AUSENTE_EN_FUENTE", NAME)


def test_contexto_del_resto_se_usa_tal_cual() -> None:
    pub = axis_publication([(100, 300)], [(40, 300)])
    groups = contrast_groups(pub)
    contexts = dict(plain_contexts(groups))
    ((key, context),) = contexts.items()
    contexts[key] = dataclasses.replace(context, recorrido=None, planning_context=None)
    merged = merge_contrast_sources(pub, fingerprints(pub), groups, contexts).publication
    rest = next(i for i in merged.content.items if i.rest_of is not None)
    assert rest.images is context.images and rest.recorrido is None
    assert isinstance(context, RestContext)
