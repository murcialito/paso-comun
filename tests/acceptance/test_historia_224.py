"""Historia #224: `publicar-capas --capa montes_utilidad_publica` publica la capa de montes de
utilidad pública en `site/datos/` (ADR 0067).

Oráculo (Bloque 0, 2026-11-29): las 7 fixtures reales de #220 pasan por el productor real
(`montes-utilidad-publica-municipios --sin-red`) y por `publicar-capas`. Coincide con la tabla
de #220 en `REGISTRY.md`: publican 28013 (`208`, 1 parte), 28019 (`182`), 28052 (`184`, 3
partes) y 28157 (`182` de 2 partes y `184` de 26). Lo que el diseño no podía saber: la astilla de
Belmonte de Tajo (28019, monte `182`, 6 partes) **deja de ser válida al redondear** a 6 decimales
(autointersección de una de sus partes) y se repara en 7 partes válidas: es el único id de
`poligonos_reparados` con las fixtures. CA6 usa además una astilla sintética.

CA7: los indicios se publican con el sink real de `publicar-discrepancias`
(`GeoJsonPublishedDiscrepancySink`, que es quien reconstruye el índice) sobre una publicación
SINTÉTICA, sin montar todo el pipeline de #94/#316.
"""

import contextlib
import io
import json
import shutil
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Final

import pytest
from shapely.geometry import Polygon, shape

from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.cli import main as cli
from parcel_intel.domain.discrepancy import Discrepancy, Measurement, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    build_discrepancy_layer,
)
from tests.convergence_support import indicio_images, indicio_tables, no_axis_stretches
from tests.fixtures.published_layers import write_real_derived_layers
from tests.municipal_forest_fixtures import prepare_forest_cache

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
SITE_INDEX_HTML = SITE / "index.html"
LAYER: Final = "montes_utilidad_publica"
D1 = date(2026, 11, 27)
ATTRIBUTION = "CC BY 4.0 Comunidad de Madrid"
NOTICE_TEXT = "cartografía informativa del catálogo de montes de utilidad pública"
HINT = "regenera la capa con montes-utilidad-publica-municipios --sin-red"
SENTINEL = "valor-secreto-rechazado"

EXPECTED_IDS = {"28013": ["208"], "28019": ["182"], "28052": ["184"], "28157": ["182", "184"]}
EMPTY = ("28043", "28170", "28180")
FEATURE_PROPERTIES = {"codigo_monte", "nombre", "fecha_dato", "procedencia"}
FORBIDDEN = (
    "propietario",
    "ds_propietario",
    "ds_nom_propietario",
    "nom_propietario",
    "titular",
    "propietario ficticio",
    "titular ficticio",
)

# Un punto de Colmenar de Oreja (EPSG:25830) para las piezas sintéticas.
X0, Y0 = 455_000.0, 4_436_000.0


def _load_construir_sitio() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "construir_sitio", ROOT / "scripts" / "construir_sitio.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


construir_sitio = _load_construir_sitio()


def _run(argv: list[str]) -> int:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    finally:
        sys.argv = old
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def _publish(entrada: Path, salida: Path, *args: str) -> int:
    return _run(["publicar-capas", "--entrada", str(entrada), "--salida", str(salida), *args])


def _publish_forests(entrada: Path, salida: Path, *codes: str) -> int:
    scope = [arg for code in codes for arg in ("--municipio", code)] or ["--ambito"]
    return _publish(entrada, salida, "--capa", LAYER, *scope)


def _load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _parts(geometry: dict[str, Any]) -> int:
    return 1 if geometry["type"] == "Polygon" else len(geometry["coordinates"])


def _positions(value: Any) -> list[tuple[float, float]]:
    if value and isinstance(value[0], int | float):
        return [(float(value[0]), float(value[1]))]
    return [position for item in value for position in _positions(item)]


