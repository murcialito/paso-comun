"""Historia #953: descarga local de Sentinel-2 por municipio y campaña con SCL y caché cruda."""

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer

from parcel_intel.adapters.sentinel2.campaign_cache import CampaignCache
from parcel_intel.adapters.sentinel2.campaign_download import CampaignDownloader
from parcel_intel.adapters.sentinel2.campaign_search import (
    Rejection,
    search_campaign,
    select_scenes,
    validate_item,
)
from parcel_intel.adapters.sentinel2.client import (
    default_content_length_getter,
    default_json_poster,
    default_ranged_http_getter,
)
from parcel_intel.adapters.sentinel2.radiometry import radiometric_check
from parcel_intel.adapters.sentinel2.scenes_reader import CachedSentinelNdviScenes
from parcel_intel.cli import main as cli
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.ports.sentinel_ndvi import SentinelNdviCacheError, SentinelNdviUnavailableError
from tests.adapters.sentinel2.campaign_helpers import (
    HREF,
    FakeCogServer,
    PagedPoster,
    item,
    mutate,
    page,
    recorded_item,
    serve_scene,
)
from tests.adapters.sentinel2.test_scenes_reader import (
    _cache_with_synthetic_scene,
    _expected_scl,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).parents[2]
TODAY = date(2026, 12, 24)
BBOX = (400600.0, 4499000.0, 400900.0, 4499300.0)
CAMPAIGN = Campaign(2026)
INE = "28043"


def _download(
    tmp_path: Path, server: FakeCogServer, items: list[dict[str, object]], cap: int = 10**12
) -> CampaignDownloader:
    downloader = CampaignDownloader(
        PagedPoster([page(items)]),
        server.ranged_get,
        server.content_length,
        CampaignCache(tmp_path / "sentinel2"),
        lambda: TODAY,
        cap_bytes=cap,
        sleep=lambda _s: None,
    )
    downloader.download(INE, BBOX, CAMPAIGN)
    return downloader


