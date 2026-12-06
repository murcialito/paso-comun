"""`FitHistoricFramesUseCase` (historia #627) con adapters reales en directorios temporales."""

import json
from pathlib import Path

import pytest

from parcel_intel.application.fit_historic_frames import (
    FitHistoricFramesUseCase,
    HistoricFrameFitError,
)
from parcel_intel.cli import main
from tests.fixtures.fotogramas_encaje import montaje as m


def _use_case(base: Path, entrada: Path, curated: Path, frames: Path) -> FitHistoricFramesUseCase:
    return main.build_fit_historic_frames_use_case(entrada, curated, frames, base / "derivado")


def test_municipio_sin_candidatos(tmp_path: Path) -> None:
    entrada, curated = m.candidate_inputs(tmp_path)
    use_case = _use_case(tmp_path, entrada, curated, tmp_path / "f")
    assert use_case.execute("28052").status == "sin_candidatos"


def test_sin_manifiesto_falla_el_municipio(tmp_path: Path) -> None:
    entrada, curated = m.candidate_inputs(tmp_path)
    use_case = _use_case(tmp_path, entrada, curated, tmp_path / "f")
    with pytest.raises(HistoricFrameFitError, match="fotogramas-candidatos preparar"):
        use_case.execute(m.INE)


def test_sin_curated_las_unidades_del_manifiesto_son_pendientes_de_puntos(tmp_path: Path) -> None:
    entrada, curated = m.candidate_inputs(tmp_path)
    m.write_manifest(tmp_path / "derivado")
    result = _use_case(tmp_path, entrada, curated, tmp_path / "f").execute(m.INE)
    assert result.status == "evaluado"
    assert [o.status for o in result.outcomes] == ["pendiente_puntos"] * 2
    assert result.count("pendiente_puntos") == 2 and result.count("fallo") == 0


def test_un_candidato_que_ya_no_esta_aprobado_es_un_fallo_de_la_unidad(tmp_path: Path) -> None:
    entrada, curated = m.candidate_inputs(tmp_path)
    shas = m.write_manifest(tmp_path / "derivado")
    frames = tmp_path / "f"
    m.write_unit(frames, "nacional", shas["nacional"])
    revision = curated / m.INE / "revision.json"
    document = json.loads(revision.read_text(encoding="utf-8"))
    for item in document["revisiones"]:
        if item["candidate_id"] == m.CANDIDATE_ID:
            item["review"] = "rechazado"
            item["review_note"] = "Ya no."
    revision.write_text(json.dumps(document), encoding="utf-8")
    result = _use_case(tmp_path, entrada, curated, frames).execute(m.INE)
    failed = [o for o in result.outcomes if o.status == "fallo"]
    assert len(failed) == 1 and "no está aprobado vigente" in (failed[0].reason or "")
