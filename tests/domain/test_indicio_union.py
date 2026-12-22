"""Unión de tramos por fuente de contraste (historia #759, ADR 0133). Datos SINTÉTICOS."""

import copy
import dataclasses

import pytest

from parcel_intel.domain import indicio_union_texts as texts
from parcel_intel.domain.convergence import ConvergenceRow
from parcel_intel.domain.indicio_union import (
    contrast_groups,
    has_contrast_groups,
    merge_contrast_sources,
)
from parcel_intel.domain.indicio_union_types import CONTRAST_ORDER, UnionNotes
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_comparison import NOT_AVAILABLE_TEXT
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
)
from parcel_intel.domain.published_stretches import PublishedStretch
from tests.union_support import (
    OTHER_LINE,
    approve_union_texts,
    fingerprints,
    near_pair,
    on_axis,
    publication,
    record,
    straight,
    with_route,
)


def _replace_items(
    pub: DiscrepancyLayerPublication, items: list[PublishedDiscrepancy]
) -> DiscrepancyLayerPublication:
    return dataclasses.replace(
        pub,
        content=PublishableLayer[PublishedDiscrepancy](name=pub.content.name, items=tuple(items)),
    )


def _pair(**kwargs: object) -> DiscrepancyLayerPublication:
    return publication(
        record("ign_red_transporte", **kwargs),  # type: ignore[arg-type]
        record("catastro_vt", **kwargs),  # type: ignore[arg-type]
    )


def test_sin_grupos_sale_el_mismo_objeto_y_sin_aviso() -> None:
    pub = publication(record("catastro_vt"), record("ign_red_transporte", zone=OTHER_LINE))
    assert not has_contrast_groups(pub)
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert result.publication is pub
    assert result.warning is None


def test_sin_la_marca_no_une_los_ausentes_y_avisa(monkeypatch: pytest.MonkeyPatch) -> None:
    assert texts.union_texts_approved()  # la marca vigente del fundador casa con su huella
    monkeypatch.setattr(texts, "UNION_TEXT_VALIDATION", None)
    assert not texts.union_texts_approved()
    pub = _pair()
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert result.publication is pub
    assert result.warning == texts.UNION_TEXTS_NOT_APPROVED


