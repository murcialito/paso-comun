"""Historia #1074: regla del ángulo con contrapartes poligonales (Catastro): dirección de paso del
polígono (hija de #1039, ADR 0178). Los docstrings copian el criterio literal.
"""

# ruff: noqa: E501

import ast
import math
from pathlib import Path

import pytest

from parcel_intel.domain import polygon_direction
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    SourceRef,
    TrailComparison,
    TrailRef,
    compare_trail_versions,
)
from parcel_intel.domain.discrepancy_criterion import (
    COVER_POLYGON_DIRECTION_MIN_COHERENCE,
    COVER_POLYGON_DIRECTION_RADIUS_M,
    CRITERION,
    SourceKind,
)
from parcel_intel.domain.geometry import Geometry, Point, Ring
from parcel_intel.domain.polygon_direction import polygon_pass_direction
from tests.trail_factories import line_shape, make_provenance, strip_shape

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ADR_0177 = next((ROOT / "docs" / "adr").glob("0177-*.md"))
ADR_0178 = (
    ROOT
    / "docs/adr/0178-direccion-de-paso-de-un-poligono-en-la-regla-del-angulo-criterio-de-discrepancia-5.md"
)


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(kind=kind, provenance=make_provenance(kind), data_date=None)


VIA = _source("via_pecuaria_oficial")
IGN = _source("ign_red_transporte")
CATASTRO = _source("catastro_vt")


def _strip() -> ComparableTrail:
    """Franja de vía pecuaria de 400 × 30 m: su eje corre en x."""
    return ComparableTrail(TrailRef("VP-1", VIA), strip_shape(0.0, 0.0, 400.0, 30.0))


def _polygon(points: list[Point]) -> Geometry:
    return Geometry(rings=((*points, points[0]),), srid=25830)


def _rect(cx: float, cy: float, length: float, width: float, angle_deg: float) -> Geometry:
    a = math.radians(angle_deg)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    hl, hw = length / 2.0, width / 2.0
    return _polygon(
        [
            (cx - hl * ux - hw * nx, cy - hl * uy - hw * ny),
            (cx + hl * ux - hw * nx, cy + hl * uy - hw * ny),
            (cx + hl * ux + hw * nx, cy + hl * uy + hw * ny),
            (cx - hl * ux + hw * nx, cy - hl * uy + hw * ny),
        ]
    )


def _cross(cx: float, cy: float, length: float, width: float, angle_deg: float) -> Geometry:
    """Cruce en X de dos caminos de `width` m (anillo único en cruz), girado `angle_deg`."""
    a = math.radians(angle_deg)
    ux, uy = math.cos(a), math.sin(a)
    h, half = width / 2.0, length / 2.0
    local = [
        (half, -h), (half, h), (h, h), (h, half), (-h, half), (-h, h),
        (-half, h), (-half, -h), (-h, -h), (-h, -half), (h, -half), (h, -h),
    ]  # fmt: skip
    return _polygon([(cx + x * ux - y * uy, cy + x * uy + y * ux) for x, y in local])


def _arc(cx: float, cy: float, radius: float, width: float, start: float, end: float) -> Geometry:
    """Sector de corona de `width` m de ancho en torno a `radius`, de `start` a `end` grados."""
    steps = 90
    angles = [math.radians(start + (end - start) * i / steps) for i in range(steps + 1)]
    outer = [
        (cx + (radius + width / 2) * math.cos(t), cy + (radius + width / 2) * math.sin(t))
        for t in angles
    ]
    inner = [
        (cx + (radius - width / 2) * math.cos(t), cy + (radius - width / 2) * math.sin(t))
        for t in reversed(angles)
    ]
    return _polygon(outer + inner)


def _catastro(shape: Geometry) -> ComparableTrail:
    return ComparableTrail(TrailRef("9001", CATASTRO), shape)


def _versus(shape: Geometry) -> TrailComparison:
    return compare_trail_versions(_strip(), CATASTRO, [_catastro(shape)])


def _angle_between(u: Point, angle_rad: float) -> float:
    cos = abs(u[0] * math.cos(angle_rad) + u[1] * math.sin(angle_rad))
    return math.degrees(math.acos(min(1.0, cos)))


