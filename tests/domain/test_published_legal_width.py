"""Anchura legal publicada (historia #469, ADR 0093). Casos sintéticos etiquetados."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain import published_legal_width as plw
from parcel_intel.domain.legal_width import (
    ClassificationOrder,
    LegalWidth,
    LegalWidthUnitRef,
    format_metres,
    match_idem_section,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.public_dates import public_day
from parcel_intel.domain.published_legal_width import (
    LEGAL_WIDTH_NO_DATA,
    NO_LEGAL_WIDTH,
    PublishedLegalWidth,
    PublishedLegalWidthError,
    PublishedOrderCitation,
    PublishedWidthValue,
    check_published_legal_width_texts,
    compute_published_legal_width_text_hash,
    published_legal_width,
    render_published_legal_width,
)
from tests.domain.test_legal_width import catalog, order, via

FIGURE_TAIL = (
    ". Es la anchura que fija la orden; la franja dibujada es la de la IDEM y no es un deslinde."
)
SURVEY = " La orden remite el deslinde; la anchura efectiva puede variar."


def _value(
    status: str = "pendiente_de_deslinde",
    metres: float | None = 20.89,
    minimum: float | None = None,
    section: int | None = None,
    order_: ClassificationOrder | None = None,
) -> PublishedWidthValue:
    width = LegalWidth(section or 1, status, metres, minimum)  # type: ignore[arg-type]
    return PublishedWidthValue.from_width(width, section, order_ or order())


def test_fecha_publica_y_cifras() -> None:
    assert public_day(date(1974, 5, 20)) == "20-05-1974"
    assert public_day(date(1969, 10, 8)) == "8-10-1969"
    assert format_metres(33.43) == "33,43"
    assert format_metres(6.0) == "6"
    assert format_metres(20.9) == "20,9"


def test_con_cifra_de_una_sola_anchura_sin_tramo_y_con_deslinde() -> None:
    text = render_published_legal_width("con_cifra", [_value()])
    assert text == (
        "Anchura legal: 20,89 m (orden de clasificación de 8-10-1969, BOE)" + FIGURE_TAIL + SURVEY
    )
    assert "Tramo" not in text


def test_con_cifra_por_tramo_de_una_orden_de_modificacion_sin_deslinde() -> None:
    modification = order("BOE-A-1974-44786", survey_clause=False, kind="modificacion")
    value = _value("fijada_en_orden", 33.43, section=1, order_=modification)
    assert render_published_legal_width("con_cifra", [value]) == (
        "Anchura legal: 33,43 m (Tramo 1 de la orden de modificación de la clasificación de "
        "8-10-1969, BOE)" + FIGURE_TAIL
    )


def test_sin_anchura_en_orden_y_variable() -> None:
    modification = order("BOE-A-1974-44786", survey_clause=False, kind="modificacion")
    none = _value("sin_anchura_en_orden", None, section=2, order_=modification)
    assert render_published_legal_width("sin_anchura_en_orden", [none]) == (
        "Anchura legal: la orden no da anchura para este tramo (Tramo 2 de la orden de "
        "modificación de la clasificación de 8-10-1969, BOE)."
    )
    variable = _value("variable_con_minimo", None, 6.0, order_=modification)
    assert render_published_legal_width("variable_con_minimo", [variable]) == (
        "Anchura legal: variable, con un mínimo de 6 m (orden de modificación de la "
        "clasificación de 8-10-1969, BOE). La determina el deslinde; la franja dibujada es la "
        "de la IDEM y no es un deslinde."
    )


def test_ambigua_cita_todas_las_candidatas() -> None:
    other = order("BOE-A-1974-44786", survey_clause=False, kind="modificacion")
    values = [
        _value(section=1),
        _value("fijada_en_orden", 15.0, section=2, order_=other),
        _value("variable_con_minimo", None, 6.0, order_=other),
        _value("sin_anchura_en_orden", None, section=3, order_=other),
    ]
    values.sort(key=PublishedWidthValue.sort_key)
    text = render_published_legal_width("ambigua", values)
    assert text == (
        "La orden da más de una anchura que puede corresponder a esta vía; se citan todas, "
        "sin elegir ninguna. 20,89 m (Tramo 1 de la orden de clasificación de 8-10-1969, BOE); "
        "mínimo 6 m (orden de modificación de la clasificación de 8-10-1969, BOE); "
        "15 m (Tramo 2 de la orden de modificación de la clasificación de 8-10-1969, BOE); "
        "sin anchura (Tramo 3 de la orden de modificación de la clasificación de 8-10-1969, "
        "BOE)."
    )
    built = PublishedLegalWidth("ambigua", text, tuple(values))
    assert built.values == tuple(values)


def test_sin_dato() -> None:
    assert render_published_legal_width("sin_dato", []) == "Anchura legal: sin dato."
    assert NO_LEGAL_WIDTH.text == LEGAL_WIDTH_NO_DATA
    assert NO_LEGAL_WIDTH.values == ()


@pytest.mark.parametrize(
    ("outcome", "count"),
    [("sin_dato", 1), ("ambigua", 1), ("ambigua", 7), ("con_cifra", 0), ("con_cifra", 2)],
)
def test_numero_de_anchuras_por_resultado(outcome: plw.PublishedWidthOutcome, count: int) -> None:
    values = [_value(section=k) for k in range(1, count + 1)]
    with pytest.raises(PublishedLegalWidthError):
        render_published_legal_width(outcome, values)


def test_estado_distinto_del_resultado_falla() -> None:
    with pytest.raises(PublishedLegalWidthError, match="estado"):
        render_published_legal_width("variable_con_minimo", [_value()])


def test_texto_distinto_del_aprobado_falla() -> None:
    with pytest.raises(PublishedLegalWidthError, match="distinto del aprobado"):
        PublishedLegalWidth("sin_dato", "Anchura legal: 25 m.", ())
    value = _value()
    with pytest.raises(PublishedLegalWidthError, match="distinto del aprobado"):
        PublishedLegalWidth("con_cifra", "Anchura legal: 20,89 m.", (value,))


def test_ambigua_desordenada_falla() -> None:
    values = (_value(section=2), _value(section=1))
    text = render_published_legal_width("ambigua", values)
    with pytest.raises(PublishedLegalWidthError, match="ordenadas"):
        PublishedLegalWidth("ambigua", text, values)


@pytest.mark.parametrize(
    "bad",
    [
        "Anchura legal: según MITECO.",
        "Anchura legal: meramente aproximativa.",
        "Anchura legal: del titular.",
        "Anchura legal: ocupación ilegal.",
        "Anchura legal: 28043A00100001.",
        "Anchura legal: ver ?parcela=1.",
    ],
)
def test_ultima_barrera_del_texto(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    monkeypatch.setattr(plw, "LEGAL_WIDTH_NO_DATA", bad)
    with pytest.raises(PublishedLegalWidthError) as info:
        PublishedLegalWidth("sin_dato", bad, ())
    assert bad not in str(info.value)


def test_marca_de_validacion() -> None:
    validation = plw.PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION
    assert validation.validated_by_founder == date(2026, 12, 1)
    assert validation.validation_url.endswith("/issues/469#issuecomment-7321275154")
    assert validation.text_hash == compute_published_legal_width_text_hash()
    check_published_legal_width_texts()
    with pytest.raises(PublishedLegalWidthError, match="sin marca"):
        check_published_legal_width_texts(None)
    with pytest.raises(PublishedLegalWidthError, match="distintos de los aprobados"):
        check_published_legal_width_texts(
            TextValidation(validation.validated_by_founder, validation.validation_url, "0" * 64)
        )


def test_cambiar_un_texto_cambia_la_huella(monkeypatch: pytest.MonkeyPatch) -> None:
    texts = {**plw.PUBLISHED_LEGAL_WIDTH_TEXTS, "LEGAL_WIDTH_NO_DATA": "Anchura legal: ?"}
    monkeypatch.setattr(plw, "PUBLISHED_LEGAL_WIDTH_TEXTS", texts)
    with pytest.raises(PublishedLegalWidthError):
        check_published_legal_width_texts()


def test_cita_de_la_orden_solo_del_boe() -> None:
    citation = PublishedOrderCitation.from_order(order())
    assert citation.bulletin == "BOE"
    assert citation.record_url == "https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149"
    for field, value in (
        ("bulletin", "BOCM"),
        ("record_url", "https://example.org"),
        ("license", "otra"),
        ("attribution", "otra"),
        ("retrieved_at", date(1900, 1, 1)),
    ):
        with pytest.raises(PublishedLegalWidthError) as info:
            replace(citation, **{field: value})  # type: ignore[arg-type]
        assert str(value) not in str(info.value)


def test_desde_la_asociacion() -> None:
    blanca = via(
        "Vereda de la Blanca",
        LegalWidth(1, "pendiente_de_deslinde", 6.69),
        LegalWidth(2, "pendiente_de_deslinde", 20.89),
    )
    single = via("Vereda del Raso")
    data = catalog(blanca, single)
    casada = match_idem_section(
        "28180", "2818001,2", "Vereda de la Blanca. Tramo 2º", "Vereda", data
    )
    width = published_legal_width(casada, data)
    assert width.outcome == "con_cifra"
    assert [(v.section, v.metres) for v in width.values] == [(2, 20.89)]
    assert "(Tramo 2 de la orden de clasificación de 8-10-1969, BOE)" in width.text
    raso = published_legal_width(
        match_idem_section("28180", "2818002", "Vereda del Raso", "Vereda", data), data
    )
    assert raso.values[0].section is None
    assert "Tramo" not in raso.text
    nothing = published_legal_width(
        match_idem_section("28180", "2818003", "Otra", "Vereda", data), data
    )
    assert nothing == NO_LEGAL_WIDTH
    anejo = published_legal_width(
        match_idem_section("28180", "2818004", "Abrevadero", "Abrevadero", data), data
    )
    assert anejo == NO_LEGAL_WIDTH
    without = published_legal_width(
        match_idem_section("28180", "2818002", "Vereda del Raso", "Vereda", None), None
    )
    assert without == NO_LEGAL_WIDTH


def test_ambigua_desde_la_asociacion_y_tope() -> None:
    orders = [order(f"BOE-A-1969-{n}") for n in range(1, 9)]
    trails = [
        via("Vereda del Raso", LegalWidth(1, "pendiente_de_deslinde", 10.0 + n), order_=o)
        for n, o in enumerate(orders[:3])
    ]
    data = catalog(*trails)
    match = match_idem_section("28180", "2818002", "Vereda del Raso", "Vereda", data)
    width = published_legal_width(match, data)
    assert width.outcome == "ambigua"
    assert [v.metres for v in width.values] == [10.0, 11.0, 12.0]
    with pytest.raises(PublishedLegalWidthError, match="sin catálogo"):
        published_legal_width(match, None)
    many = replace(
        match,
        candidates=tuple(
            LegalWidthUnitRef(o.identifier, "Vereda del Raso", None) for o in orders[:7]
        ),
    )
    with pytest.raises(PublishedLegalWidthError, match="más de 6"):
        published_legal_width(many, data)
