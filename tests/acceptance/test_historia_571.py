"""Historia #571: comando `informe`, informe por destinatario en HTML autocontenido con las
comprobaciones del dossier (ADR 0162). Los docstrings copian el criterio.

Entradas SINTÉTICAS de `tests/fixtures/informe/generar.py`: para el comando, el candidato
«aprobado» de `tests/fixtures/candidatos_revision/` con sus imágenes y su ficha de inventario
(fixtures del dossier) y las capas de `tests/fixtures/candidatos_publicar/capas`; para el caso
de uso, informes de #570 con los destinatarios de `tests/municipal_report_support.py` y
dossiers de `tests/fixtures/dossier/sintetico.py`. Las marcas de la carta y de los textos se
calculan en la fixture y se ponen con `monkeypatch`: las reales siguen vacías (decisión P2).
"""

import hashlib
import html as html_lib
import os
import re
import socket
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.files.report_sink import FileReportSink
from parcel_intel.application.generate_municipal_report import (
    GenerateMunicipalReportUseCase,
    ReportGenerationResult,
)
from parcel_intel.cli import main
from parcel_intel.domain import report_document, report_letter, report_render
from parcel_intel.domain.dossier import DOSSIER_SITE_URL, DOSSIER_SUPPORT_LINE
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.public_candidate_card import PublicCandidateCard
from parcel_intel.domain.public_card import WARNING, TextValidation
from parcel_intel.domain.report_document import (
    ReportTextsNotApprovedError,
    catastro_addendum,
)
from tests.fixtures.candidatos_revision import generar as revision
from tests.fixtures.dossier import sintetico as dossier_fixture
from tests.fixtures.informe import generar as g

pytestmark = pytest.mark.acceptance

INE = g.INE_A
APPROVED = revision.candidates()["aprobado"]
TODAY = date(2026, 12, 22)


@pytest.fixture
def marks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(report_letter, "REPORT_LETTER_TEXT_VALIDATION", g.letter_mark())
    monkeypatch.setattr(report_document, "REPORT_TEXT_VALIDATION", g.text_mark())


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("el informe no usa la red")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def _cli(base: Path, *extra: str, note: str | None = None) -> int:
    args = ["informe", *g.write_cli_inputs(base, note=note), *extra]
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code


def _use_case(
    base: Path,
    result: object,
    prepare: g.PrepareDossiers | None = None,
    *,
    letter: object = "mark",
    texts: object = "mark",
) -> tuple[GenerateMunicipalReportUseCase, g.BuildReports, g.PrepareDossiers]:
    build = g.BuildReports(result)  # type: ignore[arg-type]
    prepare = prepare or g.PrepareDossiers()
    use_case = GenerateMunicipalReportUseCase(
        build_reports=build,
        prepare_dossiers=prepare,
        sink=FileReportSink(base / "salida"),
        letter_validation=g.letter_mark() if letter == "mark" else letter,  # type: ignore[arg-type]
        text_validation=g.text_mark() if texts == "mark" else texts,  # type: ignore[arg-type]
    )
    return use_case, build, prepare


