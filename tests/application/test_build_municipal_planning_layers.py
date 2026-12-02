from parcel_intel.cli.main import build_municipal_planning_layers
from tests.municipal_layer_fixtures import FakeIgnHttp
from tests.municipal_planning_fixtures import FakePlanningIdemHttp


def test_capa_recortada_ordenada_y_con_area(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from datetime import date

    layers = build_municipal_planning_layers(
        tmp_path,
        offline=False,
        ine_codes=("28043",),
        ign_http_get=FakeIgnHttp(),
        idem_http_get=FakePlanningIdemHttp(),
        today=lambda: date(2026, 12, 2),
        sleep=lambda _: None,
    )
    (layer,) = layers
    assert layer.polygons
    assert all(p.area_m2 > 0 and p.geometry.rings for p in layer.polygons)
    keys = [(p.source.category.value, p.source.record_id) for p in layer.polygons]
    assert keys == sorted(keys)
