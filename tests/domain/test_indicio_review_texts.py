"""Textos nuevos de la ficha de indicios del backoffice (historia #567, ADR 0107 §8). La marca de
los textos de estos tests es sintética: la real la pone el fundador."""

from datetime import date

import pytest

from parcel_intel.domain import indicio_review_texts as texts
from parcel_intel.domain.indicio_review_texts import (
    INDICIO_REVIEW_TEXTS,
    IndicioReviewTextsError,
    check_indicio_review_texts,
    compute_indicio_review_text_hash,
    indicio_review_text_fingerprint,
    indicio_review_text_problems,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in


def _mark(text_hash: str | None = None) -> TextValidation:
    return TextValidation(
        validated_by_founder=date(2026, 12, 5),
        validation_url="https://github.com/murcialito/paso-comun/issues/567#issuecomment-0",
        text_hash=text_hash or compute_indicio_review_text_hash(),
    )


def test_los_textos_no_tienen_palabras_vetadas() -> None:
    assert indicio_review_text_problems() == ()
    for text in INDICIO_REVIEW_TEXTS.values():
        assert banned_words_in(text) == ()
        assert text.strip()


def test_la_huella_es_estable_y_cubre_cada_texto() -> None:
    fingerprint = indicio_review_text_fingerprint()
    assert fingerprint.splitlines() == [
        f"{k}|{INDICIO_REVIEW_TEXTS[k]}" for k in sorted(INDICIO_REVIEW_TEXTS)
    ]
    assert len(compute_indicio_review_text_hash()) == 64


def test_con_la_huella_vigente_pasa() -> None:
    check_indicio_review_texts(_mark())


def test_sin_marca_o_con_otra_huella_falla_sin_repetir_textos() -> None:
    with pytest.raises(IndicioReviewTextsError, match="sin marca") as sin:
        check_indicio_review_texts(None)
    with pytest.raises(IndicioReviewTextsError, match="pide un visto bueno nuevo") as otra:
        check_indicio_review_texts(_mark("0" * 64))
    for error in (sin.value, otra.value):
        assert not any(text in error.reason for text in INDICIO_REVIEW_TEXTS.values())


def test_un_texto_con_palabra_vetada_falla_aunque_haya_marca(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = {**INDICIO_REVIEW_TEXTS, "cola_titulo": "Un propietario ilegal"}
    monkeypatch.setattr(texts, "INDICIO_REVIEW_TEXTS", changed)
    with pytest.raises(
        IndicioReviewTextsError, match="cola_titulo: texto con una palabra vetada"
    ) as error:
        check_indicio_review_texts(_mark())
    assert "propietario" not in error.value.reason


def test_sin_argumento_lee_la_marca_vigente_del_modulo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(texts, "INDICIO_REVIEW_TEXT_VALIDATION", None)
    with pytest.raises(IndicioReviewTextsError):
        check_indicio_review_texts()
    monkeypatch.setattr(texts, "INDICIO_REVIEW_TEXT_VALIDATION", _mark())
    check_indicio_review_texts()