def test_une_dos_ausentes_con_el_id_del_catastro(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair()
    by_kind = {i.counterpart_kind: i for i in pub.content.items}
    catastro, ign = by_kind["catastro_vt"], by_kind["ign_red_transporte"]
    prints = fingerprints(pub)
    result = merge_contrast_sources(pub, prints)
    (merged,) = result.publication.content.items
    assert merged.public_id == catastro.public_id and merged.indicio_id == catastro.indicio_id
    assert ign.public_id in merged.previous_ids
    assert [s.role for s in merged.card.sources] == ["sujeto", "contraparte", "contraparte"]
    assert merged.card.text == (
        "Indicio a verificar: según vías pecuarias (IDEM) (2014), existe un trazado en este tramo "
        "que no aparece ni en trazado derivado de datos del Catastro (2025) ni en red de "
        "transporte del IGN (2026)."
    )
    assert merged.union is not None
    assert [o.tramo_id for o in merged.union.origins] == [catastro.public_id, ign.public_id]
    assert [o.fingerprint for o in merged.union.origins] == [
        prints[catastro.public_id],
        prints[ign.public_id],
    ]
    assert merged.union.sources == tuple(s.label for s in merged.card.sources[1:])
    assert result.publication.union_notes == UnionNotes(merged=1, absorbed=1, not_merged=0)
    assert result.warning is None


def test_la_confianza_es_la_mayor_nunca_la_suma(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = publication(
        record("catastro_vt", confidence=0.3), record("ign_red_transporte", confidence=0.55)
    )
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.card.confidence_level == "alta"
    pub = publication(
        record("catastro_vt", confidence=0.1), record("ign_red_transporte", confidence=0.2)
    )
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.card.confidence_level == "baja"


def test_solape_se_une_con_su_plantilla_y_no_sin_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    """#819: el SOLAPE unido nombra todas las contrapartes y, sin marca, no se une."""
    pub = _pair(kind="SOLAPE")
    result = merge_contrast_sources(pub, fingerprints(pub))
    (merged,) = result.publication.content.items
    assert "muestran el trazado de" in merged.card.text
    assert "ninguna lo muestra en el tramo marcado" in merged.card.text
    assert len(merged.card.sources) == 3
    assert result.warning is None
    monkeypatch.setattr(texts, "UNION_TEXT_VALIDATION", None)
    sin_marca = merge_contrast_sources(pub, fingerprints(pub))
    assert len(sin_marca.publication.content.items) == 2
    assert sin_marca.warning == texts.UNION_TEXTS_NOT_APPROVED


def test_desplazamiento_no_se_une_y_cuenta(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair(kind="DESPLAZAMIENTO")
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert len(result.publication.content.items) == 2
    assert result.publication.union_notes == UnionNotes(merged=0, absorbed=0, not_merged=1)


def _with_row_value(item: PublishedDiscrepancy, key: str, value: str) -> PublishedDiscrepancy:
    """La misma feature con otro valor en una fila de capa (sin pasar sus invariantes: solo se
    compara)."""
    rows = []
    for row in item.convergence.rows:
        if row.source_key == key:
            row = copy.copy(row)
            object.__setattr__(row, "value", value)
        rows.append(row)
    return dataclasses.replace(
        item, convergence=dataclasses.replace(item.convergence, rows=tuple(rows))
    )


def test_una_fila_de_capa_distinta_no_se_une(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair(kind="SOLAPE")
    items = list(pub.content.items)
    row: ConvergenceRow = next(
        r for r in items[0].convergence.rows if not r.source_key.startswith("ortofoto:")
    )
    other = "aparece" if row.value != "aparece" else "no_aparece"
    items[0] = _with_row_value(items[0], row.source_key, other)
    pub = _replace_items(pub, items)
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert len(result.publication.content.items) == 2
    assert result.publication.union_notes == UnionNotes(merged=0, absorbed=0, not_merged=1)


def test_imagenes_del_primer_origen_con_ventana(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair()
    items = list(pub.content.items)
    catastro = next(i for i in items if i.counterpart_kind == "catastro_vt")
    ign = next(i for i in items if i.counterpart_kind == "ign_red_transporte")
    assert ign.images.window is not None
    without = dataclasses.replace(
        catastro,
        images=dataclasses.replace(catastro.images, window=None, not_available=NOT_AVAILABLE_TEXT),
    )
    pub = _replace_items(pub, [without if i is catastro else i for i in items])
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.images == ign.images
    assert merged.public_id == catastro.public_id


def test_el_estado_juridico_distinto_no_se_une(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair()
    items = list(pub.content.items)
    items[0] = dataclasses.replace(items[0], card=dataclasses.replace(items[0].card, label="x"))
    pub = _replace_items(pub, items)
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert len(result.publication.content.items) == 2
    assert result.publication.union_notes == UnionNotes(merged=0, absorbed=0, not_merged=1)


def test_con_eje_id_y_anteriores_no_dependen_del_orden(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = on_axis(_pair())
    prints = fingerprints(pub)
    one = merge_contrast_sources(pub, prints).publication
    reversed_pub = _replace_items(pub, list(reversed(pub.content.items)))
    two = merge_contrast_sources(reversed_pub, prints).publication
    assert one.content.items == two.content.items
    (merged,) = one.content.items
    ign = next(i for i in pub.content.items if i.counterpart_kind == "ign_red_transporte")
    # El tramo absorbido aporta su id de tramo y, como su indicio no conserva otra feature, su
    # id de indicio.
    assert ign.public_id in merged.previous_ids and ign.indicio_id in merged.previous_ids
    assert one.stretch_notes.stretches == 1


def test_indicio_absorbido_que_conserva_otro_tramo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Precisión de CA4: si el indicio absorbido conserva otro tramo, su id de indicio no pasa."""
    approve_union_texts(monkeypatch)
    pub = on_axis(_pair())
    items = list(pub.content.items)
    ign = next(i for i in items if i.counterpart_kind == "ign_red_transporte")
    # Un segundo tramo del indicio del IGN, en otros km y en otro sitio (#804: con la misma
    # línea sería casi igual al del Catastro y el grupo de tres no se uniría), sin pareja.
    assert isinstance(ign.placement, PublishedStretch)
    extra = dataclasses.replace(
        ign,
        public_id="0123456789abcdef",
        zone=OTHER_LINE,
        placement=dataclasses.replace(ign.placement, km_start_m=500, km_end_m=600),
    )
    pub = _replace_items(pub, [*items, extra])
    prints = fingerprints(pub)
    result = merge_contrast_sources(pub, prints).publication
    merged = next(i for i in result.content.items if i.union is not None)
    assert ign.public_id in merged.previous_ids
    assert ign.indicio_id not in merged.previous_ids
    assert extra in result.content.items


def test_falta_una_huella_es_un_error(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_union_texts(monkeypatch)
    pub = _pair()
    with pytest.raises(ValueError):
        merge_contrast_sources(pub, {})


def test_el_orden_de_contraste_es_fijo() -> None:
    assert CONTRAST_ORDER == ("catastro_vt", "ign_red_transporte")


def test_la_huella_de_los_textos_es_la_de_los_textos_actuales() -> None:
    assert texts.union_text_fingerprint().splitlines() == [
        f"UNION_CARD_TEMPLATE|{texts.UNION_CARD_TEMPLATE}",
        f"UNION_SOLAPE_CARD_TEMPLATE|{texts.UNION_SOLAPE_CARD_TEMPLATE}",
        f"UNION_SOURCE_ITEM|{texts.UNION_SOURCE_ITEM}",
        f"UNION_SOURCE_JOINER|{texts.UNION_SOURCE_JOINER}",
    ]
    assert len(texts.compute_union_text_hash()) == 64


# --- Casi igualdad (historia #804, ADR 0140) ----------------------------------------------


def test_solape_0_8_es_candidato_y_0_799_no() -> None:
    """Frontera inclusiva del solape: 800 m de 1000 cerca (0,8) cuenta; 799 m, no."""
    pub = near_pair(straight(0, 1000), straight(0, 790))
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert result.publication.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)
    pub = near_pair(straight(0, 1000), straight(0, 789))
    assert not has_contrast_groups(pub)
    assert merge_contrast_sources(pub, fingerprints(pub)).publication is pub


def test_hausdorff_100_se_une_y_100_5_no(monkeypatch: pytest.MonkeyPatch) -> None:
    """Frontera inclusiva de Hausdorff: los extremos a 100 m se unen; a 100,5 m, no."""
    approve_union_texts(monkeypatch)
    pub = near_pair(straight(0, 1000), straight(100, 900))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    (merged,) = result.content.items
    assert merged.union is not None and merged.union.near
    assert result.union_notes == UnionNotes(1, 1, 0, merged_near=1, near_not_merged=0)
    pub = near_pair(straight(0, 1000), straight(100.5, 899.5))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert len(result.content.items) == 2
    assert result.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)


def test_la_misma_contraparte_no_es_candidata() -> None:
    """Dos tramos casi iguales de la misma fuente de contraste no forman grupo."""
    pub = with_route(
        publication(
            record("catastro_vt", zone=straight(0, 1000)),
            record("catastro_vt", zone=straight(0, 990, 2.0)),
        )
    )
    assert contrast_groups(pub) == ()


def test_desplazamiento_casi_igual_no_es_candidato() -> None:
    pub = near_pair(straight(0, 1000), straight(0, 995, 3.0), kind="DESPLAZAMIENTO")
    assert contrast_groups(pub) == ()


def test_un_grupo_exacto_sigue_siendo_exacto() -> None:
    (group,) = contrast_groups(_pair())
    assert group.exact and group.close
    assert [m.counterpart_kind for m in group.members] == list(CONTRAST_ORDER)


def test_casi_igual_imagenes_del_origen_que_conserva_la_geometria(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR 0140 §4: imágenes y filas de ortofoto del origen que conserva la geometría si tiene
    ventana; solo si no la tiene, del otro."""
    approve_union_texts(monkeypatch)
    pub = near_pair(straight(0, 1000), straight(40, 960, 3.0))
    items = list(pub.content.items)
    catastro = next(i for i in items if i.counterpart_kind == "catastro_vt")
    ign = next(i for i in items if i.counterpart_kind == "ign_red_transporte")
    assert catastro.images.window is not None and ign.images.window is not None
    assert catastro.images != ign.images
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.zone == catastro.zone
    assert merged.images == catastro.images
    assert merged.convergence.images_note == catastro.convergence.images_note
    without = dataclasses.replace(
        catastro,
        images=dataclasses.replace(catastro.images, window=None, not_available=NOT_AVAILABLE_TEXT),
    )
    pub = _replace_items(pub, [without if i is catastro else i for i in items])
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.zone == catastro.zone
    assert merged.images == ign.images


def test_905_no_se_unen_tramos_de_ejes_distintos(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR 0160 §6: la clave de vía de la unión incluye el eje; los mismos km y la misma zona
    en el principal y en un ramal no se unen."""
    from parcel_intel.domain.published_stretches import PublishedAxis

    approve_union_texts(monkeypatch)
    pub = on_axis(_pair())
    assert len(merge_contrast_sources(pub, fingerprints(pub)).publication.content.items) == 1
    items = list(pub.content.items)
    ign_index = next(n for n, i in enumerate(items) if i.counterpart_kind == "ign_red_transporte")
    placement = items[ign_index].placement
    assert isinstance(placement, PublishedStretch)
    items[ign_index] = dataclasses.replace(
        items[ign_index],
        placement=dataclasses.replace(placement, axis=PublishedAxis(1, "ramal", 0, 1234)),
    )
    split = _replace_items(pub, items)
    result = merge_contrast_sources(split, fingerprints(split))
    assert len(result.publication.content.items) == 2
    assert all(i.union is None for i in result.publication.content.items)
