"""`ImportSummaryFiles`: determinista y estricto (#709)."""

from pathlib import Path

import pytest

from parcel_intel.adapters.backoffice_export.import_summary_json import ImportSummaryFiles
from parcel_intel.domain.import_summary import ImportSummary, MunicipalSummary
from parcel_intel.ports.errors import ImportSummaryFileError

SUMMARY = ImportSummary("indicios", (MunicipalSummary("28043", "importado", 1, files=1),))


def test_escribe_los_mismos_bytes_y_se_lee_igual(tmp_path: Path) -> None:
    files = ImportSummaryFiles()
    files.write(SUMMARY, tmp_path / "a" / "r.json")
    files.write(SUMMARY, tmp_path / "b.json")
    assert (tmp_path / "a" / "r.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    assert files.read(tmp_path / "b.json") == SUMMARY


@pytest.mark.parametrize("text", ["", "{", '{"formato": "x"}', '{"a": 1, "a": 2}'])
def test_rechaza_sin_repetir_valores(tmp_path: Path, text: str) -> None:
    path = tmp_path / "r.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ImportSummaryFileError):
        ImportSummaryFiles().read(path)


def test_fichero_ausente(tmp_path: Path) -> None:
    with pytest.raises(ImportSummaryFileError):
        ImportSummaryFiles().read(tmp_path / "no.json")
