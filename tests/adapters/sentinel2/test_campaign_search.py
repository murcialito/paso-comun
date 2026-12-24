import copy
from typing import Any

import pytest

from parcel_intel.adapters.sentinel2.campaign_search import (
    Rejection,
    SceneItem,
    crs_shift_m,
    items_from_pages,
    search_campaign,
    select_scenes,
    validate_item,
    window_for,
)
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError
from tests.adapters.sentinel2.campaign_helpers import PagedPoster, mutate, page, recorded_item

REAL_WINDOW = (450000.0, 4450000.0, 452000.0, 4452000.0)


def _rejection(item: dict[str, Any]) -> str:
    result = validate_item(item)
    assert isinstance(result, Rejection)
    return result.reason


def test_el_item_real_grabado_valida() -> None:
    result = validate_item(recorded_item())
    assert isinstance(result, SceneItem)
    assert result.grid_code == "MGRS-30TVK"
    assert result.baseline == (5, 13)
    assert result.tile_bounds == (399960.0, 4390200.0, 509760.0, 4500000.0)


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        ("properties/s2:product_type", "S2MSI1C", "no_es_l2a"),
        ("properties/s2:processing_baseline", "03.01", "linea_base_anterior_a_04.00"),
        ("properties/s2:processing_baseline", None, "linea_base_anterior_a_04.00"),
        ("properties/proj:epsg", 32631, "epsg_distinto_de_32630"),
        ("properties/earthsearch:boa_offset_applied", False, "boa_offset_no_aplicado"),
        ("properties/earthsearch:boa_offset_applied", None, "boa_offset_no_aplicado"),
        ("assets/red/proj:transform", [20, 0, 399960, 0, -20, 4500000], "rejilla_no_alineada"),
        ("assets/nir/proj:transform", [10, 0, 399970, 0, -10, 4500000], "rejilla_no_alineada"),
        ("assets/scl/proj:transform", [20, 0, 399980, 0, -20, 4500000], "rejilla_no_alineada"),
        ("assets/scl/proj:transform", [10, 0, 399960, 0, -10, 4500000], "rejilla_no_alineada"),
        ("assets/red/raster:bands", None, "raster_bands_incompleto"),
    ],
)
def test_ca12_un_item_que_no_pasa_es_un_fallo_con_motivo(
    path: str, value: object, reason: str
) -> None:
    assert _rejection(mutate(recorded_item(), path, value)) == reason


@pytest.mark.parametrize("missing", ["nodata", "scale", "offset"])
def test_ca12_raster_bands_de_red_y_nir_traen_nodata_scale_y_offset(missing: str) -> None:
    for band in ("red", "nir"):
        item = recorded_item()
        del item["assets"][band]["raster:bands"][0][missing]
        assert _rejection(item) == "raster_bands_incompleto"


def test_ca12_faltan_assets() -> None:
    item = recorded_item()
    del item["assets"]["scl"]
    assert _rejection(item) == "faltan_assets"


def _copy(scene_id: str, day: str, *, grid: str = "MGRS-30TVK", baseline: str = "05.12") -> Any:
    item = copy.deepcopy(recorded_item())
    item["id"] = scene_id
    item["properties"]["datetime"] = f"{day}T11:00:00Z"
    item["properties"]["grid:code"] = grid
    item["properties"]["s2:processing_baseline"] = baseline
    return item


def test_ca11_varias_teselas_se_usa_la_de_grid_code_menor() -> None:
    # La tesela «30TWK» cubre la ventana (mismo transform): gana la de grid:code menor.
    items = [_copy("b", "2026-04-04", grid="MGRS-30TWK"), _copy("a", "2026-04-05")]
    selection = select_scenes(items, REAL_WINDOW)
    assert [s.scene_id for s in selection.scenes] == ["a"]


def test_ca11_reprocesados_de_la_misma_fecha_gana_baseline_mayor_y_luego_id_mayor() -> None:
    items = [
        _copy("S2A_0", "2026-04-04", baseline="05.12"),
        _copy("S2A_1", "2026-04-04", baseline="05.13"),
        _copy("S2B_2", "2026-04-10", baseline="05.12"),
        _copy("S2B_3", "2026-04-10", baseline="05.12"),
        _copy("S2A_9", "2026-04-04", baseline="05.13"),
    ]
    selection = select_scenes(items, REAL_WINDOW)
    assert [s.scene_id for s in selection.scenes] == ["S2A_9", "S2B_3"]


def test_ca11_ventana_que_no_cae_entera_en_ninguna_tesela_es_sin_tesela() -> None:
    with pytest.raises(SentinelNdviUnavailableError) as raised:
        select_scenes([_copy("a", "2026-04-04")], (509000.0, 4450000.0, 510000.0, 4451000.0))
    assert raised.value.reason == "sin_tesela"


def test_sin_items_es_sin_tesela() -> None:
    with pytest.raises(SentinelNdviUnavailableError):
        select_scenes([], REAL_WINDOW)


def test_el_prefiltro_omite_mas_del_90_por_ciento_de_nubes_y_los_invalidos_se_cuentan() -> None:
    cloudy = _copy("nube", "2026-04-04")
    cloudy["properties"]["eo:cloud_cover"] = 90.5
    bad = _copy("mala", "2026-04-06")
    bad["properties"]["s2:product_type"] = "S2MSI1C"
    selection = select_scenes([cloudy, bad, _copy("ok", "2026-04-08")], REAL_WINDOW)
    assert [s.scene_id for s in selection.scenes] == ["ok"]
    assert [r.scene_id for r in selection.rejected] == ["mala"]


def test_la_ventana_se_amplia_200_m_y_se_redondea_hacia_fuera_a_20_m() -> None:
    assert window_for((450001.0, 4450003.0, 451999.0, 4451990.0)) == (
        449800.0,
        4449800.0,
        452200.0,
        4452200.0,
    )


def test_ar_ventana_del_ambito_coincide_en_25830_y_32630() -> None:
    assert crs_shift_m(REAL_WINDOW) < 1.0


def test_la_busqueda_sigue_la_paginacion_por_cuerpo_y_guarda_cada_pagina() -> None:
    body2 = {"limit": 100, "next": "tok1"}
    body3 = {"limit": 100, "next": "tok2"}
    pages = [
        page([_copy("a", "2026-04-04")], body2),
        page([_copy("b", "2026-04-05")], body3),
        page([_copy("a", "2026-04-04"), _copy("c", "2026-04-06")]),
    ]
    poster = PagedPoster(pages)
    result = search_campaign(poster, REAL_WINDOW, Campaign(2026))
    assert poster.bodies[1] == body2 and poster.bodies[2] == body3
    assert poster.bodies[0]["datetime"] == "2025-10-01T00:00:00Z/2026-09-30T23:59:59Z"
    assert poster.bodies[0]["limit"] == 100
    assert [p["respuesta"] for p in result] == pages
    assert [i["id"] for i in items_from_pages(result)] == ["a", "b", "c"]
