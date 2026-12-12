"""Recorte de una pieza de franja con los trozos retirados (historia #772, ADR 0136)."""

from parcel_intel.domain.geometry import Geometry, PolygonPart
from parcel_intel.domain.strip_withdrawal_cut import (
    cut_strip_geometry,
    lines_near,
    mean_width_m,
    strip_cut,
)


def _ring(x0: float, y0: float, x1: float, y1: float) -> tuple[tuple[float, float], ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


PIECE = Geometry(rings=(_ring(0, 0, 1000, 75),), srid=25830)


def test_anchura_media_es_dos_veces_area_entre_perimetro() -> None:
    assert abs(mean_width_m(PIECE) - 2 * 75000 / 2150) < 1e-9
    assert mean_width_m(Geometry(rings=(), srid=25830)) == 0.0


def test_el_resto_igual_a_la_pieza_devuelve_la_misma_pieza() -> None:
    result = strip_cut(PIECE, (PolygonPart(PIECE.rings[0]),))
    assert result.geometry is PIECE and result.holed_parts == 0


def test_dos_partes_grandes_se_publican_como_anillos_exteriores() -> None:
    parts = (PolygonPart(_ring(0, 0, 400, 75)), PolygonPart(_ring(600, 0, 1000, 75)))
    cut = cut_strip_geometry(PIECE, parts)
    assert cut is not None and cut.srid == 25830
    assert cut.rings == (parts[0].exterior, parts[1].exterior)


def test_residuo_menor_que_el_minimo_se_descarta_y_el_limite_se_conserva() -> None:
    minimum = 25.0 * mean_width_m(PIECE)  # ≈ 1744,2 m²
    width = (minimum - 1.0) / 75.0
    sliver = PolygonPart(_ring(0, 0, width, 75))
    big = PolygonPart(_ring(600, 0, 1000, 75))
    cut = cut_strip_geometry(PIECE, (sliver, big))
    assert cut is not None and cut.rings == (big.exterior,)
    enough = PolygonPart(_ring(0, 0, (minimum + 1.0) / 75.0, 75))
    kept = cut_strip_geometry(PIECE, (enough, big))
    assert kept is not None and len(kept.rings) == 2


def test_parte_con_hueco_se_descarta_y_se_cuenta() -> None:
    holed = PolygonPart(_ring(0, 0, 400, 75), holes=(_ring(100, 10, 200, 60)[::-1],))
    result = strip_cut(PIECE, (holed,))
    assert result.geometry is None and result.holed_parts == 1


def test_sin_partes_no_queda_nada() -> None:
    assert cut_strip_geometry(PIECE, ()) is None


def test_lineas_cercanas_por_caja_con_el_semiancho() -> None:
    near = ((400.0, 100.0), (600.0, 100.0))  # a 25 m del borde norte
    edge = ((400.0, 115.0), (600.0, 115.0))  # a 40 m justos
    far = ((400.0, 116.0), (600.0, 116.0))  # a 41 m
    assert lines_near(PIECE, (near, edge, far)) == (near, edge)
    assert lines_near(Geometry(rings=(), srid=25830), (near,)) == ()
