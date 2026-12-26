"""Lector de índices anteriores de una tanda (historia #1081, ADR 0179 §4). Sin red."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.tanda_transfer_files import PreviousIndexFiles
from parcel_intel.ports.errors import TandaPreviousIndexError

INE = "28043"
T1, T2 = "000000a100000001", "000000a100000002"
S1, S2 = "a1" * 32, "a2" * 32
I1, I2 = "000000e100000001", "000000e100000002"


def _index(code: str, entries: list[tuple[str, str, str]]) -> dict[str, object]:
    return {
        "esquema": "indice_paquetes_indicios@1",
        "municipio": code,
        "indicios": [
            {"tramo_id": t, "indicio": i, "tipo": "x", "tramo_sha256": s, "fichero": f"{t}.json"}
            for t, s, i in entries
        ],
    }


def _write(root: Path, entry: str, document: object, code: str = INE) -> None:
    folder = root / code / entry
    folder.mkdir(parents=True)
    (folder / "indice.json").write_text(json.dumps(document), encoding="utf-8")


def test_lee_los_indices_de_cada_entrada_y_los_une(tmp_path: Path) -> None:
    _write(tmp_path, "e1", _index(INE, [(T1, S1, I1)]))
    _write(tmp_path, "e2", _index(INE, [(T2, S2, I2), (T1, S1, I1)]))
    found = PreviousIndexFiles(tmp_path).indicios(INE)
    assert found == {(T1, S1): I1, (T2, S2): I2}


def test_sin_directorio_del_municipio_no_hay_nada(tmp_path: Path) -> None:
    assert PreviousIndexFiles(tmp_path).indicios(INE) == {}


def test_dos_indicios_para_la_misma_huella_fallan(tmp_path: Path) -> None:
    _write(tmp_path, "e1", _index(INE, [(T1, S1, I1)]))
    _write(tmp_path, "e2", _index(INE, [(T1, S1, I2)]))
    with pytest.raises(TandaPreviousIndexError) as error:
        PreviousIndexFiles(tmp_path).indicios(INE)
    assert T1 not in str(error.value) and I1 not in str(error.value)


@pytest.mark.parametrize("kind", ["basura", "otro_municipio", "no_pasa_la_barrera"])
def test_un_indice_ilegible_o_que_no_pasa_la_barrera_falla_con_mensaje_fijo(
    tmp_path: Path, kind: str
) -> None:
    if kind == "basura":
        folder = tmp_path / INE / "e1"
        folder.mkdir(parents=True)
        (folder / "indice.json").write_text("{no es json", encoding="utf-8")
    elif kind == "otro_municipio":
        _write(tmp_path, "e1", _index("28044", [(T1, S1, I1)]))
    else:
        document = _index(INE, [(T1, S1, I1)])
        document["extra"] = "titular de la finca"
        _write(tmp_path, "e1", document)
    with pytest.raises(TandaPreviousIndexError) as error:
        PreviousIndexFiles(tmp_path).indicios(INE)
    assert "titular" not in str(error.value) and str(tmp_path) not in str(error.value)


def test_un_codigo_de_municipio_no_valido_falla(tmp_path: Path) -> None:
    with pytest.raises(TandaPreviousIndexError):
        PreviousIndexFiles(tmp_path).indicios("../x")
