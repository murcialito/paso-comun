"""Textos de la marca pública de revisión de los indicios (historia #735, ADR 0129)."""

from datetime import date

import pytest

from parcel_intel.domain import indicio_public_review_texts as texts
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from tests.marcas import assert_referencia_aprobacion


def _validation(text_hash: str | None = None) -> TextValidation:
    return TextValidation(
        validated_by_founder=date(2026, 12, 9),
        validation_url="https://example.invalid/sintetico",
        text_hash=text_hash or texts.compute_indicio_public_review_text_hash(),
    )


def test_la_marca_del_fundador_es_la_de_los_textos_de_hoy() -> None:
    """El fundador dio la marca el 2026-12-21 (comentario de #861, que sustituye a la de #735 al
    cambiar el aviso de imágenes, #880): vale para los textos de hoy."""
    mark = texts.INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION
    assert mark is not None
    assert_referencia_aprobacion(mark.validation_url)
    assert texts.indicio_public_review_texts_approved() is True


def test_sin_marca_no_esta_aprobada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", None)
    assert texts.indicio_public_review_texts_approved() is False


def test_aprobada_solo_con_la_huella_vigente() -> None:
    assert texts.indicio_public_review_texts_approved(_validation()) is True
    assert texts.indicio_public_review_texts_approved(_validation("0" * 64)) is False


def test_la_marca_vigente_del_modulo_se_lee_en_cada_llamada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", _validation())
    assert texts.indicio_public_review_texts_approved() is True


def test_la_huella_cubre_los_textos_y_conserva_las_lineas_historicas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#871, ADR 0153 §3: la huella no cambia ni un byte aunque «sin confirmar» ya no exista."""
    fingerprint = texts.indicio_public_review_text_fingerprint()
    assert fingerprint == (
        f"REVISADO|{texts.REVIEWED_MARK_TEXT}\n"
        "SIN_CONFIRMAR|Revisado a mano: sin confirmar.\n"
        f"AVISO_IMAGENES|{texts.INDICIO_IMAGES_WARNING_REVIEWED}\n"
        "CAMPO_EN_SIN_CONFIRMAR|false"
    )
    before = texts.compute_indicio_public_review_text_hash()
    monkeypatch.setattr(texts, "REVIEWED_MARK_TEXT", "Otro texto.")
    assert texts.indicio_public_review_texts_approved(_validation(before)) is False


def test_ya_no_hay_marca_sin_confirmar() -> None:
    for name in ("UNCONFIRMED_MARK_TEXT", "FIELD_MARK_ON_UNCONFIRMED"):
        assert not hasattr(texts, name), name


def test_los_textos_no_llevan_palabras_vetadas() -> None:
    for text in (texts.REVIEWED_MARK_TEXT, texts.INDICIO_IMAGES_WARNING_REVIEWED):
        assert banned_words_in(text) == ()


def test_el_aviso_de_revisado_no_dice_que_no_ha_sido_revisado() -> None:
    assert "no ha sido revisado" not in texts.INDICIO_IMAGES_WARNING_REVIEWED


def test_el_error_lleva_el_motivo_fijo() -> None:
    assert str(texts.UnapprovedIndicioPublicReviewTextError()) == (
        texts.INDICIO_PUBLIC_REVIEW_TEXTS_NOT_APPROVED
    )
