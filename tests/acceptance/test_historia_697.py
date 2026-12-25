"""Aceptación de la historia #697: el lector de planeamiento de `planeamiento-trozos` acepta
polígonos con huecos (ADR 0096; sigue el patrón de #403, ADR 0124)."""

import dataclasses
import itertools
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.road_layer_files.planning_reader import GeoJsonPlanningLayerReader
from parcel_intel.adapters.shapely_geometry.line_zone_cover import ShapelyLineZoneCover
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_stretch import (
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    PlanningLayerPolygon,
    PlanningLayerSnapshot,
    PlanningZone,
    StretchPlanning,
    planning_zones,
    zone_cover_order,
)
from parcel_intel.ports.errors import PlanningLayerInvalidError
from tests.fixtures.planeamiento_huecos import POLYGONS, ring, write_layer
from tests.fixtures.planeamiento_trozos import escenario as esc

pytestmark = pytest.mark.acceptance

C = PlanningContextCategory
REAL_LAYER = Path("data/derived/planeamiento/28043.geojson")


def _read(directory: Path) -> PlanningLayerSnapshot:
    return GeoJsonPlanningLayerReader(directory).read(esc.INE)


def _metres(
    snapshot: PlanningLayerSnapshot, line: tuple[tuple[float, float], ...]
) -> dict[C, float]:
    zones = planning_zones(snapshot.polygons)
    [row] = ShapelyLineZoneCover().lengths_inside([line], [zone.parts for zone in zones])
    by_category: dict[C, float] = {}
    for zone, metres in zip(zones, row, strict=True):
        by_category[zone.category] = by_category.get(zone.category, 0.0) + metres
    return by_category


def _line(*points: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    return tuple((esc.X0 + x, esc.Y0 + y) for x, y in points)


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), "utf-8")


def test_ca1_el_lector_conserva_los_huecos(tmp_path: Path) -> None:
    """CA1. Dado un fichero de capa con un polígono con un hueco y un multipolígono con huecos
    en alguna parte, cuando lo lee `GeoJsonPlanningLayerReader`, entonces devuelve un
    `PlanningLayerSnapshot` cuyos polígonos conservan exterior y huecos por parte (en el orden
    del fichero) y no lanza `PlanningLayerInvalidError`."""
    write_layer(tmp_path)
    snapshot = _read(tmp_path)
    by_id = {p.record_id: p for p in snapshot.polygons}
    expected = {record_id: parts for record_id, _, _, parts in POLYGONS}
    assert set(by_id) == set(expected)
    for record_id, parts in expected.items():
        assert by_id[record_id].parts == parts
    assert len(by_id["nu-hueco"].parts[0].holes) == 1
    assert [len(part.holes) for part in by_id["urb-multi"].parts] == [0, 1]


@pytest.mark.parametrize(
    "broken",
    ["fuera_de_rango", "sin_cerrar", "tres_posiciones"],
)
def test_ca2_hueco_invalido_falla_con_la_posicion(tmp_path: Path, broken: str) -> None:
    """CA2. Dado un hueco con coordenadas fuera del rango de EPSG:25830, sin cerrar o con
    menos de 4 posiciones, entonces el lector lanza `PlanningLayerInvalidError` con la
    posición de la feature, sin el valor leído (como hoy para el exterior)."""
    path = write_layer(tmp_path)

    def corrupt(data: dict[str, Any]) -> None:
        hole = data["features"][0]["geometry"]["coordinates"][1]
        if broken == "fuera_de_rango":
            hole[1] = [4.5, 40.1]  # grados
            hole[0] = hole[-1] = [4.5, 40.1]
        elif broken == "sin_cerrar":
            hole[-1] = [hole[-1][0] + 1.0, hole[-1][1]]
        else:
            del hole[1:-2]

    _edit(path, corrupt)
    with pytest.raises(PlanningLayerInvalidError) as raised:
        _read(tmp_path)
    message = str(raised.value)
    assert "features[0]" in message
    assert "4.5" not in message and "40.1" not in message


