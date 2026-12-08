"""Tests del contexto de planeamiento del indicio (historia #403, ADR 0124)."""

from datetime import date

import pytest

from parcel_intel.domain import indicio_planning_context as module
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import (
    PLANNING_CONTEXT_TEXT_VALIDATION,
    InvalidPlanningContextError,
    LineAreaLengths,
    PlanningInstrumentCitation,
    PublishedPlanningContext,
    compute_planning_context_text_hash,
    planning_context_for_feature,
    planning_context_text_fingerprint,
    planning_context_text_problems,
    planning_context_texts_approved,
    render_planning_context,
)
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation

PROVENANCE = Provenance(
    "idem", "https://example.invalid/idem", date(2026, 12, 6), "CC BY 4.0", Redistribution.PUBLIC
)
SQUARE = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
NS = PlanningInstrumentCitation("NORMAS SUBSIDIARIAS", date(1985, 6, 20))


def _zone(identifier: str, instrument: str, when: date) -> PlanningZone:
    return PlanningZone(
        identifier,
        PlanningCategory.PARCELACION_CATALOGADA,
        "texto oficial",
        instrument,
        when,
        (SQUARE,),
        PROVENANCE,
    )


def test_la_marca_casa_con_la_huella_y_otra_no() -> None:
    assert PLANNING_CONTEXT_TEXT_VALIDATION is not None
    assert PLANNING_CONTEXT_TEXT_VALIDATION.text_hash == compute_planning_context_text_hash()
    assert planning_context_texts_approved(PLANNING_CONTEXT_TEXT_VALIDATION)
    assert not planning_context_texts_approved(None)
    other = TextValidation(date(2026, 12, 8), "https://example.invalid", "0" * 64)
    assert not planning_context_texts_approved(other)


def test_la_huella_cambia_si_cambia_un_texto(monkeypatch: pytest.MonkeyPatch) -> None:
    before = compute_planning_context_text_hash()
    texts = dict(module.PLANNING_CONTEXT_TEXTS, SEPARADOR=" / ")
    monkeypatch.setattr(module, "PLANNING_CONTEXT_TEXTS", texts)
    assert compute_planning_context_text_hash() != before
    assert planning_context_text_fingerprint().splitlines()[0].startswith("INSTRUMENTO|")


def test_sin_palabras_vetadas() -> None:
    assert planning_context_text_problems() == ()


def test_render_con_uno_y_dos_instrumentos() -> None:
    text = render_planning_context(245, [NS])
    assert "unos 245 m de este tramo" in text
    assert "(NORMAS SUBSIDIARIAS, 1985)" in text
    two = render_planning_context(12, [NS, PlanningInstrumentCitation("PLAN", date(1999, 1, 1))])
    assert "(NORMAS SUBSIDIARIAS, 1985; PLAN, 1999)" in two
    with pytest.raises(InvalidPlanningContextError):
        render_planning_context(12, [])


@pytest.mark.parametrize(
    ("metres", "text", "instruments"),
    [
        (9, None, (NS,)),
        (True, None, (NS,)),
        (12, "otro texto", (NS,)),
        (12, None, ()),
    ],
)
def test_bloque_invalido(
    metres: int, text: str | None, instruments: tuple[PlanningInstrumentCitation, ...]
) -> None:
    with pytest.raises(InvalidPlanningContextError):
        PublishedPlanningContext(
            "parcelacion_catalogada",
            metres,
            text if text is not None else render_planning_context(12, [NS]),
            instruments,
            date(2026, 12, 6),
        )


def test_por_feature_umbral_redondeo_e_instrumentos_cruzados() -> None:
    zones = [
        _zone("a", "PLAN B", date(1999, 1, 1)),
        _zone("b", "NORMAS", date(1985, 1, 1)),
        _zone("c", "SIN CRUCE", date(1970, 1, 1)),
        _zone("d", "NORMAS", date(1985, 1, 1)),
    ]
    assert (
        planning_context_for_feature(LineAreaLengths((9.9, 0, 0, 0), 9.9), zones, date.today())
        is None
    )
    context = planning_context_for_feature(
        LineAreaLengths((5.0, 5.6, 0.0, 1.0), 10.6), zones, date(2026, 12, 6)
    )
    assert context is not None
    assert context.metres_inside == 11
    assert [(c.instrument, c.instrument_date.year) for c in context.instruments] == [
        ("NORMAS", 1985),
        ("PLAN B", 1999),
    ]
    assert context.consulted_on == date(2026, 12, 6)
    with pytest.raises(ValueError):
        planning_context_for_feature(LineAreaLengths((1.0,), 12.0), zones, date.today())
    with pytest.raises(ValueError):
        planning_context_for_feature(LineAreaLengths((0, 0, 0, 0), 12.0), zones, date.today())