def _files(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def _texts(root: Path) -> dict[str, str]:
    return {name: data.decode("utf-8") for name, data in _files(root).items()}


def _sections(document: str) -> list[str]:
    return re.findall(r'<(?:section|div class="tramo") id="([a-z0-9-]+)"', document)


def _two_municipalities() -> object:
    return g.reports_result(g.municipal(g.INE_A, g.IDS[:2]), g.municipal(g.INE_B, g.IDS[2:]))


# --- CA1 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca1_escribe_por_destinatario_e_indice_con_varios_municipios(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado `informe --municipio 28043 [--municipio ...] [--destinatario <id>]`, cuando
    hay aprobados vigentes, entonces escribe en `data/derived/informes/<destinatario>/<ine>.html`
    (fuera de git) y un `indice.html` por destinatario cuando se piden varios municipios."""
    assert main._build_parser().parse_args(["informe"]).salida == Path("data/derived/informes")
    assert _cli(tmp_path / "uno", "--municipio", INE) == 0
    out = capsys.readouterr().out
    body = tmp_path / "uno" / "salida" / "entidad-vias" / f"{INE}.html"
    assert body.is_file() and f"escrito entidad-vias {INE}: {body}" in out
    assert not (body.parent / "indice.html").exists()

    code = _cli(tmp_path / "dos", "--municipio", INE, "--municipio", g.INE_B)
    captured = capsys.readouterr()
    assert code == 0
    index = tmp_path / "dos" / "salida" / "entidad-vias" / "indice.html"
    assert index.is_file() and f"indice entidad-vias: {index}" in captured.out
    assert f"sin tramos aprobados {g.INE_B}" in captured.err

    code = _cli(tmp_path / "tres", "--municipio", INE, "--destinatario", "entidad-vias")
    assert code == 0 and (tmp_path / "tres" / "salida" / "entidad-vias" / f"{INE}.html").is_file()


# --- CA2 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("no_network")
def test_ca2_carta_indice_resumen_y_fichas_sin_fotos_y_anexo_completo(tmp_path: Path) -> None:
    """CA2. Dado el informe, entonces contiene carta (aprobada), índice y resumen, y la ficha
    de cada tramo reutilizando el render del dossier, con mapa estático y sin red. (P1, opción
    A: la serie de imágenes de cada tramo va en su anexo `<ine>-anexos/NN-<candidate_id>.html`,
    que es el dossier completo del tramo.)"""
    result = g.reports_result(g.municipal(INE, g.IDS))
    use_case, _, _ = _use_case(tmp_path, result)
    outcome = use_case.execute([INE], [], TODAY).outcomes[0]
    assert outcome.status == "escrito"
    files = _texts(tmp_path / "salida" / "entidad-vias")
    body = files[f"{INE}.html"]
    ids = _sections(body)
    assert ids[:4] == ["portada", "carta", "indice", "resumen"]
    for n in (1, 2, 3):
        for part in ("identificacion", "ficha", "evidencia", "anexo"):
            assert f"t{n}-{part}" in ids
    assert ids.index("resumen") < ids.index("t1") < ids.index("t2") < ids.index("t3")
    assert ids[-2:] == ["aviso", "procedencia"]
    assert "A la atención de Entidad sintética:" in body and '<div class="firma"></div>' in body
    assert body.count('<figure class="mapa">') == 3 and "<img" not in body
    assert "Serie de imágenes</h2>" not in body
    for n, cid in enumerate(g.IDS, start=1):
        name = f"{INE}-anexos/{n:02d}-{cid}.html"
        assert files[name] == render_dossier(g.dossier(INE, cid))
        assert "<img" in files[name] and f"Anexo {n}: {name}" in body


# --- CA3 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks")
def test_ca3_cuerpo_o_anexo_que_incumple_no_escribe_nada_y_el_lote_sigue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un informe, cuando se escribe, entonces el cuerpo y cada anexo pasan
    `check_dossier` enteros. Si alguno incumple una regla, se nombra la regla (nunca el texto)
    y no se escribe nada de ese informe. El lote sigue y el comando sale con 1."""
    secret = "delito sintético secreto"
    bad_body = g.municipal(g.INE_A, g.IDS[:1], reasons={g.IDS[0]: secret})
    ok = g.municipal(g.INE_B, g.IDS[2:])
    use_case, _, _ = _use_case(tmp_path / "a", g.reports_result(bad_body, ok))
    result = use_case.execute([g.INE_A, g.INE_B], [], TODAY)
    by_code = {o.municipality_code: o for o in result.outcomes}
    assert by_code[g.INE_A].status == "fallo"
    assert by_code[g.INE_A].reason == (
        "el informe incumple las comprobaciones de texto: palabra_vetada"
    )
    assert secret not in str(by_code[g.INE_A].reason)
    assert by_code[g.INE_B].status == "escrito" and result.failed
    written = _files(tmp_path / "a" / "salida")
    assert not any(name.startswith(f"entidad-vias/{g.INE_A}") for name in written)

    bad_annex = g.with_note(g.prepared_ok(g.INE_A, g.IDS[0]), html="<p>delito</p>")
    use_case, _, _ = _use_case(
        tmp_path / "b",
        g.reports_result(g.municipal(g.INE_A, g.IDS[:1])),
        g.PrepareDossiers({(g.INE_A, g.IDS[0]): bad_annex}),
    )
    outcome = use_case.execute([g.INE_A], [], TODAY).outcomes[0]
    assert outcome.status == "fallo" and "el anexo 1 incumple" in str(outcome.reason)
    assert "palabra_vetada" in str(outcome.reason) and not (tmp_path / "b" / "salida").exists()

    main._print_report_result(result)
    err = capsys.readouterr().err
    assert f"fallido {g.INE_A} entidad-vias: el informe incumple" in err and secret not in err


# --- CA4 ---------------------------------------------------------------------------------
def test_ca4_sin_visto_bueno_se_niega_sin_leer_entradas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado que la carta no tiene visto bueno (#569) (o, según P2, que no lo tienen los
    textos del informe), cuando se ejecuta, entonces se niega a producir ningún informe, sin
    leer entradas, y sale con 1."""
    assert report_letter.report_letter_texts_approved()
    assert report_document.report_texts_approved()
    wrong = TextValidation(TODAY, "https://example.invalid/otra", "0" * 64)
    cases = (
        (None, g.text_mark()),
        (wrong, g.text_mark()),
        (g.letter_mark(), None),
        (g.letter_mark(), wrong),
    )
    for letter, texts in cases:
        # `None` pide la marca del módulo: se parchea a `None` para probar la falta de marca.
        monkeypatch.setattr(report_letter, "REPORT_LETTER_TEXT_VALIDATION", None)
        monkeypatch.setattr(report_document, "REPORT_TEXT_VALIDATION", None)
        use_case, build, prepare = _use_case(
            tmp_path, _two_municipalities(), letter=letter, texts=texts
        )
        with pytest.raises(ReportTextsNotApprovedError):
            use_case.execute([INE], [], TODAY)
        assert build.calls == [] and prepare.calls == []

    # Por el comando: sin marcas (parcheadas a `None`) y con entradas que ni existen.
    monkeypatch.setattr(report_letter, "REPORT_LETTER_TEXT_VALIDATION", None)
    monkeypatch.setattr(report_document, "REPORT_TEXT_VALIDATION", None)
    parsed = main._build_parser().parse_args(
        ["informe", "--municipio", INE, "--salida", str(tmp_path / "salida")]
    )
    assert parsed.func(parsed) == 1
    err = capsys.readouterr().err
    assert "la carta no tiene el visto bueno del fundador" in err
    assert not (tmp_path / "salida").exists()
    monkeypatch.setattr(report_letter, "REPORT_LETTER_TEXT_VALIDATION", g.letter_mark())
    assert parsed.func(parsed) == 1
    assert "los textos del informe no tienen el visto bueno" in capsys.readouterr().err


# --- CA5 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks")
def test_ca5_html_de_mas_de_8_mb_falla_sin_escribir_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado un HTML (cuerpo, anexo o índice) de más de 8.000.000 bytes, entonces falla
    sin escribir nada de ese informe, como el dossier."""
    assert report_document.REPORT_MAX_BYTES == 8_000_000 == report_render.REPORT_MAX_BYTES
    one = g.municipal(INE, g.IDS[:1])
    big_body = g.municipal(
        INE, g.IDS[:1], reasons={g.IDS[0]: ("motivo sintético " * 500_000).strip()}
    )
    padded = g.prepared_ok(INE, g.IDS[0])
    padded = g.with_note(padded, html=str(padded.html) + " " * 8_000_000)
    cases = {
        "cuerpo": (g.reports_result(big_body), g.PrepareDossiers()),
        "anexo": (g.reports_result(one), g.PrepareDossiers({(INE, g.IDS[0]): padded})),
    }
    for label, (result, prepare) in cases.items():
        use_case, _, _ = _use_case(tmp_path / label, result, prepare)
        outcome = use_case.execute([INE], [], TODAY).outcomes[0]
        assert outcome.status == "fallo", label
        assert "y el tope es 8000000 bytes" in str(outcome.reason), label
        assert not (tmp_path / label / "salida").exists(), label

    # El índice es pequeño: se rebaja el tope solo al pintarlo.
    original = report_render.render_report_index

    def index_over_limit(*args: object) -> str:
        document = original(*args)  # type: ignore[arg-type]
        monkeypatch.setattr(report_render, "REPORT_MAX_BYTES", len(document) - 1)
        try:
            return report_render.check_report_size(document)
        finally:
            monkeypatch.setattr(report_render, "REPORT_MAX_BYTES", 8_000_000)

    monkeypatch.setattr(
        "parcel_intel.application.generate_municipal_report.render_report_index",
        index_over_limit,
    )
    use_case, _, _ = _use_case(tmp_path / "indice", _two_municipalities())
    index_result = use_case.execute([g.INE_A, g.INE_B], [], TODAY)
    assert index_result.index_paths == ()
    assert "el tope es" in index_result.index_failures[0][1]
    assert not (tmp_path / "indice" / "salida" / "entidad-vias" / "indice.html").exists()
    # El tope es inclusivo: igual al tamaño, vale.
    assert report_render.check_report_size("x" * 8_000_000) == "x" * 8_000_000
    with pytest.raises(report_render.ReportTooLargeError):
        report_render.check_report_size("x" * 8_000_001)


# --- CA6 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca6_reproducible_fecha_del_dia_y_recordatorio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. La salida es reproducible byte a byte, también los anexos y el índice. La fecha es
    la del día y el reloj solo se lee en `cli/`. stderr recuerda que el informe no es un
    dictamen y solo debe presentarse tras una revisión humana real."""
    monkeypatch.setattr(main, "_today", lambda: TODAY)
    runs = []
    for name in ("a", "b"):
        assert _cli(tmp_path / name, "--municipio", INE, "--municipio", g.INE_B) == 0
        runs.append(_files(tmp_path / name / "salida"))
    assert runs[0] == runs[1]
    assert {"entidad-vias/indice.html", f"entidad-vias/{INE}.html"} <= set(runs[0])
    assert any("-anexos/" in name for name in runs[0])
    body = runs[0][f"entidad-vias/{INE}.html"].decode("utf-8")
    assert '<time datetime="2026-12-22">22/12/2026</time>' in body
    assert "Fecha: 22/12/2026" in body
    err = capsys.readouterr().err
    assert (
        "Recordatorio: el informe no es un dictamen y solo debe presentarse tras una revisión "
        "humana real." in err
    )
    src = Path(main.__file__).resolve().parents[1]
    for module in (
        "domain/report_document.py",
        "domain/report_render.py",
        "application/generate_municipal_report.py",
        "adapters/files/report_sink.py",
    ):
        text = (src / module).read_text(encoding="utf-8")
        assert "today(" not in text and ".now(" not in text and "time.time" not in text


# --- CA7 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca7_sin_municipio_sale_con_1_sin_red_llm_ni_base_de_datos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Sin `--municipio` sale con 1. Sin red, sin LLM y sin base de datos."""
    assert _cli(tmp_path) == 1
    err = capsys.readouterr().err
    assert "Indica --municipio <INE> (repetible)." in err and "Recordatorio" in err
    assert not (tmp_path / "salida").exists()
    assert _cli(tmp_path / "con", "--municipio", INE) == 0  # con el socket bloqueado
    src = Path(main.__file__).resolve().parents[1]
    for module in (
        "domain/report_document.py",
        "domain/report_render.py",
        "application/generate_municipal_report.py",
        "adapters/files/report_sink.py",
        "ports/report_sink.py",
    ):
        text = (src / module).read_text(encoding="utf-8")
        imports = re.findall(r"^(?:from|import) ([\w.]+)", text, re.MULTILINE)
        assert imports and all(
            name.startswith(
                ("parcel_intel.domain", "parcel_intel.ports", "parcel_intel.application")
            )
            or name in {"hashlib", "re", "html", "os", "shutil", "tempfile", "dataclasses"}
            or name.startswith(("collections", "datetime", "typing", "pathlib"))
            for name in imports
        ), (module, imports)


# --- CA8 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca8_revision_provisional_falla_el_municipio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado un municipio con un tramo aprobado cuya revisión es provisional (de prueba,
    `is_provisional_review`), entonces ese municipio falla con el motivo del dossier y no se
    escribe ninguno de sus informes."""
    code = _cli(tmp_path, "--municipio", INE, note="Revisión de prueba del piloto")
    err = capsys.readouterr().err
    assert code == 1
    assert (
        f"fallido {INE}: la revisión es provisional (de prueba): rehaz la revisión antes de "
        "generar" in err
    )
    assert not (tmp_path / "salida").exists() or _files(tmp_path / "salida") == {}


# --- CA9 ---------------------------------------------------------------------------------
@pytest.mark.usefixtures("no_network")
def test_ca9_aviso_y_linea_fija_una_vez_y_catastro_en_cada_tramo(tmp_path: Path) -> None:
    """CA9. Dado un informe con varios tramos cuyas fichas llevan el añadido de Catastro en el
    aviso, entonces el aviso general (`WARNING`) y la línea fija salen una sola vez en el
    cuerpo, y cada añadido de Catastro sale en la ficha de su tramo. El único `href` es el del
    sitio: tampoco hay enlaces relativos a los anexos ni al índice, que se citan como texto."""
    prepare = g.PrepareDossiers({(INE, g.IDS[1]): g.prepared_ok(INE, g.IDS[1], catastro=False)})
    use_case, _, _ = _use_case(tmp_path, _two_municipalities(), prepare)
    result = use_case.execute([g.INE_A, g.INE_B], [], TODAY)
    assert not result.failed
    files = _texts(tmp_path / "salida" / "entidad-vias")
    body = files[f"{INE}.html"]
    assert body.count(html_lib.escape(WARNING)) == 1
    assert body.count(html_lib.escape(DOSSIER_SUPPORT_LINE)) == 1
    card = dossier_fixture.ficha_candidato(True)
    assert isinstance(card, PublicCandidateCard)
    addendum = catastro_addendum(card)
    assert addendum is not None
    first = re.search(r'id="t1".*?(?=id="t2")', body, re.DOTALL)
    second = re.search(r'id="t2".*?(?=id="aviso")', body, re.DOTALL)
    assert first and html_lib.escape(addendum) in first.group(0)
    assert second and html_lib.escape(addendum) not in second.group(0)
    for name, document in files.items():
        assert re.findall(r'href="([^"]*)"', document) == [DOSSIER_SITE_URL], name
        assert check_dossier(document) == (), name
    assert f"{INE}-anexos/01-{g.IDS[0]}.html" in body
    assert f"{INE}.html" in files["indice.html"]


# --- CA10 --------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca10_sin_ids_de_trazado_notas_coordenadas_ni_titularidad(tmp_path: Path) -> None:
    """CA10. Ni el cuerpo, ni los anexos, ni el índice contienen ids de trazado, notas de
    revisión, coordenadas en texto ni datos de titularidad. Se prueba con una fixture que tiene
    esos valores en las entradas."""
    note = f"{g.SECRET_NOTE}; {g.SECRET_OWNER}"
    assert _cli(tmp_path, "--municipio", INE, "--municipio", g.INE_B, note=note) == 0
    files = _texts(tmp_path / "salida")
    assert len(files) == 3  # cuerpo, un anexo e índice
    trail_id = APPROVED.subject.trail_id
    for name, document in files.items():
        text = html_lib.unescape(document)
        for planted in (g.SECRET_NOTE, g.SECRET_OWNER, g.SECRET_COORDS, trail_id, "4437654"):
            assert planted not in text, (name, planted)
        assert check_dossier(document) == (), name  # sin titularidad ni referencias


# --- CA11 --------------------------------------------------------------------------------
HTML_MAIN: dict[tuple[str, str, str, str, str], str] = {
    ("cand_catastro", "sin_mapa", "sin_inv", "sin_img", "sin_norm"): (
        "bd2e51cb7161d1b63a9c886017894b222b2e9c73f9c1bd67ebdc8528da9bf079"
    ),
    ("cand_catastro", "sin_mapa", "sin_inv", "sin_img", "norm"): (
        "281e683406a606c40ad28d47ca609f95c995e771e3ae7e1e33416eda87535965"
    ),
    ("cand_catastro", "sin_mapa", "sin_inv", "img", "sin_norm"): (
        "bc2c85a6fd1108d8ac84fef28a9be20464a4a2ec79ffada2babeeb093f0775cd"
    ),
    ("cand_catastro", "sin_mapa", "sin_inv", "img", "norm"): (
        "4ea881c4a3f186d18b356725e57efc59e140e3a346bba25ae2326abdf1616662"
    ),
    ("cand_catastro", "sin_mapa", "inv_min", "sin_img", "sin_norm"): (
        "2f84bb6e50fad0592267d73c153cad62ca67c4b00fecc4ec4f7eb7ca6d376305"
    ),
    ("cand_catastro", "sin_mapa", "inv_min", "sin_img", "norm"): (
        "61109771e65ceb5ee3dc0c4f7fc21fdf7c87f27385b2978914cd681520bf6771"
    ),
    ("cand_catastro", "sin_mapa", "inv_min", "img", "sin_norm"): (
        "ab9bc94e06f111b30cb24cfe76c70adff99d75e18fe042cb98aaf844b2d2a479"
    ),
    ("cand_catastro", "sin_mapa", "inv_min", "img", "norm"): (
        "fda740e2c66618c8540d6678f9d2446e56f457ef56db90b179ad3144632148f0"
    ),
    ("cand_catastro", "sin_mapa", "inv_full", "sin_img", "sin_norm"): (
        "00e873399be2e647120bce5a82ca8b8df9510e1ba95e87e240f7df49339c869b"
    ),
    ("cand_catastro", "sin_mapa", "inv_full", "sin_img", "norm"): (
        "75b13ae2518e0035bd4fab02d345f78e8f33068981813747d64b6f0fd148b53d"
    ),
    ("cand_catastro", "sin_mapa", "inv_full", "img", "sin_norm"): (
        "8c962f51cfdd042b6ce58bf3d6a14f816d3f4de8ae2c51811ddb109b02110447"
    ),
    ("cand_catastro", "sin_mapa", "inv_full", "img", "norm"): (
        "daf2d610e4a14c3db40a5d97bf8cea46c0c672ba96b6f4889ce85f611a7d537d"
    ),
    ("cand_catastro", "mapa", "sin_inv", "sin_img", "sin_norm"): (
        "68a9c4f00cb23509bdbc69ebf9244413384b1e3f7d6559a5db171e91bb318459"
    ),
    ("cand_catastro", "mapa", "sin_inv", "sin_img", "norm"): (
        "97acab7300e4d3c25e30fb3b32efb471ccfcbbca474ffc2af024834775b8a922"
    ),
    ("cand_catastro", "mapa", "sin_inv", "img", "sin_norm"): (
        "1eedb91e98b47756451d7bc81c9160bb98f4fbf7b5aa395761bdc16b99f9b763"
    ),
    ("cand_catastro", "mapa", "sin_inv", "img", "norm"): (
        "a2b041fc46ae1ef1be2f078ca59f81bda3ab3498d358d84f2401b52330938f25"
    ),
    ("cand_catastro", "mapa", "inv_min", "sin_img", "sin_norm"): (
        "0eaf4b8f03ea3c86bfa7024b90244fe73b55d2a09b342bf6ced4b2c7567a0654"
    ),
    ("cand_catastro", "mapa", "inv_min", "sin_img", "norm"): (
        "8e972bc944aa5fd77b75666c67f74129cb844c150f20ac195d3adada671f7c68"
    ),
    ("cand_catastro", "mapa", "inv_min", "img", "sin_norm"): (
        "9c652ebe9533849ef591ac1428981c2e79ef0890bbc11de4efb78dba8547a9fe"
    ),
    ("cand_catastro", "mapa", "inv_min", "img", "norm"): (
        "cf0cd71b708943846bb99c232d736eb788b84272c2d266a136e688277f2b8ec3"
    ),
    ("cand_catastro", "mapa", "inv_full", "sin_img", "sin_norm"): (
        "4c516042ff77fe0a1316882008f534b207ff07f331c067b0f0d46916f137b47f"
    ),
    ("cand_catastro", "mapa", "inv_full", "sin_img", "norm"): (
        "971f6b229672ee7101022042d6189141417850b5e0ec43ba0ac8a417cb3b64bf"
    ),
    ("cand_catastro", "mapa", "inv_full", "img", "sin_norm"): (
        "c469984844bfde1fa79c4f9c48ef454f71670510d5d98b674cc81fbe864d1fd7"
    ),
    ("cand_catastro", "mapa", "inv_full", "img", "norm"): (
        "051180598cfdcaa5a8a84020c9db2c933afd88fbe2872b5f21e00971fa4be66e"
    ),
    ("cand_sin", "sin_mapa", "sin_inv", "sin_img", "sin_norm"): (
        "0edde1639652a5e51930bafb1b19fd2fe1f9e7450c06c935ce20865cfc94d76f"
    ),
    ("cand_sin", "sin_mapa", "sin_inv", "sin_img", "norm"): (
        "54e30fa65b2fe3198b043d59f952fdf02d4b21372511ff087a29e358e3ec4212"
    ),
    ("cand_sin", "sin_mapa", "sin_inv", "img", "sin_norm"): (
        "a30dd31f5fde92f623f71bf74e3fd76c9826ec8066c11023a515459faa3a7660"
    ),
    ("cand_sin", "sin_mapa", "sin_inv", "img", "norm"): (
        "15330c11b979a6018738e692d0236c46aeff3baa6cfd94b59bed73e8afd414ff"
    ),
    ("cand_sin", "sin_mapa", "inv_min", "sin_img", "sin_norm"): (
        "9178d39aa98865cdcd2bbec57e9c083f3922903fec970ea5fed75fc489cce651"
    ),
    ("cand_sin", "sin_mapa", "inv_min", "sin_img", "norm"): (
        "27763b4aad8101b18a3e4e17bb6c7c52dbd2840a928ef67f433a43f9fdfae2dd"
    ),
    ("cand_sin", "sin_mapa", "inv_min", "img", "sin_norm"): (
        "7ee057ed0931331ce9207ef7b976e76d363ac1edc22b45d3237624afff69b337"
    ),
    ("cand_sin", "sin_mapa", "inv_min", "img", "norm"): (
        "4599dc41b39989ce41528b36c7fc5bbbddaec823495e21161983e292c59a44b5"
    ),
    ("cand_sin", "sin_mapa", "inv_full", "sin_img", "sin_norm"): (
        "370c718f2ff6e1a2aa004d0d431c5b34fcd53d4f87863215ab6a1999e8e8d358"
    ),
    ("cand_sin", "sin_mapa", "inv_full", "sin_img", "norm"): (
        "79f629c16862836adb647d690885553a76caa5df3a2cb546f5ae25647aeb68a6"
    ),
    ("cand_sin", "sin_mapa", "inv_full", "img", "sin_norm"): (
        "8b3199449ccb9168cbc8a9491c9cf930beba5259fffb7cf92857b7cf6443dcf3"
    ),
    ("cand_sin", "sin_mapa", "inv_full", "img", "norm"): (
        "befab477b42190e2c74265512633af2eb033b90cf9aa424b2dfcf8af95836911"
    ),
    ("cand_sin", "mapa", "sin_inv", "sin_img", "sin_norm"): (
        "cfed7dd66bd7058a9e2296029deda035619a3f65394067112741c6d9d81d793a"
    ),
    ("cand_sin", "mapa", "sin_inv", "sin_img", "norm"): (
        "dfa68cbcd9b6c69498849a3e96863d18ddef3c05d97d90e08af8ca8c442f1258"
    ),
    ("cand_sin", "mapa", "sin_inv", "img", "sin_norm"): (
        "f748613a8f2ca3b2967955b172776ca87138fe725fd80d83c16cad15aaac0d35"
    ),
    ("cand_sin", "mapa", "sin_inv", "img", "norm"): (
        "e3b3b15fda854a846e41c77e451a96268ff2cd003bec7a17cae4717dba368870"
    ),
    ("cand_sin", "mapa", "inv_min", "sin_img", "sin_norm"): (
        "523898431d8ce5e6c71f5c4aec462bfa95b5dd1fb6476f8efd4b57fda2099a93"
    ),
    ("cand_sin", "mapa", "inv_min", "sin_img", "norm"): (
        "3e021c570fc1cc73cb8b48db5fcd7c8994077508aa36335d169e682992061bb0"
    ),
    ("cand_sin", "mapa", "inv_min", "img", "sin_norm"): (
        "95d0166b3e3abbfdb7ec41311de54525f1942262a1cebfebb245dcd45f01a806"
    ),
    ("cand_sin", "mapa", "inv_min", "img", "norm"): (
        "d0a80cd98163ba2d69d39ecda005140b7084080110b1e610b1e7efd443f79ca4"
    ),
    ("cand_sin", "mapa", "inv_full", "sin_img", "sin_norm"): (
        "08ca2fd28b69900d9f7caca9ab8f562f78d85e2a3161bb3db0de6ba1251b317b"
    ),
    ("cand_sin", "mapa", "inv_full", "sin_img", "norm"): (
        "80635d60910e6cbcdb24061d807f5ebbdb0999e809b2c28597d56430f6775ecc"
    ),
    ("cand_sin", "mapa", "inv_full", "img", "sin_norm"): (
        "8bf7897e3eaba5318f27d42b1fa9966b3e5de1f2d99e30bae2e2a870ff6363f9"
    ),
    ("cand_sin", "mapa", "inv_full", "img", "norm"): (
        "2128c4eb866016fd460a9a490eb5f2784947bd9c0f0238c93e2fbf56fadc353b"
    ),
    ("disc", "sin_mapa", "sin_inv", "sin_img", "sin_norm"): (
        "c3182067e71d283fe7d54903db8259e4adc7549e608663955832e41920cc71bc"
    ),
    ("disc", "sin_mapa", "sin_inv", "sin_img", "norm"): (
        "e95bbb14729330e87c0060e7ab125adafe7e4c4833fcb24437a02761a2699aec"
    ),
    ("disc", "sin_mapa", "sin_inv", "img", "sin_norm"): (
        "11f7c86a541961976ec36b101f6c0fed0fdc2ce0f926a29905c6af8bf58e8167"
    ),
    ("disc", "sin_mapa", "sin_inv", "img", "norm"): (
        "a9ed94dbd5ec93075646609184865c4c0c00365b64d2db78093ec988a7594544"
    ),
    ("disc", "mapa", "sin_inv", "sin_img", "sin_norm"): (
        "048e4826d9536a97aa192ffbd968e1866d70466a6d2441fc6fcdc9222ac07e73"
    ),
    ("disc", "mapa", "sin_inv", "sin_img", "norm"): (
        "29287f9f2e99a950d5ff33c1a2f4a7929145474df72f003ba85e67868b18b8be"
    ),
    ("disc", "mapa", "sin_inv", "img", "sin_norm"): (
        "50f60b65797ad4ad10f602ce79af78ea9dad90d6ae22145c9940696801ce1e7f"
    ),
    ("disc", "mapa", "sin_inv", "img", "norm"): (
        "06fce1df904a441019f17ea470d0b836eabb978b8bbba51f6d84670092a844b9"
    ),
}
"""sha256 de `render_dossier` en `main` (85d33eef, antes de #571) por variante de (ficha,
mapa, inventario, imágenes, normativa). La ficha de discrepancia no admite inventario.
Las ocho `disc` se recalcularon en #1033 («v4» por «v5» en la ficha): solo cambia la etiqueta."""


