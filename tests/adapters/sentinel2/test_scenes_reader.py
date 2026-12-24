import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from parcel_intel.adapters.sentinel2.campaign_cache import CampaignCache
from parcel_intel.adapters.sentinel2.campaign_download import CampaignDownloader
from parcel_intel.adapters.sentinel2.scenes_reader import CachedSentinelNdviScenes
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sentinel_ndvi_signal import Campaign, NdviSceneRef, PixelKey
from parcel_intel.ports.sentinel_ndvi import SentinelNdviCacheError, SentinelNdviUnavailableError
from tests.adapters.sentinel2.campaign_helpers import (
    HREF,
    FakeCogServer,
    PagedPoster,
    item,
    page,
    serve_scene,
)

TODAY = date(2026, 12, 24)
BBOX = (400600.0, 4499000.0, 400900.0, 4499300.0)
CAMPAIGN = Campaign(2026)
INE = "28043"


def _download(tmp_path: Path, items: list[dict[str, object]], server: FakeCogServer) -> None:
    CampaignDownloader(
        PagedPoster([page(items)]),
        server.ranged_get,
        server.content_length,
        CampaignCache(tmp_path / "sentinel2"),
        lambda: TODAY,
        cap_bytes=10**12,
        sleep=lambda _s: None,
    ).download(INE, BBOX, CAMPAIGN)


def test_ca_a1_devuelve_ventana_escenas_ordenadas_buscados_y_fallidos(tmp_path: Path) -> None:
    server = FakeCogServer()
    serve_scene(server, "s3")
    serve_scene(server, "s1")
    serve_scene(server, "s2", scl=np.full((80, 80), 9, dtype=np.uint8))  # sin píxeles válidos
    serve_scene(server, "s4")
    server.failing[HREF.format(scene="s4", band="red")] = 99
    items = [
        item("s3", "2026-04-20"),
        item("s1", "2026-04-04"),
        item("s2", "2026-04-10"),
        item("s4", "2026-05-01"),
    ]
    _download(tmp_path, items, server)

    index = CachedSentinelNdviScenes(tmp_path).campaign_scenes(INE, CAMPAIGN)

    assert index.window == (400400.0, 4498800.0, 401100.0, 4499500.0)
    assert [(s.scene_id, s.scene_date) for s in index.scenes] == [
        ("s1", date(2026, 4, 4)),
        ("s2", date(2026, 4, 10)),
        ("s3", date(2026, 4, 20)),
    ]
    assert index.searched == 4 and index.failed == 1
    assert index.search_provenance.retrieved_at == TODAY
    assert index.search_provenance.url.endswith("/v1/search")
    first = index.scenes[0].provenance
    assert first.url == HREF.format(scene="s1", band="red")
    assert first.retrieved_at == TODAY and first.license and "free, full and open" in first.license
    assert first.redistribution is Redistribution.INTERNAL_ONLY


def test_ca_a1_sin_busqueda_cacheada_es_sin_cache_sentinel(tmp_path: Path) -> None:
    with pytest.raises(SentinelNdviUnavailableError) as raised:
        CachedSentinelNdviScenes(tmp_path).campaign_scenes(INE, CAMPAIGN)
    assert raised.value.reason == "sin_cache_sentinel"


def test_ca_a1_sin_tesela_que_cubra_la_ventana(tmp_path: Path) -> None:
    server = FakeCogServer()
    serve_scene(server, "s1")
    _download(tmp_path, [item("s1")], server)
    search_file = next((tmp_path / "sentinel2/busquedas").rglob("*.json"))
    payload = json.loads(search_file.read_text())
    payload["ventana"] = [399000.0, 4499000.0, 399400.0, 4499400.0]  # fuera de la tesela
    search_file.write_text(json.dumps(payload))
    with pytest.raises(SentinelNdviUnavailableError) as raised:
        CachedSentinelNdviScenes(tmp_path).campaign_scenes(INE, CAMPAIGN)
    assert raised.value.reason == "sin_tesela"


def test_ca_a1_un_npz_cuyo_sha256_no_casa_lanza_error_de_cache(tmp_path: Path) -> None:
    server = FakeCogServer()
    serve_scene(server, "s1")
    _download(tmp_path, [item("s1")], server)
    reader = CachedSentinelNdviScenes(tmp_path)
    scene = reader.campaign_scenes(INE, CAMPAIGN).scenes[0]
    red = tmp_path / "sentinel2/escenas/s1" / INE / "red.npz"
    red.write_bytes(red.read_bytes() + b"x")
    with pytest.raises(SentinelNdviCacheError):
        reader.scene_values(scene, frozenset({(40040, 449950)}))


