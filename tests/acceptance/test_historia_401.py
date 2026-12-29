"""Historia #401 (hija de #328): `publicar-capas --capa planeamiento` publica la capa de
contexto «Planeamiento» en `site/datos/` con el texto oficial literal de IDEM (ADR 0119).

Los derivados de CA1–CA9 se escriben con el propio escritor de #398/#494 sobre zonas
SINTÉTICAS (`tests/fixtures/planeamiento_publicacion`). CA10 lee los datos reales ya
publicados en `site/datos/planeamiento/` (regenerados con red el 2026-12-06).
"""

import contextlib
import io
import json
import shutil
import sys
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Final, get_args

import pytest
from shapely.geometry import Polygon, shape

from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.cli import main as cli
from parcel_intel.domain import kit_campo
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PLANNING_LICENSE, PLANNING_NOTICE, PlanningCategory
from parcel_intel.domain.planning_zone import OFFICIAL_TEXT_RULE, PUBLISHED_PLANNING_PROPERTIES
from parcel_intel.domain.published_layers import PUBLISHED_AREA_LAYERS
from tests.fixtures.planeamiento_publicacion import (
    CATALOGED_DETAIL,
    EMPTY,
    NAMES,
    ODD_DETAIL,
    WITH_ZONES,
    X0,
    Y0,
    rect,
    write_planning_layers,
    zone,
)
from tests.fixtures.published_layers import small_pair

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
SITE_DATOS = ROOT / "site" / "datos"
LAYER: Final = "planeamiento"
HINT = "regenera la capa con planeamiento-municipios --sin-red"
SENTINEL = "valor-secreto-rechazado"
FEATURE_PROPERTIES = {
    "categoria",
    "texto_oficial",
    "instrumento",
    "fecha_instrumento",
    "fecha_consulta",
}
COLLECTION_PROPERTIES = {
    "capa",
    "municipio",
    "nombre_municipio",
    "atribucion",
    "aviso",
    "procedencia",
}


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


def _publish(entrada: Path, salida: Path, *codes: str, capas: tuple[str, ...] = (LAYER,)) -> int:
    scope = [arg for code in codes for arg in ("--municipio", code)] or ["--ambito"]
    layers = [arg for capa in capas for arg in ("--capa", capa)]
    return _run(
        ["publicar-capas", "--entrada", str(entrada), "--salida", str(salida), *layers, *scope]
    )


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


def _positions(value: Any) -> list[tuple[float, float]]:
    if value and isinstance(value[0], int | float):
        return [(float(value[0]), float(value[1]))]
    return [position for item in value for position in _positions(item)]


def _polygons(geometry: dict[str, Any]) -> list[Any]:
    return [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]


def _check_published_geometry(geometry: dict[str, Any]) -> None:
    assert geometry["type"] in ("Polygon", "MultiPolygon")
    for polygon in _polygons(geometry):
        for ring in polygon:
            assert ring[0] == ring[-1] and len(ring) >= 4
    for lon, lat in _positions(geometry["coordinates"]):
        assert -4.0 < lon < -3.0 and 39.8 < lat < 40.4
        assert round(lon, 6) == lon and round(lat, 6) == lat
    assert shape(geometry).is_valid


def _holes(geometry: dict[str, Any]) -> list[int]:
    return [len(polygon) - 1 for polygon in _polygons(geometry)]


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("derivadas")
    write_planning_layers(base / LAYER)
    return base


