"""Lector del fichero interno de ocupación de la franja (historia #467, CA10)."""

import dataclasses
import json
import typing
from pathlib import Path

import pytest

from parcel_intel.adapters.strip_occupation_files import (
    GeoJsonStripOccupationReader,
    GeoJsonStripOccupationWriter,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.strip_occupation import (
    OCCUPATION_METHOD,
    MunicipalOccupationReport,
    OccupationAssessment,
    PieceOccupationResult,
    SigpacVersion,
    UseShare,
)
from parcel_intel.domain.strip_parcel_sources import PieceSignal, StripSignalFile
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError
from tests.strip_occupation_support import SHA256, SIGPAC_PROVENANCE, square
from tests.width_signal_support import IDEM


def _indicio(
    agricultural: float, confidence: typing.Literal["alta", "media", "baja"]
) -> OccupationAssessment:
    return OccupationAssessment(
        "indicio",
        agricultural_fraction=agricultural,
        non_agricultural_fraction=1 - agricultural,
        unclassified_fraction=0.0,
        uncovered_fraction=0.0,
        agricultural_uses=(UseShare("TA", agricultural),),
        confidence=confidence,
    )


def _piece(
    piece_id: str, assessment: OccupationAssessment, rings: int = 1
) -> PieceOccupationResult:
    geometry = Geometry(tuple(square(1000 * k, 0, 1000 * k + 100, 10) for k in range(rings)), 25830)
    return PieceOccupationResult(piece_id, "2804301", "Cañada sintética", geometry, assessment)


def _write(directory: Path) -> Path:
    report = MunicipalOccupationReport(
        "28043",
        "evaluado",
        OCCUPATION_METHOD,
        (IDEM,),
        SigpacVersion(SIGPAC_PROVENANCE, "2025-12-15T15:00:00Z", SHA256),
        (
            _piece("2804301-2", _indicio(0.9, "alta"), rings=2),
            _piece("2804301-1", _indicio(0.6, "media")),
            _piece("2804302", OccupationAssessment("sin_indicio", 0.1, 0.9, 0.0, 0.0)),
        ),
    )
    GeoJsonStripOccupationWriter(directory).write(report)
    return directory / "28043.geojson"


def test_ca10_ida_y_vuelta_sin_usos(tmp_path: Path) -> None:
    _write(tmp_path)
    file = GeoJsonStripOccupationReader(tmp_path).read("28043")
    assert (file.signal, file.method, file.lists_all_pieces) == (
        "ocupacion_franja_sigpac",
        OCCUPATION_METHOD,
        False,
    )
    assert [(p.piece_id, p.outcome, p.confidence, p.fraction) for p in file.pieces] == [
        ("2804301-1", "indicio", "media", 0.6),
        ("2804301-2", "indicio", "alta", 0.9),
    ]
    assert file.provenance == (SIGPAC_PROVENANCE,)
    names = {f.name for f in dataclasses.fields(StripSignalFile)}
    names |= {f.name for f in dataclasses.fields(PieceSignal)}
    assert not names & {"usos", "uses", "version", "sha256", "geometry"}
    assert "TA" not in repr(file) and SHA256 not in repr(file)


def test_sin_fichero(tmp_path: Path) -> None:
    with pytest.raises(StripSignalUnavailableError):
        GeoJsonStripOccupationReader(tmp_path).read("28043")


def test_codigo_ine_invalido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        GeoJsonStripOccupationReader(tmp_path).read("2804")


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["properties"].update(municipio="28013"),
        lambda d: d["properties"].update(metodo="ocupacion_franja_sigpac@2"),
        lambda d: d["features"][1].update(id=d["features"][0]["id"]),
        lambda d: d["features"][0]["properties"].update(id_recinto="x"),
        lambda d: d["features"][0]["properties"].update(fraccion_agricola=2),
        lambda d: d["properties"]["procedencia_sigpac"].update(sha256="x"),
    ],
)
def test_ca8_fichero_que_no_vale(
    tmp_path: Path, change: typing.Callable[[dict[str, typing.Any]], None]
) -> None:
    path = _write(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(StripSignalFileError):
        GeoJsonStripOccupationReader(tmp_path).read("28043")


def test_ca8_json_no_valido(tmp_path: Path) -> None:
    (tmp_path / "28043.geojson").write_text("[", encoding="utf-8")
    with pytest.raises(StripSignalFileError):
        GeoJsonStripOccupationReader(tmp_path).read("28043")
