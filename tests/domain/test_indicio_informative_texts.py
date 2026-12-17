"""Textos de la capa informativa de indicios (historia #825, ADR 0145)."""

import hashlib
from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from parcel_intel.domain import indicio_informative_texts as texts
from parcel_intel.domain.indicio_public_marks import PublicInformativeMark
from parcel_intel.domain.indicio_review import INDICIO_QUALIFIERS, INFORMATIVE_QUALIFIERS
from parcel_intel.domain.public_card import TextValidation

# Literales aprobados por el fundador en #820 (comentarios 7784245386/7784295098 y 7784473442).
APROBADOS = {
    "titulo": "Trazados informativos (prioridad baja)",
    "nota": (
        "Tramos revisados por una persona que difieren del trazado oficial pero no impiden el "
        "paso. Son informativos: no son cortes ni indican ninguna irregularidad. Pueden "
        "interesar al ayuntamiento para aclarar el trazado."
    ),
    "desplazado_transitable": ("Informativo: trazado desplazado respecto al oficial, transitable."),
    "acceso_dificil_sin_ocupacion": (
        "Informativo: acceso difícil por una obra o un desnivel; no se observa ocupación."
    ),
    "desdibujado_sin_ocupacion": (
        "Informativo: el camino se ha ido desdibujando con el tiempo; no se observa ocupación."
    ),
}


def test_los_literales_son_los_aprobados() -> None:
    assert texts.INFORMATIVE_LAYER_TITLE == APROBADOS["titulo"]
    assert texts.INFORMATIVE_LAYER_NOTE == APROBADOS["nota"]
    for qualifier, text in texts.INFORMATIVE_CARD_TEXTS.items():
        assert text == APROBADOS[qualifier]


def test_un_texto_por_calificativo_informativo_en_el_orden_de_la_lista() -> None:
    assert set(texts.INFORMATIVE_CARD_TEXTS) == INFORMATIVE_QUALIFIERS
    assert list(texts.INFORMATIVE_CARD_TEXTS) == [
        q for q in INDICIO_QUALIFIERS if q in INFORMATIVE_QUALIFIERS
    ]
    with pytest.raises(TypeError):
        texts.INFORMATIVE_CARD_TEXTS["desplazado_transitable"] = "x"  # type: ignore[index]


def test_la_huella_cubre_titulo_nota_y_textos() -> None:
    fingerprint = texts.indicio_informative_text_fingerprint()
    assert fingerprint.splitlines() == [
        f"CAPA_TITULO|{APROBADOS['titulo']}",
        f"CAPA_NOTA|{APROBADOS['nota']}",
        f"desplazado_transitable|{APROBADOS['desplazado_transitable']}",
        f"acceso_dificil_sin_ocupacion|{APROBADOS['acceso_dificil_sin_ocupacion']}",
        f"desdibujado_sin_ocupacion|{APROBADOS['desdibujado_sin_ocupacion']}",
    ]
    assert (
        texts.compute_indicio_informative_text_hash()
        == hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()
    )


def test_la_marca_vigente_cita_820_y_tiene_la_huella_de_hoy() -> None:
    mark = texts.INDICIO_INFORMATIVE_TEXT_VALIDATION
    assert mark is not None
    assert mark.validated_by_founder == date(2026, 12, 16)
    assert "/issues/820#issuecomment-" in mark.validation_url
    assert texts.indicio_informative_texts_approved()


def test_otra_huella_o_sin_marca_no_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    other = TextValidation(date(2026, 12, 16), "https://example.invalid/x", "0" * 64)
    assert not texts.indicio_informative_texts_approved(other)
    monkeypatch.setattr(texts, "INDICIO_INFORMATIVE_TEXT_VALIDATION", None)
    assert not texts.indicio_informative_texts_approved()


def test_textos_de_ficha_ignora_los_no_informativos_y_ordena() -> None:
    assert texts.informative_card_texts(("estrechamiento_requiere_deslinde",)) == ()
    assert texts.informative_card_texts(
        ("desdibujado_sin_ocupacion", "estrechamiento_requiere_deslinde", "desplazado_transitable")
    ) == (APROBADOS["desplazado_transitable"], APROBADOS["desdibujado_sin_ocupacion"])


def test_el_error_lleva_un_mensaje_fijo() -> None:
    assert str(texts.UnapprovedIndicioInformativeTextError()) == (
        texts.INDICIO_INFORMATIVE_TEXTS_NOT_APPROVED
    )


def test_la_marca_publica_no_admite_vacia_ni_repetidos() -> None:
    with pytest.raises(ValueError):
        PublicInformativeMark(())
    with pytest.raises(ValueError):
        PublicInformativeMark(("a", "a"))
    mark = PublicInformativeMark(("a",))
    with pytest.raises(FrozenInstanceError):
        mark.textos = ("b",)  # type: ignore[misc]