def test_ca4_lector_aplica_scl_20m_y_nodata_por_pixel(tmp_path: Path) -> None:
    """Dada una escena cacheada sintética, cuando se piden píxeles, entonces el píxel de 10 m
    `(i, j)` toma la clase SCL del píxel de 20 m que contiene su centro y solo devuelve NDVI si
    la clase es 4 o 5 y ni `red` ni `nir` son `nodata`; el resto no aparece."""
    reader, scene = _cache_with_synthetic_scene(tmp_path)
    i0, j1 = 40032, 449920
    pixels = {(i0 + c, j1 - r - 1): (r, c) for r in range(20) for c in range(16)}
    values = reader.scene_values(scene, frozenset(pixels) | {(i0 - 1, j1 - 1)})
    for key, (row, col) in pixels.items():
        valid = _expected_scl(row // 2, col // 2) in (4, 5) and (row, col) not in {(8, 5), (10, 9)}
        assert (key in values) == valid
    assert (i0 - 1, j1 - 1) not in values


@pytest.mark.integration
@pytest.mark.red
def test_ca7_busqueda_real_descarga_por_rangos_y_cachea_con_procedencia(tmp_path: Path) -> None:
    """Dada la red, cuando se ejecuta la descarga, entonces busca en STAC las escenas de la
    campaña sobre la caja del municipio (siguiendo la paginación `next` por cuerpo), lee por
    rangos las bandas `scl`, `red` y `nir` recortadas a la ventana y guarda caché cruda
    inmutable con sidecar de procedencia (sha256 de cada fichero). CA13 sobre la escena real."""
    x, y = Transformer.from_crs(4326, 25830, always_xy=True).transform(-3.38, 40.10)
    bbox = (x, y, x + 300, y + 300)
    cache = CampaignCache(tmp_path / "sentinel2")
    from parcel_intel.adapters.sentinel2.campaign_search import window_for

    pages = search_campaign(default_json_poster, window_for(bbox), CAMPAIGN)
    clear = [
        f
        for p in pages
        for f in p["respuesta"]["features"]  # type: ignore[index]
        if f["properties"]["eo:cloud_cover"] < 5
    ][:2]
    assert clear, "la campaña 2026 debe tener escenas despejadas sobre Colmenar"
    trimmed = [{"peticion": pages[0]["peticion"], "respuesta": {"features": clear, "links": []}}]
    cache.write_search(
        INE, 2026, date.today(), {"ventana": list(window_for(bbox)), "paginas": trimmed}
    )
    result = CampaignDownloader(
        default_json_poster,
        default_ranged_http_getter,
        default_content_length_getter,
        cache,
        date.today,
        cap_bytes=10**9,
    ).download(INE, bbox, CAMPAIGN)
    assert result.failures == 0 and result.count("descargada") == len(clear)
    reader = CachedSentinelNdviScenes(tmp_path)
    scene = reader.campaign_scenes(INE, CAMPAIGN).scenes[0]
    sidecar = cache.sidecar(scene.scene_id, INE)
    assert sidecar is not None and set(sidecar["bandas"]) == {"scl", "red", "nir"}
    assert all(len(b["sha256"]) == 64 for b in sidecar["bandas"].values())
    check = radiometric_check(
        cache.read_band(scene.scene_id, INE, "scl"),
        cache.read_band(scene.scene_id, INE, "red"),
        cache.read_band(scene.scene_id, INE, "nir"),
    )
    assert check.ok, check


def test_ca7_se_niega_a_pedir_red_con_ci_o_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7: se niega a pedir red si `CI` o `GITHUB_ACTIONS` están definidas."""
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv("CI", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        monkeypatch.setenv(name, "")
        args = argparse.Namespace(
            municipio=[INE], ambito=False, campana=2026, cache=Path("no-existe"), tope_gb=10.0
        )
        assert cli._sentinel_ndvi_municipios(args) == 1
        assert "solo local" in capsys.readouterr().err


def test_ca11_sin_tesela_no_baja_bandas_y_elige_tesela_y_reprocesado() -> None:
    """CA11: ventana sin tesela -> «sin tesela»; varias teselas -> `grid:code` menor; mismo día
    -> `s2:processing_baseline` mayor y, a igualdad, `id` mayor."""
    base = recorded_item()
    window = (450000.0, 4450000.0, 452000.0, 4452000.0)

    def variant(scene_id: str, day: str, grid: str, baseline: str) -> dict[str, object]:
        v = mutate(base, "id", scene_id)
        v["properties"] = {
            **v["properties"],
            "datetime": f"{day}T10:00:00Z",
            "grid:code": grid,
            "s2:processing_baseline": baseline,
        }
        return v

    selection = select_scenes(
        [
            variant("a", "2026-04-04", "MGRS-30TWK", "05.99"),
            variant("b", "2026-04-04", "MGRS-30TVK", "05.12"),
            variant("c", "2026-04-04", "MGRS-30TVK", "05.13"),
            variant("d", "2026-04-04", "MGRS-30TVK", "05.13"),
        ],
        window,
    )
    assert [s.scene_id for s in selection.scenes] == ["d"]
    with pytest.raises(SentinelNdviUnavailableError) as raised:
        select_scenes([base], (509000.0, 4450000.0, 510000.0, 4451000.0))
    assert raised.value.reason == "sin_tesela"


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("properties/s2:product_type", "S2MSI1C"),
        ("properties/s2:processing_baseline", "03.01"),
        ("properties/proj:epsg", 32631),
        ("assets/red/proj:transform", [20, 0, 399960, 0, -20, 4500000]),
        ("assets/nir/proj:transform", [10, 0, 399970, 0, -10, 4500000]),
        ("assets/scl/proj:transform", [20, 0, 399980, 0, -20, 4500000]),
        ("assets/red/raster:bands", None),
        ("properties/earthsearch:boa_offset_applied", None),
    ],
)
def test_ca12_un_item_que_no_pasa_es_un_fallo_con_motivo(path: str, value: object) -> None:
    """CA12: solo pasa si L2A, línea base >= 04.00, EPSG:32630, rejillas alineadas y
    `raster:bands` completos; un item que no pasa es un fallo con su motivo."""
    assert not isinstance(validate_item(recorded_item()), Rejection)
    result = validate_item(mutate(recorded_item(), path, value))
    assert isinstance(result, Rejection) and result.reason


def test_ca13_la_reflectancia_no_lleva_el_offset_y_hay_pixeles_con_red_bajo_1000() -> None:
    """CA13 (reescrito por el fundador): sobre una escena despejada real hay píxeles SCL 4/5 con
    `red` < 1 000 y el NDVI p95 queda por debajo de 1 (fixture real recortada)."""
    with np.load(REPO / "tests/fixtures/sentinel2/radiometria_real.npz") as data:
        check = radiometric_check(data["scl"], data["red"], data["nir"])
    assert check.share_red_below_1000 > 0 and check.ndvi_p95 < 1.0 and check.ok


@pytest.mark.integration
def test_ca13_sobre_la_cache_local_del_desarrollador() -> None:
    """CA13 sobre `data/raw/sentinel2` (sin red): cada escena `completa` de la caché local
    cumple la comprobación radiométrica; sin caché, se salta."""
    cache = CampaignCache(REPO / "data/raw/sentinel2")
    sidecars = sorted((cache.root / "escenas").glob("*/*/escena.json"))
    clear = [
        json.loads(p.read_text())
        for p in sidecars
        if json.loads(p.read_text())["estado"] == "completa"
        and json.loads(p.read_text())["propiedades"]["eo:cloud_cover"] < 5
    ]
    if not clear:
        pytest.skip("sin escenas despejadas en data/raw/sentinel2: descarga local pendiente")
    for sidecar in clear[:5]:
        args = (sidecar["scene_id"], sidecar["municipio"])
        check = radiometric_check(
            cache.read_band(*args, "scl"),
            cache.read_band(*args, "red"),
            cache.read_band(*args, "nir"),
        )
        assert check.ok, (sidecar["scene_id"], check)


def test_ca14_tope_de_disco_y_escena_sin_pixeles_validos_solo_scl(tmp_path: Path) -> None:
    """CA14: por encima del tope no empieza ninguna escena nueva; una escena con < 2 % de
    píxeles 4/5 cachea solo la SCL y no pide `red` ni `nir`."""
    server = FakeCogServer()
    scl = np.full((80, 80), 9, dtype=np.uint8)
    scl[:2, :4] = 4
    serve_scene(server, "nube", scl=scl)
    serve_scene(server, "otra")
    items = [item("nube", "2026-04-04"), item("otra", "2026-04-09")]
    _download(tmp_path, server, items, cap=10**12)
    assert set(server.range_calls) <= {HREF.format(scene=s, band="scl") for s in ("nube",)} | {
        HREF.format(scene="otra", band=b) for b in ("scl", "red", "nir")
    }
    assert not (tmp_path / "sentinel2/escenas/nube/28043/red.npz").exists()
    second = FakeCogServer()
    serve_scene(second, "otra")
    again = CampaignDownloader(
        PagedPoster([page(items + [item("nueva", "2026-05-01")])]),
        second.ranged_get,
        second.content_length,
        CampaignCache(tmp_path / "sentinel2"),
        lambda: date(2026, 12, 25),
        cap_bytes=1,
        sleep=lambda _s: None,
    ).download(INE, BBOX, CAMPAIGN)
    assert again.cap_reached and again.count("omitida_por_tope") == 1
    assert second.range_calls == []


def test_ca_a1_campaign_scenes_lee_la_cache_sin_red(tmp_path: Path) -> None:
    """CA-A1: devuelve ventana, escenas ordenadas (incluidas las `sin_pixeles_validos`),
    buscados y fallidos; sin búsqueda `sin_cache_sentinel`; sha256 distinto -> error."""
    server = FakeCogServer()
    serve_scene(server, "s2")
    serve_scene(server, "s1", scl=np.full((80, 80), 9, dtype=np.uint8))
    serve_scene(server, "s3")
    server.failing[HREF.format(scene="s3", band="nir")] = 99
    _download(
        tmp_path,
        server,
        [item("s2", "2026-04-09"), item("s1", "2026-04-04"), item("s3", "2026-05-01")],
    )
    reader = CachedSentinelNdviScenes(tmp_path)
    index = reader.campaign_scenes(INE, CAMPAIGN)
    assert [s.scene_id for s in index.scenes] == ["s1", "s2"]
    assert (index.searched, index.failed) == (3, 1)
    assert index.window == (400400.0, 4498800.0, 401100.0, 4499500.0)
    with pytest.raises(SentinelNdviUnavailableError) as raised:
        reader.campaign_scenes("28052", CAMPAIGN)
    assert raised.value.reason == "sin_cache_sentinel"
    red = tmp_path / "sentinel2/escenas/s2" / INE / "red.npz"
    red.write_bytes(red.read_bytes() + b"x")
    with pytest.raises(SentinelNdviCacheError):
        reader.scene_values(index.scenes[1], frozenset({(40040, 449950)}))


def test_ca_a2_repetir_la_descarga_no_cambia_nada_y_una_escritura_interrumpida_se_rehace(
    tmp_path: Path,
) -> None:
    """CA-A2: una escena ya cacheada no se vuelve a pedir y ningún fichero cambia; sin
    `escena.json` se rehace desde cero."""
    items = [item("s1", "2026-04-04"), item("s2", "2026-04-09")]
    server = FakeCogServer()
    serve_scene(server, "s1")
    serve_scene(server, "s2")
    _download(tmp_path, server, items)
    snapshot = {p: p.read_bytes() for p in (tmp_path / "sentinel2").rglob("*") if p.is_file()}
    again = FakeCogServer()
    serve_scene(again, "s1")
    serve_scene(again, "s2")
    _download(tmp_path, again, items)
    assert again.range_calls == []
    assert {
        p: p.read_bytes() for p in (tmp_path / "sentinel2").rglob("*") if p.is_file()
    } == snapshot
    (tmp_path / "sentinel2/escenas/s1/28043/escena.json").unlink()
    redo = FakeCogServer()
    serve_scene(redo, "s1")
    _download(tmp_path, redo, items)
    assert redo.range_calls and (tmp_path / "sentinel2/escenas/s1/28043/escena.json").exists()


def test_ca_a3_documentacion_registry_notice_comandos_y_adr() -> None:
    """CA-A3: REGISTRY.md pasa la licencia a `confirmado`, anota SCL, paginación y CA13; NOTICE
    añade la atribución; docs/comandos.md documenta el comando; el ADR 0165 existe."""
    registry = (REPO / "src/parcel_intel/sources/REGISTRY.md").read_text()
    section = registry[registry.index("## Sentinel-2 L2A") :].split("\n---\n")[0]
    assert "free, full and open" in section and "`confirmado` el 2026-12-24" in section
    assert "20 m" in section and "`uint8`" in section and "`nodata 0`" in section
    assert "rel=next" in section and "p1 del DN" in section
    notice = (REPO / "NOTICE").read_text()
    assert "Contains modified Copernicus Sentinel data" in notice
    assert "registry.opendata.aws/sentinel-2-l2a-cogs" in notice
    assert "sentinel-ndvi-municipios" in (REPO / "docs/comandos.md").read_text()
    assert list((REPO / "docs/adr").glob("0165-*.md"))
