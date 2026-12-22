"""Plantillas del informe por destinatario y de su índice (historia #571). Sin red."""

import html as html_lib
import re
from html.parser import HTMLParser

from parcel_intel.domain.dossier import DOSSIER_SITE_URL
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.municipal_report import build_indexes
from parcel_intel.domain.public_card import OMISSION_NOTICE, WARNING
from parcel_intel.domain.report_document import ReportAnnex, ReportDocument, annex_file_name
from parcel_intel.domain.report_letter import ReportLetter
from parcel_intel.domain.report_render import (
    REPORT_ALLOWED_ELEMENTS,
    render_report,
    render_report_index,
)
from tests.fixtures.informe import generar as g


class _Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)


def _tags(document: str) -> set[str]:
    parser = _Tags()
    parser.feed(document)
    return parser.tags


def _document(ids: tuple[str, ...] = g.IDS, *, catastro: bool = True) -> ReportDocument:
    report = g.municipal(g.INE_A, ids).reports[0]
    dossiers = tuple(
        g.dossier(g.INE_A, s.candidate_id, catastro=catastro) for s in report.stretches
    )
    annexes = tuple(
        ReportAnnex(n, s.candidate_id, annex_file_name(g.INE_A, n, s.candidate_id), "x")
        for n, s in enumerate(report.stretches, start=1)
    )
    return ReportDocument(
        report=report,
        letter=ReportLetter(paragraphs=("Primer párrafo", "Segundo párrafo"), draft=False),
        municipality_name="Colmenar de Oreja",
        generated_on=g.DAY,
        dossiers=dossiers,
        annexes=annexes,
    )


def test_cuerpo_determinista_con_elementos_permitidos_y_comprobaciones() -> None:
    document = _document()
    body = render_report(document)
    assert body == render_report(document)
    assert _tags(body) <= REPORT_ALLOWED_ELEMENTS
    assert check_dossier(body) == ()
    assert re.findall(r'href="([^"]*)"', body) == [DOSSIER_SITE_URL]
    assert "<img" not in body and "<script" not in body


def test_orden_de_los_tramos_y_textos_del_tramo() -> None:
    document = _document()
    body = render_report(document)
    positions = [body.index(f'id="t{n}"') for n in (1, 2, 3)]
    assert positions == sorted(positions)
    assert "Tramo 1 de 3" in body and "Tramo 3 de 3" in body
    assert "Planimetría del IGN: aparece (1875–1880)" in body
    assert "MTN50, primera edición (IGN): sin cobertura" in body
    assert "Puntuación de prioridad de red: 10" in body
    assert "Orden de revisión, no es gravedad ni dictamen." in body
    assert body.count("No consta en este informe") == 4  # resumen y cada tramo
    assert "Las imágenes del tramo están en su anexo" in body
    assert "en la sección «Serie de imágenes» de este documento" not in body


def test_aviso_una_vez_y_fuentes_sin_repetir() -> None:
    body = render_report(_document())
    assert body.count(html_lib.escape(WARNING)) == 1
    provenance = body[body.index('id="procedencia"') :]
    assert provenance.count("<li>\n<p>") == len(g.dossier(g.INE_A, g.IDS[0]).card.sources)
    assert html_lib.escape(OMISSION_NOTICE) not in body


def test_sin_catastro_no_hay_nota_de_catastro() -> None:
    body = render_report(_document(catastro=False))
    assert 'id="t1-catastro"' not in body and check_dossier(body) == ()


def test_indice_sin_enlaces_y_con_ficheros_como_texto() -> None:
    reports = [
        g.municipal(g.INE_A, g.IDS[:2]).reports[0],
        g.municipal(g.INE_B, g.IDS[2:]).reports[0],
    ]
    (index,) = build_indexes(reports)
    names = {g.INE_A: "Colmenar de Oreja", g.INE_B: "Aranjuez"}
    files = {code: f"{code}.html" for code in names}
    document = render_report_index(index, g.DAY, names, files)
    assert document == render_report_index(index, g.DAY, names, files)
    assert _tags(document) <= REPORT_ALLOWED_ELEMENTS and check_dossier(document) == ()
    assert re.findall(r'href="([^"]*)"', document) == [DOSSIER_SITE_URL]
    assert "<code>28013.html</code>" in document and "Aranjuez" in document
    assert "Índice de informes para Entidad sintética" in document and "3 tramos" in document
