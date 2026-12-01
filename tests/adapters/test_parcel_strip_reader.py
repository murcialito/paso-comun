"""Lector del fichero interno «parcela en la franja» (historia #467, CA10)."""

import dataclasses
import json
import typing
from pathlib import Path

import pytest

from parcel_intel.adapters.parcel_strip_files import (
    GeoJsonParcelStripReader,
    GeoJsonParcelStripWriter,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import (
    PARCEL_STRIP_METHOD,
    STRIP_SOURCE_IDEM,
    MunicipalParcelStripReport,
    ParcelStripCover,
    PieceParcelStripResult,
    assess_parcel_strip,
    no_data,
    too_small,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_parcel_sources import StripSignalFile
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError
from tests.cut_signal_support import CADASTRE, rect
from tests.parcel_strip_support import IDEM


def _report(cadastral: tuple[Provenance, ...] = (CADASTRE,)) -> MunicipalParcelStripReport:
    indicio = assess_parcel_strip(ParcelStripCover(10000, 6000, 4000, 0, 2500, 2500, 1))
    sin_indicio = assess_parcel_strip(ParcelStripCover(10000, 9000, 1000, 0, 0, 0, 0))
    multi = Geometry(rect(0, 0, 10, 10).rings + rect(20, 0, 30, 10).rings, 25830)
    pieces = (
        PieceParcelStripResult("VP-2", "VP", "Vía", multi, no_data("tesela 12 fallida")),
        PieceParcelStripResult("VP-1", "VP", "Vía", rect(0, 0, 500, 20), indicio),
        PieceParcelStripResult("VP-3", "VP", "Vía", rect(0, 0, 20, 20), too_small(400.0)),
        PieceParcelStripResult("VP9", "VP9", "Otra", rect(0, 0, 500, 20), sin_indicio),
    )
    return MunicipalParcelStripReport(
        "28043", "evaluado", PARCEL_STRIP_METHOD, STRIP_SOURCE_IDEM, (IDEM,), cadastral, pieces
    )


def _write(directory: Path, report: MunicipalParcelStripReport | None = None) -> Path:
    GeoJsonParcelStripWriter(directory).write(report or _report())
    return directory / "28043.geojson"


def test_ca10_ida_y_vuelta(tmp_path: Path) -> None:
    _write(tmp_path)
    file = GeoJsonParcelStripReader(tmp_path).read("28043")
    assert isinstance(file, StripSignalFile)
    assert (file.signal, file.municipality_code, file.method, file.lists_all_pieces) == (
        "parcela_en_franja",
        "28043",
        PARCEL_STRIP_METHOD,
        True,
    )
    assert [(p.piece_id, p.outcome, p.confidence, p.fraction) for p in file.pieces] == [
        ("VP-1", "indicio", "baja", 0.25),
        ("VP-2", "sin_datos", None, None),
        ("VP-3", "no_evaluable", None, None),
        ("VP9", "sin_indicio", None, 0.0),
    ]
    assert file.pieces[0].trail_code == "VP" and file.pieces[0].name == "Vía"
    assert file.provenance == (CADASTRE,)


def test_el_resultado_no_trae_motivos_ni_geometria() -> None:
    names = {f.name for f in dataclasses.fields(StripSignalFile)}
    from parcel_intel.domain.strip_parcel_sources import PieceSignal

    names |= {f.name for f in dataclasses.fields(PieceSignal)}
    assert not names & {"reason", "motivo", "geometry", "usos", "uses"}
    assert "reason" not in typing.get_type_hints(PieceSignal)


def test_sin_fichero(tmp_path: Path) -> None:
    with pytest.raises(StripSignalUnavailableError):
        GeoJsonParcelStripReader(tmp_path).read("28043")


def test_codigo_ine_invalido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        GeoJsonParcelStripReader(tmp_path).read("../x")


def _tamper(path: Path, change: typing.Callable[[dict[str, typing.Any]], None]) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["properties"].update(municipio="28013"),
        lambda d: d["properties"].update(metodo="parcela_en_franja@2"),
        lambda d: d["features"][0].update(id="VP-1"),  # id repetido
        lambda d: d["features"][0]["properties"].update(referencia="x"),  # fuera de la lista
        lambda d: d["features"][0]["properties"].update(confianza="enorme"),
        lambda d: d["features"][0]["properties"].update(fraccion_nucleo_no_camino=1.5),
        lambda d: d["features"][0]["properties"].update(confianza="alta"),  # confianza sin indicio
        lambda d: d["properties"]["procedencia_catastro"][0].update(redistribucion="publicable"),
    ],
)
def test_ca8_fichero_que_no_vale(
    tmp_path: Path, change: typing.Callable[[dict[str, typing.Any]], None]
) -> None:
    path = _write(tmp_path)
    _tamper(path, change)
    with pytest.raises(StripSignalFileError) as caught:
        GeoJsonParcelStripReader(tmp_path).read("28043")
    assert str(caught.value) == "fichero de la señal de franja no válido"


def test_ca8_json_no_valido(tmp_path: Path) -> None:
    (tmp_path / "28043.geojson").write_text("{no es json", encoding="utf-8")
    with pytest.raises(StripSignalFileError):
        GeoJsonParcelStripReader(tmp_path).read("28043")
