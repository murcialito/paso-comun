"""Escritor y esquema del fichero interno «parcela en la franja» (historia #443)."""

import dataclasses
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from parcel_intel.adapters.parcel_strip_files import (
    GeoJsonParcelStripWriter,
    ParcelStripFileError,
    parse_parcel_strip_file,
    report_to_geojson_text,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import (
    PARCEL_STRIP_METHOD,
    PARCEL_STRIP_TEXT,
    STRIP_SOURCE_IDEM,
    MunicipalParcelStripReport,
    ParcelStripCover,
    PieceParcelStripResult,
    assess_parcel_strip,
    no_data,
    too_small,
)
from parcel_intel.domain.provenance import Redistribution
from tests.cut_signal_support import CADASTRE, rect
from tests.parcel_strip_support import IDEM


def _report(*pieces: PieceParcelStripResult) -> MunicipalParcelStripReport:
    return MunicipalParcelStripReport(
        "28043", "evaluado", PARCEL_STRIP_METHOD, STRIP_SOURCE_IDEM, (IDEM,), (CADASTRE,), pieces
    )


def _pieces() -> tuple[PieceParcelStripResult, ...]:
    indicio = assess_parcel_strip(ParcelStripCover(10000, 6000, 4000, 0, 2500, 2500, 1))
    multi = Geometry(rect(0, 0, 10, 10).rings + rect(20, 0, 30, 10).rings, 25830)
    return (
        PieceParcelStripResult("VP-1", "VP", "Vía", rect(0, 0, 500, 20), indicio),
        PieceParcelStripResult("VP-2", "VP", "Vía", multi, no_data("tesela sin datos")),
        PieceParcelStripResult("VP-3", "VP", "Vía", rect(0, 0, 20, 20), too_small(400.0)),
    )


def test_una_feature_por_pieza_con_nulos_y_esquema(tmp_path: Path) -> None:
    GeoJsonParcelStripWriter(tmp_path).write(_report(*_pieces()))
    text = (tmp_path / "28043.geojson").read_text(encoding="utf-8")
    model = parse_parcel_strip_file(text)
    first, second, third = (f.properties for f in model.features)
    assert first.texto == PARCEL_STRIP_TEXT and first.motivo is None
    assert first.fraccion_nucleo_no_camino == 0.25 and first.confianza == "baja"
    assert second.resultado == "sin_datos" and second.motivo and second.texto is None
    assert second.fraccion_camino is None and second.area_m2 is None
    assert third.resultado == "no_evaluable" and third.area_m2 == 400.0 and third.motivo
    data = json.loads(text)
    assert data["features"][1]["geometry"]["type"] == "MultiPolygon"
    resumen = model.properties.resumen
    assert (resumen.indicio, resumen.sin_datos, resumen.no_evaluable) == (1, 1, 1)
    assert sum(resumen.histograma_nucleo) == 1
    assert model.properties.umbrales.tolerancia_m == 3.0
    assert model.properties.franja == "idem_superficie"


def test_determinista_sin_fecha_de_generacion() -> None:
    report = _report(*_pieces())
    assert report_to_geojson_text(report) == report_to_geojson_text(report)
    assert "generad" not in report_to_geojson_text(report)


def test_rechaza_informe_sin_vias_y_catastro_publicable(tmp_path: Path) -> None:
    sin_vias = dataclasses.replace(_report(), outcome="sin_vias")
    with pytest.raises(ParcelStripFileError):
        GeoJsonParcelStripWriter(tmp_path).write(sin_vias)
    public = dataclasses.replace(CADASTRE, redistribution=Redistribution.PUBLIC)
    with pytest.raises(ParcelStripFileError, match="uso interno"):
        report_to_geojson_text(dataclasses.replace(_report(), cadastral_provenance=(public,)))
    with pytest.raises(ParcelStripFileError, match="sin geometría"):
        report_to_geojson_text(
            _report(PieceParcelStripResult("X", "X", "X", Geometry((), 25830), no_data("x")))
        )
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("features", 0, "properties", "referencia"), "x"),
        (("features", 0, "properties", "senal"), "otra"),
        (("properties", "procedencia_catastro", 0, "redistribucion"), "publicable"),
        (("properties", "titular"), "x"),
    ],
)
def test_esquema_cerrado(path: tuple[object, ...], value: object) -> None:
    data = json.loads(report_to_geojson_text(_report(*_pieces())))
    target: object = data
    for key in path[:-1]:
        target = target[key]  # type: ignore[index]
    target[path[-1]] = value  # type: ignore[index]
    with pytest.raises(ValidationError):
        parse_parcel_strip_file(json.dumps(data))
