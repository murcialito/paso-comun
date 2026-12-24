"""`ComputeSentinelNdviSignalUseCase` (historia #954, ADR 0165) con dobles sintéticos y el
adapter real de huella."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.adapters.shapely_geometry.stretch_footprint import ShapelyStretchFootprint
from parcel_intel.application.sentinel_ndvi_signal import ComputeSentinelNdviSignalUseCase
from parcel_intel.domain.sentinel_ndvi_signal import SENTINEL_NDVI_METHOD, MunicipalNdviReport
from parcel_intel.ports.errors import CadastralServiceError, TrailLayerUnavailableError
from parcel_intel.ports.sentinel_ndvi import SentinelNdviCacheError, SentinelNdviUnavailableError
from tests.cut_signal_support import parcel, rect
from tests.parcel_strip_support import layer_of
from tests.sentinel_ndvi_support import (
    CAMPAIGN,
    INE,
    NEIGHBOUR_CURVE,
    OTHER_ROUTE,
    OTHER_TRAIL_CODE,
    ROAD,
    ROUTE,
    SEARCH,
    STRETCH_A,
    STRETCH_B,
    TRAIL_CODE,
    FakeScenes,
    Layers,
    Parcels,
    Sink,
    StretchFile,
    campaign_index,
    indicio,
    ordinary_parcel,
    stretch,
    strip_layer,
)


def _use_case(
    stretches: StretchFile,
    layers: Layers,
    parcels: Parcels,
    scenes: FakeScenes,
    sink: Sink | None = None,
) -> ComputeSentinelNdviSignalUseCase:
    return ComputeSentinelNdviSignalUseCase(
        stretches=stretches,
        layers=layers,
        parcels_for=lambda _code: parcels,
        scenes=scenes,
        footprints=ShapelyStretchFootprint(),
        sink=sink or Sink(),
        tile_side_m=5000.0,
    )


def _one_stretch_world() -> tuple[StretchFile, Layers, Parcels]:
    return (
        StretchFile(indicio("i-1", ROUTE, stretch(STRETCH_A))),
        Layers(strip_layer(TRAIL_CODE)),
        Parcels([ordinary_parcel()]),
    )


def _report(
    stretches: StretchFile,
    layers: Layers,
    parcels: Parcels,
    scenes: FakeScenes,
    sink: Sink | None = None,
) -> MunicipalNdviReport:
    result = _use_case(stretches, layers, parcels, scenes, sink).execute(INE, CAMPAIGN)
    assert result is not None
    return result


def test_ca1_lectura_completa_de_un_tramo() -> None:
    stretches, layers, parcels = _one_stretch_world()
    sink = Sink()
    report = _report(stretches, layers, parcels, FakeScenes(campaign_index()), sink)
    assert sink.written == [report]
    assert (report.municipality_code, report.method) == (INE, SENTINEL_NDVI_METHOD)
    assert (report.campaign, report.scenes_searched, report.scenes_failed) == (CAMPAIGN, 12, 0)
    [reading] = report.readings
    assert (reading.stretch_id, reading.indicio_ids, reading.route_id) == (
        STRETCH_A, ("i-1",), ROUTE
    )  # fmt: skip
    assert (reading.status, reading.reason) == ("firma_como_colindantes", None)
    assert (reading.strip_pixels, reading.neighbour_pixels, reading.neighbour_parcels) == (
        100, 450, 1
    )  # fmt: skip
    assert reading.mean_width_m == pytest.approx(20.0)
    assert len(reading.series) == 12
    assert reading.amplitude == pytest.approx(0.495)  # calculado a mano: ver el soporte
    assert reading.median_abs_difference == pytest.approx(0.02)
    first = reading.series[0]
    assert (first.scene_id, first.strip_valid, first.neighbour_valid) == (
        "S2_SINTETICA_00",
        100,
        450,
    )
    assert first.strip_median == pytest.approx(NEIGHBOUR_CURVE[0] + 0.02)
    assert not any(ROAD in repr(r) or "28043A" in repr(r) for r in report.readings)
    assert SEARCH in report.provenance


def test_ca_b1_una_llamada_por_escena_con_la_union_y_nunca_dos_a_la_vez() -> None:
    stretches = StretchFile(
        indicio("i-1", ROUTE, stretch(STRETCH_A)),
        indicio("i-2", OTHER_ROUTE, stretch(STRETCH_B, dx=2000.0)),
    )
    layers = Layers(strip_layer(TRAIL_CODE, OTHER_TRAIL_CODE))
    parcels = Parcels([ordinary_parcel(), ordinary_parcel("28043A99100002", dx=2000.0)])
    scenes = FakeScenes(campaign_index())  # el falso falla si dos llamadas se solapan
    report = _report(stretches, layers, parcels, scenes)
    assert scenes.campaign_calls == 1
    assert [scene_id for scene_id, _ in scenes.calls] == [
        f"S2_SINTETICA_{k:02d}" for k in range(12)
    ]
    expected = {(i, j) for i in range(50) for j in range(2)} | {
        (i, j) for i in range(50) for j in range(-10, -1)
    }
    expected |= {(i + 200, j) for i, j in expected}
    assert all(pixels == expected for _, pixels in scenes.calls)
    assert [r.stretch_id for r in report.readings] == [STRETCH_A, STRETCH_B]
    assert {r.status for r in report.readings} == {"firma_como_colindantes"}


def test_ca_b1_pixeles_fuera_de_la_ventana_no_se_piden() -> None:
    stretches, layers, parcels = _one_stretch_world()
    index = campaign_index()
    narrow = type(index)(
        index.municipality_code, index.campaign, (0.0, 0.0, 200.0, 400.0), index.scenes,
        index.searched, index.failed, index.search_provenance,
    )  # fmt: skip
    scenes = FakeScenes(narrow)
    _report(stretches, layers, parcels, scenes)
    pixels = scenes.calls[0][1]
    assert pixels and all(0 <= i < 20 and j >= 0 for i, j in pixels)  # colindantes en y < 0: fuera


def test_ca_b2_un_tramo_en_dos_indicios_sale_una_vez_y_sin_via_no_aparece() -> None:
    stretches = StretchFile(
        indicio("i-2", ROUTE, stretch(STRETCH_A)),
        indicio("i-1", ROUTE, stretch(STRETCH_A)),
        indicio("i-3", None, stretch(STRETCH_B, dx=2000.0)),
    )
    report = _report(
        stretches,
        Layers(strip_layer(TRAIL_CODE)),
        Parcels([ordinary_parcel()]),
        FakeScenes(campaign_index()),
    )
    [reading] = report.readings
    assert (reading.stretch_id, reading.indicio_ids) == (STRETCH_A, ("i-1", "i-2"))


def test_ca6_sin_fichero_de_tramos_no_escribe_ni_pide_nada() -> None:
    sink = Sink()
    scenes = FakeScenes(campaign_index())
    layers = Layers(strip_layer(TRAIL_CODE))
    parcels = Parcels([ordinary_parcel()])
    use_case = _use_case(StretchFile(missing=True), layers, parcels, scenes, sink)
    assert use_case.execute(INE, CAMPAIGN) is None
    assert sink.written == [] and scenes.campaign_calls == 0 and layers.requests == []


@pytest.mark.parametrize(
    ("layer", "reason"),
    [
        (TrailLayerUnavailableError("via_pecuaria_oficial", INE, "sin caché"), "sin_capa_vias"),
        (layer_of(), "sin_capa_vias"),
        (strip_layer("2804399"), "tramo_sin_via"),  # hay vías, pero no la del tramo
    ],
)
def test_ca6_sin_capa_de_vias_o_sin_la_via_del_tramo(layer: object, reason: str) -> None:
    stretches, _, parcels = _one_stretch_world()
    scenes = FakeScenes(campaign_index())
    sink = Sink()
    value = layer if isinstance(layer, Exception) else layer
    report = _report(stretches, Layers(value), parcels, scenes, sink)  # type: ignore[arg-type]
    [reading] = report.readings
    assert (reading.status, reading.reason, reading.series) == ("sin_datos", reason, ())
    assert sink.written == [report] and scenes.calls == []


@pytest.mark.parametrize("reason", ["sin_cache_sentinel", "sin_tesela"])
def test_ca6_sin_cache_de_sentinel_o_sin_tesela(reason: str) -> None:
    stretches, layers, parcels = _one_stretch_world()
    scenes = FakeScenes(SentinelNdviUnavailableError(reason))
    report = _report(stretches, layers, parcels, scenes)
    assert [(r.status, r.reason) for r in report.readings] == [("sin_datos", reason)]
    assert parcels.requests == []  # no pide Catastro si ya no hay escenas


def test_ca2_tesela_de_catastro_sin_datos() -> None:
    stretches, layers, _ = _one_stretch_world()
    parcels = Parcels([], fail=CadastralServiceError("tesela caída"))
    report = _report(stretches, layers, parcels, FakeScenes(campaign_index()))
    assert [(r.status, r.reason) for r in report.readings] == [("sin_datos", "sin_catastro")]


def test_ca2_solo_cuentan_las_parcelas_ordinarias() -> None:
    stretches, layers, _ = _one_stretch_world()
    parcels = Parcels([parcel(ROAD, rect(0, -100, 500, 0))])  # número >= 9000: camino
    report = _report(stretches, layers, parcels, FakeScenes(campaign_index()))
    assert [(r.status, r.reason) for r in report.readings] == [
        ("sin_datos", "sin_parcelas_colindantes")
    ]
    assert report.readings[0].strip_pixels == 100  # la huella se conserva para el recuento


def test_ca6_un_fichero_roto_de_la_cache_se_propaga() -> None:
    stretches, layers, parcels = _one_stretch_world()

    class Broken(FakeScenes):
        def scene_values(self, scene, pixels):  # type: ignore[no-untyped-def]
            raise SentinelNdviCacheError("sha256 distinto")

    sink = Sink()
    use_case = _use_case(stretches, layers, parcels, Broken(campaign_index()), sink)
    with pytest.raises(SentinelNdviCacheError):
        use_case.execute(INE, CAMPAIGN)
    assert sink.written == []


def test_ca4_las_escenas_con_nubes_en_un_grupo_no_cuentan_y_los_fallos_se_informan() -> None:
    stretches, layers, parcels = _one_stretch_world()
    scenes = FakeScenes(campaign_index(failed=3), cloud=lambda k: 0.6 if k in (2, 5, 9) else 0.0)
    [reading] = _report(stretches, layers, parcels, scenes).readings
    assert len(reading.series) == 9
    assert {r.scene_id for r in reading.series}.isdisjoint(
        {"S2_SINTETICA_02", "S2_SINTETICA_05", "S2_SINTETICA_09"}
    )


def test_ca5_pocas_escenas_validas_sin_datos_y_se_cuentan_las_buscadas() -> None:
    stretches, layers, parcels = _one_stretch_world()
    scenes = FakeScenes(campaign_index(failed=2), cloud=lambda k: 0.6 if k >= 5 else 0.0)
    report = _report(stretches, layers, parcels, scenes)
    [reading] = report.readings
    assert (reading.status, reading.reason, len(reading.series)) == (
        "sin_datos",
        "pocas_escenas",
        5,
    )
    assert (report.scenes_searched, report.scenes_failed) == (14, 2)


def test_ca3_franja_estrecha_no_pide_pixeles_de_escena() -> None:
    # Un tramo de 5 km sobre una franja de 500 m: anchura media 10 000 m² / 5 000 m = 2 m.
    long_stretch = replace(stretch(STRETCH_A), length_m=5000.0)
    stretches = StretchFile(indicio("i-1", ROUTE, long_stretch))
    scenes = FakeScenes(campaign_index())
    layers = Layers(strip_layer(TRAIL_CODE))
    [reading] = _report(stretches, layers, Parcels([ordinary_parcel()]), scenes).readings
    assert (reading.status, reading.reason) == ("sin_datos", "franja_estrecha")
    assert reading.mean_width_m == pytest.approx(2.0)
    assert scenes.calls == []


def test_procedencia_de_las_fuentes_usadas() -> None:
    stretches, layers, parcels = _one_stretch_world()
    report = _report(stretches, layers, parcels, FakeScenes(campaign_index()))
    sources = {p.source for p in report.provenance}
    assert sources == {
        "sentinel-2-l2a (sintético)",
        "IDEM (sintético)",
        "Catastro (sintético)",
    }
    assert all(isinstance(p.retrieved_at, date) for p in report.provenance)
