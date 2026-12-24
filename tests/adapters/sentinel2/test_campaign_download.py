import json
from datetime import date
from pathlib import Path

import numpy as np

from parcel_intel.adapters.sentinel2.campaign_cache import CampaignCache, sha256_bytes
from parcel_intel.adapters.sentinel2.campaign_download import (
    CampaignDownloader,
    TileMemory,
)
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from tests.adapters.sentinel2.campaign_helpers import (
    HREF,
    FakeCogServer,
    PagedPoster,
    item,
    page,
    serve_scene,
)

TODAY = date(2026, 12, 24)
BBOX = (400600.0, 4499000.0, 400900.0, 4499300.0)  # ventana: (400400, 4498800, 401100, 4499500)
CAMPAIGN = Campaign(2026)


def _downloader(
    tmp_path: Path,
    server: FakeCogServer,
    items: list[dict[str, object]],
    *,
    cap: int = 10**12,
    sleeps: list[float] | None = None,
) -> tuple[CampaignDownloader, PagedPoster]:
    poster = PagedPoster([page(items)])
    downloader = CampaignDownloader(
        poster,
        server.ranged_get,
        server.content_length,
        CampaignCache(tmp_path / "sentinel2"),
        lambda: TODAY,
        cap_bytes=cap,
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
    )
    return downloader, poster


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def _scene_server(*ids: str) -> FakeCogServer:
    server = FakeCogServer()
    for scene_id in ids:
        serve_scene(server, scene_id)
    return server


