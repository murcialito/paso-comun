"""Lector de `observaciones.json` (historia #252, ADR 0063). Todo sintético."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedYearObservationFiles
from parcel_intel.ports.errors import YearObservationFileError
from tests.fixtures.candidatos_observaciones import generar

INE = generar.INE
SECRET = "valor-secreto-rechazado"
VALID: dict[str, Any] = generar.observations_document()


def write(tmp_path: Path, document: object, raw: str | None = None) -> CuratedYearObservationFiles:
    directory = tmp_path / INE
    directory.mkdir(exist_ok=True)
    text = raw if raw is not None else json.dumps(document)
    (directory / "observaciones.json").write_text(text, encoding="utf-8")
    return CuratedYearObservationFiles(tmp_path)


def mutated(position: int, **changes: object) -> dict[str, Any]:
    document = copy.deepcopy(VALID)
    entry = document["observaciones"][position]
    for key, value in changes.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    return document


def test_fichero_versionado_es_el_generado() -> None:
    for relative, text in generar.texts().items():
        assert (generar.DIRECTORY / relative).read_text(encoding="utf-8") == text


def test_lee_la_fixture() -> None:
    reader = CuratedYearObservationFiles(generar.DIRECTORY / "curated")
    observations = reader.observations(INE)
    assert [(o.vintage, o.state) for o in observations] == [
        ("OLISTAT", "visible"),
        (2006, "visible"),
        (2017, "no_visible"),
        (2023, "no_visible"),
    ]


def test_sin_fichero_da_vacio(tmp_path: Path) -> None:
    assert CuratedYearObservationFiles(tmp_path).observations(INE) == ()


def test_nota_null_cuenta_como_ausente(tmp_path: Path) -> None:
    document = mutated(0, nota="x")
    document["observaciones"][0]["nota"] = None
    assert write(tmp_path, document).observations(INE)[0].note is None


@pytest.mark.parametrize(
    "document",
    [
        mutated(0, reviewed_by=None),
        mutated(0, reviewed_at=None),
        mutated(0, reviewed_at="2026-11-28T10:00:00"),
        mutated(0, imagen_sha256=None),
        mutated(0, imagen_sha256=SECRET),
        mutated(0, desconocida=SECRET),
        mutated(0, estado=SECRET),
        mutated(0, vuelo=SECRET),
        mutated(0, vuelo="2010"),
        mutated(0, reviewed_by=f"-{SECRET}"),
        mutated(0, candidate_id=SECRET),
        mutated(0, nota=f"{SECRET} 28043A99900001"),
        mutated(0, nota="vía cortada por el propietario"),
        mutated(0, nota=SECRET * 30),
        {**VALID, "municipio": "28013"},
        {**VALID, "otra": SECRET},
        {"municipio": INE, "observaciones": SECRET},
        {
            "municipio": INE,
            "observaciones": [VALID["observaciones"][0], VALID["observaciones"][0]],
        },
    ],
)
def test_se_rechaza_el_fichero_entero_sin_repetir_el_valor(
    tmp_path: Path, document: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(YearObservationFileError) as caught:
        write(tmp_path, document).observations(INE)
    shown = str(caught.value) + capsys.readouterr().out + capsys.readouterr().err
    assert SECRET not in shown
    assert "28043A99900001" not in shown


def test_json_roto_y_no_utf8(tmp_path: Path) -> None:
    with pytest.raises(YearObservationFileError):
        write(tmp_path, None, raw="{" + SECRET).observations(INE)
    path = tmp_path / INE / "observaciones.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(YearObservationFileError):
        CuratedYearObservationFiles(tmp_path).observations(INE)


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        CuratedYearObservationFiles(tmp_path).observations("../x")
