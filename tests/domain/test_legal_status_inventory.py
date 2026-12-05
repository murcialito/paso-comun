"""Actos del inventario de vías pecuarias de la Comunidad de Madrid (historia #618, ADR 0112):
entidades, resolución, textos internos y textos públicos con su marca."""

import re
from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BOCM_SOURCE,
    INVENTORY_LICENSE,
    INVENTORY_SOURCE,
    INVENTORY_URL_PREFIX,
    ActScope,
    BulletinDisposition,
    CuratedLegalAct,
    CuratedTrailLegalStatus,
    InvalidLegalStatusError,
    InventoryDisposition,
    LegalAct,
    LegalStatusCatalog,
    bocm_pdf_url,
    cite_disposition,
    describe_legal_status,
    disposition_origin,
    format_edition,
    inventory_edition,
    needs_width_orders,
    resolve_legal_statuses,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotPublishableError,
    LegalStatusUnit,
    legal_status_notes,
    public_citation,
    publish_legal_statuses,
)

INV_ID = "INVENTARIO-VP-CM-2026-05"
URL = INVENTORY_URL_PREFIX + "inventario_vp_mayo_2026.xlsx"
EXTRACTED = date(2026, 12, 5)
VIA = ActScope("via_completa")


def _disposition(**changes: object) -> InventoryDisposition:
    values: dict[str, object] = {
        "identifier": INV_ID,
        "url": URL,
        "extracted_on": EXTRACTED,
        "provenance": Provenance(INVENTORY_SOURCE, URL, EXTRACTED, INVENTORY_LICENSE),
    }
    values.update(changes)
    return InventoryDisposition(**values)  # type: ignore[arg-type]


def _curated(kind: str, day: date | None = date(1944, 10, 5), **kw: object) -> CuratedLegalAct:
    return CuratedLegalAct(kind=kind, disposition_id=INV_ID, scope=VIA, act_date=day, **kw)  # type: ignore[arg-type]


def _catalog(*acts: CuratedLegalAct) -> LegalStatusCatalog:
    return LegalStatusCatalog(
        "28013",
        (_disposition(),),
        (CuratedTrailLegalStatus("Vereda de Mora", 1, acts),),
    )


def _approved() -> TextValidation:
    return TextValidation(
        date(2026, 12, 5), "https://example.invalid", pls.compute_legal_status_inventory_text_hash()
    )


def test_edicion_y_origen_por_identificador() -> None:
    assert inventory_edition(INV_ID) == (2026, 5)
    assert inventory_edition("INVENTARIO-VP-CM-2026-13") is None
    assert format_edition(2026, 5) == "mayo de 2026"
    assert disposition_origin(INV_ID) == "inventario_comunidad"
    assert disposition_origin("BOE-A-1974-44784") == "boletin"
    assert disposition_origin("BOCM-20130417-22") == "boletin"
    assert disposition_origin("otra-cosa") is None


def test_disposicion_de_inventario_y_sus_invariantes() -> None:
    assert _disposition().identifier == INV_ID
    bad: list[dict[str, object]] = [
        {"identifier": "INVENTARIO-VP-CM-26-05"},
        {"url": "https://www.comunidad.madrid/otra.xlsx"},
        {"url": INVENTORY_URL_PREFIX + "hoja.pdf"},
        {"extracted_on": date(2026, 4, 30)},  # anterior a la edición
        {"provenance": Provenance("otra", URL, EXTRACTED, INVENTORY_LICENSE)},
        {"provenance": Provenance(INVENTORY_SOURCE, URL, date(2026, 12, 6), INVENTORY_LICENSE)},
        {"provenance": Provenance(INVENTORY_SOURCE, URL, EXTRACTED, "CC BY 4.0")},
        {
            "provenance": Provenance(
                INVENTORY_SOURCE, URL, EXTRACTED, INVENTORY_LICENSE, Redistribution.PUBLIC
            )
        },
    ]
    for changes in bad:
        with pytest.raises(InvalidLegalStatusError) as info:
            _disposition(**changes)
        assert "CC BY" not in str(info.value) and "otra" not in str(info.value)


def test_acto_curado_de_inventario() -> None:
    act = _curated("clasificacion", date(1935, 9, 30))
    assert act.origin == "inventario_comunidad" and not act.cites_width_order
    assert _curated("deslinde_aprobado").origin == "inventario_comunidad"
    assert _curated("amojonamiento", date(2000, 1, 25)).kind == "amojonamiento"
    for kind in (
        "deslinde_inicio",
        "deslinde_informacion_publica",
        "antecedente_acuerdo_municipal",
    ):
        with pytest.raises(InvalidLegalStatusError, match="solo puede ser"):
            _curated(kind)
    with pytest.raises(InvalidLegalStatusError, match="falta la fecha"):
        _curated("clasificacion", None)
    with pytest.raises(InvalidLegalStatusError, match="precisión de mes"):
        _curated("deslinde_aprobado", date(1944, 10, 1), date_precision="mes")
    with pytest.raises(InvalidLegalStatusError, match="sin_tramo_asignado"):
        CuratedLegalAct("clasificacion", INV_ID, ActScope("sin_tramo_asignado"), date(1935, 9, 30))
    # Las de boletín, como antes.
    boe = CuratedLegalAct("clasificacion", "BOE-A-1974-44784", VIA, None)
    assert boe.origin == "boletin" and boe.cites_width_order


