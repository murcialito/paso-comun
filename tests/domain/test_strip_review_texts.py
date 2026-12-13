"""Textos de la cola y la ficha de franjas del backoffice (historia #774, ADR 0135 §7)."""

from dataclasses import replace

import pytest

from parcel_intel.domain import strip_review_texts as texts
from parcel_intel.domain.strip_review_texts import (
    STRIP_REVIEW_TEXTS,
    StripReviewTextsError,
    check_strip_review_texts,
    compute_strip_review_text_hash,
    strip_review_text_fingerprint,
    strip_review_text_problems,
)
from tests.fixtures.backoffice_franjas.generar import approved_mark


def test_los_textos_pasan_el_veto_de_palabras() -> None:
    assert strip_review_text_problems() == ()


def test_la_huella_cubre_cada_clave_y_cada_texto(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = strip_review_text_fingerprint().split("\n")
    assert lines == sorted(lines)
    assert len(lines) == len(STRIP_REVIEW_TEXTS)
    before = compute_strip_review_text_hash()
    monkeypatch.setitem(STRIP_REVIEW_TEXTS, "cola_titulo", "otro")
    assert compute_strip_review_text_hash() != before


def test_sin_marca_o_con_otra_huella_no_vale() -> None:
    with pytest.raises(StripReviewTextsError, match="sin marca"):
        check_strip_review_texts(None)
    with pytest.raises(StripReviewTextsError, match="visto bueno nuevo"):
        check_strip_review_texts(replace(approved_mark(), text_hash="0" * 64))
    check_strip_review_texts(approved_mark())


def test_una_palabra_vetada_se_nombra_por_clave_sin_repetir_el_texto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(STRIP_REVIEW_TEXTS, "cola_titulo", "Un hallazgo de titularidad")
    with pytest.raises(StripReviewTextsError) as caught:
        check_strip_review_texts(approved_mark())
    assert caught.value.reason == "cola_titulo: texto con una palabra vetada"
    assert "titularidad" not in caught.value.reason


def test_la_marca_vigente_es_none_o_coincide_con_los_textos() -> None:
    mark = texts.STRIP_REVIEW_TEXT_VALIDATION
    assert mark is None or mark.text_hash == compute_strip_review_text_hash()
