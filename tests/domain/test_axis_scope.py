"""Km del eje publicado fuera de la zona analizada (historia #1156)."""

from parcel_intel.domain.axis_scope import (
    OUT_OF_SCOPE_MIN_M,
    ScopeIndex,
    axes_out_of_scope,
    out_of_scope_intervals,
)
from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.published_axis import PublishedAxisLine


def _rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _line(*xs: float, number: int = 0) -> PublishedAxisLine:
    points = tuple((x, 5.0) for x in xs)
    return PublishedAxisLine(
        number=number,
        kind="principal" if number == 0 else "parte",
        parent=None,
        junction_km_m=None,
        length_m=xs[-1] - xs[0],
        points=points,
        km_m=tuple(x - xs[0] for x in xs),
        gaps_km_m=(),
    )


def test_todo_dentro_no_da_nada() -> None:
    assert out_of_scope_intervals(_line(0, 500, 1000), (_rect(-10, 0, 1010, 10),)) == ()


def test_todo_fuera_es_el_eje_entero() -> None:
    assert out_of_scope_intervals(_line(0, 1000), (_rect(5000, 0, 6000, 10),)) == ((0.0, 1000.0),)


def test_cruces_dentro_de_un_segmento_con_km_interpolado() -> None:
    # Dentro de 200 a 700: fuera 0–200 y 700–1000 (un único segmento largo).
    assert out_of_scope_intervals(_line(0, 1000), (_rect(200, 0, 700, 10),)) == (
        (0.0, 200.0),
        (700.0, 1000.0),
    )


def test_dos_terminos_contiguos_son_una_sola_zona() -> None:
    rings = (_rect(0, 0, 400, 10), _rect(400, 0, 800, 10))
    assert out_of_scope_intervals(_line(0, 300, 600, 1000), rings) == ((800.0, 1000.0),)


def test_se_absorben_astillas_de_menos_de_50_m() -> None:
    assert OUT_OF_SCOPE_MIN_M == 50.0
    # 20 m fuera al final: se absorbe; 30 m dentro entre dos de fuera: también.
    assert out_of_scope_intervals(_line(0, 1000), (_rect(-10, 0, 980, 10),)) == ()
    assert out_of_scope_intervals(_line(0, 1000), (_rect(500, 0, 530, 10),)) == ((0.0, 1000.0),)


def test_por_numero_de_eje_con_un_indice() -> None:
    index = ScopeIndex((_rect(0, 0, 500, 10),))
    lines = (_line(0, 1000), _line(100, 400, number=2))
    assert axes_out_of_scope(lines, index) == ((0, ((500.0, 1000.0),)), (2, ()))