def test_ca1_poligono_que_cruza_no_cubre() -> None:
    """CA1. Con una contraparte poligonal alargada que **cruza** el eje (p. ej. a 90°), las muestras del cruce no cuentan como cubiertas por esa contraparte, igual que con una contraparte lineal."""
    crossing = _versus(_rect(200.0, 15.0, 80.0, 6.0, 90.0))
    assert crossing.previous is not None and crossing.previous.kind == "SOLAPE"
    assert crossing.current is not None and crossing.current.kind == "AUSENTE_EN_FUENTE"
    # Igual que con una contraparte lineal del mismo trazado.
    as_line = compare_trail_versions(
        _strip(),
        CATASTRO,
        [ComparableTrail(TrailRef("9002", CATASTRO), line_shape((200.0, -25.0), (200.0, 55.0)))],
    )
    assert as_line.current is not None and as_line.current.kind == "AUSENTE_EN_FUENTE"
    # Junto a un camino alineado, el cruce ya no cubre: el SOLAPE crece.
    aligned = _rect(150.0, 15.0, 300.0, 6.0, 0.0)
    both = Geometry(rings=(*aligned.rings, *_rect(350.0, 15.0, 80.0, 6.0, 90.0).rings), srid=25830)
    result = _versus(both)
    assert result.current is not None and result.previous is not None
    assert result.current.kind == result.previous.kind == "SOLAPE"
    assert (
        result.current.measurement("longitud_no_coincidente_m")
        > result.previous.measurement("longitud_no_coincidente_m") + 10.0
    )
    # A 45° (≤ 60°) sigue cubriendo: el @5 es el @4.
    oblique = _versus(_rect(200.0, 15.0, 80.0, 6.0, 45.0))
    assert oblique.current is not None and oblique.previous is not None
    assert oblique.current.kind == oblique.previous.kind
    assert oblique.current.measurement("longitud_no_coincidente_m") == oblique.previous.measurement(
        "longitud_no_coincidente_m"
    )


def test_ca2_poligono_alineado_cubre_sin_solape_falso() -> None:
    """CA2. Con una contraparte poligonal alargada **alineada** con el eje (también un polígono comparado consigo mismo, con las muestras dentro a distancia 0), las muestras cuentan como cubiertas: no aparece SOLAPE falso. Los tests de aceptación de las historias 14, 31, 221, 542 y 846 siguen en verde sin tocarlos."""
    aligned = _versus(_rect(200.0, 15.0, 400.0, 6.0, 0.0))
    assert aligned.current is None and aligned.previous is None
    itself = _versus(_strip().shape)  # type: ignore[arg-type]
    assert itself.current is None and itself.previous is None
    # Un polígono consigo mismo da la misma dirección a los dos lados, bit a bit.
    shape = _strip().shape
    assert isinstance(shape, Geometry)
    for point in ((1.0, 1.0), (200.0, 15.0), (399.0, 29.0)):
        assert polygon_pass_direction(point, shape) == polygon_pass_direction(point, shape)


def test_ca3_direccion_determinista_local_y_stdlib() -> None:
    """CA3. La dirección de paso de un polígono se define de forma determinista y local (decisión del diseño, p. ej. el eje largo de la parte o tramo del polígono junto a la muestra, no el borde más cercano), en `domain/` y solo con la stdlib."""
    source = Path(polygon_direction.__file__).read_text(encoding="utf-8")
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    assert all(m in {"math", "functools"} or m.startswith("parcel_intel.domain.") for m in modules)
    assert "/domain/" in Path(polygon_direction.__file__).as_posix()
    assert COVER_POLYGON_DIRECTION_RADIUS_M == 25.0
    assert COVER_POLYGON_DIRECTION_MIN_COHERENCE == 0.5
    # Local: junto al remate de una franja de 30 m manda el eje largo, no el borde más cercano.
    shape = _strip().shape
    assert isinstance(shape, Geometry)
    # En la propia punta no hay dirección clara (None), y nunca la del remate.
    for x in (370.0, 385.0, 399.0):
        near_head = polygon_pass_direction((x, 15.0), shape)
        assert near_head is None or _angle_between(near_head, 0.0) < 45.0
    along = polygon_pass_direction((370.0, 15.0), shape)
    assert along is not None and _angle_between(along, 0.0) < 1e-9
    # Determinista: mismo punto y forma, mismo resultado.
    assert polygon_pass_direction((123.0, 7.0), shape) == polygon_pass_direction(
        (123.0, 7.0), shape
    )


def test_ca4_sin_excepcion_y_adr() -> None:
    """CA4. Se quita la excepción de los polígonos y la frase que se añadió al ADR 0177 §1 en la PR #1064, y el ADR recoge la regla para polígonos (enmienda del ADR 0177 o un ADR nuevo, a decidir en el diseño). La versión del criterio solo cambia si el diseño lo justifica."""
    code = (ROOT / "src/parcel_intel/domain/discrepancy.py").read_text(encoding="utf-8")
    assert "isinstance(candidate, Geometry) or" not in code
    adr_0177 = ADR_0177.read_text(encoding="utf-8")
    assert "La regla solo se aplica cuando la contraparte más cercana es una línea" not in adr_0177
    assert "Con una contraparte poligonal, la dirección se mide como dice el ADR 0178." in adr_0177
    assert "Enmendado por: ADR 0178 (#1074)" in adr_0177
    adr_0178 = ADR_0178.read_text(encoding="utf-8")
    assert "COVER_POLYGON_DIRECTION_RADIUS_M" in adr_0178
    assert "COVER_POLYGON_DIRECTION_MIN_COHERENCE" in adr_0178
    assert (CRITERION.identifier, CRITERION.version) == ("discrepancia_trazados", 5)


