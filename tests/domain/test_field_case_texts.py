"""Tests de la frase de los casos de campo positivos (historia #547, ADR 0125 §10)."""

from datetime import date

import pytest

from parcel_intel.domain import field_case_texts
from parcel_intel.domain.public_card import TextValidation


def test_la_marca_vigente_es_la_de_la_frase_de_hoy() -> None:
    mark = field_case_texts.FIELD_CASE_TEXT_VALIDATION
    assert mark is not None
    assert mark.validated_by_founder == date(2026, 12, 8)
    assert mark.text_hash == field_case_texts.compute_field_case_text_hash()
    assert field_case_texts.field_case_texts_approved()


def test_sin_marca_o_con_otra_huella_no_esta_aprobada(monkeypatch: pytest.MonkeyPatch) -> None:
    other = TextValidation(date(2026, 12, 8), "https://example.invalid", "0" * 64)
    assert not field_case_texts.field_case_texts_approved(other)
    monkeypatch.setattr(field_case_texts, "FIELD_CASE_TEXT_VALIDATION", None)
    assert not field_case_texts.field_case_texts_approved()
    monkeypatch.undo()
    monkeypatch.setattr(field_case_texts, "FIELD_CASE_POSITIVE_TEXT", "Otra frase.")
    assert not field_case_texts.field_case_texts_approved()


def test_la_huella_cubre_la_frase() -> None:
    assert field_case_texts.field_case_text_fingerprint() == (
        f"POSITIVO|{field_case_texts.FIELD_CASE_POSITIVE_TEXT}"
    )
