"""Tests unitarios de `domain/inventory_connections.py` (historia #292). Geometría sintética."""

from decimal import ROUND_HALF_UP, Decimal

import pytest

from parcel_intel.domain.dossier_inventory import Stretch
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.inventory_connections import (
    CONNECTION_END_END,
    CONNECTION_END_START,
    CONNECTION_IGN_LINK_ONE,
    CONNECTION_IGN_MATCH,
    CONNECTION_VP_LINK,
    CONNECTION_VP_MATCH,
    ConnectionLayerElement,
    ConnectionsError,
    compute_connections,
    connection_text_fingerprint,
    format_rounded_length,
)

X0, Y0 = 460_000.0, 4_435_000.0


def line(*points: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    return tuple((X0 + x, Y0 + y) for x, y in points)


def rect(x1: float, y1: float, x2: float, y2: float) -> tuple[tuple[float, float], ...]:
    return line((x1, y1), (x2, y1), (x2, y2), (x1, y2))


def via(
    ring: tuple[tuple[float, float], ...], name: str | None, ident: str
) -> ConnectionLayerElement:
    return ConnectionLayerElement(
        "vias_pecuarias", ident, name, None, Geometry(rings=(ring,), srid=25830)
    )


def red(*lines: tuple[tuple[float, float], ...]) -> ConnectionLayerElement:
    return ConnectionLayerElement(
        "camino_actual", None, None, None, MultiLineGeometry(lines=lines, srid=25830)
    )


def test_redondeo_a_10_m_con_punto_de_miles() -> None:
    for tenths in range(0, 30000, 5):
        value = tenths / 10
        expected = int((Decimal(tenths) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)) * 10
        assert format_rounded_length(value) == f"{expected:,}".replace(",", "."), value
    assert format_rounded_length(1234.0) == "1.230"
    assert format_rounded_length(1235.0) == "1.240"


@pytest.mark.parametrize(
    ("layer", "shape", "reason"),
    [
        (
            "vias_pecuarias",
            MultiLineGeometry(lines=(line((0, 0), (1, 0)),), srid=25830),
            "superficie",
        ),
        ("camino_actual", Geometry(rings=(rect(0, 0, 1, 1),), srid=25830), "línea"),
        ("camino_actual", MultiLineGeometry(lines=(line((0, 0), (1, 0)),), srid=4326), "25830"),
        ("camino_actual", MultiLineGeometry(lines=(line((0, 0)),), srid=25830), "medible"),
        ("otra", MultiLineGeometry(lines=(line((0, 0), (1, 0)),), srid=25830), "capa admitida"),
    ],
)
def test_elemento_no_valido(layer: str, shape: object, reason: str) -> None:
    with pytest.raises(ConnectionsError, match=reason):
        ConnectionLayerElement(layer, None, None, None, shape)  # type: ignore[arg-type]


def test_linea_degenerada_no_cubre_pero_enlaza() -> None:
    stretch: Stretch = (line((0, 0), (100, 0)),)
    degenerate = red(line((0, 10), (0, 10)))
    assert [
        c.description for c in compute_connections(stretch, None, (degenerate,)).connections
    ] == [CONNECTION_IGN_LINK_ONE.format(extremo=CONNECTION_END_START)]


def test_trazado_cerrado_da_las_dos_entradas() -> None:
    stretch: Stretch = (line((0, 0), (100, 0), (100, 100), (0, 0)),)
    franja = via(rect(-30, -10, -15, 10), "Colada Cerrada", "1")
    result = compute_connections(stretch, (franja,), None)
    assert [c.description for c in result.connections] == [
        CONNECTION_VP_LINK.format(extremo=CONNECTION_END_START, nombre="Colada Cerrada"),
        CONNECTION_VP_LINK.format(extremo=CONNECTION_END_END, nombre="Colada Cerrada"),
    ]


def test_vias_con_el_mismo_nombre_normalizado_son_un_grupo() -> None:
    stretch: Stretch = (line((0, 0), (400, 0)),)
    a = via(rect(-20, -10, 190, 10), "Vereda  del   Cristo", "b")
    b = via(rect(190, -10, 420, 10), "Vereda del Cristo", "a")
    result = compute_connections(stretch, (a, b), None)
    # Una sola entrada. En la unión de las dos piezas se pierden ~10 m a cada lado: el borde
    # más cercano es la tapa, perpendicular (límite anotado en el ADR 0076).
    assert [c.description for c in result.connections] == [
        CONNECTION_VP_MATCH.format(nombre="Vereda del Cristo", metros="380")
    ]


def test_dos_vias_sin_nombre_son_grupos_distintos() -> None:
    stretch: Stretch = (line((0, 0), (400, 0)),)
    a = via(rect(-20, -10, 190, 10), None, "a")
    b = via(rect(200, -10, 420, 10), None, "b")
    result = compute_connections(stretch, (a, b), None)
    assert len(result.connections) == 2


def test_el_angulo_inclusivo_de_30_grados() -> None:
    import math

    network = (red(line((-500, 0), (500, 0))),)
    for degrees, matches in ((29.0, True), (30.0, True), (31.0, False)):
        r = math.radians(degrees)
        stretch: Stretch = (((X0, Y0), (X0 + 100 * math.cos(r), Y0 + 100 * math.sin(r))),)
        # Franja ancha: el trazado entero va dentro y su borde más cercano es el horizontal,
        # así que solo decide el ángulo. Con la línea del IGN solo los primeros ~30 m quedan
        # a ≤ 15 m: nunca coincide.
        franja = via(rect(-500, -200, 500, 200), "Ancha", "x")
        texts = [
            c.description for c in compute_connections(stretch, (franja,), network).connections
        ]
        assert any(t.startswith("Coincide con la vía") for t in texts) is matches, degrees
        assert not any(t == CONNECTION_IGN_MATCH.format(metros="100") for t in texts)


def test_elemento_de_otra_capa_se_rechaza() -> None:
    stretch: Stretch = (line((0, 0), (100, 0)),)
    with pytest.raises(ConnectionsError, match="no es de esta capa"):
        compute_connections(stretch, (red(line((0, 0), (1, 0))),), None)


def test_las_dos_capas_ausentes() -> None:
    with pytest.raises(ConnectionsError) as caught:
        compute_connections((line((0, 0), (100, 0)),), None, None)
    assert caught.value.field == "capas"


def test_huella_canonica_ordenada() -> None:
    keys = [line.split("|", 1)[0] for line in connection_text_fingerprint().splitlines()]
    assert keys == sorted(keys)
    assert len(keys) == 11


def test_textos_aprobados_redactan_los_extremos() -> None:
    """Visto bueno del fundador (#277): «En el extremo inicial/final conecta…»."""
    stretch: Stretch = (line((0, 0), (300, 0)),)
    network = (red(line((0, 5), (0, 300))), red(line((300, 5), (300, 300))))
    texts = [c.description for c in compute_connections(stretch, None, network).connections]
    assert texts == [
        "En el extremo inicial conecta con un trazado sin asfaltar de la red del IGN",
        "En el extremo final conecta con un trazado sin asfaltar de la red del IGN",
    ]
