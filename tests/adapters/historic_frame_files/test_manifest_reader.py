"""`HistoricFrameManifestFiles` (historia #627): lee lo que escribe #626."""

from pathlib import Path

import pytest

from parcel_intel.adapters.historic_frame_files.manifest_reader import (
    HistoricFrameManifestFiles,
    parse_manifest,
)
from parcel_intel.ports.errors import HistoricFrameManifestError
from tests.fixtures.fotogramas_encaje import montaje as m


def test_lee_el_manifiesto_de_626_con_sus_dos_resultados(tmp_path: Path) -> None:
    shas = m.write_manifest(tmp_path, only=("nacional",))
    manifest = HistoricFrameManifestFiles(tmp_path).get_manifest(m.INE)
    assert manifest is not None
    (candidate,) = manifest.candidates
    assert candidate.window == m.WINDOW
    inter, nac = candidate.results
    assert inter.skip_reason == "sin_huella_que_contenga_el_tramo" and inter.crop is None
    assert nac.crop is not None and nac.crop.sha256 == shas["nacional"]
    assert nac.crop.frame.frame_code == m.CODES["nacional"] and nac.crop.frame.year == 1984
    assert nac.crop.provenance.license == "CC BY 4.0 scne.es"


def test_sin_manifiesto_es_none(tmp_path: Path) -> None:
    assert HistoricFrameManifestFiles(tmp_path).get_manifest(m.INE) is None


def test_la_copia_de_trabajo_se_comprueba_contra_el_sha256(tmp_path: Path) -> None:
    m.write_manifest(tmp_path)
    reader = HistoricFrameManifestFiles(tmp_path)
    assert reader.get_crop(m.INE, m.CANDIDATE_ID, "nacional") == m.crop_content("nacional")
    work = tmp_path / m.INE / "trabajo" / f"{m.CANDIDATE_ID}-nacional.png"
    work.write_bytes(b"manipulado")
    with pytest.raises(HistoricFrameManifestError, match="sha256"):
        reader.get_crop(m.INE, m.CANDIDATE_ID, "nacional")
    work.unlink()
    with pytest.raises(HistoricFrameManifestError, match="falta la copia"):
        reader.get_crop(m.INE, m.CANDIDATE_ID, "nacional")
    with pytest.raises(HistoricFrameManifestError, match="no tiene recorte"):
        reader.get_crop(m.INE, "ffffffffffffffff", "nacional")


@pytest.mark.parametrize(
    "text",
    [
        "no es json",
        "[]",
        '{"formato": "otro@9", "municipio": "28043", "candidatos": []}',
        '{"formato": "fotogramas_candidatos@1", "municipio": "28013", "candidatos": []}',
        '{"formato": "fotogramas_candidatos@1", "municipio": "28043", "candidatos": [1]}',
    ],
)
def test_manifiesto_invalido(text: str) -> None:
    with pytest.raises(HistoricFrameManifestError):
        parse_manifest(text, "28043")
