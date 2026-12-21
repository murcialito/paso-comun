"""Escritor y lector del manifiesto v3 (historia #860, ADR 0152)."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesReader,
    JsonComparisonSeriesWriter,
    ManifestTooLargeError,
    parse_manifest,
    series_text,
    series_writer,
)
from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.domain.comparison_image import DECLARED_GAPS, FLIGHTS, attribution_for
from parcel_intel.domain.comparison_series import (
    SERIES_POLICY,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import ComparisonManifestFileError

INE = "28043"
WINDOW = OrthophotoWindow(469888, 4439888, 470112, 4440112, 25830, 448, 448)


def _flight(vintage: HistoricalVintage, image: bool) -> SeriesFlight:
    flight = FLIGHTS[vintage]
    provenance = Provenance(
        flight.source,
        comparison_window_url(WINDOW, vintage),
        date(2026, 12, 21),
        "CC BY 4.0",
        Redistribution.PUBLIC,
    )
    return SeriesFlight(
        vintage,
        flight.period,
        flight.resolution_m,
        attribution_for(vintage),
        SeriesImage("a" * 64, 100, provenance) if image else None,
    )


def _manifest() -> SeriesManifest:
    series = flight_series({"CM_1975": 1, 2012: 1, 2023: 1}, 1)
    window = SeriesWindow(
        WINDOW,
        (((144.0, 224.0), (304.0, 224.0)),),
        (_flight("CM_1975", True), _flight(2012, False), _flight(2023, True)),
    )
    return SeriesManifest(
        INE,
        SERIES_POLICY,
        series,
        DECLARED_GAPS,
        (
            StretchSeries("0" * 16, "generada", (window,)),
            StretchSeries("f" * 16, "tramo_demasiado_largo", ()),
        ),
    )


def test_texto_ordenado_y_con_null(tmp_path: Path) -> None:
    text = series_text(_manifest())
    assert text.endswith("}\n")
    document = json.loads(text)
    assert list(document) == sorted(document)
    entry = document["tramos"][0]["ventanas"][0]["vuelos"][1]
    assert entry == {
        "vuelo": 2012,
        "periodo": "2012",
        "resolucion_m": 0.5,
        "atribucion": "Obra derivada de PNOA 2012 CC-BY 4.0 scne.es",
        "estado": "sin_cobertura",
        "imagen": None,
    }
    assert document["serie"]["vuelos"] == ["CM_1975", 2012, 2023]


def test_ida_y_vuelta(tmp_path: Path) -> None:
    manifest = _manifest()
    JsonComparisonSeriesWriter(tmp_path).write(manifest)
    assert JsonComparisonSeriesReader(tmp_path).get_series(INE) == manifest


def test_tope_de_tamano(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(series_writer, "MAX_MANIFEST_BYTES", 10)
    with pytest.raises(ManifestTooLargeError):
        JsonComparisonSeriesWriter(tmp_path).write(_manifest())
    assert not (tmp_path / f"{INE}.json").exists()


def test_lector_rechaza(tmp_path: Path) -> None:
    (tmp_path / f"{INE}.json").write_text("{no es json", encoding="utf-8")
    with pytest.raises(ComparisonManifestFileError, match="JSON ilegible"):
        JsonComparisonSeriesReader(tmp_path).get_series(INE)
    JsonComparisonSeriesWriter(tmp_path).write(_manifest())
    with pytest.raises(ComparisonManifestFileError, match="municipio"):
        target = tmp_path / "otro"
        target.mkdir()
        (target / "28045.json").write_text(series_text(_manifest()), encoding="utf-8")
        JsonComparisonSeriesReader(target).get_series("28045")
    with pytest.raises(ValueError):
        JsonComparisonSeriesReader(tmp_path).get_series("2804")
    document = json.loads(series_text(_manifest()))
    document["tramos"][0]["ventanas"][0]["vuelos"][1]["estado"] = "imagen"
    with pytest.raises(ValueError, match="imagen"):
        from parcel_intel.adapters.comparison_files import parse_series

        parse_series(document, INE)


def test_el_lector_v2_rechaza_un_v3_con_el_motivo(tmp_path: Path) -> None:
    JsonComparisonSeriesWriter(tmp_path).write(_manifest())
    with pytest.raises(ComparisonManifestFileError, match="este lector solo lee el de franjas"):
        JsonComparisonManifestReader(tmp_path).get_manifest(INE)
    # Un manifiesto de otra política que no es la v3 sigue el camino de siempre.
    with pytest.raises(ValueError, match="politica|huecos|tramos"):
        parse_manifest({"municipio": INE, "politica": {"id": "x", "version": 1}}, INE)
