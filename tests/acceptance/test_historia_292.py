"""Tests de aceptación de la historia #292: conexiones y coincidencias de un tramo con las
capas publicadas (ficha de inventario del dossier, #289).

Trazados y capas SINTÉTICOS construidos en memoria cerca de (460000, 4435000) en
EPSG:25830, más dos fixtures en `tests/fixtures/inventario_conexiones/` (generadas con su
`generar.py`): `sintetico/` (inventada, municipio ficticio 28999) y `extracto_real/` (un
extracto REAL de lo ya publicado en `site/datos/` para 28043: la Cañada de la Alameda y 16
líneas del IGN de su entorno). Sin red ni PostGIS.

Adaptaciones anotadas:
- ADR: el diseño proponía el 0072, ya ocupado por #354, y el 0073 lo traen dos PR abiertas
  (#365, #375), y el 0074 y el 0075 llegaron a main con #307 y #299; queda el 0076. El
  test lo localiza por «Historias: #292».
- CA14: el oráculo con shapely mide la intersección del trazado con el `buffer(15)` de la
  línea y con el de la unión de las 16 líneas; para la línea elegida coinciden (898,62 m →
  «unos 900 m»).
- CA11: el criterio pedía `CONNECTION_TEXT_VALIDATION = None` y textos «a revisar por el
  fundador»; el fundador los aprobó en la PR (#277) con los extremos «extremo inicial» y
  «extremo final» y la variante singular `CONNECTION_VP_MORE_ONE`, así que el test comprueba
  ahora la marca de aprobación y su huella.
"""