def test_ca_a1_el_lector_no_recibe_seams_http(tmp_path: Path) -> None:
    # El constructor solo admite el directorio de la caché: no hay forma de inyectar red.
    with pytest.raises(TypeError):
        CachedSentinelNdviScenes(tmp_path, lambda *a: b"")  # type: ignore[call-arg]


def test_escena_sin_pixeles_validos_devuelve_vacio(tmp_path: Path) -> None:
    server = FakeCogServer()
    serve_scene(server, "nube", scl=np.full((80, 80), 9, dtype=np.uint8))
    _download(tmp_path, [item("nube")], server)
    reader = CachedSentinelNdviScenes(tmp_path)
    scene = reader.campaign_scenes(INE, CAMPAIGN).scenes[0]
    assert reader.scene_values(scene, frozenset({(40040, 449950)})) == {}


def _cache_with_synthetic_scene(tmp_path: Path) -> tuple[CachedSentinelNdviScenes, NdviSceneRef]:
    """Ventana (400320, 4499000, 400480, 4499200): 16 x 20 píxeles de 10 m y 8 x 10 de SCL."""
    scl = np.full((10, 8), 4, dtype=np.uint8)
    scl[0, :] = [0, 1, 2, 3, 4, 5, 6, 7]
    scl[1, :4] = [8, 9, 10, 11]
    scl[4, 2] = 4  # contiene el píxel de 10 m con `red` nodata
    scl[5, 4] = 5  # contiene el píxel de 10 m con `nir` nodata
    red = np.full((20, 16), 2000, dtype=np.uint16)
    nir = np.full((20, 16), 4000, dtype=np.uint16)
    red[8, 5] = 0
    nir[10, 9] = 0
    band = {"href": "x", "proj:transform": [], "origen": [0, 0], "nodata": 0, "offset": None}
    sidecar = {
        "scene_id": "sint",
        "municipio": INE,
        "estado": "completa",
        "ventana": [400320.0, 4499000.0, 400480.0, 4499200.0],
        "bandas": {
            "scl": {**band, "scale": 0.0, "forma": [10, 8]},
            "red": {**band, "scale": 0.0001, "offset": -0.1, "forma": [20, 16]},
            "nir": {**band, "scale": 0.0001, "offset": -0.1, "forma": [20, 16]},
        },
    }
    CampaignCache(tmp_path / "sentinel2").write_scene(
        "sint", INE, {"scl": scl, "red": red, "nir": nir}, sidecar
    )
    scene = NdviSceneRef("sint", date(2026, 4, 4), INE, Provenance("sentinel-2-l2a", "x", TODAY))
    return CachedSentinelNdviScenes(tmp_path), scene


def test_ca4_cada_pixel_toma_la_clase_scl_del_pixel_de_20_m_que_contiene_su_centro(
    tmp_path: Path,
) -> None:
    """Dada una escena cacheada sintética, cuando se piden píxeles, entonces el píxel de 10 m
    `(i, j)` toma la clase SCL del píxel de 20 m que contiene su centro y solo devuelve NDVI si
    la clase es 4 o 5 y ni `red` ni `nir` son `nodata`; el resto no aparece."""
    reader, scene = _cache_with_synthetic_scene(tmp_path)
    i0, j1 = 40032, 449920  # esquina inferior izquierda y fila superior de la ventana
    requested: dict[PixelKey, tuple[int, int]] = {
        (i0 + col, j1 - row - 1): (row, col) for row in range(20) for col in range(16)
    }
    outside: PixelKey = (i0 - 1, j1 - 1)  # una columna a la izquierda de la ventana
    values = reader.scene_values(scene, frozenset(requested) | {outside})

    scl_classes: dict[int, list[PixelKey]] = {
        c: [] for c in range(12)
    }  # clase -> píxeles de 10 m devueltos
    for key, (row, col) in requested.items():
        scl_row, scl_col = row // 2, col // 2
        expected_class = _expected_scl(scl_row, scl_col)
        nodata = (row, col) in {(8, 5), (10, 9)}
        should_be_valid = expected_class in (4, 5) and not nodata
        assert (key in values) == should_be_valid, (key, expected_class, nodata)
        if key in values:
            assert values[key] == pytest.approx(1 / 3)
            scl_classes[expected_class].append(key)
    assert outside not in values
    assert {c for c, keys in scl_classes.items() if keys} == {4, 5}
    # Cada clase 0-11 aparece en la rejilla del test
    assert {_expected_scl(r, c) for r in range(10) for c in range(8)} == set(range(12))


def _expected_scl(row: int, col: int) -> int:
    if row == 0:
        return col
    if row == 1 and col < 4:
        return 8 + col
    if (row, col) == (5, 4):
        return 5
    return 4
