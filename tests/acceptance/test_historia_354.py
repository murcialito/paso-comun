"""Historia #354 (hija A de #251): `publicar-capas --capa servidumbre_cauces` publica la zona de
servidumbre aproximada de los cauces en `site/datos/` (ADR 0072).

Los derivados se escriben con el propio escritor de #250 sobre franjas SINTÉTICAS (un municipio
de dos piezas, una pieza de dos partes, municipios sin cauces con la colección vacía).
Oráculos «igual que antes» (CA6 y CA12): se comprobaron una vez contra un worktree de `main`
(lección de #221) y quedan anotados en la PR; aquí se comprueban las propiedades que los hacen
posibles (sin directorio nuevo, sin claves nuevas en montes).
"""

import contextlib
import io
import json
import math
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
from parcel_intel.adapters.road_layer_files.watercourse_easement_writer import (
    GeoJsonWatercourseEasementLayerWriter,
)
from parcel_intel.adapters.trail_layers import (
    GeoJsonWatercourseEasementLayerReader,
    WatercourseEasementLayerFormatError,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.watercourse_easement import (
    WATERCOURSE_EASEMENT_ATTRIBUTION,
    WATERCOURSE_EASEMENT_CARD,
    WATERCOURSE_EASEMENT_LINEAGE,
    MunicipalWatercourseEasementLayer,
    WatercourseEasementStrip,
    WidthUsed,
)
from tests.fixtures.published_layers import write_real_derived_layers

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
LAYER: Final = "servidumbre_cauces"
D1 = date(2026, 11, 29)
ATTRIBUTION = "Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es"
# Copiado de #196 (decisión del fundador), no de la constante del dominio.
APPROVED_CARD = (
    "Zona de servidumbre aproximada de la margen de un cauce (art. 6 TRLA), calculada a "
    "partir del eje del cauce de la capa del IGN. Es una aproximación, no un deslinde."
)
NOTICE_TEXT = (
    "zona de servidumbre aproximada de las márgenes de los cauces; no es deslinde ni afirma "
    "nada sobre ninguna finca"
)
METHOD = "aproximación eje + semianchura + 5 m, no es deslinde"
HINT = "regenera la capa con servidumbre-cauces-municipios --sin-red"
SENTINEL = "valor-secreto-rechazado"
FEATURE_PROPERTIES = {"nombre", "anchura_usada", "ancho_m", "ficha"}
COLLECTION_PROPERTIES = {
    "capa",
    "municipio",
    "nombre_municipio",
    "atribucion",
    "aviso",
    "metodo",
    "procedencia",
}
FORBIDDEN_KEYS = (
    "propietario",
    "titular",
    "ds_propietario",
    "ds_nom_propietario",
    "refcat",
    "referencia_catastral",
    "referenciacatastral",
)

NAMES = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28052": "Chinchón",
    "28019": "Belmonte de Tajo",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
    "28157": "Valdelaguna",
}
WITH_STRIPS = ("28043", "28013", "28052", "28019")
EMPTY = ("28170", "28180", "28157")

X0, Y0 = 455_000.0, 4_436_000.0

CAUCES = Provenance(
    "idee-watercourse",
    "https://api-features.idee.es/collections/watercourse/items?f=json&limit=1000",
    D1,
    "CC BY 4.0",
    Redistribution.PUBLIC,
)
LIMITE = Provenance(
    "ign-unidades-administrativas",
    "https://example.invalid/limite",
    D1,
    "CC BY 4.0 ign.es",
    Redistribution.INTERNAL_ONLY,
)


def _rect(x: float, y: float, w: float, h: float) -> tuple[tuple[float, float], ...]:
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))


def _circle(cx: float, cy: float, radius: float, n: int) -> tuple[tuple[float, float], ...]:
    points = [
        (
            cx + radius * math.cos(2 * math.pi * k / n),
            cy + radius * math.sin(2 * math.pi * k / n),
        )
        for k in range(n)
    ]
    return (*points, points[0])


