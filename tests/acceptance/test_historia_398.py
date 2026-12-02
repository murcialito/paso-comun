"""Historia #398: capa derivada de planeamiento (clasificación del suelo) por municipio (IDEM)."""

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.idem.planning_adapter import PlanningPolygonAdapter
from parcel_intel.adapters.road_layer_files.planning_writer import layer_to_geojson_text
from parcel_intel.cli import main as cli
from parcel_intel.cli.main import build_municipal_planning_layers
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipal_planning import MunicipalPlanningLayer
from tests.municipal_layer_fixtures import FakeIgnHttp
from tests.municipal_planning_fixtures import (
    FakePlanningIdemHttp,
    prepare_planning_cache,
)

pytestmark = pytest.mark.acceptance

D1 = date(2026, 12, 2)
LICENSE = "CC BY 4.0 Comunidad de Madrid"
ALLOWED_PROPERTIES = {
    "categoria",
    "clasificacion_general",
    "clasificacion_detalle",
    "instrumento",
    "fecha_aprobacion",
    "fecha_bocm",
    "procedencia",
}

Prepared = tuple[Path, tuple[MunicipalPlanningLayer, ...]]


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Prepared:
    cache_dir = tmp_path_factory.mktemp("raw")
    return cache_dir, prepare_planning_cache(cache_dir, D1)


def _run(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["parcel-intel", "planeamiento-municipios", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def _read(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_ca1_escribe_la_capa_con_lista_blanca(
    prepared: Prepared, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un municipio del ámbito, cuando se ejecuta `planeamiento-municipios`, entonces
    escribe `data/derived/planeamiento/<ine>.geojson` (EPSG:25830, recorte con el límite del
    IGN) con lista blanca de campos: clasificación general, detalle, instrumento, fechas de
    aprobación y BOCM."""
    cache_dir, _ = prepared
    out = tmp_path / "planeamiento"
    code = _run(
        monkeypatch,
        "--municipio",
        "28043",
        "--sin-red",
        "--cache",
        str(cache_dir),
        "--salida",
        str(out),
    )
    assert code == 0
    data = _read(out / "28043.geojson")
    assert data["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::25830"
    assert data["properties"]["municipio"] == "28043"
    features = data["features"]
    assert features
    for feature in features:
        assert set(feature["properties"]) == ALLOWED_PROPERTIES
        assert feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    sample = features[0]["properties"]
    assert sample["instrumento"] == "NORMAS SUBSIDIARIAS"
    assert sample["fecha_aprobacion"] == "1985-01-30"
    assert sample["fecha_bocm"] == "1985-02-21"
    assert "NM_AREA" not in json.dumps(data) and "DS_NOTAS" not in json.dumps(data)


def test_ca2_parcelacion_catalogada_y_resto_por_clasificacion(prepared: Prepared) -> None:
    """Dado un polígono con detalle «No urbanizable incluido en Catálogo de parcelaciones
    ilegales», entonces queda marcado con una categoría cerrada `parcelacion_catalogada`; el
    resto con su clasificación (urbano, urbanizable, no urbanizable)."""
    _, layers = prepared
    by_ine = {layer.municipality.ine_code: layer for layer in layers}
    colmenar = [
        json.loads(layer_to_geojson_text(by_ine["28043"]))["features"][i]["properties"]
        for i in range(len(by_ine["28043"].polygons))
    ]
    catalogadas = [p for p in colmenar if p["categoria"] == "parcelacion_catalogada"]
    assert len(catalogadas) == 3
    assert all("parcelaciones ilegales" in p["clasificacion_detalle"] for p in catalogadas)
    categories = {
        feature["properties"]["categoria"]
        for layer in layers
        for feature in json.loads(layer_to_geojson_text(layer))["features"]
    }
    assert categories <= {"urbano", "urbanizable", "no_urbanizable", "parcelacion_catalogada"}
    assert {"urbano", "no_urbanizable"} <= categories


def test_ca3_procedencia_y_cache_cruda(
    prepared: Prepared, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dada la capa, entonces lleva procedencia (fuente, URL, fecha de descarga, licencia leída
    en #388) y una entrada en la caché cruda inmutable."""
    cache_dir, _ = prepared
    out = tmp_path / "planeamiento"
    assert _run(
        monkeypatch, "--municipio", "28052", "--sin-red", "--cache", str(cache_dir),
        "--salida", str(out),
    ) == 0  # fmt: skip
    data = _read(out / "28052.geojson")
    provenance = data["properties"]["procedencia"]
    assert provenance["fuente"] == "idem"
    assert provenance["url"].startswith("https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?")
    assert "VPLA_V_CLASIFICACION" in provenance["url"]
    assert provenance["fecha_descarga"] == "2026-12-02"
    assert provenance["licencia"] == LICENSE
    assert data["features"][0]["properties"]["procedencia"] == provenance
    sidecars = [p for p in cache_dir.rglob("*.json") if "VPLA_V_CLASIFICACION" in p.read_text()]
    assert len(sidecars) == 3  # una entrada por municipio, con su sidecar de procedencia


def test_ca4_sin_red_con_cache_incompleta_falla_y_sin_planeamiento_no(
    prepared: Prepared,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Dado `--sin-red` con la caché incompleta, entonces falla todo o nada con salida 1; dado un
    municipio sin polígonos, entonces sale «sin planeamiento» sin fallo, como en #220."""
    cache_dir, _ = prepared
    out = tmp_path / "salida"
    # 28170 (Villaconejos) no está en la caché: no se escribe nada, ni siquiera lo que sí estaba.
    code = _run(
        monkeypatch, "--municipio", "28043", "--municipio", "28170", "--sin-red",
        "--cache", str(cache_dir), "--salida", str(out),
    )  # fmt: skip
    assert code == 1
    assert not out.exists()

    empty_cache = tmp_path / "raw_vacio"
    layers = build_municipal_planning_layers(
        empty_cache,
        offline=False,
        ine_codes=("28052",),
        ign_http_get=FakeIgnHttp(),
        idem_http_get=FakePlanningIdemHttp(empty=("28052",)),
        today=lambda: D1,
        sleep=lambda _: None,
    )
    assert layers[0].polygons == ()
    capsys.readouterr()
    out_empty = tmp_path / "salida_vacia"
    code = _run(
        monkeypatch, "--municipio", "28052", "--sin-red", "--cache", str(empty_cache),
        "--salida", str(out_empty),
    )  # fmt: skip
    assert code == 0
    assert "sin planeamiento" in capsys.readouterr().out
    assert _read(out_empty / "28052.geojson")["features"] == []


def test_ca5_licencia_no_redistribuible_queda_solo_uso_interno() -> None:
    """Dada la licencia no redistribuible, entonces la capa queda `solo_uso_interno`."""
    square = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0))
    assert Geometry(rings=(square,), srid=25830)  # sanidad del helper
    http = FakePlanningIdemHttp()

    def redistribution(license_text: str) -> str:
        adapter = PlanningPolygonAdapter(http_get=http, today=lambda: D1, license_text=license_text)
        polygons = adapter.get_municipality_planning_polygons("28043")
        return polygons[0].provenance.redistribution.value

    assert redistribution(LICENSE) == "publicable"
    assert redistribution("Todos los derechos reservados") == "solo_uso_interno"
