"""Textos, marca y entidad del informe por destinatario (historia #571). Sin red."""

import dataclasses
import hashlib
from datetime import date

import pytest

from parcel_intel.domain import report_document as rd
from parcel_intel.domain.convergence import LAYER_ROW_LABEL
from parcel_intel.domain.cut_candidate import CONDITION_ORDER
from parcel_intel.domain.legal_status import TRAIL_LEGAL_STATES
from parcel_intel.domain.municipal_report import FIELD_CHECKS, HISTORIC_SOURCES, HISTORIC_VALUES
from parcel_intel.domain.public_card import BANNED_WORDS, WARNING, TextValidation
from parcel_intel.domain.published_legal_status import LEGAL_STATUS_NO_DATA
from parcel_intel.domain.report_letter import ReportLetter
from parcel_intel.domain.report_recipient import COMPETENCE_AREAS
from tests.fixtures.dossier import sintetico as df
from tests.fixtures.informe import generar as g


def test_cada_valor_cerrado_tiene_su_etiqueta() -> None:
    """Un valor nuevo de un `Literal` sin etiqueta rompería en tiempo de ejecución (#170)."""
    keys = [
        *(f"AREA_{v}" for v in COMPETENCE_AREAS),
        *(f"CONDITION_{v}" for v in CONDITION_ORDER),
        *(f"LEGAL_{v}" for v in TRAIL_LEGAL_STATES),
        *(f"HISTORIC_{v}" for v in HISTORIC_VALUES),
        *(f"SOURCE_{v}" for v in HISTORIC_SOURCES),
        *(f"FIELD_{v}" for v in FIELD_CHECKS),
    ]
    assert [k for k in keys if k not in rd.REPORT_TEXTS] == []


def test_textos_importados_y_comprobacion_de_campo_no_consta() -> None:
    assert rd.REPORT_TEXTS["LEGAL_sin_datos"] is LEGAL_STATUS_NO_DATA
    for source in HISTORIC_SOURCES:
        assert rd.REPORT_TEXTS[f"SOURCE_{source}"] == LAYER_ROW_LABEL[source]
    assert rd.REPORT_TEXTS["FIELD_sin_comprobar"] == "No consta en este informe"
    assert "sin comprobar" not in rd.REPORT_TEXTS["FIELD_sin_comprobar"].casefold()


def test_ningun_texto_lleva_palabras_vetadas() -> None:
    joined = " ".join(rd.REPORT_TEXTS.values()).casefold()
    assert [w for w in BANNED_WORDS if w.casefold() in joined] == []


def test_huella_y_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = hashlib.sha256(rd.report_text_fingerprint().encode("utf-8")).hexdigest()
    assert rd.compute_report_text_hash() == expected
    assert rd.report_text_fingerprint().splitlines()[0].startswith("ANNEX_LINE|")
    assert rd.REPORT_TEXT_VALIDATION is not None and rd.report_texts_approved()
    assert rd.report_texts_approved(g.text_mark())
    monkeypatch.setattr(rd, "REPORT_TEXT_VALIDATION", None)
    assert not rd.report_texts_approved()
    wrong = TextValidation(date(2026, 12, 22), "https://example.invalid", "0" * 64)
    assert not rd.report_texts_approved(wrong)


def test_recuento_y_nombre_de_anexo() -> None:
    assert rd.stretch_count_text(1) == "1 tramo" and rd.stretch_count_text(3) == "3 tramos"
    name = rd.annex_file_name("28043", 7, g.IDS[0])
    assert name == f"28043-anexos/07-{g.IDS[0]}.html" and rd.ANNEX_FILE_RE.fullmatch(name)


def test_identificador_de_destinatario() -> None:
    assert rd.is_recipient_id("entidad-vias") and rd.is_recipient_id("ayto-28043")
    for bad in ("", "Entidad", "a--b", "-a", "a/b", "../x", "a" * 65, 3):
        assert not rd.is_recipient_id(bad)


def test_anadido_de_catastro() -> None:
    with_catastro = df.ficha_candidato(True)
    addendum = rd.catastro_addendum(with_catastro)
    assert addendum is not None and with_catastro.warning == f"{WARNING} {addendum}"
    assert rd.catastro_addendum(df.ficha_candidato(False)) is None
    other = dataclasses.replace(with_catastro, warning="Otro aviso")
    with pytest.raises(rd.InvalidReportDocumentError) as caught:
        rd.catastro_addendum(other)
    assert "Otro aviso" not in str(caught.value)


def _document(**changes: object) -> rd.ReportDocument:
    outcome = g.municipal(g.INE_A, g.IDS[:2])
    report = outcome.reports[0]
    dossiers = tuple(g.dossier(g.INE_A, s.candidate_id) for s in report.stretches)
    annexes = tuple(
        rd.ReportAnnex(
            n, s.candidate_id, rd.annex_file_name(g.INE_A, n, s.candidate_id), "<p>x</p>"
        )
        for n, s in enumerate(report.stretches, start=1)
    )
    base = {
        "report": report,
        "letter": ReportLetter(paragraphs=("Carta",), draft=False),
        "municipality_name": "Colmenar de Oreja",
        "generated_on": g.DAY,
        "dossiers": dossiers,
        "annexes": annexes,
    }
    base.update(changes)
    return rd.ReportDocument(**base)  # type: ignore[arg-type]


def test_documento_valido() -> None:
    document = _document()
    assert len(document.dossiers) == len(document.annexes) == 2


@pytest.mark.parametrize(
    ("field", "changes"),
    [
        ("carta", {"letter": ReportLetter(paragraphs=("x",), draft=True)}),
        ("fecha", {"generated_on": "2026-12-22"}),
        ("municipio", {"municipality_name": "correo@ejemplo"}),
        ("tramos", {"dossiers": ()}),
    ],
)
def test_documento_no_valido(field: str, changes: dict[str, object]) -> None:
    with pytest.raises(rd.InvalidReportDocumentError) as caught:
        _document(**changes)
    assert caught.value.field == field


def test_documento_con_dossier_de_otro_municipio_otra_fecha_o_anexo_desordenado() -> None:
    base = _document()
    other = (g.dossier(g.INE_B, g.IDS[0]), base.dossiers[1])
    with pytest.raises(rd.InvalidReportDocumentError, match="otro municipio"):
        _document(dossiers=other)
    later = tuple(dataclasses.replace(d, generated_on=date(2026, 12, 23)) for d in base.dossiers)
    with pytest.raises(rd.InvalidReportDocumentError, match="otra fecha"):
        _document(dossiers=later)
    with pytest.raises(rd.InvalidReportDocumentError, match="fuera del orden"):
        _document(annexes=tuple(reversed(base.annexes)))
    renamed = (dataclasses.replace(base.annexes[0], file_name="x.html"), base.annexes[1])
    with pytest.raises(rd.InvalidReportDocumentError, match="nombre de fichero"):
        _document(annexes=renamed)
    discrepancy = dataclasses.replace(
        base.dossiers[0], card=df.ficha_discrepancia(), inventory=None
    )
    with pytest.raises(rd.InvalidReportDocumentError, match="tramo a verificar"):
        _document(dossiers=(discrepancy, base.dossiers[1]))
