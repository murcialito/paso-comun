"""Huellas de la Fototeca por `GetFeatureInfo` (historia #626), sobre las respuestas grabadas."""

import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from parcel_intel.adapters.fototeca_cnig.footprints import (
    FototecaFootprintAdapter,
    footprint_params,
    parse_footprints,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHTS,
    InvalidFrameFootprintError,
    InvalidFrameUrlError,
    frame_window,
    select_frame,
)
from parcel_intel.ports.errors import FrameFootprintResponseError

FIXTURES = Path(__file__).parents[2] / "fixtures" / "fototeca_cnig"
INTER = FRAME_FLIGHTS["interministerial"]
NACIONAL = FRAME_FLIGHTS["nacional"]
# Punto interior de Colmenar de Oreja de `procedencia.json`, en EPSG:25830.
POINT_28043 = (463778.0022358047, 4437276.049860726)


def _gml(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_parametros_igual_que_la_peticion_grabada() -> None:
    provenance = json.loads((FIXTURES / "procedencia.json").read_text(encoding="utf-8"))
    recorded = next(
        a["url"] for a in provenance["archivos"] if a["fichero"].startswith("gfi_28043_inter")
    )
    expected = dict(parse_qsl(urlsplit(recorded).query))
    assert footprint_params(INTER, POINT_28043) == expected


def test_lee_las_tres_huellas_del_interministerial_en_colmenar() -> None:
    footprints = parse_footprints(_gml("gfi_28043_interministerial_1973_86.gml"), INTER)
    assert [f.frame_code for f in footprints] == [
        "A-0004_0606_00D_0004",
        "A-0004_0606_00D_0005",
        "A-0004_0606_00D_0006",
    ]
    first = footprints[0]
    assert (first.date_text, first.year, first.flight_code) == ("07/1977", 1977, "A-0004")
    assert first.download_url.startswith("http://ftpcdd.cnig.es/")
    min_x, min_y, max_x, max_y = first.bbox_25830
    assert 459_000 < min_x < 460_000 < max_x - 3_000 and max_y - min_y > 4_000


def test_lee_las_seis_huellas_del_nacional_y_la_cobertura_no_entra() -> None:
    footprints = parse_footprints(_gml("gfi_28043_nacional_1980_86.gml"), NACIONAL)
    assert len(footprints) == 6
    assert {f.year for f in footprints} == {1984}


def test_caso_no_trivial_tres_fotogramas_solapados_y_solo_dos_contienen_la_ventana() -> None:
    footprints = parse_footprints(_gml("gfi_28043_interministerial_1973_86.gml"), INTER)
    stretch = MultiLineGeometry(
        (((POINT_28043[0] - 80, POINT_28043[1]), (POINT_28043[0] + 80, POINT_28043[1])),), 25830
    )
    window = frame_window(stretch)
    assert window is not None
    inside = [f for f in footprints if select_frame(INTER, window, [f]) is not None]
    assert [f.frame_code for f in inside] == ["A-0004_0606_00D_0005", "A-0004_0606_00D_0006"]
    chosen = select_frame(INTER, window, footprints)
    assert chosen is not None and chosen.frame_code == "A-0004_0606_00D_0005"


def test_vuelo_distinto_del_pedido_falla() -> None:
    with pytest.raises(FrameFootprintResponseError):
        parse_footprints(_gml("gfi_28043_nacional_1980_86.gml"), INTER)


def test_ruta_ftp_fuera_de_lista_falla_sin_repetirla() -> None:
    text = _gml("gfi_28043_interministerial_1973_86.gml").decode("utf-8")
    bad = "http://ftpcdd.cnig.es.example.invalid/Vuelos_Historicos/x.ecw"
    original = (
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/"
        "A-0004_0606_00D_0004.ecw"
    )
    with pytest.raises(InvalidFrameUrlError) as error:
        parse_footprints(text.replace(original, bad).encode("utf-8"), INTER)
    assert bad not in str(error.value)


def test_fecha_fuera_del_periodo_falla() -> None:
    text = _gml("gfi_28043_nacional_1980_86.gml").decode("utf-8")
    with pytest.raises(InvalidFrameFootprintError):
        parse_footprints(text.replace("29/06/1984", "29/06/1960").encode("utf-8"), NACIONAL)


def test_respuestas_que_no_son_un_gml_de_huellas() -> None:
    with pytest.raises(FrameFootprintResponseError):
        parse_footprints(b"<html>nope</html>", INTER)
    with pytest.raises(FrameFootprintResponseError):
        parse_footprints(b'<?xml version="1.0"?><ServiceExceptionReport/>', INTER)


def test_un_punto_sin_huellas_es_una_tupla_vacia() -> None:
    empty = b'<?xml version="1.0" encoding="UTF-8"?>\n<msGMLOutput xmlns:gml="http://www.opengis.net/gml"/>'
    assert parse_footprints(empty, INTER) == ()


def test_el_adaptador_pide_una_vez_y_cachea(tmp_path: Path) -> None:
    calls: list[dict[str, str]] = []

    def http_get(url: str, params: dict[str, str]) -> bytes:
        calls.append(params)
        return _gml("gfi_28043_interministerial_1973_86.gml")

    fetcher = CachedRawFetcher(http_get, tmp_path, lambda: date(2026, 12, 6), sleep=lambda _s: None)
    adapter = FototecaFootprintAdapter(fetcher)
    first = adapter.footprints_at(INTER, POINT_28043)
    second = adapter.footprints_at(INTER, POINT_28043)
    assert first == second and len(first) == 3
    assert len(calls) == 1 and calls[0]["LAYERS"] == "interministerial_1973_86"


def test_una_respuesta_que_no_es_gml_no_entra_en_la_cache(tmp_path: Path) -> None:
    def http_get(url: str, params: dict[str, str]) -> bytes:
        return b"<html>error</html>"

    fetcher = CachedRawFetcher(http_get, tmp_path, lambda: date(2026, 12, 6), sleep=lambda _s: None)
    with pytest.raises(FrameFootprintResponseError):
        FototecaFootprintAdapter(fetcher).footprints_at(INTER, POINT_28043)
    assert not any(tmp_path.rglob("*.body"))
