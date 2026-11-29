from shapely.geometry import Polygon

from parcel_intel.adapters.sigpac.geometry import build_enclosure_geometry
from tests.fixtures.sigpac.generar_zip_sintetico import square


def test_cuadrado_horario_valido_sin_reparar() -> None:
    result = build_enclosure_geometry((square(-3.5, 40.1),))
    assert not result.repaired and len(result.parts) == 1 and not result.parts[0].holes
    assert 7000 < Polygon(result.parts[0].exterior).area < 10000  # ~85 m × 111 m


def test_hueco_va_al_exterior_mas_pequeno_que_lo_contiene() -> None:
    """Anidado: exterior B con hueco H1; dentro de H1, exterior S con hueco H2. B también
    contiene el punto de H2, pero H2 es de S (el menor): así el MultiPolygon es válido."""
    big = square(-3.5, 40.1, side=0.01)
    hole_1 = square(-3.498, 40.102, side=0.006, clockwise=False)
    small = square(-3.497, 40.103, side=0.004)
    hole_2 = square(-3.496, 40.104, side=0.002, clockwise=False)
    result = build_enclosure_geometry((big, hole_1, small, hole_2))
    assert not result.repaired
    assert len(result.parts) == 2 and all(len(p.holes) == 1 for p in result.parts)
    areas = sorted(Polygon(p.exterior, p.holes).area for p in result.parts)
    hole_areas = sorted(Polygon(p.holes[0]).area for p in result.parts)
    assert areas[0] < areas[1] and hole_areas[0] < hole_areas[1]


def test_hueco_asignado_sin_reparar() -> None:
    outer = square(-3.5, 40.1, side=0.003)
    hole = square(-3.499, 40.101, clockwise=False)
    result = build_enclosure_geometry((outer, hole))
    assert not result.repaired
    assert len(result.parts) == 1 and len(result.parts[0].holes) == 1


def test_hueco_huerfano_pasa_a_exterior_y_queda_reparado() -> None:
    outer = square(-3.5, 40.1)
    orphan = square(-3.49, 40.1, clockwise=False)
    result = build_enclosure_geometry((outer, orphan))
    assert result.repaired
    assert len(result.parts) == 2 and all(not p.holes for p in result.parts)


def test_sin_anillo_horario_todo_exterior_reparado() -> None:
    result = build_enclosure_geometry((square(-3.5, 40.1, clockwise=False),))
    assert result.repaired and len(result.parts) == 1


def test_anillo_sin_cerrar_se_cierra_y_queda_reparado() -> None:
    ring = square(-3.5, 40.1)[:-1]
    result = build_enclosure_geometry((ring,))
    assert result.repaired and result.parts[0].exterior[0] == result.parts[0].exterior[-1]


def test_anillo_degenerado_no_es_reparable() -> None:
    line = ((-3.5, 40.1), (-3.499, 40.1), (-3.5, 40.1), (-3.5, 40.1))
    result = build_enclosure_geometry((line,))
    assert result.parts == () and result.repaired


def test_anillo_de_tres_puntos_se_ignora() -> None:
    result = build_enclosure_geometry((((-3.5, 40.1), (-3.499, 40.1), (-3.5, 40.1)),))
    assert result.parts == ()