def test_descarga_completa_guarda_bandas_sidecar_y_procedencia(tmp_path: Path) -> None:
    server = _scene_server("S2A_30TVK_20260404_0_L2A")
    downloader, poster = _downloader(tmp_path, server, [item("S2A_30TVK_20260404_0_L2A")])
    result = downloader.download("28043", BBOX, CAMPAIGN)
    assert result.error is None and result.searched == 1 and result.failures == 0
    scene_dir = tmp_path / "sentinel2/escenas/S2A_30TVK_20260404_0_L2A/28043"
    sidecar = json.loads((scene_dir / "escena.json").read_text())
    assert sidecar["estado"] == "completa"
    assert sidecar["ventana"] == [400400.0, 4498800.0, 401100.0, 4499500.0]
    assert sidecar["descarga"] == "2026-12-24"
    assert "free, full and open" in sidecar["licencia"]
    assert "Contains modified Copernicus Sentinel data" in sidecar["atribucion"]
    for band, shape in (("scl", [35, 35]), ("red", [70, 70]), ("nir", [70, 70])):
        info = sidecar["bandas"][band]
        assert info["href"] == HREF.format(scene="S2A_30TVK_20260404_0_L2A", band=band)
        assert info["forma"] == shape
        assert info["sha256"] == sha256_bytes((scene_dir / f"{band}.npz").read_bytes())
    assert sidecar["bandas"]["red"]["origen"] == [40, 4500000 // 10 - 449950]
    assert poster.bodies[0]["limit"] == 100
    search = json.loads(
        next((tmp_path / "sentinel2/busquedas/28043/2026").glob("*.json")).read_text()
    )
    assert search["consulta"] == "2026-12-24" and search["ventana"] == sidecar["ventana"]


def test_el_recorte_coincide_con_la_ventana_leida(tmp_path: Path) -> None:
    server = FakeCogServer()
    red = np.arange(160 * 160, dtype=np.uint16).reshape(160, 160) % 4000 + 1
    serve_scene(server, "s1", red=red)
    downloader, _ = _downloader(tmp_path, server, [item("s1")])
    downloader.download("28043", BBOX, CAMPAIGN)
    cache = CampaignCache(tmp_path / "sentinel2")
    stored = cache.read_band("s1", "28043", "red")
    # origen: columna (400400-400000)/10 = 40, fila (4500000-4499500)/10 = 50
    assert np.array_equal(stored, red[50:120, 40:110])


def test_ca_a2_repetir_la_descarga_no_pide_bandas_ni_cambia_ningun_fichero(tmp_path: Path) -> None:
    server = _scene_server("s1", "s2")
    items = [item("s1", "2026-04-04"), item("s2", "2026-04-09")]
    downloader, _ = _downloader(tmp_path, server, items)
    downloader.download("28043", BBOX, CAMPAIGN)
    before = _snapshot(tmp_path)
    second_server = _scene_server("s1", "s2")
    again, poster = _downloader(tmp_path, second_server, items)
    result = again.download("28043", BBOX, CAMPAIGN)
    assert second_server.range_calls == [] and poster.bodies == []
    assert result.count("ya_cacheada") == 2
    assert _snapshot(tmp_path) == before


def test_ca_a2_una_escritura_interrumpida_sin_sidecar_se_rehace(tmp_path: Path) -> None:
    server = _scene_server("s1", "s2")
    items = [item("s1", "2026-04-04"), item("s2", "2026-04-09")]
    downloader, _ = _downloader(tmp_path, server, items)
    downloader.download("28043", BBOX, CAMPAIGN)
    root = tmp_path / "sentinel2/escenas"
    (root / "s1/28043/escena.json").unlink()
    (root / "s1/28043/nir.npz").write_bytes(b"truncado")
    other = _snapshot(root / "s2")
    redo_server = _scene_server("s1", "s2")
    again, _ = _downloader(tmp_path, redo_server, items)
    result = again.download("28043", BBOX, CAMPAIGN)
    assert result.count("descargada") == 1 and result.count("ya_cacheada") == 1
    assert (root / "s1/28043/escena.json").exists()
    assert CampaignCache(tmp_path / "sentinel2").read_band("s1", "28043", "nir").shape == (70, 70)
    assert _snapshot(root / "s2") == other
    assert all("s2" not in url for url in redo_server.range_calls)


def test_ca14_con_menos_del_2_por_ciento_de_pixeles_4_5_solo_se_cachea_la_scl(
    tmp_path: Path,
) -> None:
    scl = np.full((80, 80), 9, dtype=np.uint8)
    scl[:2, :4] = 4  # 8 celdas de 1225 en la ventana = 0,65 %
    server = FakeCogServer()
    serve_scene(server, "nube", scl=scl)
    downloader, _ = _downloader(tmp_path, server, [item("nube")])
    scl_url = HREF.format(scene="nube", band="scl")
    result = downloader.download("28043", BBOX, CAMPAIGN)
    assert result.count("sin_pixeles_validos") == 1
    scene_dir = tmp_path / "sentinel2/escenas/nube/28043"
    assert sorted(p.name for p in scene_dir.iterdir()) == ["escena.json", "scl.npz"]
    assert set(server.range_calls) == {scl_url}
    sidecar = json.loads((scene_dir / "escena.json").read_text())
    assert sidecar["estado"] == "sin_pixeles_validos" and set(sidecar["bandas"]) == {"scl"}


def test_ca7_una_banda_que_falla_se_reintenta_tres_veces_con_pausa(tmp_path: Path) -> None:
    server = _scene_server("s1")
    server.failing[HREF.format(scene="s1", band="red")] = 2
    sleeps: list[float] = []
    downloader, _ = _downloader(tmp_path, server, [item("s1")], sleeps=sleeps)
    result = downloader.download("28043", BBOX, CAMPAIGN)
    assert result.count("descargada") == 1
    assert sleeps == [10.0, 10.0]


def test_ca7_una_escena_cuya_lectura_falla_tras_3_intentos_no_se_cachea_y_es_fallo(
    tmp_path: Path,
) -> None:
    server = _scene_server("s1", "s2")
    server.failing[HREF.format(scene="s1", band="nir")] = 99
    downloader, _ = _downloader(
        tmp_path, server, [item("s1", "2026-04-04"), item("s2", "2026-04-09")]
    )
    result = downloader.download("28043", BBOX, CAMPAIGN)
    assert [(o.scene_id, o.state) for o in result.outcomes] == [
        ("s1", "fallo"),
        ("s2", "descargada"),
    ]
    assert result.failures == 1
    assert not (tmp_path / "sentinel2/escenas/s1").exists()


def test_ca7_un_item_no_valido_es_fallo_con_motivo_y_no_se_cachea(tmp_path: Path) -> None:
    server = _scene_server("buena")
    malo = item("mala", "2026-04-09", baseline="03.00")
    downloader, _ = _downloader(tmp_path, server, [item("buena"), malo])
    result = downloader.download("28043", BBOX, CAMPAIGN)
    assert result.rejected == [("mala", "linea_base_anterior_a_04.00")]
    assert result.failures == 1
    assert not (tmp_path / "sentinel2/escenas/mala").exists()


def test_ca11_sin_tesela_no_descarga_ninguna_banda(tmp_path: Path) -> None:
    server = _scene_server("s1")
    downloader, _ = _downloader(tmp_path, server, [item("s1")])
    result = downloader.download("28999", (402000.0, 4499000.0, 402300.0, 4499300.0), CAMPAIGN)
    assert result.error == "sin tesela que cubra el municipio"
    assert server.range_calls == []
    assert not (tmp_path / "sentinel2/escenas").exists()


def test_ca14_por_encima_del_tope_no_empieza_ninguna_escena_nueva(tmp_path: Path) -> None:
    first = _scene_server("s1")
    downloader, _ = _downloader(tmp_path, first, [item("s1")])
    downloader.download("28043", BBOX, CAMPAIGN)
    server = _scene_server("s1")
    capped, _ = _downloader(tmp_path, server, [item("s1")], cap=1)
    result = capped.download("28052", BBOX, CAMPAIGN)
    assert result.cap_reached and result.count("omitida_por_tope") == 1
    assert server.range_calls == []
    assert not (tmp_path / "sentinel2/escenas/s1/28052").exists()


def test_la_memoria_de_tiles_evita_repetir_lecturas_entre_municipios(tmp_path: Path) -> None:
    server = _scene_server("s1")
    downloader, poster = _downloader(tmp_path, server, [item("s1")])
    poster._pages.append(poster._pages[0])  # una página por municipio
    downloader.download("28043", BBOX, CAMPAIGN)
    first = len(server.range_calls)
    downloader.download("28052", BBOX, CAMPAIGN)
    assert len(server.range_calls) == first


def test_tile_memory_expulsa_lo_menos_usado_al_pasar_el_presupuesto() -> None:
    calls: list[int] = []

    def get(url: str, start: int, length: int) -> bytes:
        calls.append(start)
        return b"x" * length

    memory = TileMemory(get, lambda _u: 10, budget_bytes=25)
    memory.ranged_get("u", 0, 10)
    memory.ranged_get("u", 10, 10)
    memory.ranged_get("u", 20, 10)  # expulsa el primero
    memory.ranged_get("u", 10, 10)  # sigue en memoria
    memory.ranged_get("u", 0, 10)  # hay que volver a pedirlo
    assert calls == [0, 10, 20, 0]
