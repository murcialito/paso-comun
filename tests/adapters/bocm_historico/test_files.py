"""Ficheros de hallazgos y de candidatas del BOCM histórico (historia #807)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.bocm_historico.candidates_files import JsonlPageCandidateFile
from parcel_intel.adapters.bocm_historico.findings_files import JsonHistoricFindingsFile
from parcel_intel.domain.bocm_historic import PageCandidate
from parcel_intel.ports.bocm_historic import HistoricFindingsFileError


def test_hallazgos_inexistente_o_no_json(tmp_path: Path) -> None:
    with pytest.raises(HistoricFindingsFileError):
        JsonHistoricFindingsFile(tmp_path / "no.json").load()
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(HistoricFindingsFileError):
        JsonHistoricFindingsFile(bad).load()
    good = tmp_path / "ok.json"
    good.write_text('{"a": 1}', encoding="utf-8")
    assert JsonHistoricFindingsFile(good).load() == {"a": 1}


def test_candidatas_jsonl_compacto_y_ordenado(tmp_path: Path) -> None:
    out = tmp_path / "sub" / "c.jsonl"
    candidate = PageCandidate("bocm-19010105-3", 2, "u", ("28043",), ("cordel",), ())
    JsonlPageCandidateFile(out).write([candidate])
    text = out.read_text(encoding="utf-8")
    assert text.endswith("\n") and ", " not in text
    assert list(json.loads(text)) == sorted(json.loads(text))
    JsonlPageCandidateFile(out).write([])
    assert out.read_text(encoding="utf-8") == ""