def test_ca11_el_dossier_sigue_igual_byte_a_byte_que_en_main() -> None:
    """CA11. `render_dossier` y el comando `dossier` siguen produciendo el mismo HTML byte a
    byte que en `main`. Se prueba con las huellas sha256 de las fixtures existentes (lección de
    #289)."""
    cards: dict[str, Callable[[], Any]] = {
        "cand_catastro": lambda: dossier_fixture.ficha_candidato(True),
        "cand_sin": lambda: dossier_fixture.ficha_candidato(False),
        "disc": dossier_fixture.ficha_discrepancia,
    }
    inventories: dict[str, Callable[[], Any]] = {
        "sin_inv": lambda: None,
        "inv_min": dossier_fixture.inventario_minimo,
        "inv_full": dossier_fixture.inventario_completo,
    }
    assert len(HTML_MAIN) == 56
    for (card, map_, inventory, images, normative), digest in HTML_MAIN.items():
        dossier = dossier_fixture.dossier_sintetico(
            card=cards[card](),
            identification=dossier_fixture.identificacion_sintetica(
                map=dossier_fixture.mapa_sintetico() if map_ == "mapa" else None
            ),
            images=dossier_fixture.serie_sintetica() if images == "img" else None,
            normative=dossier_fixture.normativa_sintetica() if normative == "norm" else None,
            inventory=inventories[inventory](),
        )
        document = render_dossier(dossier)
        assert hashlib.sha256(document.encode("utf-8")).hexdigest() == digest


