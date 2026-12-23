"""Tests de la carta modelo de presentación de informes (historia #569)."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain import report_letter as rl
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.report_letter import (
    ReportLetterError,
    build_report_letter,
    compute_report_letter_text_hash,
    report_letter_texts_approved,
    require_presentable,
)
from parcel_intel.domain.report_recipient import (
    Competence,
    Recipient,
    RecipientAssignment,
    RecipientProvenance,
)

PROV = RecipientProvenance(url="https://example.org/x", consulted_on=date(2099, 1, 1), licence="l")
ENTITY = Recipient(
    "entidad-vias",
    "entidad",
    "Entidad sintética",
    None,
    None,
    ("vias_pecuarias",),
    ("99001",),
    PROV,
)
TOWN = Recipient(
    "ayto-99001",
    "ayuntamiento",
    "Ayuntamiento de Sintético",
    None,
    None,
    ("caminos_municipales",),
    ("99001",),
    PROV,
)
COMP = Competence("vias_pecuarias", "via_pecuaria_oficial", ("via_pecuaria_oficial",))
WITH_COPY = RecipientAssignment("99001", COMP, ENTITY, (TOWN,))
NO_COPY = RecipientAssignment("99001", COMP, TOWN, ())
APPROVED = TextValidation(
    date(2099, 1, 1), "https://example.org/ok", compute_report_letter_text_hash()
)
DAY = date(2099, 2, 3)


def test_sin_marca_no_se_genera(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rl, "REPORT_LETTER_TEXT_VALIDATION", None)
    with pytest.raises(ReportLetterError) as error:
        build_report_letter(NO_COPY, "Sintético", 2, DAY)
    assert error.value.reason == "texto_sin_aprobar"


def test_otra_huella_no_se_genera() -> None:
    stale = replace(APPROVED, text_hash="0" * 64)
    with pytest.raises(ReportLetterError) as error:
        build_report_letter(NO_COPY, "Sintético", 2, DAY, validation=stale)
    assert error.value.reason == "huella_distinta"
    assert not report_letter_texts_approved(stale)


def test_aprobada_es_presentable_sin_firma() -> None:
    letter = build_report_letter(NO_COPY, "Sintético", 3, DAY, validation=APPROVED)
    assert letter.presentable and letter.signature == ""
    assert require_presentable(letter) is letter
    text = "\n".join(letter.paragraphs)
    assert "3 tramos señalados" in text and "03/02/2099" in text
    assert "Ayuntamiento de Sintético" in text and "BORRADOR" not in text
    assert letter.paragraphs[-1] == rl.LETTER_SIGNATURE_HEADING


def test_singular() -> None:
    letter = build_report_letter(NO_COPY, "Sintético", 1, DAY, validation=APPROVED)
    assert "1 tramo señalado" in "\n".join(letter.paragraphs)


def test_copia_informativa() -> None:
    letter = build_report_letter(WITH_COPY, "Sintético", 2, DAY, validation=APPROVED)
    assert rl.LETTER_COPY.format(copia=TOWN.name) in letter.paragraphs
    plain = build_report_letter(NO_COPY, "Sintético", 2, DAY, validation=APPROVED)
    assert not any("copia informativa" in p for p in plain.paragraphs)


def test_borrador_marcado_y_no_presentable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rl, "REPORT_LETTER_TEXT_VALIDATION", None)
    letter = build_report_letter(WITH_COPY, "Sintético", 2, DAY, allow_draft=True)
    assert letter.draft and letter.paragraphs[0] == rl.LETTER_DRAFT_BANNER
    with pytest.raises(ReportLetterError) as error:
        require_presentable(letter)
    assert error.value.reason == "borrador"


@pytest.mark.parametrize("count", [0, -1])
def test_sin_tramos(count: int) -> None:
    with pytest.raises(ReportLetterError) as error:
        build_report_letter(NO_COPY, "Sintético", count, DAY, validation=APPROVED)
    assert error.value.reason == "sin_tramos"


@pytest.mark.parametrize(
    "municipality",
    ["", "A@b.es", "Ilegal", " Sintético", "x\ny", "Dueño"],
)
def test_huecos_invalidos_no_repiten_el_valor(municipality: str) -> None:
    with pytest.raises(ReportLetterError) as error:
        build_report_letter(NO_COPY, municipality, 2, DAY, validation=APPROVED)
    assert error.value.reason in {"hueco_no_valido", "texto_vetado"}
    if municipality.strip():
        assert municipality not in str(error.value)


def test_tramos_no_entero_y_tope() -> None:
    for bad in (True, 2.5, rl.MAX_STRETCH_COUNT + 1):
        with pytest.raises(ReportLetterError):
            build_report_letter(
                NO_COPY,
                "Sintético",
                bad,  # type: ignore[arg-type]
                DAY,
                validation=APPROVED,
            )


def test_plantilla_con_palabra_vetada_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rl, "LETTER_NATURE", "Es una ilegalidad.")
    with pytest.raises(ReportLetterError) as error:
        build_report_letter(NO_COPY, "Sintético", 2, DAY, allow_draft=True)
    assert error.value.reason == "texto_vetado"


def test_la_huella_cambia_con_cada_texto(monkeypatch: pytest.MonkeyPatch) -> None:
    before = compute_report_letter_text_hash()
    monkeypatch.setitem(rl.REPORT_LETTER_TEXTS, "LETTER_CLOSING", "Saludos,")
    assert compute_report_letter_text_hash() != before
    assert len(before) == 64


def test_plantillas_del_modulo_coinciden_con_el_diccionario() -> None:
    for key, value in rl.REPORT_LETTER_TEXTS.items():
        assert getattr(rl, key) == value
