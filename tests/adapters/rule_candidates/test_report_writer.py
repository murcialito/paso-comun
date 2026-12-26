from pathlib import Path

import pytest

from parcel_intel.adapters.rule_candidates.report_writer import (
    DISK,
    RuleCandidateReportFile,
)
from parcel_intel.ports.errors import RuleCandidateReportWriteError


def test_escribe_el_texto_tal_cual_y_crea_los_directorios(tmp_path: Path) -> None:
    path = tmp_path / "data" / "derived" / "candidatas_reglas" / "informe.json"
    RuleCandidateReportFile(path).write('{"a": 1}\n')
    assert path.read_bytes() == b'{"a": 1}\n'


def test_reescribir_reemplaza_sin_dejar_temporales(tmp_path: Path) -> None:
    path = tmp_path / "informe.json"
    sink = RuleCandidateReportFile(path)
    sink.write("uno\n")
    sink.write("dos\n")
    assert path.read_text(encoding="utf-8") == "dos\n"
    assert [p.name for p in tmp_path.iterdir()] == ["informe.json"]


def test_un_fallo_de_disco_dice_un_texto_fijo_sin_ruta(tmp_path: Path) -> None:
    blocker = tmp_path / "es-un-fichero"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(RuleCandidateReportWriteError) as error:
        RuleCandidateReportFile(blocker / "informe.json").write("x")
    assert error.value.detail == DISK and str(tmp_path) not in str(error.value)
    assert blocker.read_text(encoding="utf-8") == "x"