import ast
import json
import math
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.domain.candidate_evaluation import has_cadastral_reference_shape
from parcel_intel.domain.dossier_inventory import (
    MAX_INVENTORY_CONNECTIONS,
    InventoryConnection,
    Stretch,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.inventory_connections import (
    CONNECTION_END_END,
    CONNECTION_END_START,
    CONNECTION_IGN_LINK_MANY,
    CONNECTION_IGN_LINK_ONE,
    CONNECTION_IGN_MATCH,
    CONNECTION_TEXT_VALIDATION,
    CONNECTION_TEXTS,
    CONNECTION_VP_LINK,
    CONNECTION_VP_LINK_UNNAMED,
    CONNECTION_VP_MATCH,
    CONNECTION_VP_MATCH_UNNAMED,
    CONNECTION_VP_MORE,
    CONNECTION_VP_MORE_ONE,
    ConnectionLayerElement,
    ConnectionLayerId,
    ConnectionsError,
    ConnectionsResult,
    compute_connection_text_hash,
    compute_connections,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/inventario_conexiones"
SYNTHETIC = FIXTURES / "sintetico"
REAL = FIXTURES / "extracto_real"
X0, Y0 = 460_000.0, 4_435_000.0
SENTINEL = "valor-secreto-rechazado"


# --- Constructores sintéticos ------------------------------------------------------------
def pt(x: float, y: float) -> tuple[float, float]:
    return (X0 + x, Y0 + y)


def line(*points: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    return tuple(pt(x, y) for x, y in points)


def rect(x1: float, y1: float, x2: float, y2: float) -> tuple[tuple[float, float], ...]:
    return line((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))


def via(
    *rings: tuple[tuple[float, float], ...], name: str | None = None, ident: str = "vp"
) -> ConnectionLayerElement:
    return ConnectionLayerElement(
        layer="vias_pecuarias",
        identifier=ident,
        name=name,
        trail_type="Cañada",
        shape=Geometry(rings=rings, srid=25830),
    )


def red(*lines: tuple[tuple[float, float], ...], ident: str = "ign") -> ConnectionLayerElement:
    return ConnectionLayerElement(
        layer="camino_actual",
        identifier=ident,
        name=None,
        trail_type=None,
        shape=MultiLineGeometry(lines=lines, srid=25830),
    )


def descriptions(result: ConnectionsResult) -> list[str]:
    return [c.description for c in result.connections]


class RecordingSource:
    """Doble del port: devuelve capas en memoria y registra las llamadas."""

    def __init__(
        self,
        layers: dict[ConnectionLayerId, tuple[ConnectionLayerElement, ...] | None],
    ) -> None:
        self.layers = layers
        self.calls: list[tuple[str, str]] = []

    def read(
        self, layer: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        self.calls.append((layer, municipality_code))
        return self.layers.get(layer)


# --- CA1 ---------------------------------------------------------------------------------
def test_ca1_coincidencia_con_via_pecuaria_poligono_y_multipoligono() -> None:
    """CA1. Dado un trazado en EPSG:25830 que sigue a ≤ 15 m (y en dirección paralela, §1.2
    del diseño) una vía pecuaria publicada durante ≥ 50 m cuando se calculan las conexiones
    entonces devuelve una entrada de tipo `via_pecuaria` con `CONNECTION_VP_MATCH`, la
    longitud redondeada a 10 m y el nombre de la vía si la capa lo trae
    (`CONNECTION_VP_MATCH_UNNAMED` si no). Se prueba con la vía como polígono (franja, como
    está publicada) **y** como multipolígono de dos partes, con el trazado coincidiendo con
    la segunda parte (lección 0001)."""
    stretch: Stretch = (line((50, 10), (200, 10), (390, 10)),)
    franja = rect(0, 0, 400, 20)

    named = compute_connections(stretch, (via(franja, name="Cañada Real de Prueba"),), ())
    assert named.connections == (
        InventoryConnection(
            kind="via_pecuaria",
            description=CONNECTION_VP_MATCH.format(nombre="Cañada Real de Prueba", metros="340"),
        ),
    )
    unnamed = compute_connections(stretch, (via(franja),), ())
    assert descriptions(unnamed) == [CONNECTION_VP_MATCH_UNNAMED.format(metros="340")]

    # Multipolígono de dos partes: el trazado solo sigue la segunda.
    multi = via(rect(0, 500, 100, 520), rect(300, 500, 600, 520), name="Vereda de Dos Partes")
    on_second = compute_connections((line((320, 510), (580, 510)),), (multi,), ())
    assert descriptions(on_second) == [
        CONNECTION_VP_MATCH.format(nombre="Vereda de Dos Partes", metros="260")
    ]
    assert on_second.connections[0].kind == "via_pecuaria"

    # Fuera de la franja pero a ≤ 15 m y paralelo también coincide.
    beside = compute_connections((line((50, 30), (350, 30)),), (via(franja, name="C"),), ())
    assert descriptions(beside) == [CONNECTION_VP_MATCH.format(nombre="C", metros="300")]


# --- CA2 ---------------------------------------------------------------------------------
def test_ca2_red_del_ign_una_sola_entrada_sin_nombre() -> None:
    """CA2. Dado un trazado que sigue una o varias líneas de la red del IGN sin asfaltar
    publicada cuando se calculan entonces devuelve **una sola** entrada de tipo `red_ign`
    con `CONNECTION_IGN_MATCH` y la longitud total (unión de las líneas), sin nombre alguno,
    aunque la propiedad `nombre` traiga texto."""
    l1 = ConnectionLayerElement(
        layer="camino_actual",
        identifier="a",
        name="Camino del Molino",
        trail_type=None,
        shape=MultiLineGeometry(lines=(line((0, 0), (200, 0)),), srid=25830),
    )
    l2 = red(line((200, 0), (450, 0)), ident="b")
    result = compute_connections((line((20, 3), (430, 3)),), None, (l1, l2))
    assert result.connections == (
        InventoryConnection(kind="red_ign", description=CONNECTION_IGN_MATCH.format(metros="410")),
    )
    assert "Molino" not in result.connections[0].description
    assert result.missing_layers == ("vias_pecuarias",)

    # Desde el fichero: la fixture sintética trae `nombre` con texto en camino_actual.
    elements = PublishedTrailGeometrySource(SYNTHETIC).read("camino_actual", "28999")
    assert elements is not None
    stretch: Stretch = (line((10, 1002), (490, 1002)),)
    from_file = compute_connections(stretch, None, elements)
    assert descriptions(from_file) == [CONNECTION_IGN_MATCH.format(metros="480")]
    assert all("sintético" not in d for d in descriptions(from_file))


# --- CA3 ---------------------------------------------------------------------------------
def test_ca3_enlaces_en_los_extremos() -> None:
    """CA3. Dado un trazado cuyo extremo inicial (o final) queda a ≤ 25 m de un elemento
    publicado que no coincide a lo largo del trazado cuando se calculan entonces devuelve
    una entrada de enlace que dice «inicio» (o «fin»); un elemento que ya coincide a lo largo
    no genera además un enlace en ningún extremo; con dos o más trazados de la red del IGN en
    el mismo extremo sale una sola entrada con `CONNECTION_IGN_LINK_MANY` y el recuento."""
    stretch: Stretch = (line((0, 0), (300, 0)),)
    start_line = red(line((0, 10), (0, 200)), ident="s")
    end_a = red(line((300, 5), (300, 200)), ident="e1")
    end_b = red(line((300, -5), (300, -200)), ident="e2")
    franja_fin = via(rect(310, -100, 330, 100), name="Colada del Fin", ident="v1")
    franja_inicio = via(rect(-30, -100, -10, 100), ident="v2")

    result = compute_connections(stretch, (franja_fin, franja_inicio), (end_b, start_line, end_a))
    assert descriptions(result) == [
        CONNECTION_VP_LINK_UNNAMED.format(extremo=CONNECTION_END_START),
        CONNECTION_VP_LINK.format(extremo=CONNECTION_END_END, nombre="Colada del Fin"),
        CONNECTION_IGN_LINK_ONE.format(extremo=CONNECTION_END_START),
        CONNECTION_IGN_LINK_MANY.format(extremo=CONNECTION_END_END, n=2),
    ]
    assert [c.kind for c in result.connections] == [
        "via_pecuaria",
        "via_pecuaria",
        "red_ign",
        "red_ign",
    ]

    # Un elemento que coincide a lo largo no enlaza en ningún extremo, aunque los toque.
    along = red(line((0, 0), (300, 0)), ident="a")
    franja_along = via(rect(-20, -10, 320, 10), name="Vereda Larga")
    only_match = compute_connections(stretch, (franja_along,), (along,))
    assert descriptions(only_match) == [
        CONNECTION_VP_MATCH.format(nombre="Vereda Larga", metros="300"),
        CONNECTION_IGN_MATCH.format(metros="300"),
    ]
    # Si el trazado sigue una línea y en su final arranca otra, se dice la otra.
    with_other = compute_connections(stretch, None, (along, end_a))
    assert descriptions(with_other) == [
        CONNECTION_IGN_MATCH.format(metros="300"),
        CONNECTION_IGN_LINK_ONE.format(extremo=CONNECTION_END_END),
    ]


# --- CA4 ---------------------------------------------------------------------------------
def test_ca4_trazado_de_varias_partes() -> None:
    """CA4. Dado un trazado de varias partes cuando se calculan entonces los extremos son el
    primer punto de la primera parte y el último de la última (`start_end_points` de #289),
    la coincidencia se mide sobre todas las partes y un recorrido continuo no salta de una
    parte a otra (dos trozos de 30 m en partes distintas no suman 50)."""
    network = (red(line((-100, 0), (1000, 0))),)
    # Dos partes contiguas de 30 m sobre la misma línea: no suman 50.
    split: Stretch = (line((0, 0), (30, 0)), line((30, 0), (60, 0)))
    assert not any("Coincide" in d for d in descriptions(compute_connections(split, None, network)))
    # Una sola parte de 60 m sí coincide.
    whole: Stretch = (line((0, 0), (60, 0)),)
    assert descriptions(compute_connections(whole, None, network)) == [
        CONNECTION_IGN_MATCH.format(metros="60")
    ]
    # La coincidencia se mide en todas las partes: la segunda, de 80 m, coincide.
    parts: Stretch = (line((0, 300), (30, 300)), line((100, 0), (180, 0)))
    result = compute_connections(parts, None, network)
    assert descriptions(result) == [CONNECTION_IGN_MATCH.format(metros="80")]

    # Extremos: primer punto de la primera parte y último de la última. El último punto de
    # la primera parte y el primero de la segunda caen junto a vías que no deben enlazar.
    three: Stretch = (
        line((0, 0), (0, 100)),
        line((500, 100), (500, 200)),
        line((1000, 200), (1000, 300)),
    )
    vias = (
        via(rect(-20, -40, -10, 10), name="Al Inicio", ident="1"),
        via(rect(-20, 90, -10, 140), name="Fin De La Primera", ident="2"),
        via(rect(510, 60, 520, 110), name="Inicio De La Segunda", ident="3"),
        via(rect(1010, 290, 1020, 340), name="Al Fin", ident="4"),
    )
    linked = compute_connections(three, vias, None)
    assert descriptions(linked) == [
        CONNECTION_VP_LINK.format(extremo=CONNECTION_END_START, nombre="Al Inicio"),
        CONNECTION_VP_LINK.format(extremo=CONNECTION_END_END, nombre="Al Fin"),
    ]


# --- CA5 ---------------------------------------------------------------------------------
def test_ca5_sin_capas_cercanas_y_capas_no_publicadas() -> None:
    """CA5. Dado un trazado sin ninguna capa cercana (> tolerancias) cuando se calculan
    entonces devuelve la tupla vacía y `missing_layers` vacío; con una capa no publicada
    devuelve `missing_layers` con su identificador; con las dos no publicadas falla con
    `ConnectionsError` que nombra el municipio y no devuelve resultado."""
    stretch: Stretch = (line((0, 0), (300, 0)),)
    far_via = via(rect(0, 100, 300, 120))
    far_red = red(line((0, -100), (300, -100)))

    source = RecordingSource({"vias_pecuarias": (far_via,), "camino_actual": (far_red,)})
    empty = ComputeInventoryConnectionsUseCase(source).execute("28043", stretch)
    assert empty == ConnectionsResult(connections=(), missing_layers=(), names_withheld=0)
    assert source.calls == [("vias_pecuarias", "28043"), ("camino_actual", "28043")]

    only_via = RecordingSource({"vias_pecuarias": (far_via,), "camino_actual": None})
    result = ComputeInventoryConnectionsUseCase(only_via).execute("28043", stretch)
    assert result.connections == ()
    assert result.missing_layers == ("camino_actual",)
    only_red = RecordingSource({"vias_pecuarias": None, "camino_actual": (far_red,)})
    assert ComputeInventoryConnectionsUseCase(only_red).execute(
        "28043", stretch
    ).missing_layers == ("vias_pecuarias",)

    none = RecordingSource({"vias_pecuarias": None, "camino_actual": None})
    with pytest.raises(ConnectionsError) as caught:
        ComputeInventoryConnectionsUseCase(none).execute("28043", stretch)
    assert "28043" in str(caught.value)
    assert "ninguna capa publicada" in str(caught.value)


# --- CA6 ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("offset", "expected"),
    [(14.9, [CONNECTION_IGN_MATCH.format(metros="100")]), (15.1, [])],
)
def test_ca6_frontera_de_distancia(offset: float, expected: list[str]) -> None:
    """CA6. Dado un solape menor de 50 m o una distancia justo por encima de la tolerancia
    (14,9 m frente a 15,1 m; 49 m frente a 51 m; extremo a 24,9 m frente a 25,1 m) cuando se
    calculan entonces se respeta el umbral en los dos lados (pruebas de frontera, con el
    trazado construido con vértices en los puntos de cambio: ver §1.2)."""
    network = (red(line((-500, 0), (500, 0))),)
    stretch: Stretch = (line((0, offset), (100, offset)),)
    result = compute_connections(stretch, None, network)
    matches = [d for d in descriptions(result) if d.startswith("Coincide")]
    assert matches == expected


@pytest.mark.parametrize(("length", "expected"), [(49.0, None), (51.0, "50")])
def test_ca6_frontera_de_solape(length: float, expected: str | None) -> None:
    """CA6 (solape mínimo de 50 m, 49 m frente a 51 m)."""
    network = (red(line((-500, 0), (500, 0))),)
    franja = (via(rect(-500, -10, 500, 10), name="Cañada Ancha"),)
    stretch: Stretch = (line((0, 0), (length, 0)),)
    result = compute_connections(stretch, franja, network)
    matches = [d for d in descriptions(result) if d.startswith("Coincide")]
    if expected is None:
        assert matches == []
    else:
        assert matches == [
            CONNECTION_VP_MATCH.format(nombre="Cañada Ancha", metros=expected),
            CONNECTION_IGN_MATCH.format(metros=expected),
        ]


@pytest.mark.parametrize(("distance", "linked"), [(24.9, True), (25.1, False)])
def test_ca6_frontera_del_extremo(distance: float, linked: bool) -> None:
    """CA6 (extremo a 24,9 m frente a 25,1 m)."""
    stretch: Stretch = (line((0, 0), (200, 0)),)
    network = (red(line((-distance, -100), (-distance, 100))),)
    franja = (via(rect(200 + distance, -50, 230 + distance, 50), name="Colada"),)
    result = compute_connections(stretch, franja, network)
    if linked:
        assert descriptions(result) == [
            CONNECTION_VP_LINK.format(extremo=CONNECTION_END_END, nombre="Colada"),
            CONNECTION_IGN_LINK_ONE.format(extremo=CONNECTION_END_START),
        ]
    else:
        assert result.connections == ()


# --- CA7 ---------------------------------------------------------------------------------
def test_ca7_determinismo_orden_y_tope() -> None:
    """CA7. Dado el mismo trazado y las mismas capas (también con las features del fichero en
    otro orden) cuando se calculan dos veces entonces el resultado es idéntico y el orden es
    el de §1.4; con más entradas de vías pecuarias de las que caben, salen las primeras y una
    última línea `CONNECTION_VP_MORE` con el recuento de las omitidas, las de la red del IGN
    no se pierden y el total nunca pasa de 12."""
    stretch: Stretch = (line((0, 0), (2100, 0)),)
    # 13 vías a lo largo del trazado, cada una en su tramo de 100 m.
    vias = tuple(
        via(rect(i * 160, -10, i * 160 + 100, 10), name=f"Vereda {i:02d}", ident=f"v{i:02d}")
        for i in range(13)
    )
    network = (
        red(line((-10, 0), (1000, 0)), ident="a"),
        red(line((1000, 0), (2110, 0)), ident="b"),
        red(line((0, 5), (0, 300)), ident="c"),  # cruza: no participa y enlaza en el inicio
        red(line((2100, 5), (2100, 300)), ident="d"),
        red(line((2100, -5), (2100, -300)), ident="e"),
    )
    first = compute_connections(stretch, vias, network)
    second = compute_connections(stretch, tuple(reversed(vias)), tuple(reversed(network)))
    assert first == second
    assert compute_connections(stretch, vias, network) == first

    texts = descriptions(first)
    assert len(texts) == MAX_INVENTORY_CONNECTIONS
    road = [c for c in first.connections if c.kind == "red_ign"]
    assert [c.description for c in road] == [
        CONNECTION_IGN_LINK_ONE.format(extremo=CONNECTION_END_START),
        CONNECTION_IGN_MATCH.format(metros="2.100"),
        CONNECTION_IGN_LINK_MANY.format(extremo=CONNECTION_END_END, n=2),
    ]
    livestock = texts[: MAX_INVENTORY_CONNECTIONS - len(road)]
    # 12 − 3 = 9 huecos: 8 vías y la línea final con las 5 omitidas.
    assert livestock[-1] == CONNECTION_VP_MORE.format(n=5)
    names = [re.search(r"«(.+)»", t).group(1) for t in livestock[:-1]]  # type: ignore[union-attr]
    assert names == [f"Vereda {i:02d}" for i in range(8)]  # por posición a lo largo
    assert all(c.kind == "via_pecuaria" for c in first.connections[: len(livestock)])

    # Sin red del IGN caben 11 vías y la línea final.
    no_road = compute_connections(stretch, vias, None)
    assert len(no_road.connections) == 12
    assert no_road.connections[-1].description == CONNECTION_VP_MORE.format(n=2)

    # Orden: dentro de la misma posición, inicio < coincide < fin; y desde el fichero, el
    # orden de las features no cambia nada.
    source = PublishedTrailGeometrySource(SYNTHETIC)
    elements = source.read("vias_pecuarias", "28999")
    assert elements is not None
    s2: Stretch = (line((310, 510), (590, 510)), line((-5, 0), (395, 0)))
    assert compute_connections(s2, elements, None) == compute_connections(
        s2, tuple(reversed(elements)), None
    )


# --- CA8 ---------------------------------------------------------------------------------
def test_ca8_adapter_reproyecta_y_solo_nombre_y_tipo() -> None:
    """CA8. Dado el adapter de lectura y un `site/datos/<capa>/<ine>.geojson` válido en
    EPSG:4326 cuando se lee entonces entrega las geometrías en EPSG:25830 con la posición de
    ida y vuelta dentro de 1 m (se comprueba contra un par de coordenadas conocido del
    fixture) y solo `nombre` y `tipo` (y `nombre` siempre `None` en `camino_actual`);
    cualquier otra propiedad se descarta y no llega al dominio."""
    synthetic = PublishedTrailGeometrySource(SYNTHETIC)
    livestock = synthetic.read("vias_pecuarias", "28999")
    network = synthetic.read("camino_actual", "28999")
    assert livestock is not None and network is not None
    first = livestock[0]
    assert isinstance(first.shape, Geometry)
    assert first.shape.srid == 25830
    x, y = first.shape.rings[0][0]
    assert math.hypot(x - X0, y - Y0) < 1.0
    assert to_lonlat(((x, y),)) == [[-3.469045, 40.064306]]
    assert (first.identifier, first.name, first.trail_type) == (
        "28999-01",
        "Cañada sintética del Norte",
        "Cañada",
    )
    multi = livestock[1].shape
    assert isinstance(multi, Geometry) and len(multi.rings) == 2
    assert {f.name for f in network} == {None}
    assert all(isinstance(f.shape, MultiLineGeometry) for f in network)
    assert len(network[1].shape.lines) == 2  # type: ignore[union-attr]
    # Ningún campo para otras propiedades.
    fields = set(ConnectionLayerElement.__dataclass_fields__)
    assert fields == {"layer", "identifier", "name", "trail_type", "shape"}
    for element in (*livestock, *network):
        assert "propiedad sintética a descartar" not in repr(element)
        assert "2020-01-01" not in repr(element)

    # Par conocido del extracto real: primer vértice de la Cañada de la Alameda.
    real = PublishedTrailGeometrySource(REAL).read("vias_pecuarias", "28043")
    assert real is not None and len(real) == 1
    rx, ry = real[0].shape.rings[0][0]  # type: ignore[union-attr]
    assert math.hypot(rx - 458442.674, ry - 4432703.195) < 1.0
    assert to_lonlat(((rx, ry),)) == [[-3.487158, 40.043538]]
    assert real[0].name == "Cañada de la Alameda"
    roads = PublishedTrailGeometrySource(REAL).read("camino_actual", "28043")
    assert roads is not None and len(roads) == 16
    assert PublishedTrailGeometrySource(REAL).read("camino_actual", "28044") is None


# --- CA9 ---------------------------------------------------------------------------------
def _copy(tmp_path: Path) -> Path:
    target = tmp_path / "datos"
    shutil.copytree(SYNTHETIC, target)
    return target


def _mutate(root: Path, layer: str, change: object) -> Path:
    path = root / layer / "28999.geojson"
    if isinstance(change, str):
        path.write_text(change, encoding="utf-8")
        return path
    document = json.loads(path.read_text(encoding="utf-8"))
    assert callable(change)
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _hole(document: dict) -> None:  # type: ignore[type-arg]
    rings = document["features"][0]["geometry"]["coordinates"]
    outer = rings[0]
    lon0, lat0 = outer[0]
    rings.append(
        [
            [lon0 + 0.0001, lat0 + 0.00005],
            [lon0 + 0.0002, lat0 + 0.00005],
            [lon0 + 0.0002, lat0 + 0.0001],
            [lon0 + 0.0001, lat0 + 0.00005],
        ]
    )


def _titular(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][1]["properties"]["procedencia"]["titular"] = SENTINEL


def _out_of_range(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["geometry"]["coordinates"][0][1] = [200.0, 40.0]


def _metric_coordinates(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["geometry"]["coordinates"] = [
        [460000.0, 4435000.0],
        [460100.0, 4435000.0],
    ]


def _line_in_livestock(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["geometry"] = {
        "type": "LineString",
        "coordinates": [[-3.4, 40.0], [-3.41, 40.0]],
    }


def _polygon_in_network(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["geometry"] = {
        "type": "Polygon",
        "coordinates": [[[-3.4, 40.0], [-3.41, 40.0], [-3.41, 40.01], [-3.4, 40.0]]],
    }


def _point(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["geometry"] = {"type": "Point", "coordinates": [-3.4, 40.0]}


def _name_not_text(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["properties"]["nombre"] = {"x": SENTINEL}


def _owner_nested(document: dict) -> None:  # type: ignore[type-arg]
    document["features"][0]["properties"]["procedencia"] = {"datos": [{"Propietario": SENTINEL}]}


@pytest.mark.parametrize(
    ("layer", "change", "reason"),
    [
        ("vias_pecuarias", "{ no es json " + SENTINEL, "no se puede leer"),
        ("vias_pecuarias", _hole, "polígono con huecos no admitido"),
        ("camino_actual", _titular, "propiedad no admitida «titular»"),
        ("vias_pecuarias", _owner_nested, "propiedad no admitida «Propietario»"),
        ("vias_pecuarias", _out_of_range, "fuera de EPSG:4326"),
        ("camino_actual", _metric_coordinates, "fuera de EPSG:4326"),
        ("vias_pecuarias", _line_in_livestock, "una vía pecuaria debe ser un polígono"),
        ("camino_actual", _polygon_in_network, "debe ser una línea"),
        ("camino_actual", _point, "tipo de geometría no admitido"),
        ("vias_pecuarias", _name_not_text, "«nombre» no es un texto"),
    ],
)
def test_ca9_fichero_no_valido(tmp_path: Path, layer: str, change: object, reason: str) -> None:
    """CA9. Dado un fichero publicado ilegible, con CRS o geometría no válidos, con un
    polígono con huecos, o con una propiedad (también anidada) cuyo nombre sea de titularidad
    o de referencia catastral (`forbidden_property_keys`) cuando se lee entonces lanza
    `PublishedLayerFileError` con la ruta y el motivo, sin repetir el valor rechazado
    (lección de #168)."""
    root = _copy(tmp_path)
    path = _mutate(root, layer, change)
    with pytest.raises(PublishedLayerFileError) as caught:
        PublishedTrailGeometrySource(root).read(layer, "28999")  # type: ignore[arg-type]
    message = str(caught.value)
    assert str(path) in message
    assert reason in message
    assert SENTINEL not in message


def test_ca9_procedencia_no_valida(tmp_path: Path) -> None:
    """CA9 (procedencia de otra capa o no redistribuible: lo comprueba el lector de #213)."""
    root = _copy(tmp_path)
    sidecar = root / "vias_pecuarias" / "28999.geojson.procedencia.json"
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["redistribucion"] = "solo_uso_interno"
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PublishedLayerFileError, match="redistribución"):
        PublishedTrailGeometrySource(root).read("vias_pecuarias", "28999")


# --- CA10 --------------------------------------------------------------------------------
GOOD: Stretch = (line((0, 0), (100, 0)),)


@pytest.mark.parametrize(
    ("municipality", "stretch", "field"),
    [
        ("28043", (((X0, Y0),),), "trazado, parte 1"),
        ("28043", (), "trazado"),
        ("28043", (line((0, 0), (10, 0)), ((X0, Y0),)), "trazado, parte 2"),
        ("28043", (((X0, Y0), (math.nan, Y0)),), "trazado, parte 1, punto 2"),
        ("28043", (((X0, Y0), (X0, math.inf)),), "trazado, parte 1, punto 2"),
        ("28043", (((X0, Y0), (True, Y0)),), "trazado, parte 1, punto 2"),
        ("28043", (((-3.48, 40.04), (-3.47, 40.05)),), "trazado, parte 1, punto 1"),
        ("28043", (((X0, Y0), (987654321.5, Y0)),), "trazado, parte 1, punto 2"),
        ("28043", (((X0, Y0), (X0, Y0, 3.0)),), "trazado, parte 1, punto 2"),
        ("28043", [[(X0, Y0), (X0 + 1, Y0)]], "trazado"),
        ("2804", GOOD, "municipio"),
        ("28O43", GOOD, "municipio"),
        ("２８０４３", GOOD, "municipio"),
        (28043, GOOD, "municipio"),
        (SENTINEL, GOOD, "municipio"),
    ],
)
def test_ca10_entrada_no_valida_sin_leer_capas(
    municipality: object, stretch: object, field: str
) -> None:
    """CA10. Dado un trazado con una parte de menos de 2 puntos, coordenadas no finitas o
    `bool`, fuera del rango de EPSG:25830 de #289, sin partes, o un código de municipio no
    válido cuando se calcula entonces lanza `ConnectionsError` con campo y motivo, sin
    repetir el valor y **sin leer ninguna capa** (el doble del port no registra llamadas)."""
    source = RecordingSource({"vias_pecuarias": (), "camino_actual": ()})
    with pytest.raises(ConnectionsError) as caught:
        ComputeInventoryConnectionsUseCase(source).execute(municipality, stretch)  # type: ignore[arg-type]
    assert caught.value.field == field
    assert caught.value.reason
    message = str(caught.value)
    for forbidden in (SENTINEL, "987654321", "nan", "inf", "True", "28O43", "２８０４３", "-3.48"):
        assert forbidden not in message
    assert source.calls == []


# --- CA11 --------------------------------------------------------------------------------
def _assert_clean(texts: list[str]) -> None:
    for text in texts:
        assert not banned_words_in(text), text
        assert not CADASTRAL_REFERENCE_RE.search(text), text
        assert not has_cadastral_reference_shape(text), text


@pytest.mark.parametrize(
    "bad_name",
    [
        "Vereda del titular de la finca",
        "Cañada 0000000AA0000A",
        "Colada " + "muy " * 60 + "larga",
    ],
)
def test_ca11_nombre_que_no_pasa_sale_como_una_via_pecuaria(bad_name: str) -> None:
    """CA11. Dado cualquier resultado cuando se inspeccionan sus textos entonces ninguno
    contiene una palabra de `banned_words_in`, la forma de una referencia catastral ni un
    nombre propio salvo el de la vía pecuaria tomado de la capa; un nombre de vía que no
    pasaría la validación de `InventoryConnection` (palabra vetada, forma de referencia
    catastral o descripción de más de 200 caracteres) sale como «una vía pecuaria» y suma en
    `names_withheld`; y los textos fijos están en `CONNECTION_TEXTS` con
    `CONNECTION_TEXT_VALIDATION = None` y su huella `compute_connection_text_hash()`,
    listados en el ADR como «a revisar por el fundador»."""
    stretch: Stretch = (line((0, 0), (300, 0)),)
    matching = via(rect(-20, -10, 320, 10), name=bad_name, ident="m")
    linking = via(rect(320, -50, 340, 50), name=bad_name, ident="l")
    result = compute_connections(stretch, (matching,), None)
    assert descriptions(result) == [CONNECTION_VP_MATCH_UNNAMED.format(metros="300")]
    assert result.names_withheld == 1
    linked = compute_connections(stretch, (linking,), None)
    assert descriptions(linked) == [CONNECTION_VP_LINK_UNNAMED.format(extremo=CONNECTION_END_END)]
    assert linked.names_withheld == 1
    for text in descriptions(result) + descriptions(linked):
        assert bad_name not in text
    _assert_clean(descriptions(result) + descriptions(linked))


def test_ca11_textos_fijos_huella_y_adr() -> None:
    """CA11 (textos fijos, huella, ADR y textos limpios en los resultados del extracto real)."""
    assert CONNECTION_TEXTS == {
        "CONNECTION_VP_MATCH": CONNECTION_VP_MATCH,
        "CONNECTION_VP_MATCH_UNNAMED": CONNECTION_VP_MATCH_UNNAMED,
        "CONNECTION_IGN_MATCH": CONNECTION_IGN_MATCH,
        "CONNECTION_VP_LINK": CONNECTION_VP_LINK,
        "CONNECTION_VP_LINK_UNNAMED": CONNECTION_VP_LINK_UNNAMED,
        "CONNECTION_IGN_LINK_ONE": CONNECTION_IGN_LINK_ONE,
        "CONNECTION_IGN_LINK_MANY": CONNECTION_IGN_LINK_MANY,
        "CONNECTION_END_START": CONNECTION_END_START,
        "CONNECTION_END_END": CONNECTION_END_END,
        "CONNECTION_VP_MORE": CONNECTION_VP_MORE,
        "CONNECTION_VP_MORE_ONE": CONNECTION_VP_MORE_ONE,
    }
    # Visto bueno del fundador (#277) con dos cambios: los extremos y la variante singular.
    assert CONNECTION_END_START == "extremo inicial"
    assert CONNECTION_END_END == "extremo final"
    assert CONNECTION_VP_MORE_ONE == "Y 1 coincidencia o conexión más con vías pecuarias"
    digest = compute_connection_text_hash()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert CONNECTION_TEXT_VALIDATION is not None
    assert CONNECTION_TEXT_VALIDATION.text_hash == digest
    assert CONNECTION_TEXT_VALIDATION.validated_by_founder == date(2026, 11, 29)
    assert CONNECTION_TEXT_VALIDATION.validation_url == (
        "https://github.com/murcialito/paso-comun/pull/376#issuecomment-7259191040"
    )
    InventoryConnection(kind="via_pecuaria", description=CONNECTION_VP_MORE_ONE)

    # Los textos sin nombre nunca fallan, ni con los números más largos.
    for word in (CONNECTION_END_START, CONNECTION_END_END):
        for text in (
            CONNECTION_VP_LINK_UNNAMED.format(extremo=word),
            CONNECTION_IGN_LINK_ONE.format(extremo=word),
            CONNECTION_IGN_LINK_MANY.format(extremo=word, n=10**6),
        ):
            InventoryConnection(kind="red_ign", description=text)
    for metros in ("50", "1.000.000.000"):
        for template in (CONNECTION_VP_MATCH_UNNAMED, CONNECTION_IGN_MATCH):
            InventoryConnection(kind="via_pecuaria", description=template.format(metros=metros))
    InventoryConnection(kind="via_pecuaria", description=CONNECTION_VP_MORE.format(n=10**6))
    _assert_clean(
        [
            t.format(nombre="X", metros="50", extremo="inicio", n=2)
            for t in CONNECTION_TEXTS.values()
        ]
    )

    adrs = [p for p in (ROOT / "docs/adr").glob("*.md") if "Historias: #292" in p.read_text()]
    assert len(adrs) == 1, adrs
    adr = adrs[0].read_text(encoding="utf-8")
    assert "visto bueno del fundador" in adr
    assert CONNECTION_TEXT_VALIDATION.validation_url in adr
    assert "CONNECTION_TEXT_VALIDATION" in adr
    assert "compute_connection_text_hash()" in adr
    assert digest in adr
    for name, literal in CONNECTION_TEXTS.items():
        assert f"| `{name}` | {literal} |" in adr, name
    numbers = [p.name[:4] for p in (ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md")]
    assert len(numbers) == len(set(numbers))

    # En datos reales: solo sale el nombre de la vía tomado de la capa.
    source = PublishedTrailGeometrySource(REAL)
    vias = source.read("vias_pecuarias", "28043")
    roads = source.read("camino_actual", "28043")
    assert vias is not None and roads is not None
    for road in roads:
        stretch: Stretch = (road.shape.lines[0],)  # type: ignore[union-attr]
        texts = descriptions(compute_connections(stretch, vias, roads))
        _assert_clean(texts)
        for text in texts:
            quoted = re.findall(r"«(.+?)»", text)
            assert quoted in ([], ["Cañada de la Alameda"]), text


# --- CA12 --------------------------------------------------------------------------------
def _imports(module: str) -> set[str]:
    path = ROOT / "src" / Path(*module.split(".")).with_suffix(".py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_ca12_capas_y_documentacion() -> None:
    """CA12. Dado el repo cuando se ejecuta `lint-imports` y mypy estricto entonces pasan:
    dominio solo con stdlib, caso de uso solo con `ports` y `domain`, pyproj solo en el
    adapter, sin red ni PostGIS en ningún test; `CLAUDE.md` documenta que el caso de uso no
    tiene comando propio y que lo consume #192."""
    stdlib = {"dataclasses", "datetime", "hashlib", "math", "re", "typing"}
    domain = _imports("parcel_intel.domain.inventory_connections")
    assert {m for m in domain if not m.startswith("parcel_intel.")} <= stdlib
    assert all(m.startswith("parcel_intel.domain.") for m in domain if m.startswith("parcel_intel"))
    application = _imports("parcel_intel.application.compute_inventory_connections")
    assert all(
        m.startswith(("parcel_intel.domain.", "parcel_intel.ports.")) for m in application
    ), application
    port = _imports("parcel_intel.ports.published_trail_layers")
    assert all(
        m == "typing" or m.startswith(("parcel_intel.domain.", "parcel_intel.ports.")) for m in port
    ), port
    adapter = _imports("parcel_intel.adapters.published_layers.trail_geometry_source")
    assert "pyproj" not in adapter  # la reproyección sigue en projection.py
    assert "pyproj" in _imports("parcel_intel.adapters.published_layers.projection")
    for module in (domain, application, port, adapter):
        assert not {"urllib.request", "requests", "httpx", "psycopg", "socket"} & module

    claude = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "#292" in claude
    note = next(line for line in claude.splitlines() if "#292" in line)
    assert "no tiene comando propio" in note
    assert "#192" in note


# --- CA13 --------------------------------------------------------------------------------
def test_ca13_cruzar_una_canada_no_es_coincidir() -> None:
    """CA13 (nuevo, arquitecto). Dado un trazado que **cruza** en perpendicular una vía
    pecuaria publicada de 75 m de ancho (cañada) cuando se calculan entonces no devuelve
    ninguna coincidencia con ella, aunque más de 50 m del trazado caigan dentro de la
    franja; el mismo trazado girado para ir a lo largo de la franja sí coincide."""
    canada = via(rect(0, 0, 1000, 75), name="Cañada Real Ancha")
    crossing: Stretch = (line((500, -100), (500, 175)),)
    assert compute_connections(crossing, (canada,), None).connections == ()
    # 75 m dentro de la franja (más de 50) y 105 m a ≤ 15 m: sin la condición de dirección
    # habría salido «unos 100 m».
    along: Stretch = (line((362.5, 37.5), (637.5, 37.5)),)
    assert descriptions(compute_connections(along, (canada,), None)) == [
        CONNECTION_VP_MATCH.format(nombre="Cañada Real Ancha", metros="280")
    ]
    # Girado 45°: tampoco va paralelo.
    diagonal: Stretch = (line((400, -50), (575, 125)),)
    assert compute_connections(diagonal, (canada,), None).connections == ()


# --- CA14 --------------------------------------------------------------------------------
REAL_LINE_ID = "280430189506"
REAL_ORACLE_M = 898.62  # shapely, fijado al escribir el test (lección 0017)


def test_ca14_extracto_real_contra_shapely() -> None:
    """CA14 (nuevo, arquitecto). Dado el fixture con un extracto real de las capas publicadas
    de 28043 (§4) y un trazado sintético dibujado sobre una de sus líneas de la red del IGN
    cuando se calculan entonces la longitud coincidente que da el caso de uso es la que da un
    control independiente con shapely (`intersection` del trazado con el `buffer(15)` de la
    línea), redondeada a 10 m; el número se fija en el test (lección 0017)."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    source = PublishedTrailGeometrySource(REAL)
    roads = source.read("camino_actual", "28043")
    assert roads is not None
    target = next(r for r in roads if r.identifier == REAL_LINE_ID)
    points = target.shape.lines[0]  # type: ignore[union-attr]
    # Trazado sintético: la línea real y 100 m más en la dirección de su último segmento.
    (x1, y1), (x2, y2) = points[-2], points[-1]
    step = math.hypot(x2 - x1, y2 - y1)
    stretch: Stretch = ((*points, (x2 + (x2 - x1) / step * 100, y2 + (y2 - y1) / step * 100)),)

    trail = LineString(stretch[0])
    oracle = trail.intersection(LineString(points).buffer(15)).length
    union = unary_union([LineString(r.shape.lines[0]) for r in roads])  # type: ignore[union-attr]
    assert oracle == pytest.approx(REAL_ORACLE_M, abs=0.01)
    assert trail.intersection(union.buffer(15)).length == pytest.approx(REAL_ORACLE_M, abs=0.01)

    result = ComputeInventoryConnectionsUseCase(source).execute("28043", stretch)
    matches = [c for c in result.connections if c.kind == "red_ign" and "Coincide" in c.description]
    assert [c.description for c in matches] == [CONNECTION_IGN_MATCH.format(metros="900")]
    assert round(oracle / 10) * 10 == 900
    assert result.missing_layers == ()