def test_ca5_un_test_por_criterio() -> None:
    """CA5. Un test de aceptación por criterio en `tests/acceptance/test_historia_<n>.py`. mypy, ruff y lint-imports en verde."""
    names = {
        node.name
        for node in ast.walk(ast.parse(Path(__file__).read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef)
    }
    for k in range(1, 9):
        assert any(name.startswith(f"test_ca{k}_") for name in names)


def test_ca6_direccion_local_en_un_arco() -> None:
    """CA6. **Dirección local en un polígono curvo.** Con un camino poligonal en arco (p. ej. un sector de corona de 6 m de ancho y radio 200 m), `polygon_pass_direction` en varios puntos del arco forma menos de 5° con la tangente del arco en ese punto. Con una muestra a 90° del arco que cruza, la muestra se descarta. El resultado no cambia al invertir el sentido del anillo ni al rotar su vértice de partida."""
    arc = _arc(0.0, 0.0, 200.0, 6.0, 0.0, 90.0)
    ring: Ring = arc.rings[0]
    open_ring = list(ring[:-1])
    reversed_arc = _polygon(list(reversed(open_ring)))
    rotated_arc = _polygon(open_ring[37:] + open_ring[:37])
    for degrees in (15.0, 30.0, 45.0, 60.0, 75.0):
        t = math.radians(degrees)
        for radius in (199.0, 200.0, 202.0, 205.0):
            point = (radius * math.cos(t), radius * math.sin(t))
            direction = polygon_pass_direction(point, arc)
            assert direction is not None
            assert _angle_between(direction, t + math.pi / 2.0) < 5.0
            for other in (reversed_arc, rotated_arc):
                again = polygon_pass_direction(point, other)
                assert again is not None
                assert abs(direction[0] * again[1] - direction[1] * again[0]) < 1e-9
    # Un arco que cruza la franja a 90° (tangente vertical en x = 200) no la cubre.
    crossing = _versus(_arc(0.0, 15.0, 200.0, 6.0, -20.0, 20.0))
    assert crossing.previous is not None and crossing.previous.kind == "SOLAPE"
    assert crossing.current is not None and crossing.current.kind == "AUSENTE_EN_FUENTE"


def test_ca7_sin_direccion_no_se_descarta() -> None:
    """CA7. **Sin dirección no se descarta.** En un cruce en X de dos caminos poligonales de 6 m (o una esquina en L), `polygon_pass_direction` devuelve None y la muestra del sujeto que cae ahí cuenta como cubierta en el @5, igual que en el @4."""
    cross = _cross(200.0, 15.0, 80.0, 6.0, 45.0)
    assert polygon_pass_direction((200.0, 15.0), cross) is None
    corner = _polygon([(0.0, 0.0), (60.0, 0.0), (60.0, 6.0), (6.0, 6.0), (6.0, 60.0), (0.0, 60.0)])
    assert polygon_pass_direction((3.0, 3.0), corner) is None
    for angle in (0.0, 45.0):
        result = _versus(_cross(200.0, 15.0, 80.0, 6.0, angle))
        assert result.current is not None and result.previous is not None
        assert result.current.kind == result.previous.kind == "SOLAPE"
        assert result.current.measurement(
            "longitud_no_coincidente_m"
        ) == result.previous.measurement("longitud_no_coincidente_m")
        assert result.current.measurement("fraccion_solapada") == result.previous.measurement(
            "fraccion_solapada"
        )


def test_ca8_contraparte_lineal_sin_cambios() -> None:
    """CA8. **Línea sin cambios y rendimiento.** Con contrapartes del IGN (líneas), `compare_trail_versions` da exactamente lo mismo que antes del cambio (los tests de #1039 sin tocar). `discrepancias --tanda lote-1` (o un municipio del lote con Catastro) no tarda más del doble que en `main`. Se anota el tiempo en la PR, sin ids ni coordenadas."""
    # Los tests de #1039 no se tocan (con líneas, la regla es pieza frente a segmento más cercano).
    # Aquí, los mismos casos de su CA1 y CA2: cruce a 90° descarta, a 59° cubre, a 61° no.
    along = ComparableTrail(TrailRef("IGN-P", IGN), line_shape((0.0, 14.0), (300.0, 14.0)))

    def crossing(angle: float) -> ComparableTrail:
        dx, dy = 35.0 * math.cos(math.radians(angle)), 35.0 * math.sin(math.radians(angle))
        return ComparableTrail(
            TrailRef("IGN-X", IGN), line_shape((350.0 - dx, 15.0 - dy), (350.0 + dx, 15.0 + dy))
        )

    def lengths(angle: float) -> tuple[float, float]:
        result = compare_trail_versions(_strip(), IGN, [along, crossing(angle)])
        assert result.current is not None and result.previous is not None
        return (
            result.current.measurement("longitud_no_coincidente_m"),
            result.previous.measurement("longitud_no_coincidente_m"),
        )

    now, before = lengths(59.0)
    assert now == before
    now, before = lengths(61.0)
    assert now > before + 10.0
    only = compare_trail_versions(_strip(), IGN, [crossing(90.0)])
    assert only.current is not None and only.current.kind == "AUSENTE_EN_FUENTE"
