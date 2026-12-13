"""Dominio de la anchura legal de vías pecuarias (historia #283). Casos sintéticos."""

from datetime import date

import pytest

from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    REASON_ANEJO,
    REASON_NO_MATCH,
    REASON_NO_ORDER,
    REASON_TRAMO_CONFLICT,
    ClassificationOrder,
    ClassifiedLivestockTrail,
    InvalidLegalWidthError,
    LegalWidth,
    LegalWidthCatalog,
    LegalWidthStatus,
    LegalWidthUnitRef,
    associate_legal_widths,
    boe_record_url,
    describe_legal_width,
    normalize_trail_name,
    split_idem_section,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.provenance import Provenance, Redistribution
from tests.legal_width_support import idem_trail

PDF = "https://www.boe.es/boe/dias/1969/10/16/pdfs/A16179-16179.pdf"


def order(
    identifier: str = "BOE-A-1969-49149", survey_clause: bool = True, **changes: object
) -> ClassificationOrder:
    values: dict[str, object] = {
        "identifier": identifier,
        "kind": "clasificacion",
        "order_date": date(1969, 10, 8),
        "record_url": boe_record_url(identifier),
        "pdf_url": PDF,
        "attribution": BOE_ATTRIBUTION,
        "survey_clause": survey_clause,
        "provenance": Provenance(
            BOE_SOURCE, PDF, date(2026, 11, 27), BOE_REUSE_LICENSE, Redistribution.INTERNAL_ONLY
        ),
    }
    values.update(changes)
    return ClassificationOrder(**values)  # type: ignore[arg-type]


def via(
    name: str,
    *widths: LegalWidth,
    order_: ClassificationOrder | None = None,
    idem_code: str | None = None,
) -> ClassifiedLivestockTrail:
    return ClassifiedLivestockTrail(
        name=name,
        trail_class="vereda",
        municipality_code="28180",
        widths=widths or (LegalWidth(1, "pendiente_de_deslinde", 20.89),),
        order=order_ or order(),
        idem_trail_code=idem_code,
    )


def catalog(*trails: ClassifiedLivestockTrail) -> LegalWidthCatalog:
    orders: list[ClassificationOrder] = []
    for trail in trails:
        if trail.order not in orders:
            orders.append(trail.order)
    return LegalWidthCatalog("28180", tuple(orders), trails)


# --- Normalización y tramo -------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Vereda de La Blanca", "vereda de la blanca"),
        ("  Cañada   GALIANA. ", "canada galiana"),
        ("Colada del Puente de Tablas o del Quiñón", "colada del puente de tablas o del quinon"),
        ("«Vereda del Raso»", "vereda del raso"),
        (
            "Vereda del Rosario, Rostro de Valquegigoso",
            "vereda del rosario, rostro de valquegigoso",
        ),
        ("Cañada de la Sierra a  San Miguel", "canada de la sierra a san miguel"),
    ],
)
def test_normalize_trail_name(raw: str, expected: str) -> None:
    assert normalize_trail_name(raw) == expected


def test_normalize_nfd_y_nfc_dan_lo_mismo() -> None:
    import unicodedata

    nfd = unicodedata.normalize("NFD", "Vereda de San José")
    assert normalize_trail_name(nfd) == normalize_trail_name("Vereda de San José")


@pytest.mark.parametrize(
    ("name", "code", "expected"),
    [
        ("Vereda de la Blanca. Tramo 1º", "2805203,1", ("Vereda de la Blanca", 1, False)),
        ("Vereda de las Asperillas.(Tramo 2)", "2818003,2", ("Vereda de las Asperillas", 2, False)),
        ("Vereda de la Blanca. Tramo 2º", "2805203", ("Vereda de la Blanca", 2, False)),
        ("Vereda de la Blanca", "2805203,2", ("Vereda de la Blanca", 2, False)),
        ("Vereda del Cristo", "2804301", ("Vereda del Cristo", None, False)),
        ("Vereda de la Blanca. TRAMO 1ª", "2805203,2", ("Vereda de la Blanca", None, True)),
    ],
)
def test_split_idem_section(name: str, code: str, expected: tuple[str, int | None, bool]) -> None:
    assert split_idem_section(name, code) == expected


