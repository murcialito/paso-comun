"""Caso de uso `GenerateMunicipalReportUseCase` (historia #571) con dobles en memoria."""

from pathlib import Path

import pytest

from parcel_intel.adapters.files.report_sink import FileReportSink
from parcel_intel.application.build_municipal_report import MunicipalReportOutcome
from parcel_intel.application.generate_municipal_report import (
    GenerateMunicipalReportUseCase,
    ReportGenerationResult,
)
from parcel_intel.domain import report_document, report_letter
from parcel_intel.domain.report_document import ReportTextsNotApprovedError
from parcel_intel.ports.errors import ReportSinkError
from tests.fixtures.informe import generar as g


class _BrokenSink:
    def write_report(self, *args: object) -> str:
        raise ReportSinkError("error de escritura en el directorio de salida")

    def write_index(self, *args: object) -> str:
        raise ReportSinkError("error de escritura en el directorio de salida")


def _run(
    base: Path,
    result: object,
    prepare: g.PrepareDossiers | None = None,
    codes: tuple[str, ...] = (g.INE_A,),
    recipients: tuple[str, ...] = (),
    sink: object = None,
) -> ReportGenerationResult:
    use_case = GenerateMunicipalReportUseCase(
        g.BuildReports(result),  # type: ignore[arg-type]
        prepare or g.PrepareDossiers(),
        sink or FileReportSink(base),  # type: ignore[arg-type]
        g.letter_mark(),
        g.text_mark(),
    )
    return use_case.execute(codes, recipients, g.DAY)


def test_escribe_con_avisos_de_los_dossiers(tmp_path: Path) -> None:
    result = _run(tmp_path, g.reports_result(g.municipal(g.INE_A, g.IDS[:1])))
    (outcome,) = result.outcomes
    assert outcome.status == "escrito" and not result.failed
    assert outcome.notes == (f"{g.IDS[0]}: capas no publicadas: camino_actual",)
    assert result.index_paths == ()  # un solo municipio: sin índice


def test_sin_marcas_se_niega(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(report_letter, "REPORT_LETTER_TEXT_VALIDATION", None)
    monkeypatch.setattr(report_document, "REPORT_TEXT_VALIDATION", None)
    build = g.BuildReports(g.reports_result())
    use_case = GenerateMunicipalReportUseCase(
        build, g.PrepareDossiers(), FileReportSink(tmp_path), None, g.text_mark()
    )
    with pytest.raises(ReportTextsNotApprovedError):
        use_case.execute([g.INE_A], [], g.DAY)
    assert build.calls == []


def test_municipio_en_fallo_y_sin_aprobados(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        g.reports_result(
            MunicipalReportOutcome(g.INE_A, "fallo", error="motivo fijo"),
            MunicipalReportOutcome(g.INE_B, "sin_tramos_aprobados"),
        ),
        codes=(g.INE_A, g.INE_B),
    )
    statuses = {o.municipality_code: (o.status, o.reason) for o in result.outcomes}
    assert statuses == {g.INE_A: ("fallo", "motivo fijo"), g.INE_B: ("sin_tramos_aprobados", None)}
    assert result.failed and result.index_paths == () and result.index_failures == ()


def test_tramo_sin_dossier_falla_el_informe_con_su_id(tmp_path: Path) -> None:
    failing = g.with_note(g.prepared_ok(g.INE_A, g.IDS[0]), dossier=None, html=None, reason="r")
    result = _run(
        tmp_path,
        g.reports_result(g.municipal(g.INE_A, g.IDS[:2])),
        g.PrepareDossiers({(g.INE_A, g.IDS[0]): failing}),
    )
    assert result.outcomes[0].reason == f"tramo {g.IDS[0]}: r"
    assert not tmp_path.exists() or list(tmp_path.rglob("*.html")) == []


def test_filtro_de_destinatario(tmp_path: Path) -> None:
    result = _run(tmp_path, g.reports_result(g.municipal(g.INE_A, g.IDS[:1])), recipients=("otro",))
    assert result.outcomes == () and result.recipient_failures == (
        ("otro", "sin informes en los municipios pedidos"),
    )
    result = _run(tmp_path, g.reports_result(), recipients=("No/Valido",))
    assert result.recipient_failures == (
        ("(no válido)", "el destinatario no tiene un formato válido"),
    )


def test_fallo_del_sink(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        g.reports_result(g.municipal(g.INE_A, g.IDS[:1]), g.municipal(g.INE_B, g.IDS[2:])),
        codes=(g.INE_A, g.INE_B),
        sink=_BrokenSink(),
    )
    assert all(o.status == "fallo" for o in result.outcomes)
    assert "No se pudo escribir el informe" in str(result.outcomes[0].reason)
    assert result.index_failures[0][0] == "entidad-vias"


def test_indice_con_varios_municipios(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        g.reports_result(g.municipal(g.INE_A, g.IDS[:2]), g.municipal(g.INE_B, g.IDS[2:])),
        codes=(g.INE_A, g.INE_B),
    )
    assert result.index_paths == (str(tmp_path / "entidad-vias" / "indice.html"),)
    text = (tmp_path / "entidad-vias" / "indice.html").read_text(encoding="utf-8")
    assert "<code>28043.html</code>" in text and "<code>28013.html</code>" in text
