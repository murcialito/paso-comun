"""Contexto retirado de la ficha de la vía (historia #730): bloque, orden y marca por huella."""

from datetime import date

import pytest

from parcel_intel.domain import withdrawn_context as wc
from parcel_intel.domain.piece_withdrawal import WithdrawalReason
from parcel_intel.domain.public_card import TextValidation


@pytest.fixture
def approved(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    mark = TextValidation(
        date(2026, 12, 10), "https://example.invalid/x", wc.compute_withdrawn_context_text_hash()
    )
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", mark)
    return mark


ONE_ROUTE: tuple[tuple[str, tuple[WithdrawalReason, ...]], ...] = (("vp-1", ("zona_edificada",)),)


def test_sin_marca_no_hay_bloque_pero_si_notas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", None)
    assert wc.withdrawn_context(ONE_ROUTE) is None
    assert wc.withdrawn_context_notes(ONE_ROUTE) == wc.WithdrawnContextNotes(
        routes=1, validation=None
    )


def test_otra_huella_no_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        wc,
        "WITHDRAWN_CONTEXT_TEXT_VALIDATION",
        TextValidation(date(2026, 12, 10), "https://example.invalid/x", "0" * 64),
    )
    assert wc.withdrawn_context(ONE_ROUTE) is None


def test_orden_fijo_y_un_solo_texto_para_urbano_y_urbanizable(approved: TextValidation) -> None:
    by_route: tuple[tuple[str, tuple[WithdrawalReason, ...]], ...] = (
        ("vp-2", ("suelo_urbano", "suelo_urbanizable")),
        ("vp-1", ("parcelacion_catalogada", "zona_edificada", "suelo_urbano")),
    )
    block = wc.withdrawn_context(by_route)
    assert block is not None
    assert [r.route for r in block.routes] == ["vp-1", "vp-2"]
    assert [(t.motive, t.text) for t in block.routes[0].texts] == [
        ("parcelacion_catalogada", wc.WITHDRAWN_CONTEXT_CATALOGUED),
        ("zona_edificada", wc.WITHDRAWN_CONTEXT_BUILT),
        ("suelo_urbano_o_urbanizable", wc.WITHDRAWN_CONTEXT_URBAN),
    ]
    assert [(t.motive, t.text) for t in block.routes[1].texts] == [
        ("suelo_urbano_o_urbanizable", wc.WITHDRAWN_CONTEXT_URBAN)
    ]


def test_infraestructura_al_final_y_vias_solo_de_infraestructura(approved: TextValidation) -> None:
    by_route: tuple[tuple[str, tuple[WithdrawalReason, ...]], ...] = (
        ("vp-2", ("zona_edificada",)),
    )
    block = wc.withdrawn_context(by_route, ("vp-1", "vp-2"))
    assert block is not None
    assert [r.route for r in block.routes] == ["vp-1", "vp-2"]
    assert [t.motive for t in block.routes[0].texts] == ["infraestructura"]
    assert [t.motive for t in block.routes[1].texts] == ["zona_edificada", "infraestructura"]
    assert block.routes[0].texts[0].text == wc.WITHDRAWN_CONTEXT_INFRASTRUCTURE
    notes = wc.withdrawn_context_notes(by_route, ("vp-1", "vp-2"))
    assert notes is not None and notes.routes == 2


def test_una_via_solo_de_infraestructura_cuenta_sin_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", None)
    assert wc.withdrawn_context((), ("vp-1",)) is None
    assert wc.withdrawn_context_notes((), ("vp-1",)) == wc.WithdrawnContextNotes(
        routes=1, validation=None
    )


def test_texto_y_motivos_invalidos_fallan() -> None:
    with pytest.raises(wc.InvalidWithdrawnContextError):
        wc.PublishedWithdrawnText(motive="infraestructura", text="")
    first = wc.PublishedWithdrawnText(motive="infraestructura", text="a")
    second = wc.PublishedWithdrawnText(motive="zona_edificada", text="b")
    with pytest.raises(wc.InvalidWithdrawnContextError):
        wc.PublishedWithdrawnRoute(route="vp-1", texts=(first, second))


def test_sin_vias_no_hay_bloque_ni_notas(approved: TextValidation) -> None:
    assert wc.withdrawn_context(()) is None
    assert wc.withdrawn_context_notes(()) is None


def test_los_textos_no_llevan_palabras_vetadas() -> None:
    assert wc.withdrawn_context_text_problems() == ()
