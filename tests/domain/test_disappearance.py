"""Dominio del intervalo de desaparición (historia #252, ADR 0063). Todo sintético."""

import dataclasses
from datetime import UTC, datetime
from typing import Any

import pytest

from parcel_intel.domain.comparison_image import FLIGHTS, attribution_for
from parcel_intel.domain.disappearance import (
    DisappearanceInterval,
    Inconclusive,
    InvalidYearObservationError,
    NoChange,
    NotObserved,
    ObservationState,
    SeriesEntry,
    SeriesImage,
    SeriesNotAvailableError,
    StaleYearObservationError,
    YearObservation,
    check_observations_current,
    comparison_series,
    compute_interval,
    period_years,
    reconcile_observations,
    series_fingerprint,
    vintage_from_label,
    vintage_label,
)
from parcel_intel.domain.orthophoto import HistoricalVintage
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar as revision

WHEN = datetime(2026, 11, 28, tzinfo=UTC)
CANDIDATE_ID = "cb30d538bb5ea601"
SHA = "a" * 64


def entry(vintage: HistoricalVintage, windows: tuple[int, ...] = (0,)) -> SeriesEntry:
    flight = FLIGHTS[vintage]
    start, end = period_years(flight.period)
    images = tuple(SeriesImage(i, f"https://ejemplo.invalido/{i}", "3" * 64) for i in windows)
    return SeriesEntry(
        vintage, "franja", flight.period, start, end, attribution_for(vintage), images,
        series_fingerprint(vintage, images),
    )  # fmt: skip


def observed(
    vintage: HistoricalVintage, state: ObservationState, sha: str = SHA
) -> YearObservation:
    return YearObservation(
        CANDIDATE_ID,
        vintage,
        state,
        "revisora-sintetica",
        WHEN,
        sha,
    )


SERIES = tuple(entry(v) for v in ("SIGPAC", 2006, 2009, 2011, 2014, 2023))


def interval(*states: ObservationState) -> object:
    return compute_interval(
        SERIES, [observed(e.vintage, s) for e, s in zip(SERIES, states, strict=True)]
    )


def test_intervalo_de_la_serie_sintetica() -> None:
    result = interval("visible", "visible", "visible", "no_visible", "no_visible", "no_visible")
    assert isinstance(result, DisappearanceInterval)
    assert (result.from_year, result.to_year) == (2009, 2011)
    assert result.visible.entry.vintage == 2009
    assert result.not_visible.entry.vintage == 2011


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (("visible",) * 6, NoChange("sin_cambio")),
        (("no_visible",) * 6, NoChange("no_visible_en_toda_la_serie")),
        (
            ("no_visible", "no_visible", "visible", "visible", "visible", "visible"),
            Inconclusive("reaparece"),
        ),
        (
            ("visible", "no_concluyente", "no_visible", "no_visible", "no_visible", "no_visible"),
            Inconclusive("ano_sin_observar"),
        ),
        (
            ("no_concluyente",) * 6,
            Inconclusive("sin_observaciones_concluyentes"),
        ),
    ],
)
def test_resultados_sin_intervalo(states: tuple[ObservationState, ...], expected: object) -> None:
    assert interval(*states) == expected


def test_sin_observaciones_y_una_sola() -> None:
    assert compute_interval(SERIES, []) == NotObserved()
    one = [observed(2009, "visible")]
    assert compute_interval(SERIES, one) == Inconclusive("una_sola_observacion")
    two_with_one_inconclusive = [observed(2009, "visible"), observed(2011, "no_concluyente")]
    assert compute_interval(SERIES, two_with_one_inconclusive) == Inconclusive(
        "una_sola_observacion"
    )


def test_un_vuelo_sin_observar_entre_a_y_b_no_ensancha_el_intervalo() -> None:
    result = compute_interval(SERIES, [observed(2006, "visible"), observed(2014, "no_visible")])
    assert result == Inconclusive("ano_sin_observar")


def test_periodos_solapados() -> None:
    series = (entry("OLISTAT"), entry("SIGPAC"))
    result = compute_interval(
        series, [observed("OLISTAT", "visible"), observed("SIGPAC", "no_visible")]
    )
    assert result == Inconclusive("periodos_solapados")


def test_periodo_como_inicio_y_fin() -> None:
    series = (entry("OLISTAT"), entry(2006))
    result = compute_interval(
        series, [observed("OLISTAT", "visible"), observed(2006, "no_visible")]
    )
    assert isinstance(result, DisappearanceInterval)
    assert (result.from_year, result.to_year) == (1997, 2006)


def test_vuelos_nuevos_solo_cambian_datos() -> None:
    series = tuple(entry(v) for v in ("CM_1975", "CM_1991", 2006))
    result = compute_interval(
        series,
        [
            observed("CM_1975", "visible"),
            observed("CM_1991", "visible"),
            observed(2006, "no_visible"),
        ],
    )
    assert isinstance(result, DisappearanceInterval)
    assert (result.from_year, result.to_year) == (1991, 2006)


def test_precondicion_de_compute_interval() -> None:
    with pytest.raises(ValueError):
        compute_interval(SERIES, [observed(2017, "visible")])
    with pytest.raises(ValueError):
        compute_interval(SERIES, [observed(2006, "visible"), observed(2006, "no_visible")])


