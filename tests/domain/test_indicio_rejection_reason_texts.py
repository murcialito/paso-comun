"""Textos del motivo de rechazo de un indicio y marca del fundador (historia #1047)."""

from datetime import date

import pytest

from parcel_intel.domain import indicio_rejection_reason_texts as texts
from parcel_intel.domain.indicio_rejection_reason_texts import (
    INDICIO_REJECTION_REASON_TEXTS,
    IndicioRejectionReasonTextsError,
    check_indicio_rejection_reason_texts,
    compute_indicio_rejection_reason_text_hash,
    indicio_rejection_reason_text_problems,
)
from parcel_intel.domain.indicio_review import INDICIO_REJECTION_REASONS
from parcel_intel.domain.public_card import TextValidation, banned_words_in


def test_ningun_texto_lleva_palabras_vetadas_y_cada_motivo_tiene_el_suyo() -> None:
    assert indicio_rejection_reason_text_problems() == ()
    for text in INDICIO_REJECTION_REASON_TEXTS.values():
        assert banned_words_in(text) == ()
    keys = [k for k in INDICIO_REJECTION_REASON_TEXTS if k.startswith("motivo.")]
    assert keys == [f"motivo.{reason}" for reason in INDICIO_REJECTION_REASONS]


def test_un_motivo_sin_texto_o_un_texto_de_mas_es_un_problema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sin = {k: v for k, v in INDICIO_REJECTION_REASON_TEXTS.items() if k != "motivo.otro"}
    monkeypatch.setattr(texts, "INDICIO_REJECTION_REASON_TEXTS", sin)
    assert texts.indicio_rejection_reason_text_problems() == ("motivo.otro: motivo sin texto",)
    de_mas = {**INDICIO_REJECTION_REASON_TEXTS, "motivo.nuevo": "Otro más"}
    monkeypatch.setattr(texts, "INDICIO_REJECTION_REASON_TEXTS", de_mas)
    assert "no está en la lista" in texts.indicio_rejection_reason_text_problems()[0]


def test_sin_marca_o_con_otra_huella_no_se_pueden_desplegar() -> None:
    with pytest.raises(IndicioRejectionReasonTextsError, match="sin marca"):
        check_indicio_rejection_reason_texts(None)
    with pytest.raises(IndicioRejectionReasonTextsError, match="distintos de los aprobados"):
        check_indicio_rejection_reason_texts(TextValidation(date(2026, 12, 25), "x", "0" * 64))
    ok = TextValidation(date(2026, 12, 25), "x", compute_indicio_rejection_reason_text_hash())
    check_indicio_rejection_reason_texts(ok)


def test_un_cambio_de_texto_caduca_la_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = TextValidation(date(2026, 12, 25), "x", compute_indicio_rejection_reason_text_hash())
    monkeypatch.setattr(texts, "INDICIO_REJECTION_REASON_TEXT_VALIDATION", ok)
    check_indicio_rejection_reason_texts()
    changed = {**INDICIO_REJECTION_REASON_TEXTS, "leyenda": "Otra leyenda"}
    monkeypatch.setattr(texts, "INDICIO_REJECTION_REASON_TEXTS", changed)
    with pytest.raises(IndicioRejectionReasonTextsError):
        check_indicio_rejection_reason_texts()
