"""Escritura de `curated/indicios/<ine>/revisiones/` (historia #566, CA1, CA4 y CA5)."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.curated_indicios.review_sink import (
    PREVIOUS_DIRECTORY,
    STAGING_DIRECTORY,
    CuratedIndicioReviewerFilesWriter,
    is_candidates_directory,
    serialize_reviewer_file,
)
from parcel_intel.domain.indicio_backoffice_export import IndicioReviewerFile
from parcel_intel.domain.indicio_review import IndicioReview
from parcel_intel.ports.errors import IndicioReviewSinkError

INE = "28043"
SHA = "a" * 64
ID1, ID2, INDICIO = "a1b2c3d4e5f60718", "c3d4e5f607182930-2", "aa00bb11cc22dd33"
AT = datetime(2026, 12, 3, 10, tzinfo=UTC)


def _review(tramo: str, who: str, status: str = "approved") -> IndicioReview:
    return IndicioReview(
        tramo,
        INDICIO,
        status,  # type: ignore[arg-type]
        who,
        AT,
        SHA if status == "approved" else None,
        None if status == "approved" else "Motivo en el registro privado del backoffice.",
    )


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_serializa_de_forma_determinista_con_las_claves_en_orden() -> None:
    file = IndicioReviewerFile("ana", (_review(ID1, "ana"), _review(ID2, "ana", "rejected")))
    text = serialize_reviewer_file(INE, file)
    assert text.endswith("}\n")
    document = json.loads(text)
    assert list(document) == ["municipio", "revisiones"]
    approved, rejected = document["revisiones"]
    assert list(approved) == [
        "tramo",
        "indicio",
        "review",
        "reviewed_by",
        "reviewed_at",
        "huella_sha256",
    ]
    assert list(rejected) == [
        "tramo",
        "indicio",
        "review",
        "reviewed_by",
        "reviewed_at",
        "review_note",
    ]
    assert approved["reviewed_at"] == "2026-12-03T10:00:00+00:00"
    assert text == serialize_reviewer_file(INE, file)


def test_lo_escrito_lo_lee_el_lector_de_565(tmp_path: Path) -> None:
    file = IndicioReviewerFile("ana", (_review(ID1, "ana"), _review(ID2, "ana", "rejected")))
    CuratedIndicioReviewerFilesWriter(tmp_path).write_reviewer_files(INE, [file])
    reviews = CuratedIndicioReviewFiles(tmp_path, tmp_path / "revisoras.json").reviews(INE)
    assert reviews.reviews == file.reviews
    assert not (tmp_path / INE / STAGING_DIRECTORY).exists()
    assert not (tmp_path / INE / PREVIOUS_DIRECTORY).exists()


def test_conserva_los_otros_ficheros_byte_a_byte(tmp_path: Path) -> None:
    writer = CuratedIndicioReviewerFilesWriter(tmp_path)
    writer.write_reviewer_files(INE, [IndicioReviewerFile("ben", (_review(ID1, "ben"),))])
    before = (tmp_path / INE / "revisiones" / "ben.json").read_bytes()
    writer.write_reviewer_files(INE, [IndicioReviewerFile("ana", (_review(ID1, "ana"),))])
    assert (tmp_path / INE / "revisiones" / "ben.json").read_bytes() == before
    assert sorted(p.name for p in (tmp_path / INE / "revisiones").iterdir()) == [
        "ana.json",
        "ben.json",
    ]


def test_dos_ficheros_para_la_misma_revisora_o_municipio_malo(tmp_path: Path) -> None:
    writer = CuratedIndicioReviewerFilesWriter(tmp_path)
    file = IndicioReviewerFile("ana", (_review(ID1, "ana"),))
    with pytest.raises(IndicioReviewSinkError, match="misma revisora"):
        writer.write_reviewer_files(INE, [file, file])
    with pytest.raises(IndicioReviewSinkError, match="código INE"):
        writer.write_reviewer_files("2804", [file])
    assert _tree(tmp_path) == {}


def test_alias_que_solo_difiere_en_mayusculas_falla_sin_tocar_nada(tmp_path: Path) -> None:
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    (directory / "Ana.json").write_text("{}", encoding="utf-8")
    before = _tree(tmp_path)
    with pytest.raises(IndicioReviewSinkError, match="sin distinguir mayúsculas"):
        CuratedIndicioReviewerFilesWriter(tmp_path).write_reviewer_files(
            INE, [IndicioReviewerFile("ana", (_review(ID1, "ana"),))]
        )
    assert _tree(tmp_path) == before


def test_anterior_sin_destino_pide_devolverlo_a_mano(tmp_path: Path) -> None:
    previous = tmp_path / INE / PREVIOUS_DIRECTORY
    previous.mkdir(parents=True)
    (previous / "ana.json").write_text("{}", encoding="utf-8")
    before = _tree(tmp_path)
    with pytest.raises(IndicioReviewSinkError, match="devuélvelo a mano"):
        CuratedIndicioReviewerFilesWriter(tmp_path).write_reviewer_files(
            INE, [IndicioReviewerFile("ana", (_review(ID1, "ana"),))]
        )
    assert _tree(tmp_path) == before


def test_un_fallo_deja_revisiones_como_estaba_y_borra_las_zonas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = CuratedIndicioReviewerFilesWriter(tmp_path)
    writer.write_reviewer_files(INE, [IndicioReviewerFile("ben", (_review(ID1, "ben"),))])
    before = _tree(tmp_path)
    real = os.replace
    calls = {"n": 0}

    def flaky(src: str | Path, dst: str | Path) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disco lleno")
        real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(IndicioReviewSinkError, match="no se pudo escribir revisiones/"):
        writer.write_reviewer_files(INE, [IndicioReviewerFile("ana", (_review(ID1, "ana"),))])
    monkeypatch.setattr(os, "replace", real)
    assert _tree(tmp_path) == before
    assert not (tmp_path / INE / STAGING_DIRECTORY).exists()
    assert not (tmp_path / INE / PREVIOUS_DIRECTORY).exists()


def test_se_niega_bajo_candidatos(tmp_path: Path) -> None:
    assert is_candidates_directory(Path("curated/candidatos"))
    assert is_candidates_directory(Path("curated/candidatos/28043"))
    assert not is_candidates_directory(Path("curated/indicios"))
    root = tmp_path / "curated" / "candidatos"
    with pytest.raises(IndicioReviewSinkError, match="curated/candidatos"):
        CuratedIndicioReviewerFilesWriter(root).write_reviewer_files(
            INE, [IndicioReviewerFile("ana", (_review(ID1, "ana"),))]
        )
    assert not root.exists()


def test_1047_el_motivo_se_escribe_solo_si_lo_hay_y_el_lector_lo_devuelve(tmp_path: Path) -> None:
    from dataclasses import replace

    con = replace(_review(ID1, "ana", "rejected"), rejection_reason="zona_edificada_o_urbana")
    sin = _review(ID2, "ana", "rejected")
    file = IndicioReviewerFile("ana", (con, sin))
    document = json.loads(serialize_reviewer_file(INE, file))
    with_reason, without = document["revisiones"]
    assert with_reason["motivo"] == "zona_edificada_o_urbana"
    assert "motivo" not in without
    CuratedIndicioReviewerFilesWriter(tmp_path).write_reviewer_files(INE, [file])
    reviews = CuratedIndicioReviewFiles(tmp_path, tmp_path / "revisoras.json").reviews(INE)
    assert reviews.reviews == file.reviews
