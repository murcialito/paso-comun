"""Escritura atómica de los informes por destinatario (historia #571)."""

import os
from pathlib import Path

import pytest

from parcel_intel.adapters.files.report_sink import FileReportSink
from parcel_intel.ports.errors import ReportSinkError

A1 = "28043-anexos/01-a1a1a1a1a1a1a1a1.html"
A2 = "28043-anexos/02-b2b2b2b2b2b2b2b2.html"


def _tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_escribe_cuerpo_anexos_e_indice(tmp_path: Path) -> None:
    sink = FileReportSink(tmp_path)
    path = sink.write_report("entidad-vias", "28043", "cuerpo", [(A1, "uno"), (A2, "dos")])
    assert path == str(tmp_path / "entidad-vias" / "28043.html")
    assert sink.write_index("entidad-vias", "indice") == str(
        tmp_path / "entidad-vias" / "indice.html"
    )
    assert _tree(tmp_path) == {
        "entidad-vias/28043.html": "cuerpo",
        f"entidad-vias/{A1}": "uno",
        f"entidad-vias/{A2}": "dos",
        "entidad-vias/indice.html": "indice",
    }


@pytest.mark.parametrize(
    ("rid", "code", "annexes"),
    [
        ("../fuera", "28043", []),
        ("Entidad", "28043", []),
        ("entidad", "2804", []),
        ("entidad", "28043", [("../../x.html", "x")]),
        ("entidad", "28043", [("28013-anexos/01-a1a1a1a1a1a1a1a1.html", "x")]),
        ("entidad", "28043", [(A1, "x"), (A1, "y")]),
    ],
)
def test_valida_antes_de_formar_la_ruta(
    tmp_path: Path, rid: str, code: str, annexes: list[tuple[str, str]]
) -> None:
    with pytest.raises(ReportSinkError) as caught:
        FileReportSink(tmp_path / "salida").write_report(rid, code, "x", annexes)
    assert str(tmp_path) not in str(caught.value)
    assert not (tmp_path / "salida").exists()


def test_reescritura_con_menos_anexos_no_deja_los_viejos(tmp_path: Path) -> None:
    sink = FileReportSink(tmp_path)
    sink.write_report("entidad", "28043", "v1", [(A1, "uno"), (A2, "dos")])
    sink.write_report("entidad", "28043", "v2", [(A1, "uno bis")])
    assert _tree(tmp_path) == {"entidad/28043.html": "v2", f"entidad/{A1}": "uno bis"}


@pytest.mark.parametrize("fail_on", ["anexo", "cuerpo"])
def test_un_fallo_deja_lo_anterior_sin_mezcla_ni_temporales(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_on: str
) -> None:
    sink = FileReportSink(tmp_path)
    sink.write_report("entidad", "28043", "v1", [(A1, "uno"), (A2, "dos")])
    before = _tree(tmp_path)
    real_rename, real_replace = os.rename, os.replace
    failed: list[str] = []

    def rename(src: object, dst: object) -> None:
        if fail_on == "anexo" and str(dst).endswith("28043-anexos") and not failed:
            failed.append(str(dst))  # solo la primera vez: deshacer sí puede renombrar
            raise OSError("fallo simulado")
        real_rename(src, dst)  # type: ignore[arg-type]

    def replace(src: object, dst: object) -> None:
        if fail_on == "cuerpo":
            raise OSError("fallo simulado")
        real_replace(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(ReportSinkError):
        sink.write_report("entidad", "28043", "v2", [(A1, "nuevo")])
    monkeypatch.undo()
    assert _tree(tmp_path) == before
    assert sorted(p.name for p in (tmp_path / "entidad").iterdir()) == [
        "28043-anexos",
        "28043.html",
    ]


def test_un_fallo_sin_nada_anterior_no_deja_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def replace(src: object, dst: object) -> None:
        raise OSError("fallo simulado")

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(ReportSinkError):
        FileReportSink(tmp_path).write_report("entidad", "28043", "v1", [(A1, "uno")])
    monkeypatch.undo()
    assert _tree(tmp_path) == {}
    assert list((tmp_path / "entidad").iterdir()) == []
