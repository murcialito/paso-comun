from dataclasses import replace

import pytest

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    PieceMapping,
    point_along,
    stretch_id,
)
from parcel_intel.domain.infrastructure_crossing import crossing_records
from parcel_intel.domain.piece_withdrawal import (
    IndicioWithdrawal,
    InfrastructureCrossing,
    PieceWithdrawal,
)
from tests.km_support import k0

RECORD = "a" * 16
PUBLIC = "0123456789abcdef"


def test_point_along_interpola_y_recorta() -> None:
    line = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0))
    assert point_along(line, 5.0) == (5.0, 0.0)
    assert point_along(line, 15.0) == (10.0, 5.0)
    assert point_along(line, -3.0) == (0.0, 0.0)
    assert point_along(line, 99.0) == (10.0, 10.0)
    assert point_along(((1.0, 2.0),), 4.0) == (1.0, 2.0)
    with pytest.raises(ValueError):
        point_along((), 1.0)


def _entry() -> IndicioStretches:
    first = IndicioStretch(
        stretch_id(RECORD, "vp-1", 0.0, 100.0),
        0.0,
        100.0,
        100.0,
        False,
        "28052",
        ("28052",),
        ((0.0, 0.0), (100.0, 0.0)),
    )
    second = IndicioStretch(
        stretch_id(RECORD, "vp-1", 200.0, 300.0),
        200.0,
        300.0,
        100.0,
        False,
        "28052",
        ("28052",),
        ((500.0, 0.0), (600.0, 0.0)),
    )
    pieces = (PieceMapping(0, 300.0, first.stretch_id, (), None, k0((0.0, 100.0), (200.0, 300.0))),)
    return IndicioStretches(
        RECORD, "SOLAPE", "ign_red_transporte", "vp-1", None, None, (first, second), pieces
    )


def _withdrawal(*crossings: InfrastructureCrossing) -> IndicioWithdrawal:
    return IndicioWithdrawal(
        RECORD, (PieceWithdrawal(0, 300.0, None, False, False),), tuple(crossings)
    )


def test_el_punto_va_al_medio_del_intervalo_mas_largo_sobre_el_tramo_que_lo_contiene() -> None:
    crossing = InfrastructureCrossing(
        0, ((10.0, 40.0), (220.0, 260.0)), 70.0, k0((10.0, 40.0), (220.0, 260.0))
    )
    zone = MultiLineGeometry((((0.0, 0.0), (300.0, 0.0)),), 25830)
    [record] = crossing_records(
        [(RECORD, PUBLIC)], {RECORD: _entry()}, {RECORD: _withdrawal(crossing)}, {RECORD: zone}
    )
    assert record.point == (540.0, 0.0)  # km 240 cae en el segundo tramo, a 40 m de su inicio
    assert record.route_id == "vp-1" and record.km == ((10.0, 40.0), (220.0, 260.0))
    assert record.length_m == 70.0 and record.indicio_id == PUBLIC


def test_orden_por_informe_trozo_e_inicio_y_sin_cruces_vacio() -> None:
    zone = MultiLineGeometry((((0.0, 0.0), (300.0, 0.0)), ((0.0, 9.0), (300.0, 9.0))), 25830)
    no_axis = replace(_entry(), stretches=(), pieces=(), route_id=None)
    withdrawal = IndicioWithdrawal(
        RECORD,
        (
            PieceWithdrawal(0, 300.0, None, False, False),
            PieceWithdrawal(1, 300.0, None, False, False),
        ),
        (
            InfrastructureCrossing(1, ((10.0, 40.0),), 30.0, ()),
            InfrastructureCrossing(0, ((200.0, 240.0),), 40.0, ()),
            InfrastructureCrossing(0, ((50.0, 90.0),), 40.0, ()),
        ),
    )
    other = "b" * 16
    records = crossing_records(
        [(other, "ffffffffffffffff"), (RECORD, PUBLIC)],
        {RECORD: no_axis, other: no_axis},
        {RECORD: withdrawal},
        {RECORD: zone, other: zone},
    )
    assert [(r.indicio_id, r.point) for r in records] == [
        (PUBLIC, (70.0, 0.0)),
        (PUBLIC, (220.0, 0.0)),
        (PUBLIC, (25.0, 9.0)),
    ]
    assert all(r.route_id is None and r.km == () for r in records)
