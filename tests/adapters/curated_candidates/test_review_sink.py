"""Escritura todo o nada de `revisiones/<revisora>.json` (historia #418, Diseño §3)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import parse_reviewer_reviews
from parcel_intel.adapters.curated_candidates import review_sink as sink_module
from parcel_intel.adapters.curated_candidates.review_sink import (
    CuratedReviewerFilesWriter,
    serialize_reviewer_file,
)
from parcel_intel.domain.backoffice_export import ReviewerFile
from parcel_intel.domain.candidate_review import CandidateReview
from parcel_intel.ports.errors import CandidateReviewSinkError

INE = "28043"
CID_1 = "0123456789abcdef"
CID_2 = "1123456789abcdef"


def _review(cid: str, status: str = "approved", reviewer: str = "ana-r") -> CandidateReview:
    rejected = status == "rejected"
    return CandidateReview(
        cid,
        status,  # type: ignore[arg-type]
        reviewed_by=reviewer,
        reviewed_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
        candidate_sha256=None if rejected else "a" * 64,
        review_note="Motivo en el registro privado del backoffice (decisión d000000000000001)."
        if rejected
        else None,
        origin="por_revisora",
    )


def test_bytes_literales_de_un_fichero_pequeno() -> None:
    file = ReviewerFile("ana-r", (_review(CID_1), _review(CID_2, "rejected")))
    assert serialize_reviewer_file(INE, file) == (
        "{\n"
        '  "municipio": "28043",\n'
        '  "revisiones": [\n'
        "    {\n"
        '      "candidate_id": "0123456789abcdef",\n'
        '      "review": "aprobado",\n'
        '      "reviewed_by": "ana-r",\n'
        '      "reviewed_at": "2026-12-01T09:00:00+00:00",\n'
        f'      "candidate_sha256": "{"a" * 64}"\n'
        "    },\n"
        "    {\n"
        '      "candidate_id": "1123456789abcdef",\n'
        '      "review": "rechazado",\n'
        '      "reviewed_by": "ana-r",\n'
        '      "reviewed_at": "2026-12-01T09:00:00+00:00",\n'
        '      "review_note": "Motivo en el registro privado del backoffice (decisión '
        'd000000000000001)."\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )


def test_ida_y_vuelta_con_el_lector_de_237() -> None:
    plus_one = datetime(2026, 11, 30, 10, tzinfo=timezone(timedelta(hours=1)))
    manual = CandidateReview(
        "2123456789abcdef",
        "approved",
        reviewed_by="ana-r",
        reviewed_at=plus_one,
        candidate_sha256="b" * 64,
        review_note="Revisión a mano: ñ y tildes.",
        origin="por_revisora",
    )
    file = ReviewerFile("ana-r", (_review(CID_1), _review(CID_2, "rejected"), manual))
    text = serialize_reviewer_file(INE, file)
    assert "+01:00" in text and "ñ" in text
    assert parse_reviewer_reviews(text, INE, "ana-r") == file.reviews


def _tree(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def test_escribe_y_deja_los_demas_ficheros_intactos(tmp_path: Path) -> None:
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    other = directory / "luis-r.json"
    other.write_bytes(b'{"municipio": "28043", "revisiones": []}')
    (directory / "ana-r.json").write_text("viejo", encoding="utf-8")
    (tmp_path / INE / "revision.json").write_text("{}", encoding="utf-8")
    file = ReviewerFile("ana-r", (_review(CID_1),))
    CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(INE, [file])
    assert other.read_bytes() == b'{"municipio": "28043", "revisiones": []}'
    assert (directory / "ana-r.json").read_text(encoding="utf-8") == serialize_reviewer_file(
        INE, file
    )
    assert sorted(_tree(tmp_path)) == [
        INE,
        f"{INE}/revision.json",
        f"{INE}/revisiones",
        f"{INE}/revisiones/ana-r.json",
        f"{INE}/revisiones/luis-r.json",
    ]


def test_crea_revisiones_si_no_existe(tmp_path: Path) -> None:
    file = ReviewerFile("ana-r", (_review(CID_1),))
    CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(INE, [file])
    assert sorted(_tree(tmp_path)) == [INE, f"{INE}/revisiones", f"{INE}/revisiones/ana-r.json"]


@pytest.mark.parametrize("failing", [sink_module.STAGING_DIRECTORY, "revisiones"])
def test_fallo_en_os_replace_deja_todo_como_estaba(
    failing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    (directory / "ana-r.json").write_text("viejo", encoding="utf-8")
    (directory / "luis-r.json").write_text("otro", encoding="utf-8")
    before = _tree(tmp_path)
    real = os.replace

    def replace(src: Any, dst: Any) -> None:
        if Path(src).name == failing:
            raise OSError("fallo inyectado")
        real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(CandidateReviewSinkError, match="OSError"):
        CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(
            INE, [ReviewerFile("ana-r", (_review(CID_1),))]
        )
    assert _tree(tmp_path) == before


def test_restos_de_una_ejecucion_anterior(tmp_path: Path) -> None:
    base = tmp_path / INE
    (base / "revisiones").mkdir(parents=True)
    (base / sink_module.STAGING_DIRECTORY).mkdir()
    (base / sink_module.STAGING_DIRECTORY / "basura.json").write_text("x", encoding="utf-8")
    (base / sink_module.PREVIOUS_DIRECTORY).mkdir()
    CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(
        INE, [ReviewerFile("ana-r", (_review(CID_1),))]
    )
    assert sorted(p.name for p in base.iterdir()) == ["revisiones"]
    assert sorted(p.name for p in (base / "revisiones").iterdir()) == ["ana-r.json"]


def test_anterior_sin_revisiones_no_se_borra(tmp_path: Path) -> None:
    previous = tmp_path / INE / sink_module.PREVIOUS_DIRECTORY
    previous.mkdir(parents=True)
    (previous / "ana-r.json").write_text("lo de antes", encoding="utf-8")
    before = _tree(tmp_path)
    with pytest.raises(CandidateReviewSinkError, match="ejecución cortada"):
        CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(
            INE, [ReviewerFile("ana-r", (_review(CID_1),))]
        )
    assert _tree(tmp_path) == before


def test_choque_de_mayusculas_con_un_fichero_existente(tmp_path: Path) -> None:
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    (directory / "x").write_text("x", encoding="utf-8")
    if (directory / "X").exists():
        pytest.skip("el disco no distingue mayúsculas en los nombres de fichero")
    (directory / "x").unlink()
    (directory / "Ana-R.json").write_text('{"municipio": "28043", "revisiones": []}')
    before = _tree(tmp_path)
    with pytest.raises(CandidateReviewSinkError, match="mayúsculas"):
        CuratedReviewerFilesWriter(tmp_path).write_reviewer_files(
            INE, [ReviewerFile("ana-r", (_review(CID_1),))]
        )
    assert _tree(tmp_path) == before


def test_rechaza_municipio_y_revisoras_repetidas(tmp_path: Path) -> None:
    writer = CuratedReviewerFilesWriter(tmp_path)
    file = ReviewerFile("ana-r", (_review(CID_1),))
    with pytest.raises(CandidateReviewSinkError):
        writer.write_reviewer_files("2804", [file])
    with pytest.raises(CandidateReviewSinkError):
        writer.write_reviewer_files(INE, [file, file])
    assert list(tmp_path.iterdir()) == []


def test_calificativos_van_como_ultima_clave_y_vuelven_igual() -> None:
    """Historia #839 (ADR 0156): `calificativos` es la última clave, solo si no está vacía."""
    from dataclasses import replace

    rejected = replace(
        _review(CID_2, "rejected"),
        qualifiers=("desplazado_transitable", "desdibujado_sin_ocupacion"),
    )
    file = ReviewerFile("ana-r", (_review(CID_1), rejected))
    text = serialize_reviewer_file(INE, file)
    assert text.endswith(
        '(decisión d000000000000001).",\n'
        '      "calificativos": [\n'
        '        "desplazado_transitable",\n'
        '        "desdibujado_sin_ocupacion"\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}\n"
    )
    assert parse_reviewer_reviews(text, INE, "ana-r") == file.reviews
    plain = ReviewerFile("ana-r", (_review(CID_1), _review(CID_2, "rejected")))
    assert "calificativos" not in serialize_reviewer_file(INE, plain)
