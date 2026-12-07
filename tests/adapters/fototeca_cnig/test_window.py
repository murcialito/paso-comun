"""Recorte de un fotograma por `GetMap` (historia #626), sin red."""

import io
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from parcel_intel.adapters.fototeca_cnig import window as window_module
from parcel_intel.adapters.fototeca_cnig.window import (
    FototecaFrameWindowAdapter,
    has_transparent_pixel,
    window_params,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.domain.historic_frame import FRAME_FLIGHTS, FrameFootprint
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import (
    FrameNotServedError,
    FrameOutsideImageError,
    HistoricFrameFileError,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "fototeca_cnig"
INTER = FRAME_FLIGHTS["interministerial"]
FRAME = FrameFootprint(
    "A-0004_0606_00D_0004",
    "A-0004",
    "07/1977",
    1977,
    "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw",
    (459230.0, 4435470.0, 463843.0, 4439735.0),
)
WINDOW = OrthophotoWindow(461244, 4437344, 461756, 4437856, 25830, 16, 16)


def _png(alpha: int = 255, mode: str = "RGBA") -> bytes:
    image = Image.new(mode, (16, 16), (120, 120, 120, alpha) if mode == "RGBA" else 120)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _fetcher(tmp_path: Path, body: bytes, calls: list[dict[str, str]]) -> CachedRawFetcher:
    def http_get(url: str, params: dict[str, str]) -> bytes:
        calls.append(params)
        return body

    return CachedRawFetcher(http_get, tmp_path, lambda: date(2026, 12, 6), sleep=lambda _s: None)


def test_parametros_del_getmap_con_imagen_del_servidor() -> None:
    params = window_params(INTER, FRAME, WINDOW)
    assert params["LAYERS"] == "imageninterministerial_1973_86"
    assert params["CRS"] == "EPSG:25830"
    assert params["BBOX"] == "461244,4437344,461756,4437856"
    assert (params["WIDTH"], params["HEIGHT"]) == ("16", "16")
    assert params["FORMAT"] == "image/png" and params["TRANSPARENT"] == "TRUE"
    assert params["VERSION"] == "1.3.0" and params["STYLES"] == ""
    assert params["IMAGEN"] == (
        "/var/www/apps/fototeca/data/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/"
        "A-0004_0606_00D_0004.ecw"
    )


def test_recorte_valido_con_procedencia_y_cache(tmp_path: Path) -> None:
    calls: list[dict[str, str]] = []
    adapter = FototecaFrameWindowAdapter(_fetcher(tmp_path, _png(), calls))
    crop = adapter.frame_window(INTER, FRAME, WINDOW)
    again = adapter.frame_window(INTER, FRAME, WINDOW)
    assert crop == again and len(calls) == 1
    assert len(crop.sha256) == 64
    provenance = crop.provenance
    assert provenance.source == "fototeca-cnig"
    assert provenance.license == "CC BY 4.0 scne.es"
    assert provenance.redistribution is Redistribution.INTERNAL_ONLY
    assert provenance.retrieved_at == date(2026, 12, 6)
    assert provenance.url.startswith("https://wms-fototeca.idee.es/fototeca?")
    assert "IMAGEN=%2Fvar%2Fwww%2Fapps%2Ffototeca%2Fdata" in provenance.url


def test_service_exception_con_200_no_es_png_y_no_se_cachea(tmp_path: Path) -> None:
    body = (FIXTURES / "getmap_service_exception.xml").read_bytes()
    calls: list[dict[str, str]] = []
    adapter = FototecaFrameWindowAdapter(_fetcher(tmp_path, body, calls))
    with pytest.raises(FrameNotServedError) as error:
        adapter.frame_window(INTER, FRAME, WINDOW)
    assert "Vuelos_Historicos" not in str(error.value)
    assert not any(tmp_path.rglob("*.body"))


def test_pixel_transparente_es_fuera_del_fotograma(tmp_path: Path) -> None:
    adapter = FototecaFrameWindowAdapter(_fetcher(tmp_path, _png(alpha=0), []))
    with pytest.raises(FrameOutsideImageError):
        adapter.frame_window(INTER, FRAME, WINDOW)


def test_transparencia_parcial_o_ninguna() -> None:
    image = Image.new("RGBA", (4, 4), (10, 10, 10, 255))
    image.putpixel((3, 3), (0, 0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    assert has_transparent_pixel(buffer.getvalue())
    assert not has_transparent_pixel(_png())
    assert not has_transparent_pixel(_png(mode="L"))


def test_recorte_de_mas_del_tope_falla_y_no_se_cachea(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window_module, "MAX_CROP_BYTES", 50)
    adapter = FototecaFrameWindowAdapter(_fetcher(tmp_path, _png(), []))
    with pytest.raises(HistoricFrameFileError):
        adapter.frame_window(INTER, FRAME, WINDOW)
    assert not any(tmp_path.rglob("*.body"))
