"""Textos del cruce de cauce y marca del fundador (historia #1011, resto del CA5 de #1010)."""

from datetime import date

import pytest

from parcel_intel.domain import watercourse_crossing_review_texts as texts
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.watercourse_crossing_review_texts import (
    WATERCOURSE_CROSSING_REVIEW_TEXTS,
    WatercourseCrossingReviewTextsError,
    check_watercourse_crossing_review_texts,
    compute_watercourse_crossing_review_text_hash,
    watercourse_crossing_review_text_problems,
)


def test_ningun_texto_lleva_palabras_vetadas() -> None:
    assert watercourse_crossing_review_text_problems() == ()
    for text in WATERCOURSE_CROSSING_REVIEW_TEXTS.values():
        assert banned_words_in(text) == ()


def test_la_marca_vigente_es_la_de_los_textos_de_hoy() -> None:
    mark = texts.WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION
    assert mark is not None and mark.validated_by_founder == date(2026, 12, 25)
    assert mark.text_hash == compute_watercourse_crossing_review_text_hash()
    check_watercourse_crossing_review_texts()


def test_sin_marca_o_con_otra_huella_no_se_pueden_desplegar() -> None:
    with pytest.raises(WatercourseCrossingReviewTextsError):
        check_watercourse_crossing_review_texts(None)
    with pytest.raises(WatercourseCrossingReviewTextsError):
        check_watercourse_crossing_review_texts(TextValidation(date(2026, 12, 25), "x", "0" * 64))


def test_un_cambio_de_texto_caduca_la_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = {**WATERCOURSE_CROSSING_REVIEW_TEXTS, "titulo": "Otro título"}
    monkeypatch.setattr(texts, "WATERCOURSE_CROSSING_REVIEW_TEXTS", changed)
    with pytest.raises(WatercourseCrossingReviewTextsError):
        check_watercourse_crossing_review_texts()


def test_textos_transversales_sin_palabras_vetadas_y_con_marca_vigente() -> None:
    assert texts.watercourse_traversal_review_text_problems() == ()
    mark = texts.WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION
    assert mark is not None and mark.validated_by_founder == date(2026, 12, 25)
    assert mark.text_hash == texts.compute_watercourse_traversal_review_text_hash()
    texts.check_watercourse_traversal_review_texts()
    with pytest.raises(WatercourseCrossingReviewTextsError):
        texts.check_watercourse_traversal_review_texts(None)
    with pytest.raises(WatercourseCrossingReviewTextsError):
        texts.check_watercourse_traversal_review_texts(
            TextValidation(date(2026, 12, 25), "x", "0" * 64)
        )


def test_un_cambio_de_texto_transversal_no_invalida_la_marca_del_a_lo_largo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = {**texts.WATERCOURSE_TRAVERSAL_REVIEW_TEXTS, "rotulo_cola": "Otro"}
    monkeypatch.setattr(texts, "WATERCOURSE_TRAVERSAL_REVIEW_TEXTS", changed)
    with pytest.raises(WatercourseCrossingReviewTextsError):
        texts.check_watercourse_traversal_review_texts()
    check_watercourse_crossing_review_texts()
