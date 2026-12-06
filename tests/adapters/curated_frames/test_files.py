"""`CuratedFrameFiles` (historia #627): lector estricto de `curated/fotogramas/`."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_frames.files import CuratedFrameFiles
from parcel_intel.ports.errors import CuratedFrameFormatError
from tests.fixtures.fotogramas_encaje import montaje as m

SHA = "a" * 64


def _errors(root: Path) -> list[str]:
    return [r.error or "" for r in CuratedFrameFiles(root).units(m.INE)]


def test_sin_directorio_no_hay_unidades(tmp_path: Path) -> None:
    assert CuratedFrameFiles(tmp_path).units(m.INE) == ()
    with pytest.raises(CuratedFrameFormatError):
        CuratedFrameFiles(tmp_path).units("abc")


def test_directorios_con_nombre_no_admitido_son_errores_de_unidad(tmp_path: Path) -> None:
    (tmp_path / m.INE / "no-es-un-id" / "nacional").mkdir(parents=True)
    (tmp_path / m.INE / m.CANDIDATE_ID / "vuelo-raro").mkdir(parents=True)
    errors = _errors(tmp_path)
    assert any("un directorio de candidato no es un id" in e for e in errors)
    assert any("un directorio de vuelo no es un vuelo" in e for e in errors)


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("fotograma.json", "no json", "no es JSON válido"),
        ("fotograma.json", json.dumps({"formato": "otro"}), "falta el campo"),
        ("puntos_control.csv", "a,b\n1,2\n", "la cabecera debe ser exactamente"),
        ("comprobacion.csv", "", "la cabecera debe ser exactamente"),
        ("aprobacion.json", json.dumps({"formato": "x"}), "falta el campo"),
    ],
)
def test_ficheros_mal_formados(tmp_path: Path, name: str, content: str, expected: str) -> None:
    directory = m.write_unit(tmp_path, "nacional", SHA, approval=m.approval_document("b" * 64))
    (directory / name).write_text(content, encoding="utf-8")
    (error,) = _errors(tmp_path)
    assert expected in error and name in error


def test_falta_un_fichero_obligatorio_y_el_otro_vuelo_sigue(tmp_path: Path) -> None:
    directory = m.write_unit(tmp_path, "nacional", SHA)
    (directory / "comprobacion.csv").unlink()
    m.write_unit(tmp_path, "interministerial", SHA)
    reads = CuratedFrameFiles(tmp_path).units(m.INE)
    assert [r.flight_dir for r in reads] == ["interministerial", "nacional"]
    assert reads[0].unit is not None
    assert reads[1].error == "comprobacion.csv: falta el fichero"


def test_directorio_que_no_coincide_con_el_json(tmp_path: Path) -> None:
    m.write_unit(tmp_path, "nacional", SHA, spec=m.spec_text("interministerial", SHA))
    (error,) = _errors(tmp_path)
    assert "no coincide con el directorio" in error


def test_csv_con_referencia_catastral_o_id_repetido(tmp_path: Path) -> None:
    rows = m.control_rows()
    rows[1] = rows[1].replace("cruce_caminos", "0000000AB0000A0001XX")
    m.write_unit(tmp_path, "nacional", SHA, controls=rows)
    assert "referencia catastral" in _errors(tmp_path)[0]
    duplicated = m.control_rows()
    duplicated[1] = duplicated[1].replace("P02", "P01")
    m.write_unit(tmp_path, "nacional", SHA, controls=duplicated)
    assert "punto_id repetido" in _errors(tmp_path)[0]
