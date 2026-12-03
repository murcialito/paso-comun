"""Dominio de la capa `franjas` (historia #538). Entradas sintéticas."""

import dataclasses
from datetime import date

import pytest

from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import CATASTRO_ATTRIBUTION, TextValidation
from parcel_intel.domain.published_strip import (
    PublishedStrip,
    PublishedStripCard,
    PublishedStripSignal,
    StripPublicationError,
    build_strip_layer,
    catastro_citation,
    format_percentage,
    strip_public_id,
    text_problem,
)
from parcel_intel.domain.published_strip_texts import (
    STRIP_INDICIO_TEXT_VALIDATION,
    WIDTH_EVIDENCE_TEMPLATE,
    compute_strip_indicio_text_hash,
    strip_indicio_texts_approved,
)

EVIDENCE = WIDTH_EVIDENCE_TEMPLATE.format(porcentaje="20 %")
CITATION = "Dirección General del Catastro, 01/12/2026"


def _provenance(day: int, redistribution: Redistribution) -> Provenance:
    return Provenance(
        source="Fuente sintética",
        url=f"https://example.invalid/{day}",
        retrieved_at=date(2026, 11, day),
        license="licencia sintética",
        redistribution=redistribution,
    )


def _signal(**changes: object) -> PublishedStripSignal:
    base = PublishedStripSignal(
        signal="estrechamiento_via_pecuaria",
        confidence="media",
        evidence=EVIDENCE,
        citation=CITATION,
        attribution=CATASTRO_ATTRIBUTION,
        review_mode="simple",
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("fraction", "expected"),
    [
        (0.0, "menos del 1 %"),
        (0.004, "menos del 1 %"),
        (0.005, "1 %"),
        (0.125, "13 %"),
        (0.135, "14 %"),
        (0.2, "20 %"),
        (1.0, "100 %"),
    ],
)
def test_porcentaje_redondeo_half_up(fraction: float, expected: str) -> None:
    assert format_percentage(fraction) == expected


def test_porcentaje_fuera_de_rango() -> None:
    with pytest.raises(StripPublicationError):
        format_percentage(1.5)


def test_id_publico_solo_con_datos_publicos() -> None:
    public = strip_public_id("28043", "2804302-1")
    assert len(public) == 16
    assert public == strip_public_id("28043", "2804302-1")
    assert public != strip_public_id("28043", "2804302-2")
    assert public != strip_public_id("28013", "2804302-1")


def test_cita_con_la_fecha_mas_antigua() -> None:
    provenance = (
        _provenance(28, Redistribution.INTERNAL_ONLY),
        _provenance(3, Redistribution.INTERNAL_ONLY),
    )
    assert catastro_citation(provenance) == "Dirección General del Catastro, 03/11/2026"
    with pytest.raises(StripPublicationError):
        catastro_citation(())


def test_marca_de_los_textos() -> None:
    assert strip_indicio_texts_approved()
    other = TextValidation(
        date(2026, 12, 2), STRIP_INDICIO_TEXT_VALIDATION.validation_url, "0" * 64
    )
    assert not strip_indicio_texts_approved(other)
    assert STRIP_INDICIO_TEXT_VALIDATION.text_hash == compute_strip_indicio_text_hash()


@pytest.mark.parametrize(
    "changes",
    [
        {"evidence": "Según Catastro, mucho."},
        {"evidence": WIDTH_EVIDENCE_TEMPLATE.format(porcentaje="0 %")},
        {"citation": None},
        {"citation": "Catastro, 01/12/2026"},
        {"attribution": "otra"},
        {"review_mode": "triple"},
        {"confidence": "muy alta"},
        {"signal": "ocupacion_franja_sigpac"},
        {"signal": "parcela_en_franja"},
    ],
)
def test_senal_revalida_sus_textos(changes: dict[str, object]) -> None:
    with pytest.raises(StripPublicationError):
        _signal(**changes)


def test_ficha_solo_con_los_textos_aprobados() -> None:
    PublishedStripCard()
    with pytest.raises(StripPublicationError):
        PublishedStripCard(text="Otro texto.")


def test_pieza_rechaza_lineas_nombres_vetados_y_sigpac() -> None:
    square = Geometry(rings=(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)),), srid=25830)

    def strip(**changes: object) -> PublishedStrip:
        base = PublishedStrip(
            municipality_code="28043",
            piece_id="2804301",
            via="vp-2804301",
            name="Vereda de la Sierra",
            trail_type="Vereda",
            card=PublishedStripCard(),
            signals=(_signal(),),
            geometry=square,
        )
        return dataclasses.replace(base, **changes)  # type: ignore[arg-type]

    strip()
    for changes in (
        {"geometry": MultiLineGeometry(lines=(((0.0, 0.0), (1.0, 1.0)),), srid=25830)},
        {"name": "Vereda ilegal"},
        {"name": "Vereda del recinto"},
        {"name": "Vereda 28043A00100012"},
        {"signals": ()},
        {"signals": (_signal(), _signal())},
        {"via": "2804301"},
    ):
        with pytest.raises(StripPublicationError):
            strip(**changes)


def test_texto_problema_no_repite_el_valor() -> None:
    problem = text_problem("SIGPAC 28043A00100012", internal_sources_closed=True)
    assert problem is not None and "28043A00100012" not in problem
    assert text_problem("Vereda de la Sierra", internal_sources_closed=True) is None
    assert text_problem("según SIGPAC", internal_sources_closed=False) is None


def test_sin_aprobados_no_hay_capa() -> None:
    public = _provenance(1, Redistribution.PUBLIC)
    assert build_strip_layer("28043", "Colmenar de Oreja", [], {}, public, {}) is None