@pytest.fixture(scope="module")
def published(derived: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    salida = tmp_path_factory.mktemp("salida") / "datos"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert _publish(derived, salida) == 0
    return salida, out.getvalue()


def _copy_derived(derived: Path, tmp_path: Path) -> Path:
    target = tmp_path / "derived"
    shutil.copytree(derived / LAYER, target / LAYER)
    return target


def _edit(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = _load(path)
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def _set(path: tuple[str, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        holder: Any = document
        for key in path[:-1]:
            holder = holder[int(key)] if key.isdecimal() else holder[key]
        holder[path[-1]] = value

    return change


def _delete(path: tuple[str, ...]) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        holder: Any = document
        for key in path[:-1]:
            holder = holder[int(key)] if key.isdecimal() else holder[key]
        del holder[path[-1]]

    return change


def _features(salida: Path, code: str) -> dict[str, dict[str, Any]]:
    document = _load(salida / LAYER / f"{code}.geojson")
    return {feature["id"]: feature for feature in document["features"]}


def test_ca1_publica_con_huecos_lista_blanca_procedencia_e_indice(
    published: tuple[Path, str],
) -> None:
    """CA1. Dada la capa de #398 (regenerada con huecos por #494, `formato: "planeamiento@2"`) y
    una licencia redistribuible, cuando se ejecuta `publicar-capas --capa planeamiento`, entonces
    escribe `site/datos/planeamiento/<ine>.geojson` (EPSG:4326, 6 decimales, polígonos válidos
    **con sus huecos**) con solo `categoria`, `texto_oficial`, `instrumento`, `fecha_instrumento`
    y `fecha_consulta` por feature (id = el `CDID` de IDEM); más su `.procedencia.json` y el
    índice."""
    salida, _ = published
    assert sorted(path.name for path in (salida / LAYER).iterdir()) == sorted(
        name
        for code in WITH_ZONES
        for name in (f"{code}.geojson", f"{code}.geojson.procedencia.json")
    )
    for code in WITH_ZONES:
        document = _load(salida / LAYER / f"{code}.geojson")
        assert "crs" not in document
        assert set(document["properties"]) == COLLECTION_PROPERTIES
        assert document["properties"]["capa"] == LAYER
        assert document["properties"]["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
        assert document["properties"]["aviso"] == PLANNING_NOTICE
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            _check_published_geometry(feature["geometry"])
        sidecar = _load(salida / LAYER / f"{code}.geojson.procedencia.json")
        for key in (
            "fuente",
            "url",
            "fecha_descarga",
            "licencia",
            "redistribucion",
            "atribucion",
            "aviso",
            "capa",
            "municipio",
            "procedencia_limite",
            "transformacion",
            "texto_oficial",
        ):
            assert key in sidecar, key
        assert sidecar["redistribucion"] == "publicable"
        assert sidecar["licencia"] == "CC BY 4.0 Comunidad de Madrid"
        assert sidecar["texto_oficial"] == OFFICIAL_TEXT_RULE
        assert sidecar["transformacion"]["poligonos_reparados"] == []
    colmenar = _features(salida, "28043")
    assert list(colmenar) == ["900001", "900002", "900003", "900004"]  # CDID de IDEM
    assert _holes(colmenar["900001"]["geometry"]) == [1]
    assert _holes(colmenar["900004"]["geometry"]) == [1, 0]
    assert colmenar["900004"]["geometry"]["type"] == "MultiPolygon"
    # El hueco del no urbanizable es el urbano: el mismo punto no tiene dos clasificaciones.
    hole = shape(colmenar["900001"]["geometry"])
    island = shape(colmenar["900002"]["geometry"])
    assert hole.intersection(island).area < 1e-12
    index = _load(salida / "indice.json")
    with_layer = {
        entry["ine"]: entry["capas"][LAYER]
        for entry in index["municipios"]
        if LAYER in entry["capas"]
    }
    assert with_layer == {code: f"{LAYER}/{code}.geojson" for code in WITH_ZONES}


@pytest.mark.parametrize(
    "case",
    ["solo_uso_interno", "otra_licencia_marcada_publicable", "sin_marca", "licencia_nula"],
)
def test_ca2_licencia_no_redistribuible_o_no_verificada_no_escribe_nada(
    case: str, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dada una licencia no redistribuible o no verificada (`procedencia.redistribucion`
    distinta de `publicable`, o `procedencia.licencia` distinta de `CC BY 4.0 Comunidad de
    Madrid` o nula, aunque la marca diga `publicable`), entonces sale con 1, no escribe nada (ni
    las demás capas pedidas ni el índice) y no se publica."""
    entrada = _copy_derived(derived, tmp_path)
    small_pair(entrada, "28043", name="Colmenar de Oreja")
    path = entrada / LAYER / "28043.geojson"
    provenances = [("properties", "procedencia")] + [
        ("features", str(k), "properties", "procedencia") for k in range(4)
    ]
    for prefix in provenances:
        if case == "solo_uso_interno":
            _edit(path, _set((*prefix, "redistribucion"), "solo_uso_interno"))
        elif case == "otra_licencia_marcada_publicable":
            _edit(path, _set((*prefix, "licencia"), "CC BY-NC 4.0"))
        elif case == "sin_marca":
            _edit(path, _delete((*prefix, "redistribucion")))
        else:
            _edit(path, _set((*prefix, "licencia"), None))
    salida = tmp_path / "salida"
    capsys.readouterr()
    code = _publish(entrada, salida, "28043", capas=("vias_pecuarias", "camino_actual", LAYER))
    captured = capsys.readouterr()
    assert code == 1
    assert LAYER in captured.err and "28043" in captured.err
    if case != "licencia_nula":
        assert f"ERROR {LAYER} 28043: no redistribuible" in captured.err
    assert _snapshot(salida) == {}


def test_ca3_municipio_sin_poligonos_capa_vacia(published: tuple[Path, str]) -> None:
    """CA3. Dado un municipio sin polígonos, entonces sale «capa vacía, no se publica:
    planeamiento <ine>»."""
    salida, out = published
    for code in EMPTY:
        assert f"capa vacía, no se publica: {LAYER} {code}" in out
        assert not (salida / LAYER / f"{code}.geojson").exists()


CORRUPT: dict[str, Callable[[dict[str, Any]], None]] = {
    "clave_de_titularidad_en_feature": _set(
        ("features", "1", "properties", "DS_PROPIETARIO"), SENTINEL
    ),
    "clave_fuera_de_lista_en_feature": _set(("features", "1", "properties", "NM_AREA"), SENTINEL),
    "clave_de_titularidad_en_coleccion": _set(("properties", "DS_PROPIETARIO"), SENTINEL),
    "clave_fuera_de_lista_en_procedencia": _set(
        ("features", "1", "properties", "procedencia", "titular"), SENTINEL
    ),
}


@pytest.mark.parametrize("case", list(CORRUPT))
def test_ca4_clave_fuera_de_la_lista_blanca_falla_sin_escribir_y_sin_valor(
    case: str, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada cualquier propiedad fuera de la lista blanca del derivado (por feature o de
    colección), o de titularidad, entonces falla sin escribir, con un mensaje que nombra el
    fichero, la posición y el campo, nunca el valor, y la pista `regenera la capa con
    planeamiento-municipios --sin-red`."""
    entrada = _copy_derived(derived, tmp_path)
    path = entrada / LAYER / "28043.geojson"
    _edit(path, CORRUPT[case])
    salida = tmp_path / "salida"
    capsys.readouterr()
    assert _publish(entrada, salida, "28013", "28043") == 1
    captured = capsys.readouterr()
    assert HINT in captured.err
    assert str(path) in captured.err
    assert SENTINEL not in captured.err and SENTINEL not in captured.out
    field = {"clave_fuera_de_lista_en_feature": "NM_AREA"}.get(
        case, "titular" if "procedencia" in case else "DS_PROPIETARIO"
    )
    assert field in captured.err
    if "feature" in case or "procedencia" in case:
        assert "features.1" in captured.err  # posición de la feature
    assert _snapshot(salida) == {}


def test_ca5_sin_capa_no_se_publica_ni_entra_en_el_kit(derived: Path, tmp_path: Path) -> None:
    """CA5. Sin `--capa` sigue sin publicarse esta capa; no entra en el kit de campo
    (`KIT_LAYER_IDS`) ni en QField."""
    entrada = _copy_derived(derived, tmp_path)
    small_pair(entrada, "28043", name="Colmenar de Oreja")
    salida = tmp_path / "salida"
    assert (
        _run(
            [
                "publicar-capas",
                "--entrada",
                str(entrada),
                "--salida",
                str(salida),
                "--municipio",
                "28043",
            ]
        )
        == 0
    )
    assert not (salida / LAYER).exists()
    assert all(LAYER not in entry["capas"] for entry in _load(salida / "indice.json")["municipios"])
    assert LAYER not in kit_campo.KIT_LAYER_IDS
    assert LAYER not in get_args(kit_campo.KitLayerId)
    qfield = ROOT / "src" / "parcel_intel" / "adapters" / "kit_campo"
    for module in qfield.glob("*.py"):
        assert LAYER not in module.read_text(encoding="utf-8"), module.name


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _strings_outside_official_text(value: Any, key: str | None = None) -> Iterator[str]:
    """Todas las claves y valores de texto, salvo los valores de `texto_oficial`."""
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield child_key
            yield from _strings_outside_official_text(child, child_key)
    elif isinstance(value, list):
        for child in value:
            yield from _strings_outside_official_text(child, key)
    elif isinstance(value, str) and key != "texto_oficial":
        yield value


def _check_no_label(directory: Path) -> int:
    """Devuelve cuántos `texto_oficial` contienen la palabra (solo ahí puede aparecer)."""
    inside = 0
    files = sorted(directory.glob("*.geojson")) + sorted(directory.glob("*.procedencia.json"))
    assert files
    for path in files:
        document = _load(path)
        for text in _strings_outside_official_text(document):
            assert "ilegal" not in _normalize(text), (path.name, text)
        for feature in document.get("features", []):
            inside += "ilegal" in _normalize(feature["properties"]["texto_oficial"])
    return inside


def test_ca6_ilegal_solo_dentro_del_texto_oficial(published: tuple[Path, str]) -> None:
    """CA6. Ningún texto contiene «ilegal» como rótulo: solo la cita oficial literal con su
    fuente. Un test recorre el GeoJSON y el `.procedencia.json` publicados (claves y valores) y
    comprueba, sin distinguir tildes ni mayúsculas, que «ilegal» solo aparece dentro de valores
    de `texto_oficial`. Ni `categoria`, ni `aviso`, ni `atribucion`, ni ninguna constante nueva
    lo contienen."""
    salida, _ = published
    assert _check_no_label(salida / LAYER) == 1  # la parcelación catalogada sintética
    assert _check_no_label(SITE_DATOS / LAYER) == 3  # los 3 polígonos reales de Colmenar
    constants = [
        PLANNING_NOTICE,
        PLANNING_LICENSE,
        OFFICIAL_TEXT_RULE,
        *PUBLISHED_PLANNING_PROPERTIES,
        *(category.value for category in PlanningCategory),
        PUBLISHED_AREA_LAYERS["planeamiento"].attribution,
        PUBLISHED_AREA_LAYERS["planeamiento"].notice,
    ]
    for text in constants:
        assert "ilegal" not in _normalize(text), text
    for module in (
        "domain/planning_zone.py",
        "ports/planning_layer.py",
        "adapters/trail_layers/planning_reader.py",
    ):
        source = (ROOT / "src" / "parcel_intel" / module).read_text(encoding="utf-8")
        assert "ilegal" not in _normalize(source), module


def test_ca7_texto_oficial_literal_instrumento_y_fechas(
    published: tuple[Path, str], derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. `texto_oficial` es el valor literal de IDEM, sin corregir tildes, mayúsculas ni
    espacios: `clasificacion_detalle` si no es nulo ni vacío y, si no, `clasificacion_general`.
    `instrumento` es `DS_DOCU` literal y `fecha_instrumento` es `FC_AC` (`fecha_aprobacion` del
    derivado). `fecha_consulta` es la `fecha_descarga` de la procedencia de la capa. Un polígono
    sin `instrumento` o sin `fecha_aprobacion` hace fallar el municipio («no se publica una
    clasificación sin su instrumento»), sin publicar nada."""
    salida, _ = published
    colmenar = _features(salida, "28043")
    assert colmenar["900001"]["properties"] == {
        "categoria": "no_urbanizable",
        "texto_oficial": "Suelo No Urbanizable Común",
        "instrumento": "NORMAS SUBSIDIARIAS SINTÉTICAS",
        "fecha_instrumento": "1985-01-30",
        "fecha_consulta": "2026-12-06",
    }
    assert colmenar["900002"]["properties"]["texto_oficial"] == "Suelo Urbano"
    assert colmenar["900002"]["properties"]["instrumento"] == "PLAN GENERAL SINTÉTICO"
    assert colmenar["900002"]["properties"]["fecha_instrumento"] == "1996-09-04"
    assert colmenar["900003"]["properties"]["categoria"] == "parcelacion_catalogada"
    assert colmenar["900003"]["properties"]["texto_oficial"] == CATALOGED_DETAIL
    assert colmenar["900004"]["properties"]["texto_oficial"] == ODD_DETAIL  # tal cual
    sidecar = _load(salida / LAYER / "28043.geojson.procedencia.json")
    assert colmenar["900001"]["properties"]["fecha_consulta"] == sidecar["fecha_descarga"]

    for field in ("instrumento", "fecha_aprobacion"):
        entrada = _copy_derived(derived, tmp_path / field)
        _edit(
            entrada / LAYER / "28043.geojson",
            _set(("features", "2", "properties", field), None),
        )
        out = tmp_path / field / "salida"
        capsys.readouterr()
        assert _publish(entrada, out, "28013", "28043") == 1
        err = capsys.readouterr().err
        assert "no se publica una clasificación sin su instrumento" in err
        assert f"features[2].properties.{field}" in err
        assert _snapshot(out) == {}


# Astilla SINTÉTICA (la de #224): válida en EPSG:25830, deja de serlo al redondear.
SLIVER = (
    (X0 + 5000, Y0),
    (X0 + 5100, Y0),
    (X0 + 5100, Y0 + 10),
    (X0 + 5000, Y0 + 10),
    (X0 + 5000, Y0 + 0.02),
    (X0 + 5099, Y0 + 0.01),
    (X0 + 5000, Y0),
)
SPECK = ((X0, Y0), (X0 + 0.01, Y0), (X0 + 0.01, Y0 + 0.01), (X0, Y0))


def test_ca8_multipoligono_con_hueco_y_astilla_se_repara_conservando_el_hueco(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Caso no trivial (lecciones de 0001 y #224): dada una fixture sintética con un
    `MultiPolygon` de dos partes, una de ellas con un hueco, más una astilla que deja de ser
    válida al redondear a 6 decimales, entonces se publica con el hueco, la astilla se repara de
    forma determinista (`reparados tras redondear: <ids>` y `transformacion.poligonos_reparados`)
    y el resultado es `is_valid`. Si la reparación no puede dejarla válida, sale con 1 nombrando
    capa, municipio e id."""
    assert Polygon(SLIVER).is_valid
    assert not Polygon(to_lonlat(SLIVER)).is_valid
    holed = PolygonPart(rect(X0, Y0, 500, 500), (rect(X0 + 100, Y0 + 100, 100, 100),))
    zones = {"28043": (zone("700001", (holed, PolygonPart(SLIVER))),)}
    entrada = tmp_path / "derived"
    write_planning_layers(entrada / LAYER, zones)
    outputs = []
    for run in ("a", "b"):
        capsys.readouterr()
        assert _publish(entrada, tmp_path / run, "28043") == 0
        assert "reparados tras redondear: 700001" in capsys.readouterr().out
        sidecar = _load(tmp_path / run / LAYER / "28043.geojson.procedencia.json")
        assert sidecar["transformacion"]["poligonos_reparados"] == ["700001"]
        (feature,) = _load(tmp_path / run / LAYER / "28043.geojson")["features"]
        _check_published_geometry(feature["geometry"])
        assert sorted(_holes(feature["geometry"])) == [0, 1]  # el hueco sigue ahí
        outputs.append(_snapshot(tmp_path / run))
    assert outputs[0] == outputs[1]

    write_planning_layers(entrada / LAYER, {"28043": (zone("700002", (PolygonPart(SPECK),)),)})
    salida = tmp_path / "degenerado"
    capsys.readouterr()
    assert _publish(entrada, salida, "28043") == 1
    assert f"{LAYER}/28043 feature '700002'" in capsys.readouterr().err
    assert _snapshot(salida) == {}


def _categoria_wrong(document: dict[str, Any]) -> None:
    document["features"][0]["properties"]["categoria"] = "urbano"


def _repeated_id(document: dict[str, Any]) -> None:
    document["features"][1]["id"] = document["features"][0]["id"]


def _other_provenance(document: dict[str, Any]) -> None:
    document["features"][1]["properties"]["procedencia"]["fecha_descarga"] = "2026-01-01"


CA9_CASES: dict[str, tuple[Callable[[dict[str, Any]], None], str]] = {
    "sin_formato": (_delete(("properties", "formato")), "capa anterior a #494"),
    "otro_formato": (_set(("properties", "formato"), "planeamiento@1"), "capa anterior a #494"),
    "categoria_no_casa": (_categoria_wrong, "features[0].properties.categoria"),
    "id_repetido": (_repeated_id, "features[1]: id repetido"),
    "procedencia_distinta": (_other_provenance, "features[1].properties.procedencia"),
}


@pytest.mark.parametrize("case", list(CA9_CASES))
def test_ca9_derivado_anterior_o_incoherente_es_fichero_corrupto(
    case: str, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado un derivado anterior a #494 (sin `formato` o con otro valor), una `categoria` que
    no casa con `classify_planning(clasificacion_general, clasificacion_detalle)`, ids repetidos o
    una procedencia de feature distinta de la de la colección, entonces falla como fichero
    corrupto con la pista de regenerar."""
    change, expected = CA9_CASES[case]
    entrada = _copy_derived(derived, tmp_path)
    path = entrada / LAYER / "28043.geojson"
    _edit(path, change)
    salida = tmp_path / "salida"
    capsys.readouterr()
    assert _publish(entrada, salida, "28013", "28043") == 1
    err = capsys.readouterr().err
    assert f"ERROR fichero corrupto {path} (capa planeamiento)" in err
    assert expected in err
    assert HINT in err
    assert _snapshot(salida) == {}


def test_ca10_datos_reales_publicados_de_los_siete_municipios(
    derived: Path, tmp_path: Path
) -> None:
    """CA10. (`[datos reales]`.) Regenerados los derivados de los 7 municipios
    (`planeamiento-municipios --ambito`, con red) y publicada la capa (`publicar-capas --capa
    planeamiento --ambito`), `site/datos/planeamiento/` tiene los 7 ficheros y el índice los
    lista. Montes, servidumbre, vías pecuarias, camino actual, indicios y candidatos no cambian
    ni un byte. Colmenar (28043) tiene exactamente 3 features `parcelacion_catalogada` con
    `texto_oficial` = `No urbanizable incluido en Catalogo de parcelaciones ilegales`,
    `instrumento` = `NORMAS SUBSIDIARIAS` y `fecha_instrumento` = `1985-01-30`. Ningún otro
    municipio tiene `parcelacion_catalogada`. El test de #85 (CA8) pasa con la lista blanca de
    esta capa añadida y sin relajar las demás."""
    directory = SITE_DATOS / LAYER
    assert {f"{code}.geojson" for code in NAMES} <= {p.name for p in directory.glob("*.geojson")}
    index = _load(SITE_DATOS / "indice.json")
    listed = {e["ine"]: e["capas"].get(LAYER) for e in index["municipios"]}
    assert all(listed.get(code) == f"{LAYER}/{code}.geojson" for code in NAMES)
    for code in NAMES:
        document = _load(directory / f"{code}.geojson")
        assert document["properties"]["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
        assert (directory / f"{code}.geojson.procedencia.json").is_file()
        catalogued = [
            f
            for f in document["features"]
            if f["properties"]["categoria"] == "parcelacion_catalogada"
        ]
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            assert shape(feature["geometry"]).is_valid
        if code != "28043":
            assert catalogued == [], code
            continue
        assert len(catalogued) == 3
        for feature in catalogued:
            assert feature["properties"]["texto_oficial"] == (
                "No urbanizable incluido en Catalogo de parcelaciones ilegales"
            )
            assert feature["properties"]["instrumento"] == "NORMAS SUBSIDIARIAS"
            assert feature["properties"]["fecha_instrumento"] == "1985-01-30"

    # Publicar planeamiento sobre una copia del sitio real no toca ni un byte de las demás capas.
    copy = tmp_path / "datos"
    shutil.copytree(SITE_DATOS, copy)
    before = _snapshot(copy)
    assert _publish(derived, copy, "28043") == 0
    after = _snapshot(copy)
    touched = {name for name in set(before) | set(after) if before.get(name) != after.get(name)}
    assert touched <= {
        "indice.json",
        "indice.json.procedencia.json",
        f"{LAYER}/28043.geojson",
        f"{LAYER}/28043.geojson.procedencia.json",
    }
