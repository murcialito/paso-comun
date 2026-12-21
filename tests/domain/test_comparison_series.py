"""Serie completa de vuelos, política v3 (historia #860, ADR 0152)."""

from datetime import date

import pytest

from parcel_intel.domain.comparison_image import DECLARED_GAPS, FLIGHTS, attribution_for
from parcel_intel.domain.comparison_series import (
    SERIES_CANDIDATES,
    SERIES_POLICY,
    ExcludedFlight,
    FlightSeries,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution

WINDOW = OrthophotoWindow(0, 0, 224, 224, 25830, 448, 448)


def test_politica_v3() -> None:
    assert (SERIES_POLICY.identifier, SERIES_POLICY.version) == ("imagenes_comparacion", 3)


def test_candidatos_son_las_claves_de_flights() -> None:
    assert set(SERIES_CANDIDATES) == set(FLIGHTS)
    assert len(SERIES_CANDIDATES) == len(set(SERIES_CANDIDATES)) == 17


def test_flight_series_entra_con_una_ventana() -> None:
    series = flight_series({2012: 1, 2023: 3}, windows_probed=3)
    assert 2012 in series.flights and 2023 in series.flights
    assert len(series.flights) == 2
    assert series.excluded[0] == ExcludedFlight("AMS_1956-1957", "sin_imagen_en_el_municipio", 3)
    assert len(series.excluded) == 15


def test_flight_series_sin_ventanas() -> None:
    series = flight_series({}, windows_probed=0)
    assert series.flights == ()
    assert [e.vintage for e in series.excluded] == list(SERIES_CANDIDATES)
    assert {e.reason for e in series.excluded} == {"sin_ventanas"}
    assert {e.windows_probed for e in series.excluded} == {0}


def test_flight_series_cero_cuenta_como_sin_imagen() -> None:
    series = flight_series({2012: 0}, windows_probed=2)
    assert 2012 not in series.flights


def test_flight_series_rechaza_particion_incorrecta() -> None:
    with pytest.raises(ValueError, match="a la vez"):
        FlightSeries((2012,), (ExcludedFlight(2012, "sin_ventanas", 0),))
    with pytest.raises(ValueError, match="subsecuencia"):
        FlightSeries((2024, 2012), ())
    with pytest.raises(ValueError, match="resto"):
        FlightSeries(SERIES_CANDIDATES[1:], ())


def _flight(vintage: int, image: bool = True) -> SeriesFlight:
    provenance = Provenance(
        "pnoa-historico", "u", date(2026, 12, 21), "CC BY 4.0", Redistribution.PUBLIC
    )
    return SeriesFlight(
        vintage,
        FLIGHTS[vintage].period,
        FLIGHTS[vintage].resolution_m,
        attribution_for(vintage),
        SeriesImage("0" * 64, 10, provenance) if image else None,
    )


def _manifest(stretches: tuple[StretchSeries, ...]) -> SeriesManifest:
    series = flight_series({2012: 1, 2023: 1}, 1)
    return SeriesManifest("28043", SERIES_POLICY, series, DECLARED_GAPS, stretches)


def test_manifiesto_exige_las_entradas_de_la_serie_en_orden() -> None:
    good = SeriesWindow(WINDOW, (), (_flight(2012, image=False), _flight(2023)))
    manifest = _manifest((StretchSeries("a" * 16, "generada", (good,)),))
    assert manifest.window_count == 1
    assert manifest.stretch("a" * 16) is not None and manifest.stretch("b" * 16) is None
    wrong = SeriesWindow(WINDOW, (), (_flight(2023), _flight(2012)))
    with pytest.raises(ValueError, match="en su orden"):
        _manifest((StretchSeries("a" * 16, "generada", (wrong,)),))


def test_manifiesto_ids_unicos_y_ordenados() -> None:
    a = StretchSeries("a" * 16, "tramo_demasiado_largo", ())
    b = StretchSeries("b" * 16, "tramo_demasiado_largo", ())
    with pytest.raises(ValueError, match="repetidos"):
        _manifest((a, a))
    with pytest.raises(ValueError, match="ordenados"):
        _manifest((b, a))