def test_etiquetas_y_periodos() -> None:
    assert vintage_label(2009) == "2009"
    assert vintage_from_label("2009") == 2009
    assert vintage_from_label("OLISTAT") == "OLISTAT"
    assert vintage_from_label("2010") is None
    assert period_years("1997-2003") == (1997, 2003)
    for bad in ("reciente", "2003-1997", "97"):
        with pytest.raises(ValueError):
            period_years(bad)


def test_la_huella_depende_de_los_sha_y_del_indice_de_ventana() -> None:
    base = (SeriesImage(0, "u", "1" * 64),)
    assert series_fingerprint(2006, base) == series_fingerprint(
        2006, (SeriesImage(0, "otra-url", "1" * 64),)
    )
    assert series_fingerprint(2006, base) != series_fingerprint(
        2006, (SeriesImage(0, "u", "2" * 64),)
    )
    assert series_fingerprint(2006, base) != series_fingerprint(
        2006, (SeriesImage(1, "u", "1" * 64),)
    )
    assert series_fingerprint(2006, base) != series_fingerprint(2009, base)


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_id": "XYZ"},
        {"vintage": 2010},
        {"state": "tal vez"},
        {"reviewed_by": "-no valido-"},
        {"reviewed_at": datetime(2026, 11, 28)},
        {"image_sha256": "abc"},
        {"note": "   "},
    ],
)
def test_observacion_invalida(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidYearObservationError):
        dataclasses.replace(observed(2006, "visible"), **changes)


# --- serie real a partir de la fixture de #172 ---------------------------------------------
CANDIDATES = revision.candidates()
APPROVED = CANDIDATES["aprobado"]


def test_serie_del_candidato_aprobado() -> None:
    comparison = publicar.stretch_comparison(APPROVED)
    series = comparison_series(APPROVED.stretch, comparison)
    assert [vintage_label(e.vintage) for e in series] == ["OLISTAT", "2006", "2017", "2023"]
    assert [(e.start_year, e.end_year) for e in series] == [
        (1997, 1999), (2006, 2006), (2017, 2017), (2023, 2023),
    ]  # fmt: skip


def test_serie_no_disponible_si_el_tramo_es_demasiado_largo_o_incoherente() -> None:
    comparison = publicar.stretch_comparison(APPROVED)
    too_long = dataclasses.replace(comparison, status="tramo_demasiado_largo", windows=())
    with pytest.raises(SeriesNotAvailableError):
        comparison_series(APPROVED.stretch, too_long)
    with pytest.raises(SeriesNotAvailableError):
        comparison_series(CANDIDATES["propuesto"].stretch, comparison)


def test_serie_multiventana_con_un_vuelo_solo_en_una_ventana() -> None:
    from tests.fixtures.candidatos_publicar import generar_idem

    candidate = generar_idem.two_window_candidate()
    comparison = publicar.stretch_comparison(candidate)
    assert len(comparison.windows) == 2
    first, second = comparison.windows
    dropped = tuple(i for i in second.images if i.vintage != 2006)
    partial = dataclasses.replace(
        comparison, windows=(first, dataclasses.replace(second, images=dropped))
    )
    before = {e.vintage: e for e in comparison_series(candidate.stretch, comparison)}
    after = {e.vintage: e for e in comparison_series(candidate.stretch, partial)}
    assert [i.window_index for i in before[2006].images] == [0, 1]
    assert [i.window_index for i in after[2006].images] == [0]
    assert before[2006].fingerprint != after[2006].fingerprint
    assert before[2017].fingerprint == after[2017].fingerprint
    changed = dataclasses.replace(second.images[0], sha256="9" * 64)
    other = dataclasses.replace(
        comparison,
        windows=(first, dataclasses.replace(second, images=(changed, *second.images[1:]))),
    )
    renamed = {e.vintage: e for e in comparison_series(candidate.stretch, other)}
    assert (
        renamed[second.images[0].vintage].fingerprint
        != before[second.images[0].vintage].fingerprint
    )


def test_vigencia_caducada_y_huerfana() -> None:
    report = revision.report()
    manifest = publicar.manifest_for(list(CANDIDATES.values()))
    current = comparison_series(APPROVED.stretch, publicar.stretch_comparison(APPROVED))
    by_vintage = {e.vintage: e.fingerprint for e in current}
    good = observed(2006, "visible", by_vintage[2006])
    stale = observed(2017, "no_visible", "f" * 64)
    out_of_series = observed(2011, "visible")
    other = dataclasses.replace(good, candidate_id="0123456789abcdef")
    state = reconcile_observations(
        dataclasses.replace(report, candidates=report.candidates),
        manifest,
        [APPROVED_OBS(good), stale, out_of_series, other],
    )
    assert state.stale() == ((APPROVED.candidate_id, "2017"),)
    assert set(state.orphan_keys()) == {
        (APPROVED.candidate_id, "2011"),
        ("0123456789abcdef", "2006"),
    }
    assert not state.is_current()
    with pytest.raises(StaleYearObservationError) as caught:
        check_observations_current(state)
    assert "2017" in str(caught.value)
    only_good = reconcile_observations(report, manifest, [APPROVED_OBS(good)])
    assert only_good.is_current()
    check_observations_current(only_good)


def APPROVED_OBS(observation: YearObservation) -> YearObservation:
    return dataclasses.replace(observation, candidate_id=APPROVED.candidate_id)


def test_par_repetido_se_rechaza() -> None:
    report = revision.report()
    manifest = publicar.manifest_for(list(CANDIDATES.values()))
    one = APPROVED_OBS(observed(2006, "visible"))
    with pytest.raises(InvalidYearObservationError):
        reconcile_observations(report, manifest, [one, one])
