"""Escritura de `curated/campo/<ine>/` (historia #658): determinista y todo o nada."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_field_checks import (
    CuratedFieldCheckFiles,
    CuratedFieldCheckFilesWriter,
)
from parcel_intel.adapters.curated_field_checks.sink import is_protected_directory
from parcel_intel.domain.field_check import FieldCheck
from parcel_intel.domain.field_check_import import FieldCheckReviewerFile
from parcel_intel.ports.errors import FieldCheckSinkError

AT = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)


def file_of(alias: str, month: str = "2026-12") -> FieldCheckReviewerFile:
    check = FieldCheck(
        "indicios",
        "a1b2c3d4e5f60718",
        "comprobado_en_campo",
        month,
        "a" * 64,
        alias,
        AT,
        "0123456789abcdef",
        "aa00bb11cc22dd33",
    )
    return FieldCheckReviewerFile(alias, (check,))


def test_escribe_el_formato_que_lee_el_lector_y_deja_los_demas_ficheros(tmp_path: Path) -> None:
    writer = CuratedFieldCheckFilesWriter(tmp_path)
    writer.write_reviewer_files("28043", [file_of("ana")])
    (tmp_path / "28043" / "bea.json").write_text("{}", encoding="utf-8")
    writer.write_reviewer_files("28043", [file_of("ana", "2027-01")])
    assert (tmp_path / "28043" / "bea.json").read_text("utf-8") == "{}"
    text = (tmp_path / "28043" / "ana.json").read_text("utf-8")
    assert text.endswith("}\n") and '"mes": "2027-01"' in text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["28043"]
    (tmp_path / "28043" / "bea.json").unlink()
    (check,) = CuratedFieldCheckFiles(tmp_path).checks("28043").checks
    assert check.month == "2027-01" and check.registered_at == AT


def test_se_niega_en_directorios_protegidos_y_con_alias_que_solo_difieren_en_mayusculas(
    tmp_path: Path,
) -> None:
    assert is_protected_directory(tmp_path / "curated" / "indicios" / "campo")
    assert not is_protected_directory(tmp_path / "curated" / "campo")
    with pytest.raises(FieldCheckSinkError):
        CuratedFieldCheckFilesWriter(tmp_path / "candidatos").write_reviewer_files(
            "28043", [file_of("ana")]
        )
    writer = CuratedFieldCheckFilesWriter(tmp_path)
    writer.write_reviewer_files("28043", [file_of("Ana")])
    with pytest.raises(FieldCheckSinkError, match="mayúsculas"):
        writer.write_reviewer_files("28043", [file_of("ana")])