def _check_published_geometry(geometry: dict[str, Any]) -> None:
    assert geometry["type"] in ("Polygon", "MultiPolygon")
    polygons = (
        [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    )
    for polygon in polygons:
        assert len(polygon) == 1, "sin huecos"
        ring = polygon[0]
        assert len(ring) >= 4 and ring[0] == ring[-1]
    for lon, lat in _positions(geometry["coordinates"]):
        assert -3.8 < lon < -3.0 and 39.8 < lat < 40.4  # [lon, lat], no [lat, lon]
        assert round(lon, 6) == lon and round(lat, 6) == lat
    assert shape(geometry).is_valid


def _check_no_ownership(text: str) -> None:
    lowered = text.lower()
    for word in FORBIDDEN:
        assert word not in lowered, word


def _all_text(directory: Path) -> str:
    return "".join(
        path.read_text(encoding="utf-8") for path in sorted(directory.rglob("*")) if path.is_file()
    )


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Capas derivadas reales: trazados (#84) y montes del productor real de #220."""
    base = tmp_path_factory.mktemp("derivadas")
    write_real_derived_layers(base / "derived", base / "raw_trazados")
    prepare_forest_cache(base / "raw_montes", D1)
    assert (
        _run(
            [
                "montes-utilidad-publica-municipios",
                "--sin-red",
                "--cache",
                str(base / "raw_montes"),
                "--salida",
                str(base / "derived" / LAYER),
            ]
        )
        == 0
    )
    return base / "derived"


@pytest.fixture(scope="module")
def published(derived: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    """`publicar-capas --capa montes_utilidad_publica --ambito` y su salida estándar."""
    salida = tmp_path_factory.mktemp("salida") / "datos"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert _publish_forests(derived, salida) == 0
    return salida, out.getvalue()


def _copy_derived(derived: Path, tmp_path: Path) -> Path:
    target = tmp_path / "derived"
    shutil.copytree(derived / LAYER, target / LAYER)
    return target


def _edit(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = _load(path)
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def test_ca1_publica_los_cuatro_municipios_con_poligonos_validos(
    published: tuple[Path, str],
) -> None:
    """Dados los ficheros derivados que escribe el productor real de #220
    (`montes-utilidad-publica-municipios --sin-red` sobre la caché rellenada con las fixtures de
    `tests/fixtures/public_utility_forests/`, helper `tests/municipal_forest_fixtures.py`), cuando
    se ejecuta `publicar-capas --capa montes_utilidad_publica --ambito`, entonces sale con 0 y
    escribe exactamente `site/datos/montes_utilidad_publica/{28013,28019,28052,28157}.geojson`,
    cada uno con su `.procedencia.json`; en EPSG:4326 (`[lon, lat]`, 6 decimales, sin miembro
    `crs`); con los ids de feature `28013: ["208"]`, `28019: ["182"]`, `28052: ["184"]`,
    `28157: ["182", "184"]`; con geometrías `Polygon`/`MultiPolygon` sin huecos y **válidas**
    según `shapely` (`is_valid`) tal como quedan publicadas; y el `28157` con el monte `184` como
    `MultiPolygon` de varias partes (caso multiparte real, lección 0001)."""
    salida, _ = published
    files = sorted(path.name for path in (salida / LAYER).iterdir())
    assert files == sorted(
        name
        for code in EXPECTED_IDS
        for name in (f"{code}.geojson", f"{code}.geojson.procedencia.json")
    )
    for code, ids in EXPECTED_IDS.items():
        document = _load(salida / LAYER / f"{code}.geojson")
        assert document["type"] == "FeatureCollection"
        assert "crs" not in document
        assert [feature["id"] for feature in document["features"]] == ids
        for feature in document["features"]:
            _check_published_geometry(feature["geometry"])

    valdelaguna = _load(salida / LAYER / "28157.geojson")
    by_id = {feature["id"]: feature for feature in valdelaguna["features"]}
    assert by_id["184"]["geometry"]["type"] == "MultiPolygon"
    assert _parts(by_id["184"]["geometry"]) == 26
    assert _parts(by_id["182"]["geometry"]) == 2


def test_ca2_indice_atribucion_aviso_y_municipios_vacios(published: tuple[Path, str]) -> None:
    """Dado el mismo caso, cuando termina, entonces `site/datos/indice.json` incluye
    `"montes_utilidad_publica": "montes_utilidad_publica/<ine>.geojson"` solo en 28013, 28019,
    28052 y 28157; cada fichero y su procedencia llevan la atribución `CC BY 4.0 Comunidad de
    Madrid` y el aviso `cartografía informativa del catálogo de montes de utilidad pública`; y la
    salida dice `capa vacía, no se publica: montes_utilidad_publica <ine>` para 28043, 28170 y
    28180, que no son fallo."""
    salida, out = published
    index = _load(salida / "indice.json")
    with_layer = {
        entry["ine"]: entry["capas"][LAYER]
        for entry in index["municipios"]
        if LAYER in entry["capas"]
    }
    assert with_layer == {code: f"{LAYER}/{code}.geojson" for code in EXPECTED_IDS}
    for code in EXPECTED_IDS:
        properties = _load(salida / LAYER / f"{code}.geojson")["properties"]
        assert properties["atribucion"] == ATTRIBUTION
        assert properties["aviso"] == NOTICE_TEXT
        assert properties["capa"] == LAYER
        sidecar = _load(salida / LAYER / f"{code}.geojson.procedencia.json")
        assert sidecar["atribucion"] == ATTRIBUTION
        assert sidecar["aviso"] == NOTICE_TEXT
        assert sidecar["licencia"] == ATTRIBUTION
        assert sidecar["redistribucion"] == "publicable"
        sidecar_path = salida / LAYER / f"{code}.geojson.procedencia.json"
        assert construir_sitio._check_provenance(sidecar_path) == []
    for code in EMPTY:
        assert f"capa vacía, no se publica: {LAYER} {code}" in out
        assert not (salida / LAYER / f"{code}.geojson").exists()
    # El oráculo del Bloque 0: la astilla de Belmonte se repara al redondear.
    assert _load(salida / LAYER / "28019.geojson.procedencia.json")["transformacion"][
        "poligonos_reparados"
    ] == ["182"]
    assert "reparados tras redondear: 182" in out


def test_ca3_lista_blanca_y_sin_titularidad(
    published: tuple[Path, str],
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Dados los ficheros publicados, cuando un test recorre todas las features, entonces sus
    propiedades son exactamente `{"codigo_monte", "nombre", "fecha_dato", "procedencia"}`
    (`codigo_monte` es el `CD_UP`; el municipio va en las propiedades de la colección,
    `municipio` y `nombre_municipio`); no hay `area_m2` (el área sobrestima el monte,
    `REGISTRY.md` #220); y ni las claves ni los valores del GeoJSON, la procedencia y el índice
    contienen `propietario`, `DS_PROPIETARIO`, `DS_NOM_PROPIETARIO`, `nom_propietario`,
    `titular`, `PROPIETARIO FICTICIO` ni `TITULAR FICTICIO` (comparación sin distinguir
    mayúsculas). Y dado un fichero derivado sintético al que se añade la propiedad
    `DS_PROPIETARIO` con el valor centinela `valor-secreto-rechazado` (en una feature o en la
    colección), cuando se publica, entonces sale con 1, no escribe nada y el centinela no aparece
    en stdout ni en stderr (lección de #168)."""
    salida, _ = published
    for code in EXPECTED_IDS:
        document = _load(salida / LAYER / f"{code}.geojson")
        assert document["properties"]["municipio"] == code
        assert document["properties"]["nombre_municipio"]
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            assert feature["properties"]["codigo_monte"] == feature["id"]
    _check_no_ownership(_all_text(salida))

    for where in ("feature", "coleccion"):
        entrada = _copy_derived(derived, tmp_path / where)
        target = tmp_path / where / "salida"

        def poison(document: dict[str, Any], where: str = where) -> None:
            holder = (
                document["features"][0]["properties"]
                if where == "feature"
                else document["properties"]
            )
            holder["DS_PROPIETARIO"] = SENTINEL

        _edit(entrada / LAYER / "28157.geojson", poison)
        capsys.readouterr()
        assert _publish_forests(entrada, target) == 1
        captured = capsys.readouterr()
        assert SENTINEL not in captured.out and SENTINEL not in captured.err
        assert _snapshot(target) == {}


def _no_holes(document: dict[str, Any]) -> None:
    ring = document["features"][0]["geometry"]["coordinates"][0][0]
    hole = [[x + 0.0, y + 0.0] for x, y in ring[:1]] * 4
    document["features"][0]["geometry"]["coordinates"][0].append(hole)


def _line(document: dict[str, Any]) -> None:
    document["features"][0]["geometry"] = {
        "type": "LineString",
        "coordinates": [[X0, Y0], [X0 + 10, Y0 + 10]],
    }


def _set(path: tuple[str, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        holder: Any = document
        for key in path[:-1]:
            holder = holder[int(key)] if key.isdecimal() else holder[key]
        holder[path[-1]] = value

    return change


def _drop(path: tuple[str, ...]) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        holder: Any = document
        for key in path[:-1]:
            holder = holder[int(key)] if key.isdecimal() else holder[key]
        del holder[path[-1]]

    return change


CORRUPT: dict[str, Callable[[dict[str, Any]], None] | None] = {
    "json_ilegible": None,
    "otro_crs": _set(("crs", "properties", "name"), "urn:ogc:def:crs:EPSG::4326"),
    "otra_fuente": _set(("properties", "fuente"), "via_pecuaria_oficial"),
    "otro_municipio": _set(("properties", "municipio"), "28013"),
    "linea": _line,
    "con_huecos": _no_holes,
    "id_que_no_casa": _set(("features", "0", "id"), "999"),
}

NOT_REDISTRIBUTABLE: dict[str, Callable[[dict[str, Any]], None]] = {
    "coleccion_sin_marca": _drop(("properties", "procedencia", "redistribucion")),
    "feature_solo_uso_interno": _set(
        ("features", "0", "properties", "procedencia", "redistribucion"), "solo_uso_interno"
    ),
}


@pytest.mark.parametrize(
    "case", ["falta", *CORRUPT, *NOT_REDISTRIBUTABLE], ids=["falta", *CORRUPT, *NOT_REDISTRIBUTABLE]
)
def test_ca4_capa_ausente_corrupta_o_no_redistribuible_falla_sin_escribir(
    case: str, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio pedido cuya capa derivada de montes (a) falta, (b) es corrupta (JSON
    ilegible, otro CRS, otra `fuente`, otro `municipio`, una geometría de línea, un polígono con
    huecos, un id que no casa con su `codigo_monte`) o (c) tiene procedencia no redistribuible
    (sin `redistribucion` o `solo_uso_interno`), cuando se ejecuta `publicar-capas --capa
    montes_utilidad_publica`, entonces sale con 1, lo informa por stderr con la pista `regenera
    la capa con montes-utilidad-publica-municipios --sin-red` y no escribe nada en la salida
    (todo o nada; también si los otros municipios pedidos están bien)."""
    entrada = _copy_derived(derived, tmp_path)
    path = entrada / LAYER / "28157.geojson"
    if case == "falta":
        path.unlink()
    elif case == "json_ilegible":
        path.write_text("{no es json", encoding="utf-8")
    else:
        change = CORRUPT.get(case) or NOT_REDISTRIBUTABLE[case]
        assert change is not None
        _edit(path, change)
    salida = tmp_path / "salida"

    capsys.readouterr()
    assert _publish_forests(entrada, salida, "28013", "28157", "28052") == 1
    err = capsys.readouterr().err
    assert HINT in err
    assert "28157" in err
    assert _snapshot(salida) == {}


def test_ca5_simplifica_valdelaguna_con_la_tolerancia_del_adr_0036(
    derived: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Dado un umbral de peso pequeño (parámetro `size_threshold_bytes` de
    `build_publish_use_case`), cuando se publica Valdelaguna, entonces el fichero se simplifica
    con la tolerancia del ADR 0036 (2,0 m, en EPSG:25830, antes de reproyectar), sigue con
    geometrías válidas y el mismo número de partes por feature, la salida imprime `simplificada
    con tolerancia 2.0 m (antes N bytes)` y la procedencia lo registra en
    `transformacion.simplificacion` (`tolerancia_m`, `bytes_antes`, `bytes_despues`), como en vías
    pecuarias. Si tras simplificar sigue por encima del umbral, se publica con `AVISO: sigue por
    encima del umbral` (comportamiento del ADR 0036, sin cambios)."""
    full = tmp_path / "completo"
    assert _publish_forests(derived, full, "28157") == 0
    original = _load(full / LAYER / "28157.geojson")
    original_bytes = (full / LAYER / "28157.geojson").stat().st_size

    # Por la API: el parámetro del composition root.
    api = tmp_path / "api"
    result = cli.build_publish_use_case(derived, api, size_threshold_bytes=100_000).execute(
        ["28157"], [LAYER]
    )
    (file,) = result.published
    assert file.simplification is not None and file.simplification.tolerance_m == 2.0
    assert file.simplification.bytes_before == original_bytes
    assert file.size_bytes < original_bytes and not file.over_threshold

    # Por la CLI: el mismo umbral que lee `publicar-capas`.
    monkeypatch.setattr(cli, "PUBLISH_SIZE_THRESHOLD_BYTES", 1_000)
    small = tmp_path / "pequeño"
    capsys.readouterr()
    assert _publish_forests(derived, small, "28157") == 0
    out = capsys.readouterr().out
    simplified = _load(small / LAYER / "28157.geojson")
    sidecar = _load(small / LAYER / "28157.geojson.procedencia.json")
    simplification = sidecar["transformacion"]["simplificacion"]
    assert simplification == {
        "tolerancia_m": 2.0,
        "bytes_antes": original_bytes,
        "bytes_despues": (small / LAYER / "28157.geojson").stat().st_size,
    }
    assert f"simplificada con tolerancia 2.0 m (antes {original_bytes} bytes)" in out
    assert "AVISO: sigue por encima del umbral" in out
    assert simplification["bytes_despues"] < original_bytes
    before = {feature["id"]: _parts(feature["geometry"]) for feature in original["features"]}
    after = {feature["id"]: _parts(feature["geometry"]) for feature in simplified["features"]}
    assert after == before == {"182": 2, "184": 26}
    for feature in simplified["features"]:
        _check_published_geometry(feature["geometry"])


def _synthetic_layer(path: Path, rings: list[list[list[float]]], identifier: str = "900") -> None:
    """Capa derivada SINTÉTICA con el formato de #220 y una pieza de `rings` (EPSG:25830)."""
    provenance = {
        "fuente": "idem",
        "url": "https://example.invalid/sintetica/montes",
        "fecha_descarga": "2026-11-27",
        "licencia": ATTRIBUTION,
        "redistribucion": "publicable",
    }
    geometry = (
        {"type": "Polygon", "coordinates": [rings[0]]}
        if len(rings) == 1
        else {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}
    )
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "properties": {
            "fuente": "monte_utilidad_publica",
            "municipio": "28043",
            "nombre_municipio": "Colmenar de Oreja",
            "procedencia": provenance,
            "procedencia_limite": {
                **provenance,
                "fuente": "ign",
                "redistribucion": "solo_uso_interno",
            },
            "aviso": NOTICE_TEXT,
        },
        "features": [
            {
                "type": "Feature",
                "id": identifier,
                "geometry": geometry,
                "properties": {
                    "codigo_monte": identifier,
                    "nombre": "Monte SINTÉTICO",
                    "area_m2": 1.0,
                    "fecha_dato": None,
                    "procedencia": provenance,
                },
            }
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


# Astilla SINTÉTICA: un rectángulo de 100 × 10 m con una muesca de 99 m de largo y 1-2 cm de
# ancho junto al borde inferior. Válida en EPSG:25830; al redondear a 6 decimales la muesca
# cruza el borde (encontrada por búsqueda en el Bloque 0).
SLIVER = [
    [X0, Y0],
    [X0 + 100, Y0],
    [X0 + 100, Y0 + 10],
    [X0, Y0 + 10],
    [X0, Y0 + 0.02],
    [X0 + 99, Y0 + 0.01],
    [X0, Y0],
]
# Triángulo SINTÉTICO de 1 cm: al redondear colapsa y la reparación no deja superficie.
SPECK = [[X0, Y0], [X0 + 0.01, Y0], [X0 + 0.01, Y0 + 0.01], [X0, Y0]]


def test_ca6_repara_lo_que_el_redondeo_invalida_o_falla_con_capa_municipio_e_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un polígono sintético que al reproyectar y redondear a 6 decimales deja de ser
    válido (p. ej. una astilla con un extremo de menos de 0,05 m de ancho que se cruza), cuando
    se publica, entonces se repara de forma determinista (ver Diseño, §Validez) y su id queda en
    `transformacion.poligonos_reparados` de la procedencia y en la salida (`reparados tras
    redondear: <ids>`); y dado uno que tras reparar queda vacío o sigue sin ser válido, cuando se
    publica, entonces sale con 1 con un mensaje que nombra la capa, el municipio y el id de la
    feature, y no escribe nada."""
    sliver = [(x, y) for x, y in SLIVER]
    assert Polygon(sliver).is_valid
    assert not Polygon(to_lonlat(tuple(sliver))).is_valid  # el redondeo lo invalida

    entrada = tmp_path / "derived"
    _synthetic_layer(entrada / LAYER / "28043.geojson", [SLIVER])
    outputs = []
    for run in ("a", "b"):
        capsys.readouterr()
        assert _publish_forests(entrada, tmp_path / run, "28043") == 0
        out = capsys.readouterr().out
        assert "reparados tras redondear: 900" in out
        sidecar = _load(tmp_path / run / LAYER / "28043.geojson.procedencia.json")
        assert sidecar["transformacion"]["poligonos_reparados"] == ["900"]
        document = _load(tmp_path / run / LAYER / "28043.geojson")
        _check_published_geometry(document["features"][0]["geometry"])
        outputs.append(_snapshot(tmp_path / run))
    assert outputs[0] == outputs[1]  # determinista

    _synthetic_layer(entrada / LAYER / "28043.geojson", [SPECK], identifier="901")
    salida = tmp_path / "degenerado"
    capsys.readouterr()
    assert _publish_forests(entrada, salida, "28043") == 1
    err = capsys.readouterr().err
    assert f"{LAYER}/28043 feature '901'" in err
    assert _snapshot(salida) == {}


def _discrepancy_publication() -> DiscrepancyLayerPublication:
    """Publicación de indicios SINTÉTICA de Colmenar de Oreja (como la de los tests del sink)."""
    prov = Provenance(
        "SINTÉTICO vías", "https://example.invalid/v", D1, "SINT", Redistribution.PUBLIC
    )
    other = Provenance(
        "SINTÉTICO ign", "https://example.invalid/i", D1, "SINT", Redistribution.PUBLIC
    )
    discrepancy = Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=Geometry(
            rings=(((455000.0, 4436000.0), (455100.0, 4436000.0), (455100.0, 4436010.0)),),
            srid=25830,
        ),
        subject=TrailRef("VP-2", SourceRef("via_pecuaria_oficial", prov, date(2014, 1, 1))),
        counterpart_source=SourceRef("ign_red_transporte", other, date(2025, 3, 15)),
        counterpart_trails=(),
        confidence=0.7,
        evidence=(Measurement("radio_busqueda_m", 33.541, "m"),),
        criterion=CRITERION,
    )
    report = MunicipalDiscrepancyReport(
        "28043",
        "discrepancia_trazados@5",
        (),
        (DiscrepancyRecord("00000000000000a1", discrepancy, (), False),),
        True,
        "Colmenar de Oreja",
    )
    images, notes = indicio_images(report)
    publication = build_discrepancy_layer(
        report,
        indicio_tables(report),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(report),
    ).publication
    assert publication is not None
    return publication


def _layers_in_index(salida: Path) -> dict[str, set[str]]:
    return {
        entry["ine"]: set(entry["capas"]) for entry in _load(salida / "indice.json")["municipios"]
    }


def test_ca7_sin_capa_no_cambia_y_las_capas_no_se_pisan(derived: Path, tmp_path: Path) -> None:
    """Dado `publicar-capas` sin `--capa`, cuando se ejecuta, entonces el comportamiento no
    cambia: publica solo `vias_pecuarias` y `camino_actual` y no crea
    `site/datos/montes_utilidad_publica/`. Y dados ficheros ya publicados de `vias_pecuarias`,
    `camino_actual` y `discrepancias` en la salida, cuando después se publica `--capa
    montes_utilidad_publica`, entonces esos ficheros y sus procedencias quedan byte a byte iguales
    y siguen en el índice; y al revés, volver a publicar las capas de trazados o los indicios
    (`publicar-discrepancias`) no quita `montes_utilidad_publica` del índice."""
    salida = tmp_path / "datos"
    assert _publish(derived, salida, "--ambito") == 0
    assert sorted(path.name for path in salida.iterdir() if path.is_dir()) == [
        "camino_actual",
        "vias_pecuarias",
    ]
    assert not (salida / LAYER).exists()
    sink = GeoJsonPublishedDiscrepancySink(salida, cli.REPOSITORY_URL)
    sink.publish([_discrepancy_publication()])
    before = _snapshot(salida)
    before_layers = _layers_in_index(salida)
    assert "discrepancias" in before_layers["28043"]

    assert _publish_forests(derived, salida) == 0
    after = _snapshot(salida)
    for name, content in before.items():
        if not name.startswith("indice.json"):
            assert after[name] == content, name
    after_layers = _layers_in_index(salida)
    for code, layers in before_layers.items():
        assert layers <= after_layers[code]
    with_forests = {code for code, layers in after_layers.items() if LAYER in layers}
    assert with_forests == set(EXPECTED_IDS)

    assert _publish(derived, salida, "--ambito") == 0
    assert {c for c, layers in _layers_in_index(salida).items() if LAYER in layers} == with_forests
    sink.publish([_discrepancy_publication()])
    final = _layers_in_index(salida)
    assert {c for c, layers in final.items() if LAYER in layers} == with_forests
    assert final == after_layers
    forests_now = {k: v for k, v in _snapshot(salida).items() if k.startswith(LAYER)}
    assert forests_now == {k: v for k, v in after.items() if k.startswith(LAYER)}


def test_ca8_datos_reales_publicados_en_el_repo(tmp_path: Path) -> None:
    """[datos reales] Dado el ámbito real, cuando el desarrollador ejecuta
    `montes-utilidad-publica-municipios` (con red) y `publicar-capas --capa
    montes_utilidad_publica --ambito`, entonces la PR incluye `site/datos/montes_utilidad_publica/`
    con los 4 municipios de CA1 y el índice regenerado, y un test sobre el `site/datos` del repo
    comprueba CA3 (lista blanca y sin titularidad), la validez de CA1 y que
    `scripts/construir_sitio.py` acepta el sitio. Si IDEM o el IGN no responden desde el runner,
    se anota en la PR y no se commitean datos inventados ni salidos de las fixtures."""
    datos = SITE / "datos"
    directory = datos / LAYER
    assert directory.is_dir()
    codes = sorted(path.name.removesuffix(".geojson") for path in directory.glob("*.geojson"))
    assert codes == sorted(EXPECTED_IDS)
    index = _load(datos / "indice.json")
    indexed = {e["ine"] for e in index["municipios"] if LAYER in e["capas"]}
    assert indexed == set(EXPECTED_IDS)
    for code in codes:
        path = directory / f"{code}.geojson"
        document = _load(path)
        assert "crs" not in document
        assert document["properties"]["atribucion"] == ATTRIBUTION
        assert document["properties"]["aviso"] == NOTICE_TEXT
        assert document["features"]
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            _check_published_geometry(feature["geometry"])
        # Datos reales, no de las fixtures: la procedencia es la de la descarga real.
        assert document["properties"]["procedencia"]["fuente"] == "idem"
        assert construir_sitio._check_provenance(Path(f"{path}.procedencia.json")) == []
        _check_no_ownership(path.read_text(encoding="utf-8"))
        _check_no_ownership(Path(f"{path}.procedencia.json").read_text(encoding="utf-8"))
    _check_no_ownership((datos / "indice.json").read_text(encoding="utf-8"))
    _check_no_ownership((datos / "indice.json.procedencia.json").read_text(encoding="utf-8"))

    assert construir_sitio.main(str(SITE), str(tmp_path / "_site")) == 0
    assert (tmp_path / "_site" / "datos" / LAYER).is_dir()
