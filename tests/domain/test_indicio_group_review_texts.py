"""Textos de los grupos de tramos y su marca del fundador (historia #1026, hija C de #1018)."""

from datetime import date

import pytest

from parcel_intel.domain import indicio_group_review_texts as texts
from parcel_intel.domain.indicio_group_review_texts import (
    INDICIO_GROUP_REVIEW_TEXTS,
    IndicioGroupReviewTextsError,
    check_indicio_group_review_texts,
    compute_indicio_group_review_text_hash,
    indicio_group_review_text_problems,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in


def test_ningun_texto_lleva_palabras_vetadas() -> None:
    assert indicio_group_review_text_problems() == ()
    for text in INDICIO_GROUP_REVIEW_TEXTS.values():
        assert banned_words_in(text) == ()


def test_la_marca_esta_vacia_y_no_se_puede_desplegar() -> None:
    assert texts.INDICIO_GROUP_REVIEW_TEXT_VALIDATION is None
    with pytest.raises(IndicioGroupReviewTextsError):
        check_indicio_group_review_texts()


def test_con_la_huella_de_hoy_pasa_y_con_otra_no() -> None:
    mark = TextValidation(date(2026, 12, 25), "x", compute_indicio_group_review_text_hash())
    check_indicio_group_review_texts(mark)
    with pytest.raises(IndicioGroupReviewTextsError):
        check_indicio_group_review_texts(TextValidation(date(2026, 12, 25), "x", "0" * 64))


def test_un_cambio_de_texto_cambia_la_huella(monkeypatch: pytest.MonkeyPatch) -> None:
    antes = compute_indicio_group_review_text_hash()
    monkeypatch.setattr(
        texts, "INDICIO_GROUP_REVIEW_TEXTS", {**INDICIO_GROUP_REVIEW_TEXTS, "titulo": "Otro"}
    )
    assert compute_indicio_group_review_text_hash() != antes