def _strip(
    rings: tuple[tuple[tuple[float, float], ...], ...],
    name: str | None = "Arroyo SINTÉTICO",
    width: WidthUsed | None = None,
) -> WatercourseEasementStrip:
    return WatercourseEasementStrip(
        name=name,
        width=width or WidthUsed(width_m=4.0, basis="ancho_max"),
        geometry=Geometry(rings=rings, srid=25830),
        provenance=CAUCES,
    )


def _boundary(code: str) -> MunicipalBoundary:
    return MunicipalBoundary(
        code,
        NAMES[code],
        Geometry(rings=(_rect(X0 - 5000, Y0 - 5000, 10000, 10000),), srid=25830),
        LIMITE,
    )


def _layer(
    code: str, strips: tuple[WatercourseEasementStrip, ...]
) -> MunicipalWatercourseEasementLayer:
    return MunicipalWatercourseEasementLayer(municipality=_boundary(code), strips=strips)


def _write_derived(
    directory: Path, extra: dict[str, tuple[WatercourseEasementStrip, ...]] | None = None
) -> None:
    writer = GeoJsonWatercourseEasementLayerWriter(directory)
    strips: dict[str, tuple[WatercourseEasementStrip, ...]] = {
        # Un municipio de dos piezas, una de ellas de dos partes.
        "28043": (
            _strip((_rect(X0, Y0, 200, 10),)),
            _strip((_rect(X0, Y0 + 100, 100, 10), _rect(X0 + 300, Y0 + 100, 100, 10)), name=None),
        ),
        "28013": (_strip((_rect(X0 + 1000, Y0, 150, 12),), width=WidthUsed(0.0, "ninguna")),),
        "28052": (_strip((_rect(X0 + 2000, Y0, 150, 12),), width=WidthUsed(3.0, "ancho_min")),),
        "28019": (_strip((_rect(X0 + 3000, Y0, 150, 12),)),),
    }
    for code in NAMES:
        writer.write(_layer(code, (extra or {}).get(code, strips.get(code, ()))))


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


def _publish_easements(entrada: Path, salida: Path, *codes: str) -> int:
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


def _positions(value: Any) -> list[tuple[float, float]]:
    if value and isinstance(value[0], int | float):
        return [(float(value[0]), float(value[1]))]
    return [position for item in value for position in _positions(item)]


def _parts(geometry: dict[str, Any]) -> int:
    return 1 if geometry["type"] == "Polygon" else len(geometry["coordinates"])