# --- Invariantes -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "metres", "minimum"),
    [
        ("fijada_en_orden", None, None),
        ("fijada_en_orden", 0.0, None),
        ("pendiente_de_deslinde", -1.0, None),
        ("pendiente_de_deslinde", 20.89, 6.0),
        ("pendiente_de_deslinde", float("nan"), None),
        ("pendiente_de_deslinde", 20.891, None),
        ("variable_con_minimo", None, None),
        ("variable_con_minimo", 20.89, 6.0),
        ("sin_anchura_en_orden", 20.89, None),
        ("sin_anchura_en_orden", None, 6.0),
    ],
)
def test_legal_width_rechaza_cifras_incoherentes(
    status: LegalWidthStatus, metres: float | None, minimum: float | None
) -> None:
    with pytest.raises(InvalidLegalWidthError):
        LegalWidth(1, status, metres, minimum)


def test_legal_width_rechaza_tramo_no_positivo_y_bool() -> None:
    with pytest.raises(InvalidLegalWidthError):
        LegalWidth(0, "sin_anchura_en_orden")
    with pytest.raises(InvalidLegalWidthError):
        LegalWidth(True, "sin_anchura_en_orden")
    with pytest.raises(InvalidLegalWidthError):
        LegalWidth(1, "fijada_en_orden", True)


def test_tramos_consecutivos() -> None:
    with pytest.raises(InvalidLegalWidthError, match="consecutivos"):
        via("Vereda", LegalWidth(2, "pendiente_de_deslinde", 20.89))
    with pytest.raises(InvalidLegalWidthError, match="consecutivos"):
        via(
            "Vereda",
            LegalWidth(1, "pendiente_de_deslinde", 20.89),
            LegalWidth(1, "pendiente_de_deslinde", 20.89),
        )


def test_pendiente_exige_frase_de_deslinde() -> None:
    with pytest.raises(InvalidLegalWidthError, match="frase de deslinde"):
        via("Vereda", order_=order(survey_clause=False))


@pytest.mark.parametrize(
    "changes",
    [
        {"identifier": "BOE-B-1969-1"},
        {"record_url": "https://example.invalid/"},
        {"pdf_url": "https://example.invalid/x.pdf"},
        {"attribution": "otra"},
        {"kind": "deslinde"},
        {"order_date": date(2027, 1, 1)},
        {
            "provenance": Provenance(
                BOE_SOURCE, PDF, date(2026, 11, 27), "otra", Redistribution.INTERNAL_ONLY
            )
        },
        {
            "provenance": Provenance(
                BOE_SOURCE, PDF, date(2026, 11, 27), BOE_REUSE_LICENSE, Redistribution.PUBLIC
            )
        },
    ],
)
def test_orden_rechaza(changes: dict[str, object]) -> None:
    with pytest.raises(InvalidLegalWidthError):
        order(**changes)  # type: ignore[arg-type]


def test_catalogo_rechaza_nombre_repetido_orden_no_citada_y_otro_municipio() -> None:
    with pytest.raises(InvalidLegalWidthError, match="mismo nombre"):
        catalog(via("Vereda del Raso"), via("VEREDA DEL RASO."))
    lonely = order("BOE-A-1972-46448")
    with pytest.raises(InvalidLegalWidthError, match="no la cita"):
        LegalWidthCatalog("28180", (order(), lonely), (via("Vereda del Raso"),))
    with pytest.raises(InvalidLegalWidthError, match="no declara"):
        LegalWidthCatalog("28180", (lonely,), (via("Vereda del Raso"),))
    with pytest.raises(InvalidLegalWidthError, match="otro municipio"):
        LegalWidthCatalog("28170", (order(),), (via("Vereda del Raso"),))


def test_cd_vp_curado_con_forma_de_cd_vp() -> None:
    with pytest.raises(InvalidLegalWidthError):
        via("Vereda", idem_code="no-es-cd-vp")
    assert via("Vereda", idem_code="280520A").idem_trail_code == "280520A"


# --- Asociación ------------------------------------------------------------------


def test_sin_catalogo_todo_sin_orden_y_no_clasifica_tipos() -> None:
    trails = [
        idem_trail("2818002", "B", "Majada"),
        idem_trail("2818001", "A", "Abrevadero"),
        idem_trail("2806002", "Otra", municipality_code="28060"),
    ]
    matches, orphans = associate_legal_widths("28180", trails, None)
    assert [m.trail_code for m in matches] == ["2818001", "2818002"]
    assert all(m.reason == REASON_NO_ORDER and m.outcome == "sin_casar" for m in matches)
    assert orphans == ()