# --- CA12 --------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks")
def test_ca12_el_indice_solo_si_se_escribieron_todos_sus_informes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. El índice de un destinatario se escribe solo si se escribieron todos sus informes
    del lote. Si falla uno, el índice no se escribe y stderr lo dice."""
    failing = g.with_note(g.prepared_ok(g.INE_B, g.IDS[2]), dossier=None, html=None, reason="x")
    prepare = g.PrepareDossiers({(g.INE_B, g.IDS[2]): failing})
    use_case, _, _ = _use_case(tmp_path, _two_municipalities(), prepare)
    result = use_case.execute([g.INE_A, g.INE_B], [], TODAY)
    assert isinstance(result, ReportGenerationResult) and result.failed
    out = tmp_path / "salida" / "entidad-vias"
    assert (out / f"{g.INE_A}.html").is_file() and not (out / f"{g.INE_B}.html").exists()
    assert not (out / "indice.html").exists() and result.index_paths == ()
    main._print_report_result(result)
    err = capsys.readouterr().err
    assert f"fallido {g.INE_B} entidad-vias: tramo {g.IDS[2]}: x" in err
    assert (
        "indice no escrito entidad-vias: no se escribe el índice: falló algún informe de este "
        "destinatario" in err
    )


# --- CA13 --------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks", "no_network")
def test_ca13_destinatario_no_valido_o_sin_informes_y_municipio_sin_aprobados(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. Dado un `--destinatario` sin formato válido, o sin informes en los municipios
    pedidos, entonces lo dice en stderr con un motivo fijo y sale con 1. Un municipio sin
    aprobados vigentes no es un fallo: lo dice y no escribe nada."""
    bad = "Destinatario/../Raro"
    assert _cli(tmp_path / "a", "--municipio", INE, "--destinatario", bad) == 1
    err = capsys.readouterr().err
    assert "fallido destinatario (no válido): el destinatario no tiene un formato válido" in err
    assert bad not in err and not (tmp_path / "a" / "salida").exists()

    assert _cli(tmp_path / "b", "--municipio", INE, "--destinatario", f"ayto-{INE}") == 1
    err = capsys.readouterr().err
    assert f"fallido destinatario ayto-{INE}: sin informes en los municipios pedidos" in err
    assert not (tmp_path / "b" / "salida").exists()

    assert _cli(tmp_path / "c", "--municipio", g.INE_B) == 0
    err = capsys.readouterr().err
    assert f"sin tramos aprobados {g.INE_B}" in err
    assert not (tmp_path / "c" / "salida").exists()


