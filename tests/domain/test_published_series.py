"""Recorrido publicable de un tramo (historia #879, ADR 0155). Datos sintéticos."""

import dataclasses

import pytest

from parcel_intel.domain.comparison_image import DECLARED_GAPS, FLIGHTS, attribution_for
from parcel_intel.domain.comparison_series import SERIES_POLICY, SeriesImage
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.published_comparison import (
    IMAGE_ALT_TEXT,
    ComparisonManifestNotUsableError,
    ComparisonNotPublishableError,
)
from parcel_intel.domain.published_series import (
    RecorridoImage,
    RecorridoNotes,
    RecorridoWindow,
    build_recorrido,
    check_series_manifest,
    select_recorrido,
)
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar
from tests.series_support import derive_series

MANIFEST = publicar.manifest_for(list(generar.candidates().values()))
SERIES = derive_series(MANIFEST, extra=(2012, "CM_1975"))
INE = MANIFEST.municipality_code


def _notes() -> RecorridoNotes:
    return check_series_manifest(SERIES, INE, IMAGE_ALT_TEXT)


def test_tabla_de_vuelos_en_el_orden_de_la_serie() -> None:
    notes = _notes()
    assert notes.policy == "imagenes_comparacion v3"
    assert [f.vintage for f in notes.flights] == list(SERIES.series.flights)
    for flight in notes.flights:
        info = FLIGHTS[flight.vintage]
        assert flight.attribution == attribution_for(flight.vintage)
        assert flight.alt_text == f"Ortofoto de {info.period} con el tramo por comprobar marcado"
        assert flight.notice == info.notice and flight.source == info.source
    assert [e.reason for e in notes.excluded] == [e.reason for e in SERIES.series.excluded]


@pytest.mark.parametrize(
    "change",
    [
        {"municipality_code": "28999"},
        {"policy": CriterionRef("imagenes_comparacion", 2)},
        {"gaps": ()},
    ],
)
def test_manifiesto_no_utilizable(change: dict[str, object]) -> None:
    with pytest.raises(ComparisonManifestNotUsableError) as error:
        check_series_manifest(dataclasses.replace(SERIES, **change), INE, IMAGE_ALT_TEXT)  # type: ignore[arg-type]
    assert "imagenes-serie" in error.value.reason or "municipio" in error.value.reason
    assert SERIES.policy == SERIES_POLICY and SERIES.gaps == DECLARED_GAPS


def test_recorrido_indices_crecientes_y_sin_cobertura_fuera() -> None:
    notes = _notes()
    for comparison in MANIFEST.stretches:
        series = SERIES.stretch(comparison.stretch_id)
        assert series is not None
        recorrido = build_recorrido(comparison, series, notes)
        assert len(recorrido.windows) == len(comparison.windows)
        for window, source in zip(recorrido.windows, series.windows, strict=True):
            assert [i.flight_index for i in window.images] == [
                i for i, f in enumerate(source.flights) if f.image is not None
            ]
        assert len(recorrido.images()) == sum(len(w.images) for w in recorrido.windows)


def test_ausente_e_incoherente() -> None:
    notes = _notes()
    comparison = MANIFEST.stretches[0]
    series = SERIES.stretch(comparison.stretch_id)
    assert series is not None
    with pytest.raises(ComparisonNotPublishableError, match="imagenes-serie"):
        build_recorrido(comparison, None, notes)
    window = series.windows[0]
    for bad in (
        dataclasses.replace(series, status="tramo_demasiado_largo"),
        dataclasses.replace(series, windows=series.windows[1:]),
        dataclasses.replace(
            series,
            windows=(dataclasses.replace(window, stretch_px=()), *series.windows[1:]),
        ),
        dataclasses.replace(
            series,
            windows=(dataclasses.replace(window, flights=window.flights[1:]), *series.windows[1:]),
        ),
    ):
        with pytest.raises(ComparisonNotPublishableError, match="imagenes-serie"):
            build_recorrido(comparison, bad, notes)


def test_imagen_no_publicable() -> None:
    notes = _notes()
    comparison = MANIFEST.stretches[0]
    series = SERIES.stretch(comparison.stretch_id)
    assert series is not None
    window = series.windows[0]
    index = next(i for i, f in enumerate(window.flights) if f.image is not None)
    entry = window.flights[index]
    assert entry.image is not None
    for provenance in (
        dataclasses.replace(entry.image.provenance, license="CC BY-NC"),
        dataclasses.replace(entry.image.provenance, redistribution=Redistribution.INTERNAL_ONLY),
        dataclasses.replace(entry.image.provenance, source="otra"),
    ):
        image = SeriesImage(entry.image.sha256, entry.image.byte_size, provenance)
        flights = list(window.flights)
        flights[index] = dataclasses.replace(entry, image=image)
        bad = dataclasses.replace(
            series,
            windows=(dataclasses.replace(window, flights=tuple(flights)), *series.windows[1:]),
        )
        with pytest.raises(ComparisonNotPublishableError, match="no es publicable"):
            build_recorrido(comparison, bad, notes)


def test_indices_no_crecientes_no_valen() -> None:
    window = build_recorrido(
        MANIFEST.stretches[0], SERIES.stretch(MANIFEST.stretches[0].stretch_id), _notes()
    ).windows[0]
    image = RecorridoImage(1, "u", window.images[0].retrieved_at)
    with pytest.raises(ValueError, match="estrictamente crecientes"):
        RecorridoWindow(window.window, (image, image))


def test_select_recorrido() -> None:
    recorrido = build_recorrido(
        MANIFEST.stretches[0], SERIES.stretch(MANIFEST.stretches[0].stretch_id), _notes()
    )
    assert select_recorrido(recorrido, None).windows == ()
    assert select_recorrido(recorrido, 0).windows == (recorrido.windows[0],)
