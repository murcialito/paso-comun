"""Historia #569: carta modelo de presentación con texto aprobado."""

import re
from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain import report_letter as rl
from parcel_intel.domain.dossier_checks import EXTRA_BANNED_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation
from parcel_intel.domain.report_recipient import (
    Competence,
    Recipient,
    RecipientAssignment,
    RecipientProvenance,
)

pytestmark = pytest.mark.acceptance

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
OK = TextValidation(
    date(2099, 1, 1), "https://example.org/ok", rl.compute_report_letter_text_hash()
)
DAY = date(2099, 2, 3)
_HOLE = re.compile(r"\\\{\w+\\\}")


def test_ca1_plantillas_cerradas_con_huecos_tipados() -> None:
    """Dado un destinatario y un recuento de tramos, cuando se genera la carta, entonces el
    texto sale de plantillas cerradas con huecos tipados (destinatario, municipio, número de
    tramos, fecha), sin texto libre."""
    letter = rl.build_report_letter(WITH_COPY, "Sintético", 4, DAY, validation=OK)
    text = "\n".join(letter.paragraphs)
    assert ENTITY.name in text and "Sintético" in text and "4 tramos" in text
    assert "03/02/2099" in text
    patterns = [
        re.compile(_HOLE.sub(".+", re.escape(template)))
        for template in rl.REPORT_LETTER_TEXTS.values()
    ]
    for paragraph in letter.paragraphs:
        assert any(pattern.fullmatch(paragraph) for pattern in patterns)
    with pytest.raises(rl.ReportLetterError):
        rl.build_report_letter(WITH_COPY, "Sintético", 0, DAY, validation=OK)
    with pytest.raises(rl.ReportLetterError):
        rl.build_report_letter(WITH_COPY, "Sintético", 2, "ayer", validation=OK)  # type: ignore[arg-type]


def test_ca2_sin_marca_o_con_otra_huella_no_se_genera(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dado el texto de cada plantilla, entonces tiene la marca `REPORT_LETTER_TEXT_VALIDATION`
    con huella; sin marca o con otra huella la carta no se genera (falla con motivo)."""
    assert rl.REPORT_LETTER_TEXT_VALIDATION is not None
    assert rl.report_letter_texts_approved()
    monkeypatch.setattr(rl, "REPORT_LETTER_TEXT_VALIDATION", None)
    with pytest.raises(rl.ReportLetterError) as sin:
        rl.build_report_letter(NO_COPY, "Sintético", 2, DAY)
    assert sin.value.reason == "texto_sin_aprobar"
    with pytest.raises(rl.ReportLetterError) as otra:
        rl.build_report_letter(
            NO_COPY, "Sintético", 2, DAY, validation=replace(OK, text_hash="0" * 64)
        )
    assert otra.value.reason == "huella_distinta"
    assert rl.build_report_letter(NO_COPY, "Sintético", 2, DAY, validation=OK).presentable


def test_ca3_sin_afirmaciones_ni_nombres_y_firma_vacia() -> None:
    """Dada cualquier carta, entonces no contiene afirmaciones de ilegalidad, culpa, nombres de
    propietarios ni referencias catastrales (pasa las comprobaciones de palabras vetadas del
    dossier, #191) y deja el espacio de firma vacío para la asociación."""
    for assignment in (WITH_COPY, NO_COPY):
        for n in (1, 5):
            letter = rl.build_report_letter(assignment, "Sintético", n, DAY, allow_draft=True)
            text = "\n".join(letter.paragraphs).casefold()
            for term in (*BANNED_WORDS, *EXTRA_BANNED_TERMS):
                assert term.casefold() not in text
            assert CADASTRAL_REFERENCE_RE.search(text) is None
            assert "@" not in text
            assert letter.signature == ""
    for value in rl.REPORT_LETTER_TEXTS.values():
        assert not any(term in value.casefold() for term in (*BANNED_WORDS, *EXTRA_BANNED_TERMS))


def test_ca4_copia_informativa_con_frase_aprobada() -> None:
    """Dado un informe con copia informativa, entonces la carta lo dice con la frase aprobada."""
    letter = rl.build_report_letter(WITH_COPY, "Sintético", 2, DAY, validation=OK)
    assert rl.LETTER_COPY.format(copia=TOWN.name) in letter.paragraphs
    sin = rl.build_report_letter(NO_COPY, "Sintético", 2, DAY, validation=OK)
    assert not any(p.startswith("Se remite copia") for p in sin.paragraphs)


def test_ca5_borrador_marcado_y_no_presentable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hasta el visto bueno del fundador, el texto queda como borrador marcado y los comandos
    que lo usan se niegan a producir un informe «presentable»."""
    monkeypatch.setattr(rl, "REPORT_LETTER_TEXT_VALIDATION", None)
    letter = rl.build_report_letter(WITH_COPY, "Sintético", 2, DAY, allow_draft=True)
    assert letter.draft and not letter.presentable
    assert letter.paragraphs[0] == rl.LETTER_DRAFT_BANNER
    with pytest.raises(rl.ReportLetterError) as error:
        rl.require_presentable(letter)
    assert error.value.reason == "borrador"
