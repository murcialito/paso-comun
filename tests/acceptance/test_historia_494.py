"""Historia #494: la capa derivada de planeamiento conserva los huecos de los polígonos."""

import dataclasses
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import shape

from parcel_intel.adapters.idem.planning_parsing import parse_wfs_planning_polygons
from parcel_intel.adapters.road_layer_files import planning_writer
from parcel_intel.adapters.road_layer_files.planning_writer import (
    FEATURE_PROPERTIES,
    PLANNING_LAYER_FORMAT,
    layer_to_geojson_text,
)
from parcel_intel.adapters.shapely_geometry import ShapelyPolygonPartClipper
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import Geometry, PolygonPart, polygon_part_area
from parcel_intel.domain.municipal_planning import MunicipalPlanningLayer
from tests.municipal_planning_fixtures import planning_fixture_for, prepare_planning_cache

pytestmark = pytest.mark.acceptance

D1 = date(2026, 12, 2)
X0, Y0 = 450_000.0, 4_430_000.0
Prepared = tuple[Path, tuple[MunicipalPlanningLayer, ...]]


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Prepared:
    cache_dir = tmp_path_factory.mktemp("raw")
    return cache_dir, prepare_planning_cache(cache_dir, D1)


def _box(x0: float, y0: float, x1: float, y1: float) -> tuple[tuple[float, float], ...]:
    a, b, c, d = X0 + x0, Y0 + y0, X0 + x1, Y0 + y1
    return ((a, b), (c, b), (c, d), (a, d), (a, b))


def _boundary(x0: float, y0: float, x1: float, y1: float) -> Geometry:
    return Geometry(rings=(_box(x0, y0, x1, y1),), srid=25830)