def test_catalogo_con_inventario() -> None:
    catalog = _catalog(_curated("clasificacion", date(1935, 9, 30)), _curated("deslinde_aprobado"))
    assert not needs_width_orders(catalog)
    with pytest.raises(InvalidLegalStatusError, match="posterior a la de extracción"):
        _catalog(_curated("clasificacion", date(2026, 12, 6)))
    with pytest.raises(InvalidLegalStatusError, match="ningún acto la cita"):
        url = bocm_pdf_url("BOCM-20130417-22")
        LegalStatusCatalog(
            "28013",
            (
                _disposition(),
                BulletinDisposition(
                    "BOCM-20130417-22",
                    "BOCM",
                    date(2013, 4, 17),
                    url,
                    Provenance(BOCM_SOURCE, url, date(2026, 11, 29), BOCM_LICENSE),
                ),
            ),
            (CuratedTrailLegalStatus("Vereda de Mora", 1, (_curated("deslinde_aprobado"),)),),
        )
    with pytest.raises(InvalidLegalStatusError, match="no está declarada"):
        LegalStatusCatalog(
            "28013",
            (),
            (CuratedTrailLegalStatus("Vereda de Mora", 1, (_curated("clasificacion"),)),),
        )


def test_resolver_sin_anchuras_y_textos_internos() -> None:
    catalog = _catalog(_curated("clasificacion", date(1935, 9, 30)), _curated("deslinde_aprobado"))
    [status] = resolve_legal_statuses(catalog, None)
    classification, survey = status.acts
    for act in status.acts:
        assert act.origin == "inventario_comunidad"
        assert (act.bulletin, act.published_on, act.page, act.url) == (None, None, None, URL)
        assert act.provenance == _disposition().provenance
    assert cite_disposition(survey) == "inventario de la Comunidad de Madrid, datos a mayo de 2026"
    assert describe_legal_status("clasificada_sin_deslinde_localizado", [classification]) == (
        "clasificada el 30 de septiembre de 1935 (inventario de la Comunidad de Madrid, datos a "
        "mayo de 2026); deslinde no localizado en las fuentes consultadas"
    )
    assert describe_legal_status("deslindada", [classification, survey]) == (
        "deslinde aprobado el 5 de octubre de 1944 (inventario de la Comunidad de Madrid, datos "
        "a mayo de 2026)"
    )


def test_acto_resuelto_invariantes() -> None:
    [status] = resolve_legal_statuses(_catalog(_curated("deslinde_aprobado")), None)
    [act] = status.acts
    with pytest.raises(InvalidLegalStatusError):
        replace(act, bulletin="BOE")
    with pytest.raises(InvalidLegalStatusError):
        replace(act, published_on=date(1944, 11, 1))
    with pytest.raises(InvalidLegalStatusError):
        replace(act, page=3)
    with pytest.raises(InvalidLegalStatusError):
        replace(act, kind="deslinde_inicio")
    with pytest.raises(InvalidLegalStatusError):
        replace(act, identifier="BOE-A-1944-1")
    with pytest.raises(InvalidLegalStatusError):
        LegalAct(
            "deslinde_aprobado",
            date(2013, 3, 8),
            "dia",
            VIA,
            "BOCM-20130417-22",
            None,
            "https://example.invalid",
            date(2013, 4, 17),
            None,
            None,
            act.provenance,
        )


def test_textos_publicos_de_inventario_y_su_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    # Huella y textos: «según el inventario», sin palabras vetadas ni ausencias afirmadas.
    assert set(pls.LEGAL_STATUS_INVENTORY_TEXTS.values()) == {
        pls.LEGAL_STATUS_INVENTORY_CLASSIFIED,
        pls.LEGAL_STATUS_INVENTORY_DELIMITED,
        pls.LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY,
        pls.LEGAL_STATUS_INVENTORY_CITATION,
        pls.LEGAL_STATUS_INVENTORY_SOURCE_MENTION,
        pls.LEGAL_STATUS_INVENTORY_NOTICE,
    }
    for text in pls.LEGAL_STATUS_INVENTORY_TEXTS.values():
        folded = text.casefold()
        assert not any(re.search(rf"\b{re.escape(w)}\b", folded) for w in BANNED_WORDS), text
        assert not re.search(r"\bno\s+exist", folded)
    assert re.fullmatch(r"[0-9a-f]{64}", pls.compute_legal_status_inventory_text_hash())
    # Sin marca, nada de inventario se publica; con ella, sí.
    [status] = resolve_legal_statuses(_catalog(_curated("deslinde_aprobado")), None)
    unit = LegalStatusUnit("Vereda de Mora", "deslindada", status.acts)
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", None)
    with pytest.raises(LegalStatusNotPublishableError) as info:
        publish_legal_statuses([unit])
    assert info.value.reason == pls.REASON_INVENTORY_TEXTS_NOT_APPROVED
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", _approved())
    published = publish_legal_statuses([unit])
    [item] = published
    assert item.text == (
        "Vía deslindada (5-10-1944, según el inventario de la Comunidad de Madrid; resolución "
        "no localizada)"
    )
    [act] = item.acts
    assert act.citation == public_citation(status.acts[0])
    assert (
        act.citation
        == "Inventario de vías pecuarias de la Comunidad de Madrid, datos a mayo de 2026"
    )
    assert act.origin == "inventario_comunidad" and act.bulletin is None
    notes = legal_status_notes([published])
    assert notes is not None and notes.inventory_validation == _approved()
    assert pls.inventory_source_mention(INV_ID, EXTRACTED) == (
        "Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias, datos a mayo "
        "de 2026, extraído el 5-12-2026"
    )
    # Sin inventario, el bloque no lleva la marca del inventario.
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", None)
    empty = publish_legal_statuses([LegalStatusUnit("Vereda de Mora", "sin_datos", ())])
    notes = legal_status_notes([empty])
    assert notes is not None and notes.inventory_validation is None
