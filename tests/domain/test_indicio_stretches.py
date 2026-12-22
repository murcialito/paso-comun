"""Tramos de indicio sobre el eje (historia #458, ADR 0091): dominio puro, eje sintético."""

import math

import pytest

from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.geometry import Line
from parcel_intel.domain.strip_axis import SecondaryAxis, StripAxis
from tests.km_support import k0

WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)  # lo contiene todo

X, Y = 460000.0, 4436000.0
RID = "a" * 16


def axis(*points: tuple[float, float]) -> StripAxis:
    length = sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))
    return StripAxis("vp-2804399", tuple(points), length, 1, 0, (), 2 * length)


STRAIGHT = axis((X, Y), (X + 1000, Y))


def compute(*pieces: Line, ax: StripAxis = STRAIGHT, width: float = 20.0) -> st.IndicioStretches:
    return st.compute_stretches(
        RID, "SOLAPE", "ign_red_transporte", pieces, ax, width, "28043", ("28043",), WORLD
    )


def test_proyeccion_punto_mas_cercano_y_empate_al_menor_km() -> None:
    projector = st.AxisProjector(axis((X, Y), (X + 100, Y), (X + 100, Y + 100), (X, Y + 100)))
    m, distance = projector.project((X + 50, Y + 3), 10.0)
    assert m == pytest.approx(50.0) and distance == pytest.approx(3.0)
    # Centro del cuadrado: a 50 m de los tres lados (km 50, 150 y 250): gana el menor km.
    m, distance = projector.project((X + 50, Y + 50), 60.0)
    assert (m, distance) == (50.0, 50.0)
    m, distance = projector.project((X + 50, Y + 500), 10.0)
    assert math.isinf(distance)


def test_sub_line_interpola_los_extremos() -> None:
    projector = st.AxisProjector(axis((X, Y), (X + 100, Y), (X + 100, Y + 100)))
    assert projector.sub_line(50.0, 150.0) == ((X + 50, Y), (X + 100, Y), (X + 100, Y + 50))
    assert projector.sub_line(10.0, 20.0) == ((X + 10, Y), (X + 20, Y))


def test_dos_bordes_dan_un_solo_tramo() -> None:
    result = compute(((X + 100, Y - 5), (X + 400, Y - 5)), ((X + 400, Y + 5), (X + 100, Y + 5)))
    [stretch] = result.stretches
    assert (stretch.km_start, stretch.km_end, stretch.length_m) == (100.0, 400.0, 300.0)
    assert stretch.line == ((X + 100, Y), (X + 400, Y))
    assert [p.stretch_id for p in result.pieces] == [stretch.stretch_id] * 2
    assert result.no_axis_reason is None


def test_hueco_de_fusion_inclusivo() -> None:
    gap = st.STRETCH_MERGE_GAP_M
    joined = compute(((X + 100, Y), (X + 200, Y)), ((X + 200 + gap, Y), (X + 300, Y)))
    assert len(joined.stretches) == 1
    split = compute(((X + 100, Y), (X + 200, Y)), ((X + 200 + gap + 0.5, Y), (X + 300, Y)))
    assert len(split.stretches) == 2


def test_muy_corto_estricto() -> None:
    result = compute(((X + 100, Y), (X + 150, Y)), ((X + 500, Y), (X + 549, Y)))
    assert [s.too_short for s in result.stretches] == [False, True]


def test_salto_de_proyeccion_y_fuera_del_eje() -> None:
    # Codo en L: un trozo que cruza el codo por fuera salta en la proyección.
    elbow = axis((X, Y), (X + 100, Y), (X + 100, Y + 100))
    result = compute(
        ((X + 10, Y), (X + 90, Y)),
        ((X + 300, Y + 300), (X + 310, Y + 300)),
        ax=elbow,
    )
    assert result.pieces[1].reason == "fuera_del_eje"
    jump = st.compute_stretches(
        RID,
        "SOLAPE",
        "ign_red_transporte",
        (((X + 50, Y + 50), (X + 50, Y + 52)),),  # equidistante: proyecta a los dos lados
        elbow,
        200.0,
        "28043",
        (),
        WORLD,
    )
    # Si las piezas válidas dan un grupo, mide < 10 m y se descarta (#843, ADR 0149).
    assert jump.pieces[0].reason in {"salto_de_proyeccion", "tramo_no_significativo"}


