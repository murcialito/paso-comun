"""Cruces con la red asfaltada del IGN en la retirada de trozos (historia #844 B, ADR 0150)."""

from dataclasses import replace

from parcel_intel.domain import piece_withdrawal as pw
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    PieceMapping,
    stretch_id,
)
from tests.km_support import k0, pairs

R1 = "1" * 16


def _entry(length: float, *pieces: tuple[float, float]) -> IndicioStretches:
    """Un tramo de `length` m sobre el eje principal y un trozo por intervalo de `pieces`."""
    line = ((0.0, 0.0), (length, 0.0))
    stretch = IndicioStretch(
        stretch_id(R1, "vp-1", 0.0, length),
        0.0,
        length,
        length,
        False,
        "28043",
        ("28043",),
        line,
    )
    return IndicioStretches(
        R1,
        "SOLAPE",
        "ign_red_transporte",
        "vp-1",
        None,
        None,
        (stretch,),
        tuple(
            PieceMapping(k, b - a, stretch.stretch_id, (), None, k0((a, b)))
            for k, (a, b) in enumerate(pieces)
        ),
    )


def _zone(*lengths: float) -> MultiLineGeometry:
    return MultiLineGeometry(
        tuple(((0.0, 3.0 + 10 * k), (length, 3.0 + 10 * k)) for k, length in enumerate(lengths)),
        25830,
    )


def _withdrawal(
    *pieces: tuple[float, tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]],
) -> pw.IndicioWithdrawal:
    """Un trozo por (longitud, infraestructura de planeamiento, red del IGN)."""
    return pw.IndicioWithdrawal(
        R1,
        tuple(
            pw.PieceWithdrawal(k, length, None, False, False, infra, road)
            for k, (length, infra, road) in enumerate(pieces)
        ),
    )


def _sources() -> pw.WithdrawalSources:
    return pw.WithdrawalSources("zona", "plan", (), None, None, None)


def test_tramo_entero_en_una_isleta_se_retira_con_origen_red_ign() -> None:
    entry = _entry(65.0, (0.0, 65.0))
    resolved = pw.resolve_crossings(_withdrawal((65.0, (), ((0.0, 65.0),))), entry, _zone(65.0))
    [crossing] = resolved.crossings
    assert crossing.origin == "red_ign" and pairs(crossing.km) == ((0.0, 65.0),)
    assert pw.remaining_stretches(entry, resolved) == ()
    assert not pw.indicio_kept(entry, resolved)
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert (notes.road_crossings, notes.road_metres, notes.road_partial) == (1, 65, 0)
    assert notes.infrastructure_crossings == 0 and notes.infrastructure_routes == ()
    assert notes.indicios_withdrawn == 1


def test_isleta_en_mitad_de_un_tramo_largo_es_parcial_y_no_cambia_nada() -> None:
    entry = _entry(300.0, (0.0, 300.0))
    withdrawal = _withdrawal((300.0, (), ((120.0, 180.0),)))
    resolved = pw.resolve_crossings(withdrawal, entry, _zone(300.0))
    assert resolved.crossings == () and resolved.road_partial == 1
    assert not resolved.affects_publication
    assert pw.remaining_stretches(entry, resolved)[0].stretch is entry.stretches[0]
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert (notes.road_crossings, notes.road_metres, notes.road_partial) == (0, 0, 1)
    assert notes.indicios_cut == 0 and notes.indicios_withdrawn == 0


def test_cruce_corto_es_todo_el_tramo_y_uno_paralelo_no_cambia() -> None:
    entry = _entry(20.0, (0.0, 20.0))
    short = _withdrawal((20.0, (), ((0.0, 20.0),)))
    resolved = pw.resolve_crossings(short, entry, _zone(20.0))
    assert [c.origin for c in resolved.crossings] == ["red_ign"]
    assert not pw.indicio_kept(entry, resolved)
    long = _entry(300.0, (0.0, 300.0))
    parallel = _withdrawal((300.0, (), ()))
    assert pw.resolve_crossings(parallel, long, _zone(300.0)) is parallel


def test_trozo_de_menos_de_5_m_entero_pasa_siempre() -> None:
    entry = _entry(3.0, (0.0, 3.0))
    resolved = pw.resolve_crossings(_withdrawal((3.0, (), ((0.0, 3.0),))), entry, _zone(3.0))
    assert [c.origin for c in resolved.crossings] == ["red_ign"]
    # Una racha de 4 m dentro de un trozo largo no llega al mínimo.
    long = _withdrawal((100.0, (), ((10.0, 14.0),)))
    assert pw.resolve_crossings(long, _entry(100.0, (0.0, 100.0)), _zone(100.0)) is long


def test_sin_eje_parte_el_trozo_y_conserva_el_otro() -> None:
    entry = replace(_entry(1.0, (0.0, 1.0)), stretches=(), route_id=None)
    zone = _zone(53.0, 400.0)
    withdrawal = _withdrawal(
        (53.0, (), ((0.0, 53.0),)),
        (400.0, (), ((170.0, 230.0),)),
    )
    resolved = pw.resolve_crossings(withdrawal, entry, zone)
    assert [(c.piece_index, c.origin, c.km) for c in resolved.crossings] == [
        (0, "red_ign", ()),
        (1, "red_ign", ()),
    ]
    shape = pw.remaining_shape(zone, resolved)
    assert isinstance(shape, MultiLineGeometry)
    # Primero ya no sale; del segundo quedan dos partes de 170 m (sin residuos <25 m).
    assert [round(line[-1][0] - line[0][0]) for line in shape.lines] == [170, 170]
    assert pw.indicio_kept(entry, resolved)
    only_first = _withdrawal((53.0, (), ((0.0, 53.0),)))
    gone = pw.resolve_crossings(only_first, entry, _zone(53.0))
    assert pw.remaining_shape(_zone(53.0), gone) is None
    assert not pw.indicio_kept(entry, gone)