def _run(monkeypatch: pytest.MonkeyPatch, cache_dir: Path, out: Path) -> int:
    monkeypatch.setattr(
        sys,
        "argv",
        ["parcel-intel", "planeamiento-municipios", "--municipio", "28043", "--sin-red"]
        + ["--cache", str(cache_dir), "--salida", str(out)],
    )
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def _read(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _gml_polygon(exterior: str, *interiors: str) -> str:
    inner = "".join(
        f"<gml:interior><gml:LinearRing><gml:posList>{i}</gml:posList></gml:LinearRing>"
        "</gml:interior>"
        for i in interiors
    )
    return (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f"<gml:posList>{exterior}</gml:posList></gml:LinearRing></gml:exterior>{inner}"
        "</gml:Polygon>"
    )


def _wfs(*polygons: str) -> bytes:
    members = "".join(f"<gml:surfaceMember>{p}</gml:surfaceMember>" for p in polygons)
    return (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:u="urn:u" numberMatched="1">'
        "<wfs:member><u:VPLA_V_CLASIFICACION><u:CDID>1</u:CDID>"
        f"<u:geom><gml:MultiSurface>{members}</gml:MultiSurface></u:geom>"
        "</u:VPLA_V_CLASIFICACION></wfs:member></wfs:FeatureCollection>"
    ).encode()


def _pos(ring: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{x} {y}" for x, y in ring)


def test_ca1_cada_poligono_es_una_parte_con_sus_huecos(prepared: Prepared) -> None:
    """Dado un `GetFeature` con un polígono con anillos interiores, cuando se ejecuta
    `planeamiento-municipios`, entonces el derivado escribe cada `gml:Polygon` del
    `MultiSurface` como una parte con su exterior y sus huecos: GeoJSON `Polygon`
    `[exterior, hueco…]` si hay una parte y `MultiPolygon` si hay varias. Queda recortado con
    el límite del IGN y conserva los huecos."""
    (raw,) = parse_wfs_planning_polygons(
        _wfs(
            _gml_polygon(_pos(_box(0, 0, 100, 100)), _pos(_box(10, 10, 20, 20))),
            _gml_polygon(_pos(_box(200, 0, 300, 100))),
        )
    )
    parts = tuple(PolygonPart(ext, holes) for ext, holes in raw["parts"])
    assert [len(p.holes) for p in parts] == [1, 0]
    clipped = ShapelyPolygonPartClipper().clip_parts(parts, _boundary(-10, -10, 250, 110), 25830)
    assert len(clipped) == 2
    assert [len(p.holes) for p in clipped] == [1, 0]
    assert max(x for x, _ in clipped[1].exterior) == X0 + 250  # recortado con el límite

    # Lo que escribe el derivado: una parte = `Polygon` [exterior, hueco…]; varias = `MultiPolygon`.
    _, layers = prepared
    layer = layers[0]
    first = dataclasses.replace(layer.polygons[0], parts=clipped[:1])
    both = dataclasses.replace(layer.polygons[0], parts=clipped)
    one = json.loads(layer_to_geojson_text(dataclasses.replace(layer, polygons=(first,))))[
        "features"
    ][0]["geometry"]
    assert one["type"] == "Polygon"
    assert len(one["coordinates"]) == 2  # exterior + un hueco
    assert one["coordinates"][1][0] == [X0 + 10, Y0 + 10]
    two = json.loads(layer_to_geojson_text(dataclasses.replace(layer, polygons=(both,))))[
        "features"
    ][0]["geometry"]
    assert two["type"] == "MultiPolygon"
    assert [len(part) for part in two["coordinates"]] == [2, 1]

    # Con los datos reales: hay polígonos con hueco y el GeoJSON los escribe.
    fixture = parse_wfs_planning_polygons(planning_fixture_for("28043").read_bytes())
    assert any(holes for r in fixture for _, holes in r["parts"])


def test_ca2_recorte_conserva_huecos_y_area(tmp_path: Path) -> None:
    """Caso no trivial: dado un `MultiSurface` sintético de dos partes, una con dos huecos, y
    otro polígono cuyo hueco cruza el límite municipal, entonces el recorte conserva los dos
    huecos de la primera, el hueco cortado por el límite queda como entrante del borde (sin
    área perdida ni sobrante) y `area_m2` es igual a los exteriores menos los huecos (un
    cuadrado de 100 × 100 m con un hueco de 10 × 10 m da 9 900 m²)."""
    clipper = ShapelyPolygonPartClipper()
    two_holes = PolygonPart(_box(0, 0, 100, 100), (_box(10, 10, 20, 20), _box(60, 60, 70, 70)))
    plain = PolygonPart(_box(200, 0, 300, 100))
    clipped = clipper.clip_parts((two_holes, plain), _boundary(-10, -10, 400, 110), 25830)
    first = next(p for p in clipped if len(p.exterior) == 5 and p.exterior[0][0] == X0)
    assert len(first.holes) == 2
    assert polygon_part_area(first) == pytest.approx(10_000 - 200)

    square_with_hole = PolygonPart(_box(0, 0, 100, 100), (_box(10, 10, 20, 20),))
    assert polygon_part_area(square_with_hole) == pytest.approx(9_900)

    # El hueco 80..120 cruza el límite en x = 100: queda un entrante en el borde.
    crossing = PolygonPart(_box(0, 0, 200, 100), (_box(80, 40, 120, 60),))
    (cut,) = clipper.clip_parts((crossing,), _boundary(0, 0, 100, 100), 25830)
    assert cut.holes == ()  # el hueco ya no es interior: forma parte del contorno
    assert polygon_part_area(cut) == pytest.approx(100 * 100 - 20 * 20)
    expected = shape({"type": "Polygon", "coordinates": [list(crossing.exterior)]}).intersection(
        shape({"type": "Polygon", "coordinates": [list(_box(0, 0, 100, 100))]})
    )
    assert polygon_part_area(cut) == pytest.approx(expected.area - 20 * 20)
    assert len(cut.exterior) > 5  # entrante: más vértices que el cuadrado


def test_ca3_punto_interior_de_urbano_y_parcelacion_cae_en_su_poligono(
    prepared: Prepared,
) -> None:
    """Dada la fixture real de Colmenar (28043, 23 polígonos), cuando se construye la capa sin
    red, entonces el punto interior (`point_on_surface`) de cada polígono `urbano` y
    `parcelacion_catalogada` cae dentro de exactamente un polígono del derivado: el suyo."""
    _, layers = prepared
    layer = next(item for item in layers if item.municipality.ine_code == "28043")
    assert len(layer.polygons) == 23
    features = json.loads(layer_to_geojson_text(layer))["features"]
    shapes = {f["id"]: shape(f["geometry"]) for f in features}
    checked = 0
    for feature in features:
        if feature["properties"]["categoria"] not in {"urbano", "parcelacion_catalogada"}:
            continue
        point = shapes[feature["id"]].representative_point()
        containing = [fid for fid, geom in shapes.items() if geom.contains(point)]
        assert containing == [feature["id"]]
        checked += 1
    assert checked > 0


def test_ca4_formato_y_reproducibilidad(
    prepared: Prepared, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La colección del derivado lleva `formato: "planeamiento@2"`. Regenerar desde la caché
    (`--sin-red`) da los mismos ids, categorías y propiedades que antes; solo cambian las
    geometrías, `area_m2` del resumen y la marca. Dos ejecuciones dan los mismos bytes."""
    cache_dir, layers = prepared
    out1, out2 = tmp_path / "a", tmp_path / "b"
    assert _run(monkeypatch, cache_dir, out1) == 0
    assert _run(monkeypatch, cache_dir, out2) == 0
    first = (out1 / "28043.geojson").read_bytes()
    assert first == (out2 / "28043.geojson").read_bytes()
    data = json.loads(first)
    assert data["properties"]["formato"] == PLANNING_LAYER_FORMAT == "planeamiento@2"
    layer = next(item for item in layers if item.municipality.ine_code == "28043")
    assert [f["id"] for f in data["features"]] == [p.source.record_id for p in layer.polygons]
    assert [f["properties"]["categoria"] for f in data["features"]] == [
        p.source.category.value for p in layer.polygons
    ]


def test_ca5_lista_blanca_exportada_sin_titularidad(prepared: Prepared) -> None:
    """La lista blanca de propiedades por feature no cambia. El escritor la exporta como
    constante (`FEATURE_PROPERTIES`) para que el lector de #401 compruebe que casa, y un test
    comprueba que no hay titularidad."""
    assert set(FEATURE_PROPERTIES) == {
        "categoria",
        "clasificacion_general",
        "clasificacion_detalle",
        "instrumento",
        "fecha_aprobacion",
        "fecha_bocm",
        "procedencia",
    }
    assert planning_writer.FEATURE_PROPERTIES is FEATURE_PROPERTIES
    _, layers = prepared
    for layer in layers:
        for feature in json.loads(layer_to_geojson_text(layer))["features"]:
            assert set(feature["properties"]) == set(FEATURE_PROPERTIES)
    forbidden = ("titular", "propiet", "owner", "nif", "dni")
    assert not any(any(word in name for word in forbidden) for name in FEATURE_PROPERTIES)


def test_ca6_resumen_con_huecos(
    prepared: Prepared,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El resumen por municipio añade `con huecos: N` (polígonos con al menos un hueco tras
    recortar). Un municipio sin polígonos sigue siendo «sin planeamiento», sin fallo, y todo o
    nada como en #398."""
    cache_dir, layers = prepared
    layer = next(item for item in layers if item.municipality.ine_code == "28043")
    expected = sum(1 for p in layer.polygons if any(part.holes for part in p.parts))
    assert expected > 0
    assert _run(monkeypatch, cache_dir, tmp_path / "salida") == 0
    assert f"con huecos: {expected}" in capsys.readouterr().out