def test_trozo_sin_longitud() -> None:
    result = compute(((X + 10, Y), (X + 10, Y)), ((X + 100, Y), (X + 300, Y)))
    assert result.pieces[0].reason == "sin_longitud_sobre_eje"
    assert result.pieces[1].stretch_id == result.stretches[0].stretch_id


def test_sin_tramos_sobre_el_eje_conserva_los_trozos() -> None:
    result = compute(((X + 100, Y + 500), (X + 300, Y + 500)))
    assert result.no_axis_reason == "sin_tramos_sobre_eje"
    assert result.stretches == ()
    assert result.pieces[0].reason == "fuera_del_eje"


def test_trozo_que_toca_dos_tramos() -> None:
    piece: Line = (
        (X + 100, Y),
        (X + 200, Y),
        (X + 200, Y + 300),
        (X + 600, Y + 300),
        (X + 600, Y),
        (X + 620, Y),
    )
    result = compute(piece)
    assert len(result.stretches) == 2
    mapping = result.pieces[0]
    assert mapping.stretch_id == result.stretches[0].stretch_id  # 100 m frente a 20 m
    assert mapping.other_stretch_ids == (result.stretches[1].stretch_id,)


def test_without_axis() -> None:
    result = st.without_axis(
        RID,
        "AUSENTE_EN_FUENTE",
        "catastro_vt",
        (((X, Y), (X + 3, Y + 4)),),
        None,
        "sin_eje_via_no_pecuaria",
        None,
    )
    assert result.stretches == ()
    assert result.pieces == (st.PieceMapping(0, 5.0, None, (), "indicio_sin_eje"),)


def test_id_de_tramo() -> None:
    value = st.stretch_id(RID, "vp-2804399", 99.5, 200.49)
    assert st.STRETCH_ID_RE.fullmatch(value)
    assert value == st.stretch_id(RID, "vp-2804399", 100.4, 199.5)
    assert value != st.stretch_id("b" * 16, "vp-2804399", 100.0, 200.0)


def test_descarte_bajo_el_minimo_estricto_y_tras_fundir() -> None:
    """#843, ADR 0149: un grupo < `STRETCH_DISCARD_BELOW_M` no es tramo; el descarte va tras
    fundir, así que dos piezas cortas a ≤ 25 m forman un tramo que se conserva."""
    short = compute(((X + 100, Y), (X + 109, Y)), ((X + 500, Y), (X + 600, Y)))
    assert [(s.km_start, s.km_end) for s in short.stretches] == [(500.0, 600.0)]
    assert short.discarded_km == k0((100.0, 109.0))
    assert [p.reason for p in short.pieces] == ["tramo_no_significativo", None]
    exact = compute(((X + 100, Y), (X + 110, Y)))
    assert [s.length_m for s in exact.stretches] == [10.0] and exact.discarded_km == ()
    merged = compute(((X + 100, Y), (X + 104, Y)), ((X + 120, Y), (X + 124, Y)))
    assert [s.length_m for s in merged.stretches] == [24.0]
    only = compute(((X + 100, Y), (X + 105, Y)))
    assert only.no_axis_reason == "sin_tramos_significativos"
    assert st.stretches_unpublished(only)
    assert not st.stretches_unpublished(short)


# --- Ejes secundarios (historia #904, ADR 0160) -------------------------------------------


def _t_axis() -> StripAxis:
    return StripAxis(
        "vp-2804399",
        ((X, Y), (X + 1000.0, Y)),
        1000.0,
        1,
        0,
        (),
        2000.0,
        (SecondaryAxis(1, "ramal", 0, 500.0, ((X + 500.0, Y), (X + 500.0, Y + 300.0)), 300.0),),
    )