def _check_published_geometry(geometry: dict[str, Any]) -> None:
    assert geometry["type"] in ("Polygon", "MultiPolygon")
    polygons = (
        [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    )
    for polygon in polygons:
        assert len(polygon) == 1, "sin huecos"
        assert polygon[0][0] == polygon[0][-1]
    for lon, lat in _positions(geometry["coordinates"]):
        assert -4.0 < lon < -3.0 and 39.8 < lat < 40.4
        assert round(lon, 6) == lon and round(lat, 6) == lat
    assert shape(geometry).is_valid


def _all_text(directory: Path) -> str:
    return "".join(
        path.read_text(encoding="utf-8") for path in sorted(directory.rglob("*")) if path.is_file()
    )


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("derivadas")
    _write_derived(base / LAYER)
    return base


@pytest.fixture(scope="module")
def published(derived: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    salida = tmp_path_factory.mktemp("salida") / "datos"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert _publish_easements(derived, salida) == 0
    return salida, out.getvalue()


def _copy_derived(derived: Path, tmp_path: Path) -> Path:
    target = tmp_path / "derived"
    shutil.copytree(derived / LAYER, target / LAYER)
    return target


def _edit(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = _load(path)
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def test_ca1_publica_los_municipios_con_franjas_con_poligonos_validos_y_procedencia(
    published: tuple[Path, str],
) -> None:
    """Dados derivados de #250 escritos por el propio escritor en un directorio temporal
    (franjas sintéticas, con un municipio de dos piezas y una pieza de dos partes), cuando se
    ejecuta `publicar-capas --capa servidumbre_cauces --ambito`, entonces escribe
    `site/datos/servidumbre_cauces/<ine>.geojson` en EPSG:4326 (6 decimales, sin `crs`) con
    polígonos que pasan `shapely.is_valid` y su `.procedencia.json`, con `fuente`, `url`,
    `fecha_descarga`, `licencia`, `redistribucion`, `atribucion`, `aviso`, `metodo` (=
    `EASEMENT_METHOD`), `ficha`, `procedencia_limite` y `transformacion`."""
    salida, _ = published
    files = sorted(path.name for path in (salida / LAYER).iterdir())
    assert files == sorted(
        name
        for code in WITH_STRIPS
        for name in (f"{code}.geojson", f"{code}.geojson.procedencia.json")
    )
    for code in WITH_STRIPS:
        document = _load(salida / LAYER / f"{code}.geojson")
        assert "crs" not in document
        for feature in document["features"]:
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
            "metodo",
            "ficha",
            "procedencia_limite",
            "transformacion",
        ):
            assert key in sidecar, key
        assert sidecar["metodo"] == METHOD
        assert sidecar["fuente"] == "idee-watercourse"
        assert sidecar["redistribucion"] == "publicable"
        assert sidecar["procedencia_limite"]["fuente"] == "ign-unidades-administrativas"
    colmenar = _load(salida / LAYER / "28043.geojson")
    assert [feature["id"] for feature in colmenar["features"]] == ["28043-1", "28043-2"]
    assert _parts(colmenar["features"][0]["geometry"]) == 1
    assert _parts(colmenar["features"][1]["geometry"]) == 2


def test_ca2_indice_solo_con_franjas_y_vacios_informados(published: tuple[Path, str]) -> None:
    """Dado el mismo caso, con un municipio del ámbito cuyo derivado es una colección vacía (sin
    cauces), cuando termina, entonces `site/datos/indice.json` lista `servidumbre_cauces` solo en
    los municipios con franjas, el municipio vacío se informa como `capa vacía, no se publica:
    servidumbre_cauces <ine>`, el comando sale con 0 y no existe
    `servidumbre_cauces/<ine>.geojson` del vacío."""
    salida, out = published
    index = _load(salida / "indice.json")
    with_layer = {
        entry["ine"]: entry["capas"][LAYER]
        for entry in index["municipios"]
        if LAYER in entry["capas"]
    }
    assert with_layer == {code: f"{LAYER}/{code}.geojson" for code in WITH_STRIPS}
    for code in EMPTY:
        assert f"capa vacía, no se publica: {LAYER} {code}" in out
        assert not (salida / LAYER / f"{code}.geojson").exists()


def test_ca3_lista_blanca_ficha_literal_y_sin_titularidad(published: tuple[Path, str]) -> None:
    """Dados los ficheros publicados, cuando un test recorre las propiedades, entonces cada
    feature tiene exactamente `nombre`, `anchura_usada`, `ancho_m` y `ficha`, con `ficha ==
    WATERCOURSE_EASEMENT_CARD`, igual carácter a carácter al texto aprobado (el test lleva el
    literal copiado de #196, no la constante); la colección tiene exactamente `capa`,
    `municipio`, `nombre_municipio`, `atribucion`, `aviso`, `metodo` y `procedencia`, con `aviso
    == EASEMENT_NOTICE`. El test falla si aparece cualquier otra clave, en particular de
    titularidad o de referencia catastral. `test_historia_85.py` CA8 gana la entrada de este
    directorio sin relajar las demás."""
    salida, _ = published
    assert WATERCOURSE_EASEMENT_CARD == APPROVED_CARD
    for code in WITH_STRIPS:
        document = _load(salida / LAYER / f"{code}.geojson")
        assert set(document["properties"]) == COLLECTION_PROPERTIES
        assert document["properties"]["aviso"] == NOTICE_TEXT
        assert document["properties"]["atribucion"] == ATTRIBUTION
        assert document["properties"]["metodo"] == METHOD
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            assert feature["properties"]["ficha"] == APPROVED_CARD
    colmenar = _load(salida / LAYER / "28043.geojson")
    assert colmenar["features"][0]["properties"] == {
        "nombre": "Arroyo SINTÉTICO",
        "anchura_usada": "ancho_max",
        "ancho_m": 4.0,
        "ficha": APPROVED_CARD,
    }
    assert colmenar["features"][1]["properties"]["nombre"] is None
    aranjuez = _load(salida / LAYER / "28013.geojson")
    assert aranjuez["features"][0]["properties"]["anchura_usada"] == "ninguna"
    assert aranjuez["features"][0]["properties"]["ancho_m"] == 0.0
    lowered = _all_text(salida).lower()
    for word in FORBIDDEN_KEYS:
        assert word not in lowered, word


def _set(path: tuple[str, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        holder: Any = document
        for key in path[:-1]:
            holder = holder[int(key)] if key.isdecimal() else holder[key]
        holder[path[-1]] = value

    return change


CORRUPT: dict[str, Callable[[dict[str, Any]], None] | None] = {
    "json_ilegible": None,
    "clave_de_titularidad_en_feature": _set(
        ("features", "0", "properties", "DS_PROPIETARIO"), SENTINEL
    ),
    "clave_de_titularidad_en_coleccion": _set(("properties", "DS_PROPIETARIO"), SENTINEL),
    "clave_de_referencia_catastral": _set(
        ("features", "0", "properties", "referencia_catastral"), SENTINEL
    ),
}


@pytest.mark.parametrize(
    "case",
    ["falta", "solo_uso_interno", *CORRUPT],
    ids=["falta", "solo_uso_interno", *CORRUPT],
)
def test_ca4_derivado_ausente_corrupto_o_no_redistribuible_falla_sin_escribir(
    case: str, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio cuyo derivado (a) falta, (b) es JSON ilegible, (c) trae una clave fuera
    de la lista blanca o (d) tiene `procedencia.redistribucion == "solo_uso_interno"`, cuando se
    ejecuta, entonces sale con 1, la salida de error nombra la capa y el municipio y lleva
    `regenera la capa con servidumbre-cauces-municipios --sin-red`, y no escribe nada en la
    salida (ni el fichero de otro municipio que sí valía, ni el índice). En (c) el mensaje
    nombra el campo pero no repite el valor."""
    entrada = _copy_derived(derived, tmp_path)
    path = entrada / LAYER / "28043.geojson"
    if case == "falta":
        path.unlink()
    elif case == "json_ilegible":
        path.write_text("{no es json", encoding="utf-8")
    elif case == "solo_uso_interno":
        _edit(path, _set(("properties", "procedencia", "redistribucion"), "solo_uso_interno"))
    else:
        change = CORRUPT[case]
        assert change is not None
        _edit(path, change)
    salida = tmp_path / "salida"

    capsys.readouterr()
    assert _publish_easements(entrada, salida, "28013", "28043", "28052") == 1
    captured = capsys.readouterr()
    assert HINT in captured.err
    assert "28043" in captured.err
    assert LAYER in captured.err
    assert SENTINEL not in captured.err and SENTINEL not in captured.out
    if case.startswith("clave_de_"):
        assert "DS_PROPIETARIO" in captured.err or "referencia_catastral" in captured.err
    assert _snapshot(salida) == {}


def _dense_strip() -> WatercourseEasementStrip:
    """Dos círculos de 400 m de radio con 3000 vértices cada uno: se simplifican mucho a 2 m."""
    return _strip((_circle(X0, Y0, 400.0, 3000), _circle(X0 + 2000, Y0, 400.0, 3000)))


def test_ca5_simplifica_con_la_tolerancia_del_adr_0036(tmp_path: Path) -> None:
    """Dado (a) un umbral de peso bajo (`size_threshold_bytes` del composition root en el test),
    cuando se publica, entonces el fichero se simplifica con 2,0 m, sigue con polígonos válidos y
    el mismo número de partes por pieza, y `transformacion.simplificacion` registra la tolerancia
    y los bytes antes y después."""
    entrada = tmp_path / "derived"
    _write_derived(entrada / LAYER, {"28043": (_dense_strip(),)})
    full = tmp_path / "completo"
    assert _publish_easements(entrada, full, "28043") == 0
    original = _load(full / LAYER / "28043.geojson")
    original_bytes = (full / LAYER / "28043.geojson").stat().st_size

    api = tmp_path / "api"
    result = cli.build_publish_use_case(entrada, api, size_threshold_bytes=100_000).execute(
        ["28043"], [LAYER]
    )
    (file,) = result.published
    assert file.simplification is not None and file.simplification.tolerance_m == 2.0
    assert file.simplification.bytes_before == original_bytes
    assert file.size_bytes < original_bytes and not file.over_threshold

    simplified = _load(api / LAYER / "28043.geojson")
    sidecar = _load(api / LAYER / "28043.geojson.procedencia.json")
    assert sidecar["transformacion"]["simplificacion"] == {
        "tolerancia_m": 2.0,
        "bytes_antes": original_bytes,
        "bytes_despues": file.size_bytes,
    }
    assert (
        [_parts(f["geometry"]) for f in simplified["features"]]
        == [_parts(f["geometry"]) for f in original["features"]]
        == [2]
    )
    for feature in simplified["features"]:
        _check_published_geometry(feature["geometry"])


# Astilla SINTÉTICA (la de #224): válida en EPSG:25830, deja de serlo al redondear.
SLIVER = (
    (X0, Y0),
    (X0 + 100, Y0),
    (X0 + 100, Y0 + 10),
    (X0, Y0 + 10),
    (X0, Y0 + 0.02),
    (X0 + 99, Y0 + 0.01),
    (X0, Y0),
)
SPECK = ((X0, Y0), (X0 + 0.01, Y0), (X0 + 0.01, Y0 + 0.01), (X0, Y0))


def test_ca5b_repara_lo_que_el_redondeo_invalida_o_falla_con_capa_municipio_e_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dada (b) una pieza con una muesca de 1–2 cm junto a un borde (lección de #224), cuando se
    publica, entonces se repara, su id sale en `transformacion.poligonos_reparados` y en
    `reparados tras redondear: …`. Si no se puede reparar, sale con 1 nombrando capa, municipio
    e id."""
    assert Polygon(SLIVER).is_valid
    assert not Polygon(to_lonlat(SLIVER)).is_valid

    entrada = tmp_path / "derived"
    _write_derived(entrada / LAYER, {"28043": (_strip((SLIVER,)),)})
    outputs = []
    for run in ("a", "b"):
        capsys.readouterr()
        assert _publish_easements(entrada, tmp_path / run, "28043") == 0
        assert "reparados tras redondear: 28043-1" in capsys.readouterr().out
        sidecar = _load(tmp_path / run / LAYER / "28043.geojson.procedencia.json")
        assert sidecar["transformacion"]["poligonos_reparados"] == ["28043-1"]
        document = _load(tmp_path / run / LAYER / "28043.geojson")
        _check_published_geometry(document["features"][0]["geometry"])
        outputs.append(_snapshot(tmp_path / run))
    assert outputs[0] == outputs[1]

    _write_derived(entrada / LAYER, {"28043": (_strip((SPECK,)),)})
    salida = tmp_path / "degenerado"
    capsys.readouterr()
    assert _publish_easements(entrada, salida, "28043") == 1
    assert f"{LAYER}/28043 feature '28043-1'" in capsys.readouterr().err
    assert _snapshot(salida) == {}


def test_ca6_sin_capa_no_publica_servidumbre_y_no_cambia_los_trazados(
    derived: Path, tmp_path: Path
) -> None:
    """Dado `publicar-capas --ambito` sin `--capa`, con derivados de servidumbre presentes,
    cuando se ejecuta, entonces publica solo `vias_pecuarias` y `camino_actual`, no crea
    `site/datos/servidumbre_cauces/`, y los ficheros de trazados son byte a byte los mismos que
    con el código de `main` (oráculo desde un worktree de `main`, lección de #221: comprobado
    al preparar la PR; aquí, que los bytes no dependen de que existan derivados de servidumbre)."""
    entrada = tmp_path / "derived"
    write_real_derived_layers(entrada, tmp_path / "raw")
    sin = tmp_path / "sin_servidumbre"
    assert _publish(entrada, sin, "--ambito") == 0
    shutil.copytree(derived / LAYER, entrada / LAYER)
    con = tmp_path / "con_servidumbre"
    assert _publish(entrada, con, "--ambito") == 0
    assert sorted(path.name for path in con.iterdir() if path.is_dir()) == [
        "camino_actual",
        "vias_pecuarias",
    ]
    assert not (con / LAYER).exists()
    assert _snapshot(con) == _snapshot(sin)


def test_ca7_notice_y_registry_con_la_atribucion_literal() -> None:
    """Dado el repo, cuando se leen `NOTICE` y `REGISTRY.md`, entonces `NOTICE` tiene una
    sección «IGN/CNIG — Hidrografía (zona de servidumbre aproximada de los cauces)» con licencia,
    URL de licencia, atribución literal (= `WATERCOURSE_EASEMENT_ATTRIBUTION`) y el aviso.
    `REGISTRY.md` anota la lectura de la tabla del SCNE (fecha, fila, variante usada,
    discrepancia con `IGR-HY` del metadato) y añade una fila «Publicar» en el Resumen."""
    assert WATERCOURSE_EASEMENT_ATTRIBUTION == ATTRIBUTION
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    title = "### IGN/CNIG — Hidrografía (zona de servidumbre aproximada de los cauces)"
    assert title in notice
    section = notice.split(title)[1].split("\n### ")[0]
    assert "CC BY 4.0" in section
    assert "https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf" in section
    assert f"`{ATTRIBUTION}`" in section
    assert NOTICE_TEXT in " ".join(section.split())  # NOTICE parte las líneas
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    assert "tablaProductos.php" in registry
    assert "IGR_HIDROGRAFIA v1" in registry and "2026-11-29" in registry
    assert "IGR-HY" in registry
    rows = [line for line in registry.splitlines() if line.startswith("| Hidrografía del IGN")]
    assert len(rows) == 1 and "**Publicar**" in rows[0]


def test_ca8_el_kit_de_campo_no_incluye_la_servidumbre(derived: Path, tmp_path: Path) -> None:
    """Dado `site/datos` con la capa de servidumbre publicada, cuando se ejecutan
    `publicar-kit-campo --ambito` y `publicar-kit-campo-qfield --ambito` sobre él, entonces
    ningún fichero del kit ni `kit/indice.json` contiene `servidumbre_cauces` ni el texto de la
    ficha."""
    entrada = tmp_path / "derived"
    write_real_derived_layers(entrada, tmp_path / "raw")
    shutil.copytree(derived / LAYER, entrada / LAYER)
    datos = tmp_path / "datos"
    assert _publish(entrada, datos, "--ambito") == 0
    assert _publish_easements(entrada, datos) == 0
    assert (datos / LAYER / "28043.geojson").is_file()

    assert (
        _run(["publicar-kit-campo", "--ambito", "--entrada", str(datos), "--salida", str(datos)])
        == 0
    )
    assert (
        _run(
            [
                "publicar-kit-campo-qfield",
                "--ambito",
                "--entrada",
                str(datos),
                "--salida",
                str(datos),
            ]
        )
        == 0
    )
    kit = datos / "kit"
    assert (kit / "indice.json").is_file()
    for path in sorted(kit.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix in {".gpkg", ".zip"}:
            blob = path.read_bytes()
            assert LAYER.encode() not in blob, path
            assert APPROVED_CARD.encode() not in blob, path
            continue
        text = path.read_text(encoding="utf-8")
        assert LAYER not in text, path
        assert APPROVED_CARD not in text, path


def _write_layer(tmp_path: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    directory = tmp_path / "derived"
    _write_derived(directory)
    path = directory / "28043.geojson"
    _edit(path, change)
    return directory


READER_CASES: dict[str, Callable[[dict[str, Any]], None]] = {
    "id_que_no_casa": _set(("features", "0", "id"), "28043-01"),
    "id_de_otro_municipio": _set(("features", "0", "id"), "28013-1"),
    "con_hueco": lambda d: d["features"][0]["geometry"]["coordinates"].append(
        [[X0 + 1, Y0 + 1], [X0 + 2, Y0 + 1], [X0 + 2, Y0 + 2], [X0 + 1, Y0 + 1]]
    ),
    "en_grados": lambda d: d["features"][0].update(
        {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[-3.4, 40.1], [-3.3, 40.1], [-3.3, 40.2], [-3.4, 40.1]]],
            }
        }
    ),
    "otro_metodo": _set(("properties", "metodo"), "otro"),
    "otro_aviso": _set(("properties", "aviso"), "otro"),
    "ninguna_con_ancho": lambda d: d["features"][0]["properties"].update(
        {"anchura_usada": "ninguna", "ancho_m": 3.0}
    ),
    "ids_repetidos": _set(("features", "1", "id"), "28043-1"),
}


@pytest.mark.parametrize("case", sorted(READER_CASES))
def test_ca9_el_lector_es_estricto_y_no_repite_el_valor(case: str, tmp_path: Path) -> None:
    """Dado el lector `GeoJsonWatercourseEasementLayerReader`, cuando lee un fichero con (a) un
    `id` que no casa con `<ine>-<k>`, (b) un polígono con hueco, (c) coordenadas en grados, (d)
    `metodo` o `aviso` distintos de los de #250, (e) `anchura_usada == "ninguna"` con `ancho_m >
    0`, o (f) ids repetidos, entonces lanza `WatercourseEasementLayerFormatError` con la ruta y
    el motivo, sin el valor leído."""
    directory = _write_layer(tmp_path, READER_CASES[case])
    with pytest.raises(WatercourseEasementLayerFormatError) as error:
        GeoJsonWatercourseEasementLayerReader(directory).get_layer("28043")
    assert str(directory / "28043.geojson") in str(error.value)
    if case in ("otro_metodo", "otro_aviso"):
        assert "'otro'" not in str(error.value)
    if case in ("id_que_no_casa", "id_de_otro_municipio"):
        assert error.value.detail
        assert "28043-01" not in str(error.value)
        assert "28013-1" not in str(error.value)


def test_ca9_ida_y_vuelta_del_escritor_de_250(derived: Path) -> None:
    """Un fichero que escribe el escritor de #250 se lee sin error (ida y vuelta)."""
    reader = GeoJsonWatercourseEasementLayerReader(derived / LAYER)
    layer = reader.get_layer("28043")
    assert [piece.identifier for piece in layer.pieces] == ["28043-1", "28043-2"]
    assert [len(piece.geometry.rings) for piece in layer.pieces] == [1, 2]
    assert layer.pieces[0].width.basis == "ancho_max"
    assert layer.provenance == CAUCES
    empty = reader.get_layer("28170")
    assert empty.pieces == ()
    assert empty.provenance.source == "ign-unidades-administrativas"


def test_ca10_metadatos_de_licencia_con_la_atribucion_literal(
    published: tuple[Path, str],
) -> None:
    """Dado un fichero publicado, cuando se lee su `.procedencia.json`, entonces
    `metadatos_licencia.resumen`, `.linaje` y `.restricciones_acceso` contienen literalmente la
    atribución (licencia del IGN, punto 5), y `linaje == WATERCOURSE_EASEMENT_LINEAGE`."""
    salida, _ = published
    for code in WITH_STRIPS:
        sidecar = _load(salida / LAYER / f"{code}.geojson.procedencia.json")
        metadata = sidecar["metadatos_licencia"]
        assert set(metadata) == {"resumen", "linaje", "restricciones_acceso"}
        for key in ("resumen", "linaje", "restricciones_acceso"):
            assert ATTRIBUTION in metadata[key]
        assert metadata["linaje"] == WATERCOURSE_EASEMENT_LINEAGE
        assert sidecar["ficha"] == APPROVED_CARD


def test_ca12_montes_no_gana_claves_nuevas() -> None:
    """Dado `publicar-capas --capa montes_utilidad_publica --ambito` sobre las fixtures de
    #224, cuando se ejecuta con el código nuevo, entonces sus ficheros y procedencias son byte
    a byte los de `main`: los campos opcionales nuevos de `AreaLayerSpec` no añaden claves a
    montes. (Oráculo contra `main`: comprobado al preparar la PR; aquí, la ausencia de las
    claves nuevas en lo ya publicado y en lo que genera el sink.)"""
    from parcel_intel.domain.published_layers import PUBLISHED_AREA_LAYERS

    spec = PUBLISHED_AREA_LAYERS["montes_utilidad_publica"]
    assert spec.method is None and spec.card is None
    directory = SITE / "datos" / "montes_utilidad_publica"
    for path in sorted(directory.glob("*.geojson")):
        assert "metodo" not in _load(path)["properties"]
        sidecar = _load(Path(f"{path}.procedencia.json"))
        assert not {"metodo", "ficha", "metadatos_licencia"} & set(sidecar)


def test_ca13_otros_publicadores_conservan_la_capa_en_el_indice(
    derived: Path, tmp_path: Path
) -> None:
    """Dado `site/datos` con la capa de servidumbre publicada, cuando se ejecutan
    `publicar-discrepancias` y `publicar-candidatos` (fixtures de sus historias), entonces
    `indice.json` conserva `servidumbre_cauces` en sus municipios. (Los tres sinks reconstruyen
    el índice con `INDEXED_LAYER_IDS`; aquí con el sink real de indicios y una publicación
    sintética, y las capas de trazados.)"""
    from tests.acceptance.test_historia_224 import _discrepancy_publication

    salida = tmp_path / "datos"
    assert _publish_easements(derived, salida) == 0
    before = {
        entry["ine"]: entry["capas"][LAYER]
        for entry in _load(salida / "indice.json")["municipios"]
        if LAYER in entry["capas"]
    }
    assert set(before) == set(WITH_STRIPS)
    GeoJsonPublishedDiscrepancySink(salida, cli.REPOSITORY_URL).publish(
        [_discrepancy_publication()]
    )
    after = _load(salida / "indice.json")["municipios"]
    kept = {entry["ine"]: entry["capas"].get(LAYER) for entry in after if LAYER in entry["capas"]}
    assert kept == before
    assert "discrepancias" in next(e for e in after if e["ine"] == "28043")["capas"]


def test_ca14_municipio_sin_cauces_escribe_la_capa_vacia(tmp_path: Path) -> None:
    """Dado un municipio sin cauces, cuando se ejecuta `servidumbre-cauces-municipios`,
    entonces informa «sin cauces», escribe `<ine>.geojson` con `features: []` y la `procedencia`
    del límite del IGN y sale con 0. (El comando completo, con caché, está en
    `test_historia_250.py::test_ca4`, enmendado; aquí, el escritor y la ida y vuelta.)"""
    GeoJsonWatercourseEasementLayerWriter(tmp_path).write(_layer("28170", ()))
    document = _load(tmp_path / "28170.geojson")
    assert document["features"] == []
    assert document["properties"]["procedencia"] == document["properties"]["procedencia_limite"]
    assert document["properties"]["procedencia"]["fuente"] == "ign-unidades-administrativas"
    assert GeoJsonWatercourseEasementLayerReader(tmp_path).get_layer("28170").pieces == ()


def test_ca11_datos_reales_publicados_en_el_repo() -> None:
    """[datos reales] Dada la caché descargada con red (`servidumbre-cauces-municipios --ambito`,
    IDEE `watercourse`, #257), cuando se ejecuta `publicar-capas --capa servidumbre_cauces
    --ambito`, entonces sale con 0, se commitean `site/datos/servidumbre_cauces/*` y el índice,
    ningún fichero pasa de 3 000 000 bytes, y `REGISTRY.md` anota por municipio el número de
    franjas, los bytes, si se simplificó y los ids reparados. (Esta comprobación mira lo
    commiteado en el repo; la descarga y la publicación reales se hicieron al preparar la PR.)"""
    datos = SITE / "datos"
    directory = datos / LAYER
    assert directory.is_dir()
    index = _load(datos / "indice.json")
    indexed = {e["ine"] for e in index["municipios"] if LAYER in e["capas"]}
    codes = {path.name.removesuffix(".geojson") for path in directory.glob("*.geojson")}
    assert codes and codes == indexed
    for code in codes:
        path = directory / f"{code}.geojson"
        assert path.stat().st_size <= 3_000_000
        document = _load(path)
        assert document["properties"]["procedencia"]["fuente"] == "idee-watercourse"
        for feature in document["features"]:
            assert set(feature["properties"]) == FEATURE_PROPERTIES
            _check_published_geometry(feature["geometry"])
        lowered = path.read_text(encoding="utf-8").lower()
        for word in FORBIDDEN_KEYS:
            assert word not in lowered, word