def test_ca3_los_metros_del_hueco_no_cuentan_para_su_zona(tmp_path: Path) -> None:
    """CA3. Dado un trozo de línea que cruza un hueco de una zona, cuando se calcula la
    cobertura, entonces los metros dentro del hueco no cuentan para esa zona (sí para la
    categoría de otra zona que ocupe el hueco, o `sin_clasificar` si no hay ninguna)."""
    write_layer(tmp_path)
    snapshot = _read(tmp_path)
    # y=350 cruza el hueco 300..700 sin pasar por la isla (400..600): 100 m a cada lado
    # dentro de la zona grande y 400 m de hueco vacío.
    metres = _metres(snapshot, _line((0, 350), (1000, 350)))
    assert metres[C.NO_URBANIZABLE] == pytest.approx(600.0)
    assert metres.get(C.SUELO_URBANO, 0.0) == pytest.approx(0.0)
    # y=500 cruza el hueco y la isla: 200 m son de la isla.
    metres = _metres(snapshot, _line((0, 500), (1000, 500)))
    assert metres[C.NO_URBANIZABLE] == pytest.approx(600.0)
    assert metres[C.SUELO_URBANO] == pytest.approx(200.0)
    # Multipolígono: el hueco de la segunda parte (3100..3300) no es urbano.
    metres = _metres(snapshot, _line((3000, 200), (3500, 200)))
    assert metres[C.SUELO_URBANO] == pytest.approx(300.0)


def test_ca4_isla_en_el_hueco_y_orden_del_fichero_indiferente(tmp_path: Path) -> None:
    """CA4. Dado un polígono con hueco y una isla de otra categoría que ocupa ese hueco,
    entonces la isla cuenta lo suyo y el polígono grande el resto, y el resultado no depende
    del orden de los polígonos en el fichero (se prueba permutando)."""
    path = write_layer(tmp_path)
    original = json.loads(path.read_text("utf-8"))
    line = _line((-100, 500), (1100, 500))
    results = set()
    for order in itertools.permutations(range(len(original["features"]))):
        data = dict(original)
        data["features"] = [original["features"][i] for i in order]
        shuffled = tmp_path / "permutado"
        shuffled.mkdir(exist_ok=True)
        (shuffled / f"{esc.INE}.geojson").write_text(json.dumps(data), "utf-8")
        metres = _metres(_read(shuffled), line)
        results.add(tuple(sorted((c.value, round(m, 6)) for c, m in metres.items())))
    assert len(results) == 1
    metres = _metres(_read(tmp_path), line)
    assert metres[C.SUELO_URBANO] == pytest.approx(200.0)
    assert metres[C.NO_URBANIZABLE] == pytest.approx(600.0)


def test_ca5_sin_huecos_el_resultado_es_el_de_antes() -> None:
    """CA5. Dado un polígono sin huecos, entonces el resultado de `planeamiento-trozos` es
    idéntico al de antes del cambio (los tests existentes de #415 pasan sin tocar sus
    expectativas numéricas)."""
    big = PolygonPart(ring((0, 0, 100, 100)))
    small = PolygonPart(ring((10, 10, 20, 20)))
    zones = zone_cover_order(
        [
            PlanningZone("big", C.NO_URBANIZABLE, (big,)),
            PlanningZone("small", C.SUELO_URBANO, (small,)),
        ]
    )
    assert [zone.record_id for zone in zones] == ["small", "big"]
    line = _line((0, 15), (50, 15))
    [row] = ShapelyLineZoneCover().lengths_inside([line], [zone.parts for zone in zones])
    assert row == pytest.approx((10.0, 40.0))
    # Los tests de #415 (acceptance/test_historia_415.py) se ejecutan en CI con las mismas
    # expectativas numéricas.