# --- CA14 --------------------------------------------------------------------------------
@pytest.mark.usefixtures("marks")
def test_ca14_escritura_atomica_por_informe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA14. Escritura atómica por informe: si falla la escritura, quedan el informe y los
    anexos anteriores de esa clave o ninguno, nunca una mezcla."""
    use_case, _, _ = _use_case(tmp_path, g.reports_result(g.municipal(INE, g.IDS)))
    assert use_case.execute([INE], [], TODAY).outcomes[0].status == "escrito"
    before = _files(tmp_path / "salida")
    assert len(before) == 4

    later = date(2026, 12, 23)
    real_replace = os.replace

    def broken(src: object, dst: object) -> None:
        if str(dst).endswith(f"{INE}.html"):
            raise OSError("disco lleno")
        real_replace(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", broken)
    use_case, _, _ = _use_case(tmp_path, g.reports_result(g.municipal(INE, g.IDS[:2])))
    outcome = use_case.execute([INE], [], later).outcomes[0]
    assert outcome.status == "fallo" and "No se pudo escribir el informe" in str(outcome.reason)
    assert _files(tmp_path / "salida") == before  # ni temporales ni mezcla
    monkeypatch.setattr(os, "replace", real_replace)

    assert use_case.execute([INE], [], later).outcomes[0].status == "escrito"
    after = _files(tmp_path / "salida")
    assert len(after) == 3  # un anexo menos: el viejo no queda
    assert all("2026-12-23" in data.decode("utf-8") for data in after.values())