def test_planeamiento_y_red_ign_solapados_no_cuentan_dos_veces() -> None:
    entry = _entry(100.0, (0.0, 100.0))
    withdrawal = _withdrawal((100.0, ((0.0, 50.0),), ((0.0, 100.0),)))
    resolved = pw.resolve_crossings(withdrawal, entry, _zone(100.0))
    origins = {c.origin: c for c in resolved.crossings}
    assert pairs(origins["planeamiento"].km) == ((0.0, 50.0),)
    assert origins["red_ign"].along == ((50.0, 100.0),)
    assert pairs(origins["red_ign"].km) == ((50.0, 100.0),)
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert (notes.infrastructure_metres, notes.road_metres) == (50, 50)
    # Una racha de la red del IGN dentro de la de planeamiento queda vacía y se descarta.
    inside = _withdrawal((100.0, ((0.0, 50.0),), ((10.0, 40.0),)))
    resolved = pw.resolve_crossings(inside, entry, _zone(100.0))
    assert [c.origin for c in resolved.crossings] == ["planeamiento"]
    assert resolved.road_partial == 0 and resolved.road_unmapped == 0


def test_sin_intervalos_de_la_red_el_resultado_es_el_mismo_objeto() -> None:
    entry = _entry(300.0, (0.0, 300.0))
    withdrawal = _withdrawal((300.0, ((100.0, 150.0),), ()))
    planning_only = pw.resolve_crossings(withdrawal, entry, _zone(300.0))
    assert [c.origin for c in planning_only.crossings] == ["planeamiento"]
    assert planning_only.road_partial == 0
    untouched = _withdrawal((300.0, (), ()))
    assert pw.resolve_crossings(untouched, entry, _zone(300.0)) is untouched


def test_el_texto_publico_cuenta_solo_planeamiento() -> None:
    entry = _entry(65.0, (0.0, 65.0))
    resolved = pw.resolve_crossings(_withdrawal((65.0, (), ((0.0, 65.0),))), entry, _zone(65.0))
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert notes.infrastructure_routes == ()
    assert notes.infrastructure_crossings == 0 and notes.infrastructure_metres == 0


def test_la_funcion_de_partes_es_la_de_cut() -> None:
    parts, slivers, small = pw._stretch_parts(0.0, 100.0, [(0.0, 100.0)], [(10.0, 90.0)])
    assert parts == [] and slivers == 2 and small == 0
    entry = _entry(100.0, (0.0, 100.0))
    withdrawal = _withdrawal((100.0, ((10.0, 90.0),), ()))
    resolved = pw.resolve_crossings(withdrawal, entry, _zone(100.0))
    assert pw.remaining_stretches(entry, resolved) == ()


def test_metodo_y_umbrales() -> None:
    assert pw.WITHDRAWAL_METHOD == "retirada_trozos@4"
    assert pw.withdrawal_thresholds()["red_ign_racha_minima_m"] == pw.ROAD_ISLAND_MIN_RUN_M
    assert pw.SIGNAL_METHODS["red_ign"] == "red_ign_trozo@1"
    rule = pw.road_crossing_rule()
    assert rule["metodo_senal"] == "red_ign_trozo@1" and "umbrales_senal" in rule


def test_la_isleta_de_un_ramal_no_recorta_al_principal_en_los_mismos_km() -> None:
    """ADR 0160: los km van por eje; una isleta en el eje 1 no toca los tramos del eje 0."""
    from parcel_intel.domain.indicio_stretches import KmInterval

    main = _entry(300.0, (0.0, 300.0))
    branch_line = ((0.0, 50.0), (300.0, 50.0))
    branch = IndicioStretch(
        stretch_id(R1, "vp-1~1", 0.0, 300.0),
        0.0,
        300.0,
        300.0,
        False,
        "28043",
        ("28043",),
        branch_line,
        axis=1,
    )
    entry = replace(
        main,
        stretches=(*main.stretches, branch),
        pieces=(PieceMapping(0, 300.0, branch.stretch_id, (), None, (KmInterval(1, 0.0, 300.0),)),),
    )
    zone = MultiLineGeometry((((0.0, 50.0), (300.0, 50.0)),), 25830)
    withdrawal = _withdrawal((300.0, (), ((0.0, 300.0),)))
    resolved = pw.resolve_crossings(withdrawal, entry, zone)
    [crossing] = resolved.crossings
    assert {i.axis for i in crossing.km} == {1}
    parts = pw.remaining_stretches(entry, resolved)
    assert [(p.stretch.axis, p.stretch.km_start, p.stretch.km_end) for p in parts] == [
        (0, 0.0, 300.0)
    ]
    assert parts[0].stretch is main.stretches[0]