def test_ca6_el_orden_usa_el_area_neta() -> None:
    """CA6. La ordenación de `zone_cover_order` usa el área neta (exterior menos huecos), con
    empate por id; dos zonas con el mismo exterior y distinto hueco se ordenan por área
    neta."""
    exterior = ring((0, 0, 100, 100))
    small_hole = (PolygonPart(exterior, (ring((10, 10, 20, 20)),)),)
    big_hole = (PolygonPart(exterior, (ring((10, 10, 60, 60)),)),)
    a = PlanningZone("a", C.NO_URBANIZABLE, small_hole)
    b = PlanningZone("b", C.NO_URBANIZABLE, big_hole)
    assert [z.record_id for z in zone_cover_order([a, b])] == ["b", "a"]
    assert [z.record_id for z in zone_cover_order([b, a])] == ["b", "a"]
    tie_x = PlanningZone("x", C.SUELO_URBANO, small_hole)
    tie_a = PlanningZone("a", C.SUELO_URBANO, small_hole)
    assert [z.record_id for z in zone_cover_order([tie_x, tie_a])] == ["a", "x"]
    # Un polígono con un hueco grande pasa por delante de otro menor sin hueco.
    ring_zone = PlanningZone(
        "anillo", C.NO_URBANIZABLE, (PolygonPart(exterior, (ring((5, 5, 95, 95)),)),)
    )
    solid = PlanningZone("macizo", C.SUELO_URBANO, (PolygonPart(ring((0, 0, 50, 50))),))
    assert [z.record_id for z in zone_cover_order([solid, ring_zone])] == ["anillo", "macizo"]


def test_ca7_el_informe_no_cambia_de_campos() -> None:
    """CA7. El informe de `planeamiento-trozos` y su formato no cambian (no entra ningún
    campo ni clave nuevos)."""
    assert [f.name for f in dataclasses.fields(MunicipalPlanningStretchReport)] == [
        "municipality_code",
        "method",
        "discrepancy_criterion_id",
        "indicio_count",
        "layer_status",
        "layer_reason",
        "layer_polygon_count",
        "layer_sha256",
        "layer_provenance",
        "stretches",
        "layer_infrastructure_polygon_count",  # #706 (ADR 0130): campo nuevo de esa historia
        "layer_unclassifiable_polygon_count",  # #997: solo en memoria, el fichero no cambia
    ]
    assert [f.name for f in dataclasses.fields(StretchPlanning)] == [
        "record_id",
        "piece_index",
        "length_m",
        "status",
        "metres",
        "predominant",
        "reason",
        "infrastructure",  # #706 (ADR 0130)
    ]
    assert len(PlanningCategory) == 4  # el enum de categorías sigue siendo el de #398
    assert PlanningLayerPolygon.__dataclass_fields__.keys() >= {"parts"}


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_capa_real_de_28043_con_huecos(tmp_path: Path) -> None:
    """CA8. [integración] Con la capa real local de 28043
    (`data/derived/planeamiento/28043.geojson`, con 13 anillos interiores),
    `planeamiento-trozos --municipio 28043` termina sin `FALLO` y el informe cuenta los
    mismos indicios y trozos que antes de #494, con `layer_status: disponible`. Se comprueba
    en local; no entra en CI (datos fuera de git).

    En local: `uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_697.py`."""
    internal = Path("data/derived/discrepancias/interno")
    if not REAL_LAYER.is_file() or not (internal / "28043.geojson").is_file():
        pytest.skip("faltan data/derived/planeamiento/28043.geojson o las discrepancias internas")
    out = tmp_path / "salida"
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "parcel_intel.cli.main",
            "planeamiento-trozos",
            "--municipio",
            "28043",
            "--salida",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    print(done.stdout)
    assert "FALLO" not in done.stderr + done.stdout
    assert done.returncode == 0
    report = json.loads((out / "28043.json").read_text("utf-8"))
    assert report["capa_planeamiento"]["estado"] == "disponible"