def test_tramo_repetido_de_la_idem_se_cuenta_una_vez() -> None:
    trails = [idem_trail("2818001", "Vereda del Raso"), idem_trail("2818001", "Vereda del Raso")]
    matches, _ = associate_legal_widths("28180", trails, catalog(via("Vereda del Raso")))
    assert len(matches) == 1 and matches[0].outcome == "casada"


def test_via_de_una_anchura_frente_a_tramo_con_sufijo_no_casa() -> None:
    raso = via("Vereda del Raso")
    [match], orphans = associate_legal_widths(
        "28180", [idem_trail("2818001,1", "Vereda del Raso. Tramo 1º")], catalog(raso)
    )
    assert match.outcome == "sin_casar" and match.reason == REASON_NO_MATCH
    assert orphans == (LegalWidthUnitRef("BOE-A-1969-49149", "Vereda del Raso", None),)


def test_tramo_solo_en_cd_vp_casa() -> None:
    blanca = via(
        "Vereda de La Blanca",
        LegalWidth(1, "pendiente_de_deslinde", 6.69),
        LegalWidth(2, "pendiente_de_deslinde", 20.89),
    )
    [match], orphans = associate_legal_widths(
        "28180", [idem_trail("2805203,2", "Vereda de la Blanca")], catalog(blanca)
    )
    assert match.outcome == "casada" and match.width == blanca.widths[1]
    assert match.section == 2
    assert orphans == (LegalWidthUnitRef("BOE-A-1969-49149", "Vereda de La Blanca", 1),)


def test_conflicto_de_tramo_antes_que_el_nombre() -> None:
    [match], _ = associate_legal_widths(
        "28180", [idem_trail("9999999,2", "Nada. Tramo 1º")], catalog(via("Vereda del Raso"))
    )
    assert match.reason == REASON_TRAMO_CONFLICT


def test_anejo_con_catalogo_y_tipo_desconocido_propaga() -> None:
    raso = catalog(via("Vereda del Raso"))
    [match], _ = associate_legal_widths(
        "28180", [idem_trail("281800A", "Vereda del Raso", "Abrevadero-Descansadero")], raso
    )
    assert match.reason == REASON_ANEJO and match.width is None
    with pytest.raises(UnknownLivestockTrailTypeError):
        associate_legal_widths("28180", [idem_trail("2818001", "X", "Majada")], raso)


def test_ambigua_con_tres_candidatas_ordenadas_y_ninguna_huerfana() -> None:
    first = via("Vereda del Raso", order_=order("BOE-A-1974-44786"))
    second = via("Vereda del Raso", order_=order("BOE-A-1969-49149"))
    third = via("vereda del raso", order_=order("BOE-A-1972-46448"))
    [match], orphans = associate_legal_widths(
        "28180", [idem_trail("2818001", "Vereda del Raso")], catalog(first, second, third)
    )
    assert match.outcome == "ambigua" and match.reason is None
    assert [c.order_id for c in match.candidates] == [
        "BOE-A-1969-49149",
        "BOE-A-1972-46448",
        "BOE-A-1974-44786",
    ]
    assert orphans == ()


def test_catalogo_de_otro_municipio_falla() -> None:
    with pytest.raises(InvalidLegalWidthError):
        associate_legal_widths("28170", [], catalog(via("Vereda del Raso")))


# --- Texto -----------------------------------------------------------------------


def test_describe_legal_width_cuatro_estados() -> None:
    boe = order()
    assert describe_legal_width(LegalWidth(1, "pendiente_de_deslinde", 20.89), boe) == (
        "20,89 m según la orden BOE-A-1969-49149; la orden dice que la anchura quedará "
        "definitivamente fijada al practicarse el deslinde"
    )
    free = order(survey_clause=False)
    assert describe_legal_width(LegalWidth(1, "fijada_en_orden", 33.43), free) == (
        "33,43 m según la orden BOE-A-1969-49149"
    )
    assert describe_legal_width(LegalWidth(1, "variable_con_minimo", None, 6), free) == (
        "variable, mínimo 6 m según la orden BOE-A-1969-49149; la determina el deslinde"
    )
    assert describe_legal_width(LegalWidth(2, "sin_anchura_en_orden"), free) == (
        "la orden BOE-A-1969-49149 no da anchura"
    )