def test_axis_set_projector_zona_de_empalme_y_empate() -> None:
    projector = st.AxisSetProjector(_t_axis())
    assert projector.numbers == (0, 1)
    a = projector.project((X + 500.0, Y + 4.0), 10.0)
    b = projector.project((X + 500.0, Y + 6.0), 10.0)
    assert projector.choose(a, b, 10.0) == 0  # a 4 y 6 m del km 0 del ramal: zona de empalme
    a = projector.project((X + 500.0, Y + 20.0), 10.0)
    b = projector.project((X + 500.0, Y + 21.0), 10.0)
    assert projector.choose(a, b, 10.0) == 1
    assert projector.sub_line(1, 20.0, 21.0) == ((X + 500.0, Y + 20.0), (X + 500.0, Y + 21.0))
    # Una parte no tiene zona de empalme; con la misma distancia, gana el número menor.
    part = StripAxis(
        "vp-2804399",
        ((X, Y), (X + 100.0, Y)),
        100.0,
        2,
        0,
        (),
        1.0,
        (SecondaryAxis(1, "parte", None, None, ((X, Y + 4.0), (X + 100.0, Y + 4.0)), 100.0),),
    )
    projector = st.AxisSetProjector(part)
    a = projector.project((X + 50.0, Y + 2.0), 10.0)
    b = projector.project((X + 51.0, Y + 2.0), 10.0)
    assert projector.choose(a, b, 10.0) == 0
    a = projector.project((X + 1.0, Y + 3.0), 10.0)
    b = projector.project((X + 2.0, Y + 3.0), 10.0)
    assert projector.choose(a, b, 10.0) == 1


def test_eje_dominante() -> None:
    assert st.dominant_axis(()) == 0
    intervals = (
        st.KmInterval(0, 0.0, 10.0),
        st.KmInterval(1, 0.0, 30.0),
        st.KmInterval(2, 0.0, 30.0),
    )
    assert st.dominant_axis(intervals) == 1


def _guard_entry(*axes: int) -> st.IndicioStretches:
    stretches = tuple(
        st.IndicioStretch(
            f"ti-{n:016x}",
            0.0,
            100.0,
            100.0,
            False,
            "28043",
            ("28043",),
            ((0.0, 0.0), (100.0, 0.0)),
            axis=a,
        )
        for n, a in enumerate(axes)
    )
    pieces = tuple(
        st.PieceMapping(n, 100.0, s.stretch_id, (), None, (st.KmInterval(s.axis, 0.0, 100.0),))
        for n, s in enumerate(stretches)
    )
    return st.IndicioStretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        "vp-1",
        None,
        None,
        stretches,
        pieces,
        (st.KmInterval(1, 200.0, 205.0),) if 1 in axes else (),
    )


def test_guarda_de_publicacion_solo_eje_principal() -> None:
    """#904, ADR 0160 §10: hasta la #905 solo el eje principal llega a `publicar-discrepancias`."""
    only_principal = _guard_entry(0)
    assert st.principal_axis_only(only_principal) == (only_principal, 0)
    assert st.principal_axis_only(only_principal)[0] is only_principal
    mixed, dropped = st.principal_axis_only(_guard_entry(0, 1, 2))
    assert dropped == 2 and [s.axis for s in mixed.stretches] == [0]
    assert [p.reason for p in mixed.pieces] == [None, "fuera_del_eje", "fuera_del_eje"]
    assert [p.km_intervals for p in mixed.pieces][1:] == [(), ()]
    assert mixed.discarded_km == () and mixed.no_axis_reason is None
    secondary_only, dropped = st.principal_axis_only(_guard_entry(1))
    assert dropped == 1 and secondary_only.stretches == ()
    assert secondary_only.no_axis_reason == "sin_tramos_sobre_eje"
    assert {p.stretch_id for p in secondary_only.pieces} == {None}
