"""Escritura de dossiers en disco (historia #192)."""

from pathlib import Path

import pytest

from parcel_intel.adapters.files import FileDossierSink
from parcel_intel.ports.errors import DossierSinkError

CID = "0123456789abcdef"


def test_escribe_en_ine_candidate_id_y_sobrescribe_sin_temporales(tmp_path: Path) -> None:
    sink = FileDossierSink(tmp_path / "out")
    path = sink.write("28043", CID, "uno\n")
    sink.write("28043", CID, "dos\n")
    assert Path(path) == tmp_path / "out" / "28043" / f"{CID}.html"
    assert Path(path).read_text(encoding="utf-8") == "dos\n"
    assert [p.name for p in (tmp_path / "out" / "28043").iterdir()] == [f"{CID}.html"]


@pytest.mark.parametrize(
    ("code", "candidate_id"),
    [("../x", CID), ("28043", "../../etc/passwd"), ("28043", CID.upper()), ("2804", CID)],
)
def test_rechaza_rutas_que_salen_de_salida(tmp_path: Path, code: str, candidate_id: str) -> None:
    with pytest.raises(DossierSinkError):
        FileDossierSink(tmp_path / "out").write(code, candidate_id, "x")
    assert not (tmp_path / "out").exists()


def test_error_de_escritura_es_dossier_sink_error(tmp_path: Path) -> None:
    blocker = tmp_path / "out"
    blocker.write_text("fichero, no directorio", encoding="utf-8")
    with pytest.raises(DossierSinkError) as info:
        FileDossierSink(blocker).write("28043", CID, "x")
    assert str(tmp_path) not in str(info.value)