@pytest.mark.parametrize(
    ("metres", "text"), [(12, "12 m"), (12.0, "12 m"), (6.69, "6,69 m"), (37.6, "37,6 m")]
)
def test_coma_decimal_sin_ceros_sobrantes(metres: float, text: str) -> None:
    described = describe_legal_width(
        LegalWidth(1, "fijada_en_orden", metres), order(survey_clause=False)
    )
    assert described.startswith(f"{text} según")


# --- Clasificación anulada por sentencia (historia #794, ADR 0139) ------------------------
def _judgment(annuls: str | None = "BOE-A-1969-49149", **changes: object) -> ClassificationOrder:
    values: dict[str, object] = {
        "kind": "cumplimiento_de_sentencia",
        "order_date": date(1978, 9, 15),
        "survey_clause": False,
        "annuls": annuls,
    }
    values.update(changes)
    return order("BOE-A-1978-27728", **values)  # type: ignore[arg-type]


def test_orden_de_cumplimiento_de_sentencia_exige_anula_valida() -> None:
    judgment = _judgment()
    assert judgment.annuls == "BOE-A-1969-49149"
    for bad in (None, "no-boe", "BOE-A-1978-27728"):
        with pytest.raises(InvalidLegalWidthError) as error:
            _judgment(bad)
        assert "annuls" in str(error.value)
    with pytest.raises(InvalidLegalWidthError, match="frase de deslinde"):
        _judgment(survey_clause=True)
    with pytest.raises(InvalidLegalWidthError, match="annuls solo vale"):
        order(annuls="BOE-A-1960-1")


def test_anchura_anulada_sin_cifra_y_con_orden_de_sentencia() -> None:
    judgment = _judgment()
    width = LegalWidth(1, "clasificacion_anulada", annulled_by=judgment)
    assert describe_legal_width(width, order()) == (
        "clasificación anulada por sentencia (orden BOE-A-1978-27728); la orden "
        "BOE-A-1969-49149 que la clasificaba no rige para esta vía; sin anchura vigente"
    )
    with pytest.raises(InvalidLegalWidthError, match="exige annulled_by"):
        LegalWidth(1, "clasificacion_anulada")
    with pytest.raises(InvalidLegalWidthError, match="no lleva cifra"):
        LegalWidth(1, "clasificacion_anulada", minimum_m=6, annulled_by=judgment)
    with pytest.raises(InvalidLegalWidthError, match="cumplimiento de sentencia"):
        LegalWidth(1, "clasificacion_anulada", annulled_by=order())
    with pytest.raises(InvalidLegalWidthError, match="solo vale en clasificacion_anulada"):
        LegalWidth(1, "sin_anchura_en_orden", annulled_by=judgment)


def test_via_y_catalogo_con_anulacion() -> None:
    judgment = _judgment()
    annulled = LegalWidth(1, "clasificacion_anulada", annulled_by=judgment)
    trail = via("Colada", annulled)
    catalog = LegalWidthCatalog("28180", (order(), judgment), (trail,))
    assert catalog.trails[0].widths[0].annulled_by == judgment
    with pytest.raises(InvalidLegalWidthError, match="clasificación o de modificación"):
        via("Colada", LegalWidth(1, "sin_anchura_en_orden"), order_=judgment)
    with pytest.raises(InvalidLegalWidthError, match="todos los tramos"):
        via("Colada", annulled, LegalWidth(2, "pendiente_de_deslinde", 20.89))
    with pytest.raises(InvalidLegalWidthError, match="no anula la orden de la vía"):
        via("Colada", LegalWidth(1, "clasificacion_anulada", annulled_by=_judgment("BOE-A-1960-1")))
    with pytest.raises(InvalidLegalWidthError, match="no declara"):
        LegalWidthCatalog("28180", (order(),), (trail,))
    later = _judgment(order_date=date(1960, 1, 1))
    with pytest.raises(InvalidLegalWidthError, match="igual o posterior"):
        LegalWidthCatalog(
            "28180",
            (order(), later),
            (via("Colada", LegalWidth(1, "clasificacion_anulada", annulled_by=later)),),
        )
