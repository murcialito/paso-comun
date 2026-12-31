"""Historia #404: la vía pecuaria como objeto — unión de trozos por CD_VP e identificador.

Los recuentos (67 vías, 79 trozos, 14 astillas, 8 solo astillas, 11 códigos con trozos en
varios municipios, 6 que los recorren) son la medición independiente del arquitecto (`jq`
sobre lo publicado), confirmada en el Bloque 0 pasando las fixtures reales de #36 por el
código de producción. Los casos «sintéticos» lo dicen en su nombre.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.road_layer_files import livestock_trail_writer
from parcel_intel.cli import main as cli
from parcel_intel.domain import municipal_livestock_trails
from parcel_intel.domain.geometry import Geometry, polygon_area
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_LICENSE, LivestockTrail
from parcel_intel.domain.livestock_trail_route import (
    SLIVER_MAX_MEAN_WIDTH_M,
    build_routes,
    is_sliver,
    mean_width_m,
)
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution
from tests.municipal_layer_fixtures import NoNetwork, prepare_cache

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
RETRIEVED = date(2026, 11, 26)
AMBITO = ("28013", "28019", "28043", "28052", "28157", "28170", "28180")
ROUTE_ID_RE = re.compile(r"^vp-[0-9]{5}[0-9A-Z]{2}(-[1-9][0-9]*)?$")
PIECE_ID_RE = re.compile(r"^[0-9a-f]{16}$")
FORBIDDEN_RE = re.compile(r"catastr|titular|propietari|refcat|referencia_catastral", re.I)
COLLECTION_KEYS = {"metodo", "criterio_astilla", "aviso", "atribucion", "municipios_ambito", "vias"}
ROUTE_KEYS = {
    "id",
    "codigo_via",
    "nombre",
    "tipo",
    "longitud_idem_m",
    "parte_en_ambito",
    "municipios",
    "trozos",
    "anchura_legal",  # historia #469 (ADR 0093): clave aditiva; su contenido lo prueba #469
    "estado_juridico",  # historia #523 (ADR 0103): clave aditiva; su contenido lo prueba #523
    "divulgacion_tipo",  # historia #522 (ADR 0100): clave aditiva; su contenido lo prueba #522
    "longitud_eje_m",  # historia #865: clave aditiva; su contenido lo prueba #865
    "fuera_ambito_km_m",  # historia #1156: clave aditiva; su contenido lo prueba #1156
}
PIECE_KEYS = {"municipio", "id", "area_m2", "parte_del_tramo", "astilla", "procedencia"}
PIECE_PROVENANCE_KEYS = {"fuente", "url", "fecha_descarga", "licencia"}
TWO_MUNICIPALITIES = {
    "vp-2801301": ["28013", "28043"],
    "vp-2801308": ["28013", "28043"],
    "vp-2801309": ["28013", "28043"],
    "vp-2805203-1": ["28013", "28052"],
    "vp-2805203-2": ["28013", "28052"],
    "vp-2805204": ["28052", "28170"],
}
ONE_MUNICIPALITY = {
    "vp-2804302": ["28043"],
    "vp-280430C": ["28043"],
    "vp-281470B": ["28013"],
    "vp-2817001": ["28170"],
    "vp-2817002": ["28170"],
}
ONLY_SLIVERS = [
    "2804005",
    "2806002",
    "2809109",
    "2811010",
    "2813201",
    "2814601",
    "2814701",
    "2817301",
]
GALIANA_LINE = "mismo nombre, código distinto: «cordel de la galiana» 2813201, 2814701 (28052)"


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            pytest.raises(SystemExit) as exit_info,
        ):
            cli.main()
    finally:
        sys.argv = old
    code = exit_info.value.code
    assert isinstance(code, int)
    return code, out.getvalue(), err.getvalue()


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()
    }


def _load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


class Ambito:
    """Cadena de extremo a extremo (lección de #160) sobre la caché de las fixtures de #36:
    `vias-pecuarias-municipios --sin-red` → `publicar-capas` → `publicar-vias`."""

    def __init__(self, base: Path) -> None:
        self.raw = base / "raw"
        self.derived = base / "derived"
        self.pub = base / "pub"
        self.layers = prepare_cache(self.raw, RETRIEVED)
        code, _, err = _run(
            [
                "vias-pecuarias-municipios",
                "--sin-red",
                "--cache",
                str(self.raw),
                "--salida",
                str(self.derived / "vias_pecuarias"),
            ]
        )
        assert code == 0, err
        code, _, err = _run(
            [
                "publicar-capas",
                "--ambito",
                "--capa",
                "vias_pecuarias",
                "--entrada",
                str(self.derived),
                "--salida",
                str(self.pub),
            ]
        )
        assert code == 0, err
        self.before = _snapshot(self.pub)
        self.code, self.stdout, self.stderr = _run(
            ["publicar-vias", "--cache", str(self.raw), "--publicado", str(self.pub)]
            + ["--salida", str(self.pub)]
            + ["--tramos-indicio", str(self.raw / "sin_tramos_indicio")]  # #865: hermético
        )
        self.document = _load(self.pub / "vias.json")
        self.sidecar = _load(self.pub / "vias.json.procedencia.json")
        self.routes = {via["id"]: via for via in self.document["vias"]}


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h404"))


def _published_pieces(pub: Path) -> list[tuple[str, str, str]]:
    result = []
    for path in sorted((pub / "vias_pecuarias").glob("*.geojson")):
        for feature in _load(path)["features"]:
            result.append((path.stem, feature["id"], feature["properties"]["nombre"]))
    return result


def _copy(ambito: Ambito, tmp_path: Path) -> tuple[Path, Path]:
    raw, pub = tmp_path / "raw", tmp_path / "pub"
    shutil.copytree(ambito.raw, raw)
    shutil.copytree(ambito.pub, pub)
    return raw, pub


def _publish(raw: Path, pub: Path) -> tuple[int, str, str]:
    return _run(
        ["publicar-vias", "--cache", str(raw), "--publicado", str(pub), "--salida", str(pub)]
        + ["--tramos-indicio", str(raw / "sin_tramos_indicio")]  # #865: hermético
    )


def _assert_fails_without_writing(raw: Path, pub: Path, expected: str) -> str:
    before = _snapshot(pub)
    code, out, err = _publish(raw, pub)
    assert code == 1, out + err
    assert expected in err, err
    assert "fichero:" not in out
    assert _snapshot(pub) == before
    return err


def _with_layers(
    monkeypatch: pytest.MonkeyPatch, layers: tuple[MunicipalLivestockTrailLayer, ...]
) -> None:
    monkeypatch.setattr(cli, "build_municipal_layers", lambda *args, **kwargs: layers)


def _replace_piece(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    ine: str,
    position: int,
    **changes: Any,
) -> tuple[MunicipalLivestockTrailLayer, ...]:
    result = []
    for layer in layers:
        if layer.municipality.ine_code == ine:
            trails = list(layer.trails)
            piece = trails[position]
            source_changes = {k: v for k, v in changes.items() if k != "provenance"}
            source = replace(piece.source, **source_changes)
            if "provenance" in changes:
                source = replace(source, provenance=changes["provenance"])
            trails[position] = replace(piece, source=source)
            layer = replace(layer, trails=tuple(trails))
        result.append(layer)
    return tuple(result)


# --- Sintéticas etiquetadas --------------------------------------------------------------

_SYNTHETIC_PROVENANCE = Provenance(
    source="idem",
    url="https://idem.comunidad.madrid/geoidem/Zonas/wfs?bbox=sintetica",
    retrieved_at=RETRIEVED,
    license=LIVESTOCK_TRAIL_LICENSE,
    redistribution=Redistribution.PUBLIC,
)
_BOUNDARY_PROVENANCE = Provenance(
    source="ign_unidades_administrativas",
    url="https://www.ign.es/wfs-inspire/unidades-administrativas?sintetica",
    retrieved_at=RETRIEVED,
    license="CC BY 4.0 ign.es",
)


def _rect(x: float, y: float, width: float, height: float) -> Geometry:
    return Geometry(
        rings=(((x, y), (x + width, y), (x + width, y + height), (x, y + height)),), srid=25830
    )


def _synthetic_layer(
    ine: str, pieces: list[tuple[str, str, Geometry]]
) -> MunicipalLivestockTrailLayer:
    boundary = MunicipalBoundary(
        ine_code=ine,
        name=f"Municipio sintético {ine}",
        geometry=_rect(450000, 4430000, 20000, 10000),
        provenance=_BOUNDARY_PROVENANCE,
    )
    trails = []
    for code, name, geometry in pieces:
        area = polygon_area(geometry)
        source = LivestockTrail(
            trail_type="Vereda",
            name=name,
            municipality_code=ine,
            municipality_name=boundary.name,
            trail_code=code,
            length_m=1000.0,
            area_m2=area,
            geometry=geometry,
            provenance=_SYNTHETIC_PROVENANCE,
        )
        trails.append(
            ClippedLivestockTrail(
                source=source, geometry=geometry, area_m2=area, share_of_source=1.0
            )
        )
    return MunicipalLivestockTrailLayer(municipality=boundary, trails=tuple(trails))


def _publish_synthetic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    layers: tuple[MunicipalLivestockTrailLayer, ...],
) -> tuple[int, str, str, Path]:
    derived, pub = tmp_path / "derived", tmp_path / "pub"
    writer = livestock_trail_writer.GeoJsonLivestockTrailLayerWriter(derived / "vias_pecuarias")
    argv = ["publicar-capas", "--capa", "vias_pecuarias", "--entrada", str(derived)]
    for layer in layers:
        writer.write(layer)
        argv += ["--municipio", layer.municipality.ine_code]
    code, _, err = _run([*argv, "--salida", str(pub)])
    assert code == 0, err
    _with_layers(monkeypatch, layers)
    code, out, err = _publish(tmp_path / "raw", pub)
    return code, out, err, pub


# --- Criterios ----------------------------------------------------------------------------


def test_ca1_union_por_codigo(ambito: Ambito) -> None:
    """CA1. Unión por código. Dado los 7 municipios del ámbito (caché de las fixtures de #36),
    cuando se ejecuta `publicar-vias`, entonces sale una vía por `CD_VP` distinto: **67 vías con
    79 trozos**. Los 11 códigos con piezas en más de un municipio salen como una vía cada uno,
    con todos sus trozos y el municipio de cada uno. `municipios` lista los municipios con algún
    trozo que no es astilla. Las 6 vías con dos municipios son: `vp-2801301` (28013, 28043),
    `vp-2801308` (28013, 28043), `vp-2801309` (28013, 28043), `vp-2805203-1` (28013, 28052),
    `vp-2805203-2` (28013, 28052) y `vp-2805204` (28052, 28170). Las otras 5 tienen un
    municipio: `vp-2804302` y `vp-280430C` (28043), `vp-281470B` (28013), y `vp-2817001` y
    `vp-2817002` (28170)."""
    assert ambito.code == 0, ambito.stderr
    vias = ambito.document["vias"]
    assert len(vias) == 67
    assert sum(len(via["trozos"]) for via in vias) == 79
    assert ambito.stdout.startswith("vías: 67 (trozos: 79, astillas: 14)\n")
    assert "con trozos en varios municipios: 11\n" in ambito.stdout
    assert "recorren varios municipios: 6\n" in ambito.stdout
    # Una vía por CD_VP distinto, con todos los trozos de ese código y su municipio.
    expected_pieces: Counter[tuple[str, str]] = Counter(
        (piece.source.trail_code, layer.municipality.ine_code)
        for layer in ambito.layers
        for piece in layer.trails
    )
    assert len({code for code, _ in expected_pieces}) == 67
    actual = Counter(
        (via["codigo_via"], trozo["municipio"]) for via in vias for trozo in via["trozos"]
    )
    assert actual == expected_pieces
    crossing = {via["id"]: via for via in vias if len({t["municipio"] for t in via["trozos"]}) > 1}
    assert set(crossing) == set(TWO_MUNICIPALITIES) | set(ONE_MUNICIPALITY)
    for route_id, municipios in {**TWO_MUNICIPALITIES, **ONE_MUNICIPALITY}.items():
        assert ambito.routes[route_id]["municipios"] == municipios, route_id
    assert ambito.routes["vp-2805203-2"]["codigo_via"] == "2805203,2"
    assert {t["municipio"] for t in ambito.routes["vp-2805203-2"]["trozos"]} == {
        "28013",
        "28052",
        "28170",
    }
    for route_id, municipios in TWO_MUNICIPALITIES.items():
        name = ambito.routes[route_id]["nombre"]
        assert f"{route_id} «{name}»: {', '.join(municipios)}\n" in ambito.stdout
    # `municipios` = los de algún trozo no astilla, para todas las vías.
    for via in vias:
        assert via["municipios"] == sorted(
            {t["municipio"] for t in via["trozos"] if not t["astilla"]}
        )


def test_ca2_mismo_nombre_codigo_distinto_no_se_funden(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Mismo nombre, código distinto: no se funden. Dado dos elementos de la IDEM con el
    mismo nombre normalizado (`normalize_trail_name` de #283) y distinto `CD_VP`, cuando se une,
    entonces salen como dos vías y la salida del comando lo informa en una línea
    `mismo nombre, código distinto: «<nombre normalizado>» <códigos> (<municipios>)`. Caso real:
    «Cordel de la Galiana», `2813201` y `2814701`, en 28052; las dos son astillas de vías de
    fuera del ámbito. Caso sintético etiquetado: dos vías con el mismo nombre en dos municipios
    vecinos, sin contacto geométrico, en dos vías y con la línea informada."""
    # Caso real.
    assert GALIANA_LINE + "\n" in ambito.stdout
    for trail_code in ("2813201", "2814701"):
        via = ambito.routes[f"vp-{trail_code}"]
        assert via["nombre"] == "Cordel de la Galiana"
        assert via["municipios"] == []
        assert [t["municipio"] for t in via["trozos"]] == ["28052"]
        assert all(t["astilla"] for t in via["trozos"])
    assert ambito.stdout.count("mismo nombre, código distinto:") == 1
    # Caso sintético etiquetado: mismo nombre (con otra grafía), dos municipios, sin contacto.
    layers = (
        _synthetic_layer(
            "28043", [("9900001", "Vereda Sintética", _rect(455000, 4435000, 500, 10))]
        ),
        _synthetic_layer(
            "28170", [("9900002", "VEREDA  sintetica.", _rect(458000, 4436000, 500, 10))]
        ),
    )
    code, out, err, pub = _publish_synthetic(tmp_path, monkeypatch, layers)
    assert code == 0, err
    document = _load(pub / "vias.json")
    assert [(v["id"], v["municipios"]) for v in document["vias"]] == [
        ("vp-9900001", ["28043"]),
        ("vp-9900002", ["28170"]),
    ]
    assert (
        "mismo nombre, código distinto: «vereda sintetica» 9900001, 9900002 (28043, 28170)\n" in out
    )


def test_ca3_los_enlaces_y_los_ficheros_actuales_no_cambian(ambito: Ambito) -> None:
    """CA3. Los enlaces y los ficheros actuales no cambian. Dado el visor y lo ya publicado,
    cuando se ejecuta `publicar-vias`:
    - cada feature publicada (municipio, `id`) de `vias_pecuarias` aparece como trozo en
      **exactamente una** vía, con ese mismo `id`;
    - el comando no escribe nada fuera de `vias.json` y su `.procedencia.json`: los ficheros de
      `site/datos/vias_pecuarias/`, `discrepancias/`, `candidatos/`, `indice.json` y
      `cobertura.geojson` quedan byte a byte iguales;
    - no toca `site/*.js` ni `index.html`, así que `?municipio=&tramo=` (que solo abre indicios
      y tramos a verificar) resuelve igual;
    - ningún id de vía casa con `^[0-9a-f]{16}$` (ids de tramo) ni con un `id` de feature
      publicada; todos casan con `^vp-[0-9]{5}[0-9A-Z]{2}(-[1-9][0-9]*)?$`."""
    assert ambito.code == 0, ambito.stderr
    published = _published_pieces(ambito.pub)
    assert len(published) == 79
    occurrences = Counter(
        (trozo["municipio"], trozo["id"])
        for via in ambito.document["vias"]
        for trozo in via["trozos"]
    )
    for municipio, identifier, _ in published:
        assert occurrences[(municipio, identifier)] == 1, (municipio, identifier)
    assert sum(occurrences.values()) == len(published)
    # Solo se añaden los dos ficheros (y, desde #1148, `ejes.json` y su procedencia); todo lo
    # anterior queda byte a byte igual.
    after = _snapshot(ambito.pub)
    assert set(after) - set(ambito.before) == {
        "vias.json",
        "vias.json.procedencia.json",
        "ejes.json",
        "ejes.json.procedencia.json",
    }
    assert {k: after[k] for k in ambito.before} == ambito.before
    assert "indice.json" in ambito.before
    # El comando escribe solo en --salida: no hay ningún destino por defecto en site/.
    feature_ids = {identifier for _, identifier, _ in published}
    for route_id in ambito.routes:
        assert ROUTE_ID_RE.match(route_id), route_id
        assert not PIECE_ID_RE.match(route_id)
        assert route_id not in feature_ids
    # Las fuentes del visor no usan los ids de vía (`vp-…`): `?tramo=` lleva el id del trozo. Desde
    # #405 el visor sí lee `vias.json` (ficha de la vía); desde #865 el modo Ruta los lleva en
    # `via=` (nunca en `tramo=`), pero ningún id de vía está escrito en las fuentes.
    for path in [*SITE.glob("*.js"), SITE / "index.html"]:
        assert not re.search(r"\bvp-\d", path.read_text(encoding="utf-8")), path


def test_ca4_informe_de_medicion_en_el_adr() -> None:
    """CA4. Informe de medición en el ADR. El ADR trae la tabla de uniones por nombre, por
    código y por ambos, con sus falsos positivos y las continuaciones con código distinto (tabla
    del Diseño, recalculada en el Bloque 0 donde se pueda con el pipeline)."""
    [adr] = sorted((ROOT / "docs" / "adr").glob("0083-*.md"))
    text = adr.read_text(encoding="utf-8")
    for needle in (
        "`CD_VP` exacto",
        "Nombre normalizado exacto",
        "Ambos (código y nombre)",
        "Nombre aproximado",
        "Falsos positivos",
        "Cordel de la Galiana",
        "2813201",
        "2814701",
        "Bloque 0",
        "via_por_cd_vp@1",
    ):
        assert needle in text, needle
    # Continuaciones con código distinto y cruces junto a la linde.
    for pair in ("2805206", "2817002", "2804310", "2817001", "2801308", "281470B"):
        assert pair in text, pair
    # Los 11 códigos con piezas en varios municipios, en la tabla.
    for route_id in [*TWO_MUNICIPALITIES, *ONE_MUNICIPALITY]:
        assert route_id.removeprefix("vp-").replace("-", ",") in text, route_id


def test_ca5_contenido(ambito: Ambito) -> None:
    """CA5. Contenido. Dado `site/datos/vias.json`, entonces cada vía lleva exactamente `id`,
    `codigo_via`, `nombre`, `tipo`, `longitud_idem_m`, `parte_en_ambito`, `municipios` y
    `trozos`. Cada trozo lleva exactamente `municipio`, `id`, `area_m2`, `parte_del_tramo`,
    `astilla` y `procedencia` (`fuente`, `url`, `fecha_descarga`, `licencia`). La colección lleva
    exactamente `metodo`, `criterio_astilla`, `aviso`, `atribucion`, `municipios_ambito` y
    `vias`. Ninguna clave ni valor casa con
    `catastr|titular|propietari|refcat|referencia_catastral`. El test compara con listas blancas
    de claves (como conjunto; lección de #315)."""
    document = ambito.document
    assert set(document) == COLLECTION_KEYS
    assert document["metodo"] == "via_por_cd_vp@1"
    assert document["municipios_ambito"] == list(AMBITO)
    assert document["aviso"] == "cartografía informativa, no deslinde"
    assert document["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
    for via in document["vias"]:
        # #906/#1148: `ejes_secundarios` solo en las vías que los tienen.
        assert set(via) - {"ejes_secundarios"} == ROUTE_KEYS, via["id"]
        assert via["id"] == "vp-" + via["codigo_via"].replace(",", "-")
        assert 0 <= via["parte_en_ambito"] <= 1
        for trozo in via["trozos"]:
            assert set(trozo) == PIECE_KEYS
            assert set(trozo["procedencia"]) == PIECE_PROVENANCE_KEYS
            assert trozo["procedencia"]["fuente"] == "idem"
            assert trozo["procedencia"]["licencia"] == "CC BY 4.0 Comunidad de Madrid"
    blanca = ambito.routes["vp-2805203-2"]
    assert blanca["nombre"] == "Vereda de la Blanca. Tramo 2º"
    assert blanca["tipo"] == "Vereda"

    def walk(value: object) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                assert not FORBIDDEN_RE.search(key), key
                walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
        elif isinstance(value, str):
            assert not FORBIDDEN_RE.search(value), value

    walk(document)
    walk(ambito.sidecar)


def test_ca6_astillas(ambito: Ambito) -> None:
    """CA6. Astillas. Dado una pieza cuya anchura media (2 × área / perímetro, EPSG:25830) es
    **menor** que 1,0 m, entonces el trozo es `astilla: true` y su municipio no entra en
    `municipios`, salvo que la vía tenga en él otro trozo que no lo sea. Con las fixtures:
    - salen **14 astillas** y **8 vías solo con astillas** (`municipios: []`). Son `2804005`,
      `2806002`, `2809109`, `2811010`, `2813201`, `2814601`, `2814701` y `2817301`. El comando
      las cuenta en `solo astillas: 8`.
    - Valdelaguna (28157) tiene una única pieza, `2811010`, que es astilla.
    - Casos que fijan por qué el criterio es la anchura y no el área:
      - `2804302` en 28013 (unos 241 m², 6 partes, anchura de unos 0,2 m) **es** astilla;
      - `2805203,1` en 28013 (unos 184 m², anchura de unos 5,4 m) **no** lo es.
    - Tests unitarios: una anchura de exactamente 1,0 m no es astilla (el umbral es estricto);
      una pieza de varias partes se mide sumando el área y el perímetro de todas."""
    vias = ambito.document["vias"]
    assert sum(t["astilla"] for via in vias for t in via["trozos"]) == 14
    assert sorted(via["codigo_via"] for via in vias if via["municipios"] == []) == ONLY_SLIVERS
    assert "solo astillas: 8\n" in ambito.stdout
    assert ambito.document["criterio_astilla"] == {
        "anchura_media_max_m": 1.0,
        "medida": "2 × superficie / perímetro de la pieza recortada, EPSG:25830",
    }
    # Valdelaguna.
    valdelaguna = [
        (via["codigo_via"], t) for via in vias for t in via["trozos"] if t["municipio"] == "28157"
    ]
    assert [(code, t["astilla"]) for code, t in valdelaguna] == [("2811010", True)]
    # Anchura frente a área, con las piezas de la caché.
    pieces = {
        (layer.municipality.ine_code, p.source.trail_code): p
        for layer in ambito.layers
        for p in layer.trails
    }
    camera = pieces[("28013", "2804302")]
    assert len(camera.geometry.rings) == 6
    assert 200 < camera.area_m2 < 300
    assert mean_width_m(camera.geometry) < 0.3
    blanca = pieces[("28013", "2805203,1")]
    assert 150 < blanca.area_m2 < 200
    assert mean_width_m(blanca.geometry) == pytest.approx(5.4, abs=0.1)
    assert camera.area_m2 > blanca.area_m2  # el área no los separa
    trozo = {(t["municipio"], via["codigo_via"]): t for via in vias for t in via["trozos"]}
    assert trozo[("28013", "2804302")]["astilla"] is True
    assert trozo[("28013", "2805203,1")]["astilla"] is False
    assert "28013" not in ambito.routes["vp-2804302"]["municipios"]
    # Unitarios: umbral estricto y suma de partes.
    assert SLIVER_MAX_MEAN_WIDTH_M == 1.0
    square = _rect(0, 0, 2, 2)  # 2 · 4 / 8 = 1,0 m exactos
    assert mean_width_m(square) == 1.0
    assert not is_sliver(square)
    assert is_sliver(_rect(0, 0, 1.9, 1.9))
    two_parts = Geometry(rings=(square.rings[0], _rect(10, 10, 4, 4).rings[0]), srid=25830)
    assert mean_width_m(two_parts) == pytest.approx(2 * (4 + 16) / (8 + 16))


def test_ca7_todo_o_nada(ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA7. Todo o nada. Dado cualquiera de estos casos, cuando se ejecuta `publicar-vias`,
    entonces sale con 1, informa el motivo en stderr y no escribe nada (si ya había un
    `vias.json`, queda igual):
    - falta la caché (el mensaje pide ejecutar `vias-pecuarias-municipios`);
    - un `CD_VP` no tiene la forma admitida (el mensaje da la posición, no el valor);
    - un mismo `CD_VP` trae nombre, tipo, `NM_LONG` o `NM_AREA` distintos en dos municipios;
    - la capa publicada de un municipio no corresponde a la caché, porque le sobra o le falta un
      id o le cambian el nombre o el tipo (el mensaje pide `publicar-capas --ambito`);
    - un municipio con trozos no tiene capa publicada;
    - un fichero publicado no es válido;
    - un trozo no es redistribuible o su licencia no es `CC BY 4.0 Comunidad de Madrid`."""
    # Falta la caché.
    raw, pub = _copy(ambito, tmp_path / "sin_cache")
    shutil.rmtree(raw)
    raw.mkdir()
    _assert_fails_without_writing(raw, pub, "vias-pecuarias-municipios")

    # Un CD_VP sin la forma admitida: da la posición, nunca el valor.
    raw, pub = _copy(ambito, tmp_path / "codigo")
    with monkeypatch.context() as m:
        _with_layers(m, _replace_piece(ambito.layers, "28013", 2, trail_code="BAD-ÑÑ"))
        err = _assert_fails_without_writing(raw, pub, "municipio 28013, pieza 2")
    assert "BAD" not in err

    # Mismo CD_VP con datos de la IDEM distintos en dos municipios (nombre, tipo, NM_LONG, NM_AREA).
    position = next(
        i
        for i, p in enumerate(
            next(la for la in ambito.layers if la.municipality.ine_code == "28043").trails
        )
        if p.source.trail_code == "2801301"
    )
    for field, value in (
        ("name", "Otro nombre"),
        ("trail_type", "Cañada"),
        ("length_m", 1.0),
        ("area_m2", 1.0),
    ):
        raw, pub = _copy(ambito, tmp_path / f"idem_{field}")
        with monkeypatch.context() as m:
            _with_layers(m, _replace_piece(ambito.layers, "28043", position, **{field: value}))
            _assert_fails_without_writing(
                raw, pub, "CD_VP 2801301: datos de la IDEM distintos entre"
            )

    # La capa publicada no corresponde: falta un id, sobra uno, cambia el nombre o el tipo.
    def edit_published(pub: Path, change: Any) -> None:
        path = pub / "vias_pecuarias" / "28043.geojson"
        document = _load(path)
        change(document["features"])
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    def drop(features: list[dict[str, Any]]) -> None:
        features.pop(0)

    def extra(features: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(features[0]))
        clone["id"] = "9999999"
        features.append(clone)

    def rename(features: list[dict[str, Any]]) -> None:
        features[0]["properties"]["nombre"] = "Nombre cambiado"

    def retype(features: list[dict[str, Any]]) -> None:
        features[0]["properties"]["tipo"] = "Colada"

    first_id = _load(ambito.pub / "vias_pecuarias" / "28043.geojson")["features"][0]["id"]
    for name, change, detail in (
        ("falta", drop, f"faltan: {first_id}"),
        ("sobra", extra, "sobran: 9999999"),
        ("nombre", rename, f"cambian nombre o tipo: {first_id}"),
        ("tipo", retype, f"cambian nombre o tipo: {first_id}"),
    ):
        raw, pub = _copy(ambito, tmp_path / f"publicado_{name}")
        edit_published(pub, change)
        err = _assert_fails_without_writing(raw, pub, "publicar-capas --ambito")
        assert "ERROR 28043: la capa publicada no corresponde a la caché" in err
        assert detail in err, err

    # Un municipio con trozos sin capa publicada.
    raw, pub = _copy(ambito, tmp_path / "sin_capa")
    (pub / "vias_pecuarias" / "28157.geojson").unlink()
    (pub / "vias_pecuarias" / "28157.geojson.procedencia.json").unlink()
    err = _assert_fails_without_writing(raw, pub, "ERROR 28157:")
    assert "sin capa publicada" in err

    # Un fichero publicado no válido.
    raw, pub = _copy(ambito, tmp_path / "invalido")
    (pub / "vias_pecuarias" / "28052.geojson").write_text("{", encoding="utf-8")
    _assert_fails_without_writing(raw, pub, "28052.geojson")

    # Un trozo no redistribuible, o con otra licencia.
    first = ambito.layers[0].trails[0]
    internal = replace(first.provenance, redistribution=Redistribution.INTERNAL_ONLY)
    other_license = replace(first.provenance, license="CC BY-NC 4.0")
    ine = ambito.layers[0].municipality.ine_code
    for name, provenance, expected in (
        ("interno", internal, "no es publicable"),
        ("licencia", other_license, "licencia distinta de CC BY 4.0 Comunidad de Madrid"),
    ):
        raw, pub = _copy(ambito, tmp_path / name)
        with monkeypatch.context() as m:
            _with_layers(m, _replace_piece(ambito.layers, ine, 0, provenance=provenance))
            _assert_fails_without_writing(raw, pub, expected)


def test_ca8_reproducible_y_sin_red(ambito: Ambito, tmp_path: Path) -> None:
    """CA8. Reproducible y sin red. Dado la misma caché y lo mismo publicado, cuando se ejecuta
    dos veces, entonces `vias.json` y su `.procedencia.json` salen byte a byte iguales. Ningún
    getter HTTP se llama: el test usa un getter que falla si se llama, y el comando no tiene
    `--sin-red` porque siempre va sin red. El fichero no lleva fecha de generación."""
    outputs = []
    for run in ("a", "b"):
        out = tmp_path / run
        code = cli.publish_livestock_trail_routes(
            ambito.raw, ambito.pub, out, ign_http_get=NoNetwork(), idem_http_get=NoNetwork()
        )
        assert code == 0
        outputs.append(_snapshot(out))
    assert outputs[0] == outputs[1]
    assert set(outputs[0]) == {
        "vias.json",
        "vias.json.procedencia.json",
        "ejes.json",
        "ejes.json.procedencia.json",
    }
    assert outputs[0]["vias.json"] == (ambito.pub / "vias.json").read_bytes()
    # Sin --sin-red: la opción no existe.
    with pytest.raises(SystemExit) as exit_info:
        cli._build_parser().parse_args(["publicar-vias", "--sin-red"])
    assert exit_info.value.code == 2
    # Sin fecha de generación: las únicas fechas son las de descarga. Desde #469 la
    # `anchura_legal` de cada vía cita sus órdenes con su fecha y su fecha de descarga: se
    # quitan antes de comparar (las prueba `test_historia_469.py`). Lo mismo con los actos del
    # `estado_juridico` de #523 (los prueba `test_historia_523.py`). Desde #522 también la
    # `divulgacion_tipo` (la prueba `test_historia_522.py`; la fecha de consulta de la cita del
    # art. 4 va en la procedencia).
    document = json.loads(outputs[0]["vias.json"])
    for via in document["vias"]:
        via.pop("anchura_legal")
        via.pop("estado_juridico")
        via.pop("divulgacion_tipo")
    text = json.dumps(document, ensure_ascii=False)
    assert set(re.findall(r"\d{4}-\d{2}-\d{2}", text)) == {RETRIEVED.isoformat()}
    assert not re.search(r"generad|generation|generated", text + str(ambito.sidecar), re.I)


def test_ca9_procedencia(ambito: Ambito, tmp_path: Path) -> None:
    """CA9. Procedencia. Dado `vias.json.procedencia.json`, entonces:
    - trae `fuente: "idem"`, `url` (la base del WFS de la IDEM, sin consulta), `fecha_descarga`
      (la más reciente de los trozos), `licencia`, `atribucion`, `aviso`,
      `redistribucion: "publicable"`, `capa: "vias"`, `metodo` y `criterio_astilla`;
    - `procedencias` trae, por municipio con trozos, su `url` y `fecha_descarga`, iguales a las
      del `procedencia` de sus trozos;
    - `procedencia_limites` trae los límites del IGN, por municipio;
    - `scripts/construir_sitio.py` pasa con el sitio completo;
    - `test_historia_85.py::test_ca8` sigue en verde sin tocarlo."""
    sidecar = ambito.sidecar
    assert sidecar["fuente"] == "idem"
    assert sidecar["url"] == "https://idem.comunidad.madrid/geoidem/Zonas/wfs"
    assert sidecar["fecha_descarga"] == RETRIEVED.isoformat()
    assert sidecar["licencia"] == "CC BY 4.0 Comunidad de Madrid"
    assert sidecar["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
    assert sidecar["aviso"] == "cartografía informativa, no deslinde"
    assert sidecar["redistribucion"] == "publicable"
    assert sidecar["capa"] == "vias"
    assert sidecar["metodo"] == "via_por_cd_vp@1"
    assert sidecar["criterio_astilla"] == ambito.document["criterio_astilla"]
    # Procedencias por municipio con trozos (Belmonte de Tajo no tiene).
    with_pieces = sorted({t["municipio"] for via in ambito.document["vias"] for t in via["trozos"]})
    assert with_pieces == [c for c in AMBITO if c != "28019"]
    assert sorted(sidecar["procedencias"]) == with_pieces
    for via in ambito.document["vias"]:
        for trozo in via["trozos"]:
            municipal = sidecar["procedencias"][trozo["municipio"]]
            assert municipal == {
                "url": trozo["procedencia"]["url"],
                "fecha_descarga": trozo["procedencia"]["fecha_descarga"],
            }
    # Límites del IGN, por municipio leído.
    assert sorted(sidecar["procedencia_limites"]) == list(AMBITO)
    for limite in sidecar["procedencia_limites"].values():
        assert limite["fuente"] == "ign_unidades_administrativas"
        assert limite["licencia"] == "CC BY 4.0 ign.es"
    # El sitio completo, con vias.json, pasa la última barrera.
    origen = tmp_path / "sitio"
    shutil.copytree(SITE, origen)
    for name in ("vias.json", "vias.json.procedencia.json"):
        shutil.copy2(ambito.pub / name, origen / "datos" / name)
    resultado = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "construir_sitio.py"), str(origen)]
        + [str(tmp_path / "destino")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert (tmp_path / "destino" / "datos" / "vias.json").is_file()


def test_ca10_fichero_publicado(ambito: Ambito) -> None:
    """CA10. [datos reales] Fichero publicado. Dado la caché real que deja
    `vias-pecuarias-municipios` (con red), cuando se ejecuta `publicar-vias`, entonces se
    commitea `site/datos/vias.json` con su `.procedencia.json`. Un test comprueba que el fichero
    commiteado es coherente con `site/datos/vias_pecuarias/` del repo: cada (municipio, id)
    publicado está en una sola vía y los nombres coinciden.
    - Si la IDEM ha cambiado y la comprobación de CA7 falla, no se regenera nada más: se comenta
      en la issue y se pasa a `estado:necesita-fundador`.
    - Alternativa válida si la IDEM no responde: la caché de las fixtures con la fecha de la
      descarga publicada (2026-11-26), diciéndolo en la PR."""
    datos = SITE / "datos"
    document = _load(datos / "vias.json")
    sidecar = _load(datos / "vias.json.procedencia.json")
    assert sidecar["redistribucion"] == "publicable"
    assert sidecar["capa"] == "vias"
    placement: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for via in document["vias"]:
        for trozo in via["trozos"]:
            placement.setdefault((trozo["municipio"], trozo["id"]), []).append(via)
    published = _published_pieces(datos)
    assert published
    for municipio, identifier, nombre in published:
        vias = placement.get((municipio, identifier), [])
        assert len(vias) == 1, (municipio, identifier)
        assert vias[0]["nombre"] == nombre, (municipio, identifier)
    assert len(placement) == len(published)
    assert len({via["id"] for via in document["vias"]}) == len(document["vias"])
    # La IDEM no ha cambiado el ámbito medido: cada vía de las fixtures sigue publicada con al menos
    # sus municipios (lo publicado puede llevar tandas posteriores).
    published_in = {v["id"]: set(v["municipios"]) for v in document["vias"]}
    for via in ambito.document["vias"]:
        assert set(via["municipios"]) <= published_in[via["id"]], via["id"]


def test_ca11_arquitectura() -> None:
    """CA11. Arquitectura. `uv run lint-imports`, `uv run mypy`, `uv run ruff check .` y
    `uv run pytest` en verde. El dominio nuevo solo importa stdlib y `domain`.
    - La función de ids de pieza se extrae del escritor de #83 a
      `domain/municipal_livestock_trails.py` y la usan los dos: el escritor y la unión.
    - Los ficheros derivados de #83 salen byte a byte iguales: los tests de #83 siguen en verde
      sin tocarlos."""
    source = ROOT / "src" / "parcel_intel" / "domain" / "livestock_trail_route.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert (
                module.startswith("parcel_intel.domain")
                or module.split(".")[0] in sys.stdlib_module_names
            ), module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in sys.stdlib_module_names, alias.name
    # Una sola función de ids, usada por el escritor y por la unión.
    from parcel_intel.domain import livestock_trail_route

    shared = municipal_livestock_trails.livestock_trail_piece_ids
    assert vars(livestock_trail_writer)["livestock_trail_piece_ids"] is shared
    assert vars(livestock_trail_route)["livestock_trail_piece_ids"] is shared
    writer_source = Path(livestock_trail_writer.__file__).read_text(encoding="utf-8")
    assert "Counter" not in writer_source
    # Los ids del escritor son los de los trozos, con un caso de varias piezas del mismo código.
    square = _rect(455000, 4435000, 30, 30)
    layer = _synthetic_layer(
        "28043",
        [("9900001", "A", square), ("9900001", "A", _rect(456000, 4435000, 30, 30))],
    )
    features = json.loads(livestock_trail_writer.layer_to_geojson_text(layer))["features"]
    route_set = build_routes([layer])
    assert [f["id"] for f in features] == [p.piece_id for p in route_set.routes[0].pieces]
    assert [p.piece_id for p in route_set.routes[0].pieces] == ["9900001-1", "9900001-2"]
