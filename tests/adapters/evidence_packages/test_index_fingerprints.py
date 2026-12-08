"""`EvidenceIndexFingerprints` y `InternalCandidateFingerprints` (historia #708, ADR 0127)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.cut_candidate_files import (
    GeoJsonCutCandidateReader,
    InternalCandidateFingerprints,
)
from parcel_intel.adapters.evidence_packages import EvidenceIndexFingerprints
from parcel_intel.domain.candidate_review import fingerprints_of
from parcel_intel.ports.errors import CandidateFingerprintFileError
from tests.fixtures.candidatos_revision import generar as revision

INE = revision.INE
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CANDIDATES = FIXTURES / "candidatos_revision" / "candidatos"
INDEX = FIXTURES / "backoffice_ficha" / "completa" / "28043"


def test_lee_el_indice_de_un_paquete() -> None:
    found = EvidenceIndexFingerprints(INDEX.parent).fingerprints("28043")
    assert found is not None
    document = json.loads((INDEX / "indice.json").read_text(encoding="utf-8"))
    assert found.as_dict() == {
        c["candidate_id"]: c["candidate_sha256"] for c in document["candidatos"]
    }


def test_sin_directorio_o_sin_indice_es_none(tmp_path: Path) -> None:
    assert EvidenceIndexFingerprints(tmp_path).fingerprints("28043") is None
    (tmp_path / "28043").mkdir()
    assert EvidenceIndexFingerprints(tmp_path).fingerprints("28043") is None


def test_codigo_no_ine_lanza_value_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        EvidenceIndexFingerprints(tmp_path).fingerprints("../x")


def test_json_ilegible_nombra_el_fichero_sin_valores(tmp_path: Path) -> None:
    (tmp_path / "28043").mkdir()
    (tmp_path / "28043" / "indice.json").write_text("{SENTINELA", encoding="utf-8")
    with pytest.raises(CandidateFingerprintFileError) as error:
        EvidenceIndexFingerprints(tmp_path).fingerprints("28043")
    assert "SENTINELA" not in str(error.value)
    assert error.value.path == "28043/indice.json"


def test_el_adaptador_interno_da_las_huellas_del_fichero_y_traduce_el_error(
    tmp_path: Path,
) -> None:
    source = InternalCandidateFingerprints(GeoJsonCutCandidateReader(CANDIDATES))
    assert source.fingerprints(INE) == fingerprints_of(revision.report())
    assert source.fingerprints("28999") is None
    (tmp_path / f"{INE}.geojson").write_text("no json", encoding="utf-8")
    broken = InternalCandidateFingerprints(GeoJsonCutCandidateReader(tmp_path))
    with pytest.raises(CandidateFingerprintFileError):
        broken.fingerprints(INE)
