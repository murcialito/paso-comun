"""Tramos de ejes secundarios publicados (historia #905, ADR 0160 §6 y §7). Datos sintéticos."""

import pytest

from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain import published_stretches as ps
from parcel_intel.domain.review_transfer import (
    TransferElement,
    base_route,
    match_elements,
)
from parcel_intel.domain.strip_axis import axis_key
from tests.marcas import assert_referencia_aprobacion

BRANCH = st.SecondaryAxisRef(1, "ramal", 0, 1234.4)
PART = st.SecondaryAxisRef(2, "parte", None, None)


def _stretch(axis: int) -> st.IndicioStretch:
    return st.IndicioStretch(
        "ti-" + "0" * 16, 0.0, 250.4, 250.4, False, "28043", ("28043",), ((0.0, 0.0), (1.0, 1.0)),
        axis=axis,
    )  # fmt: skip


def test_el_eje_principal_no_cambia_nada() -> None:
    placement = ps.publish_stretch(_stretch(0), "vp-1", "SOLAPE", "Colmenar de Oreja")
    assert placement.axis is None and placement.axis_key == "vp-1"
    assert placement.label.startswith("km 0,0–0,3 · ")
    assert placement.warning == ps.STRETCH_KM_WARNING


def test_rotulo_y_aviso_de_ramal_y_de_parte() -> None:
    branch = ps.publish_stretch(_stretch(1), "vp-1", "SOLAPE", "Colmenar de Oreja", BRANCH)
    assert branch.label == (
        "ramal 1 · km 0,0–0,3 · Cobertura parcial entre fuentes · Colmenar de Oreja"
    )
    assert branch.axis == ps.PublishedAxis(1, "ramal", 0, 1234)
    assert branch.axis_key == "vp-1~1"
    part = ps.publish_stretch(_stretch(2), "vp-1", "SOLAPE", "Colmenar de Oreja", PART)
    assert part.label.startswith("parte 2 · km 0,0–0,3 · ")
    assert part.axis == ps.PublishedAxis(2, "parte", None, None)
    assert branch.warning == part.warning == ps.SECONDARY_STRETCH_KM_WARNING
    assert "vp-" not in branch.label  # ningún id ni clave de vía en el texto público


def test_textos_de_ejes_secundarios_aprobados_con_su_marca() -> None:
    assert ps.secondary_texts_approved()
    mark = ps.SECONDARY_STRETCH_TEXT_VALIDATION
    assert mark.text_hash == ps.compute_secondary_text_hash()
    assert_referencia_aprobacion(mark.validation_url)
    assert "github.com" not in mark.validation_url
    assert set(ps.SECONDARY_STRETCH_TEXTS) == {
        "SECONDARY_LABEL_BRANCH",
        "SECONDARY_LABEL_PART",
        "SECONDARY_RIBBON_BRANCH",
        "SECONDARY_RIBBON_PART",
        "SECONDARY_STRETCH_KM_WARNING",
    }
    # Los textos del principal siguen con su propia marca.
    assert ps.stretch_texts_approved()


def test_id_publico_distinto_por_eje_y_el_del_principal_no_cambia() -> None:
    main = ps.public_stretch_id("0123456789abcdef", axis_key("vp-1", 0), 100, 900)
    assert main == ps.public_stretch_id("0123456789abcdef", "vp-1", 100, 900)
    assert main != ps.public_stretch_id("0123456789abcdef", axis_key("vp-1", 1), 100, 900)


def _element(
    element_id: str,
    route: str | None,
    km: tuple[float, float] | None,
    indicio: str = "c000000000000001",
) -> TransferElement:
    return TransferElement(element_id, indicio, (), "solape", route, km, (), "f" * 64)


@pytest.mark.parametrize(("key", "base"), [("vp-1", "vp-1"), ("vp-1~3", "vp-1")])
def test_via_base_de_una_clave_de_eje(key: str, base: str) -> None:
    assert base_route(key) == base


def test_traslado_de_unidad_a_un_unico_tramo() -> None:
    old = _element("a" * 16, "vp-1", None)
    new = _element("b" * 16, "vp-1~1", (0.0, 0.3))
    transfers, no_transfers = match_elements("indicios", [old], [new], {old.element_id})
    assert [(t.origin_id, t.target_id) for t in transfers] == [("a" * 16, "b" * 16)]
    assert no_transfers == ()


def test_traslado_de_unidad_a_varios_tramos_es_ambiguo() -> None:
    old = _element("a" * 16, "vp-1", None)
    news = [
        _element("b" * 16, "vp-1", (0.0, 0.3)),
        _element("c" * 16, "vp-1~1", (0.0, 0.3)),
    ]
    transfers, no_transfers = match_elements("indicios", [old], news, {old.element_id})
    assert transfers == ()
    assert [n.reason for n in no_transfers] == ["ambiguo_varios_destinos"]
    assert no_transfers[0].related == ("b" * 16, "c" * 16)


def test_unidad_de_otra_via_no_se_traslada() -> None:
    old = _element("a" * 16, "vp-9", None)
    new = _element("b" * 16, "vp-1", (0.0, 0.3))
    transfers, no_transfers = match_elements("indicios", [old], [new], {old.element_id})
    assert transfers == () and no_transfers[0].reason == "solape_insuficiente"


def test_ramal_y_principal_en_los_mismos_km_no_heredan_el_uno_del_otro() -> None:
    main_old = _element("a" * 16, "vp-1", (0.0, 0.3))
    branch_old = _element("b" * 16, "vp-1~1", (0.0, 0.3))
    main_new = _element("c" * 16, "vp-1", (0.0, 0.3))
    branch_new = _element("d" * 16, "vp-1~1", (0.0, 0.3))
    transfers, no_transfers = match_elements(
        "indicios",
        [main_old, branch_old],
        [main_new, branch_new],
        {main_old.element_id, branch_old.element_id},
    )
    assert {(t.origin_id, t.target_id) for t in transfers} == {
        ("a" * 16, "c" * 16),
        ("b" * 16, "d" * 16),
    }
    assert no_transfers == ()
    # Solo el principal revisado y solo el ramal nuevo: no hay pareja.
    transfers, no_transfers = match_elements(
        "indicios", [main_old], [branch_new], {main_old.element_id}
    )
    assert transfers == () and no_transfers[0].reason == "via_distinta"
