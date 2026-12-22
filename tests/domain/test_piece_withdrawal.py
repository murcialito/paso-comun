"""Retirada de trozos de indicio (historia #416, ADR 0128): decisión, coherencia y recorte."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain import piece_withdrawal as pw
from parcel_intel.domain.built_zone import (
    BUILT_ZONE_METHOD,
    BuiltZoneAssessment,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
)
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    PieceMapping,
    line_between,
    stretch_id,
)
from parcel_intel.domain.planning_stretch import (
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    stretch_planning,
    stretch_planning_unavailable,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_crossing import (
    ROAD_CROSSING_METHOD,
    MunicipalRoadCrossingReport,
    stretch_road_crossing,
)
from tests.km_support import k0

C = PlanningContextCategory
R1, R2 = "1" * 16, "2" * 16
CRITERION = "discrepancia_trazados@4"
EXPECTED = [(R1, (100.0, 50.0)), (R2, (30.0,))]
PROV = Provenance(
    "cat",
    "https://example.invalid/t?bbox=1",
    date(2026, 12, 1),
    "INSPIRE",
    Redistribution.INTERNAL_ONLY,
)
LAYER = Provenance(
    "idem", "https://example.invalid/idem", date(2026, 11, 2), "CC BY 4.0", Redistribution.PUBLIC
)


def _built(marks: dict[tuple[str, int], str] | None = None) -> MunicipalBuiltZoneReport:
    marks = marks or {}
    stretches = []
    for record, lengths in EXPECTED:
        for k, length in enumerate(lengths):
            mark = marks.get((record, k), "no")
            assessment = (
                BuiltZoneAssessment("sin_datos", length, None, "tesela")
                if mark == "sin_datos"
                else BuiltZoneAssessment(mark, length, 150.0 if mark == "si" else 0.0, None)  # type: ignore[arg-type]
            )
            stretches.append(StretchBuiltZone(record, k, assessment))
    return MunicipalBuiltZoneReport(
        "28043", BUILT_ZONE_METHOD, CRITERION, 2, (PROV,), 1, 0, tuple(stretches)
    )


def _planning(
    categories: dict[tuple[str, int], C | None] | None = None, sha: str | None = "a" * 64
) -> MunicipalPlanningStretchReport:
    categories = categories or {}
    stretches = []
    for record, lengths in EXPECTED:
        for k, length in enumerate(lengths):
            category = categories.get((record, k), C.NO_URBANIZABLE)
            stretches.append(
                stretch_planning_unavailable(record, k, length, "sin capa")
                if category is None
                else stretch_planning(record, k, length, {category: length})
            )
    return MunicipalPlanningStretchReport(
        "28043",
        PLANNING_STRETCH_METHOD,
        CRITERION,
        2,
        "disponible" if sha else "sin_datos",
        None if sha else "sin capa",
        1,
        sha,
        LAYER if sha else None,
        tuple(stretches),
    )


def _road(
    island: dict[tuple[str, int], list[tuple[float, float]]] | None = None,
    short: tuple[tuple[str, int], ...] = (),
    sha: str | None = "b" * 64,
) -> MunicipalRoadCrossingReport:
    island = island or {}
    stretches = [
        stretch_road_crossing(record, k, length, island.get((record, k), []), (record, k) in short)
        for record, lengths in EXPECTED
        for k, length in enumerate(lengths)
    ]
    return MunicipalRoadCrossingReport(
        ROAD_CROSSING_METHOD,
        "28043",
        CRITERION,
        sha,
        LAYER if sha else None,
        (("0-20", 0), ("20-40", 0), ("40-60", 0)),
        tuple(stretches),
    )


def test_decision_y_sin_datos() -> None:
    built = _built({(R1, 0): "si", (R1, 1): "sin_datos"})
    planning = _planning({(R1, 1): C.SUELO_URBANIZABLE_SIN_PRECISAR, (R2, 0): None})
    decided = pw.decide_withdrawals(built, planning, _road(), EXPECTED)
    assert [p.reason for p in decided[R1].pieces] == ["zona_edificada", "suelo_urbanizable"]
    assert decided[R1].pieces[1].built_zone_missing
    assert decided[R2].pieces[0].reason is None and decided[R2].pieces[0].planning_missing
    assert decided[R1].all_withdrawn and not decided[R2].any_withdrawn


@pytest.mark.parametrize(
    ("built", "planning", "sha", "reason"),
    [
        (None, _planning(), "a" * 64, pw.BUILT_ZONE_MISSING),
        (
            replace(_built(), method="zona_edificada@1"),
            _planning(),
            "a" * 64,
            pw.BUILT_ZONE_OTHER_METHOD,
        ),
        (
            replace(_built(), discrepancy_criterion_id="x@1"),
            _planning(),
            "a" * 64,
            pw.BUILT_ZONE_MISMATCH,
        ),
        (
            replace(_built(), stretches=_built().stretches[1:]),
            _planning(),
            "a" * 64,
            pw.BUILT_ZONE_MISMATCH,
        ),
        (_built(), None, "a" * 64, pw.PLANNING_STRETCH_MISSING),
        (_built(), replace(_planning(), method="x"), "a" * 64, pw.PLANNING_STRETCH_OTHER_METHOD),
        (
            _built(),
            replace(_planning(), municipality_code="28045"),
            "a" * 64,
            pw.PLANNING_STRETCH_MISMATCH,
        ),
        (_built(), _planning(), "b" * 64, pw.PLANNING_LAYER_CHANGED),
        (_built(), _planning(), None, pw.PLANNING_LAYER_CHANGED),
    ],
)
def test_coherencia_de_las_senales(
    built: MunicipalBuiltZoneReport | None,
    planning: MunicipalPlanningStretchReport | None,
    sha: str | None,
    reason: str,
) -> None:
    with pytest.raises(pw.SignalFileMismatchError) as error:
        pw.check_signal_files(built, planning, sha, "28043", CRITERION, EXPECTED)
    assert error.value.reason == reason
    assert R1 not in reason


def test_longitud_a_001_m_y_sobrantes() -> None:
    pw.check_signal_files(
        _built(), _planning(), "a" * 64, "28043", CRITERION, [(R1, (100.009, 50.0))]
    )  # R2 sobra: se ignora
    with pytest.raises(pw.SignalFileMismatchError):
        pw.check_signal_files(
            _built(), _planning(), "a" * 64, "28043", CRITERION, [(R1, (100.02, 50.0))]
        )


def test_capa_sin_fichero_casa_con_none() -> None:
    pw.check_signal_files(_built(), _planning(sha=None), None, "28043", CRITERION, EXPECTED)


def _entry(*pieces: tuple[tuple[float, float], ...]) -> IndicioStretches:
    line = ((0.0, 0.0), (1000.0, 0.0))
    stretch = IndicioStretch(
        stretch_id(R1, "vp-1", 0.0, 1000.0), 0.0, 1000.0, 1000.0, False, "28043", ("28043",), line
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
            PieceMapping(k, 1.0, stretch.stretch_id, (), None, k0(*iv))
            for k, iv in enumerate(pieces)
        ),
    )


def _w(*withdrawn: int, n: int) -> pw.IndicioWithdrawal:
    return pw.IndicioWithdrawal(
        R1,
        tuple(
            pw.PieceWithdrawal(k, 1.0, "suelo_urbano" if k in withdrawn else None, False, False)
            for k in range(n)
        ),
    )


def test_recorte_intacto_parte_y_residuo() -> None:
    entry = _entry(((0.0, 400.0),), ((400.0, 600.0),), ((600.0, 1000.0),))
    assert pw.remaining_stretches(entry, _w(n=3))[0].stretch is entry.stretches[0]
    assert pw.remaining_stretches(entry, None)[0].original is None
    parts = pw.remaining_stretches(entry, _w(1, n=3))
    assert [(p.stretch.km_start, p.stretch.km_end) for p in parts] == [
        (0.0, 400.0),
        (600.0, 1000.0),
    ]
    # Hueco de 20 m entre lo que queda y lo retirado: la parte es solo lo que cubre K.
    gap = _entry(((0.0, 380.0),), ((400.0, 1000.0),))
    kept = pw.remaining_stretches(gap, _w(1, n=2))
    assert [(p.stretch.km_start, p.stretch.km_end) for p in kept] == [(0.0, 380.0)]
    assert not pw.indicio_kept(entry, _w(0, 1, 2, n=3))
    notes = pw.withdrawal_notes(
        {R1: _w(1, n=3)}, {R1: entry}, pw.withdrawal_sources(_built(), _planning(), _road())
    )
    assert (notes.indicios_cut, notes.stretches_cut, notes.slivers_withdrawn) == (1, 1, 0)
    assert dict(notes.pieces_by_reason)["suelo_urbano"] == 1
    assert notes.by_route == (("vp-1", ("suelo_urbano",)),)
    assert notes.sources.built_zone_sources == (("cat", "INSPIRE"),)


def test_retirado_fuera_del_eje_no_resta() -> None:
    entry = _entry(((0.0, 1000.0),), ())
    assert pw.remaining_stretches(entry, _w(1, n=2))[0].stretch is entry.stretches[0]


def test_line_between() -> None:
    line = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0))
    assert line_between(line, 5.0, 15.0) == ((5.0, 0.0), (10.0, 0.0), (10.0, 5.0))
    assert line_between(line, 0.0, 20.0) == line
    with pytest.raises(ValueError):
        line_between(((0.0, 0.0),), 0.0, 1.0)


# --- Cruces con suelo de infraestructuras (#706). -------------------------------------------


def test_rachas_de_infraestructura() -> None:
    assert pw.infrastructure_runs([(10.0, 30.0), (30.01, 40.0)], 100.0, False) == (((10.0, 40.0),),)
    assert pw.infrastructure_runs([(10.0, 34.99)], 100.0, False) == ()
    assert pw.infrastructure_runs([(10.0, 35.0)], 100.0, False) == (((10.0, 35.0),),)
    # Arranque de un anillo: se unen solo con loop.
    split = [(0.0, 15.0), (85.0, 100.0)]
    assert pw.infrastructure_runs(split, 100.0, False) == ()
    assert pw.infrastructure_runs(split, 100.0, True) == (((0.0, 15.0), (85.0, 100.0)),)


def _crossing_w(
    along: tuple[tuple[float, float], ...], length: float = 1000.0
) -> pw.IndicioWithdrawal:
    return pw.IndicioWithdrawal(R1, (pw.PieceWithdrawal(0, length, None, False, False, along),))


def test_km_de_un_cruce_y_recorte() -> None:
    from parcel_intel.domain.geometry import MultiLineGeometry

    entry = _entry(((0.0, 1000.0),))
    zone = MultiLineGeometry((((0.0, 3.0), (1000.0, 3.0)),), 25830)
    assert pw.resolve_crossings(_crossing_w(()), entry, zone) == _crossing_w(())
    same = _crossing_w(((100.0, 110.0),))
    assert pw.resolve_crossings(same, entry, zone) is same  # menos de 25 m: el mismo objeto
    resolved = pw.resolve_crossings(_crossing_w(((400.0, 450.0),)), entry, zone)
    [crossing] = resolved.crossings
    assert crossing.km == k0((400.0, 450.0)) and crossing.length_m == 50.0
    parts = pw.remaining_stretches(entry, resolved)
    assert [(p.stretch.km_start, p.stretch.km_end) for p in parts] == [
        (0.0, 400.0),
        (450.0, 1000.0),
    ]
    notes = pw.withdrawal_notes(
        {R1: resolved}, {R1: entry}, pw.withdrawal_sources(_built(), _planning(), _road())
    )
    assert (notes.infrastructure_crossings, notes.infrastructure_metres) == (1, 50)
    assert dict(notes.pieces_by_reason)["suelo_urbano"] == 0


def test_cruce_sin_ventana_de_km_no_se_aplica() -> None:
    from parcel_intel.domain.geometry import MultiLineGeometry

    entry = _entry(())
    zone = MultiLineGeometry((((0.0, 3.0), (1000.0, 3.0)),), 25830)
    resolved = pw.resolve_crossings(_crossing_w(((400.0, 450.0),)), entry, zone)
    assert resolved.crossings == () and resolved.crossings_unmapped == 1
    assert not resolved.affects_publication
    assert pw.remaining_stretches(entry, resolved)[0].stretch is entry.stretches[0]
