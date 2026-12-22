from datetime import date

import pytest

from parcel_intel.domain import inventory_request_template as tpl


def test_huella_estable_y_de_64_hex() -> None:
    assert tpl.text_hash() == tpl.text_hash()
    assert len(tpl.text_hash()) == 64


def test_texto_vigente_sin_problemas() -> None:
    assert tpl.text_problems() == ()


@pytest.mark.parametrize(
    "text",
    ["el propietario", "ref 28043A00109101", "el tramo", "D. Fulano", "Fincas S.L."],
)
def test_texto_con_problemas(text: str) -> None:
    assert tpl.text_problems(text)


def test_publicable() -> None:
    ok = tpl.LegalReview(True, date(2026, 12, 1), tpl.text_hash())
    assert tpl.is_publishable(ok) is True
    assert tpl.is_publishable(None) is False
    assert tpl.is_publishable(tpl.LegalReview(False, None, None)) is False
    with pytest.raises(tpl.TextModifiedAfterReviewError, match="texto modificado tras la revisión"):
        tpl.is_publishable(tpl.LegalReview(True, date(2026, 12, 1), "0" * 64))


def test_cada_texto_publico_de_la_pagina_entra_en_la_huella(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_intel.adapters.inventory_request.files import render_page

    base = tpl.text_hash()
    for name in ("PAGE_TITLE", "NOTICE", "LINK_LABEL", "LICENSE_NOTE"):
        monkeypatch.setattr(tpl, name, getattr(tpl, name) + " x")
        assert tpl.text_hash() != base, name
        monkeypatch.undo()
    page = render_page()
    fingerprint = tpl.text_fingerprint()
    assert tpl.LICENSE_NOTE in fingerprint
    for paragraph in tpl.BODY_PARAGRAPHS:
        assert paragraph in fingerprint
    assert tpl.LICENSE_NOTE.split(":")[0] in page
