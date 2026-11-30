"""Anchura oficial citada en la ficha de inventario (historia #290, ADR 0085). Casos finos
del dominio; los criterios van en `tests/acceptance/test_historia_290.py`."""

import html

import pytest

from parcel_intel.domain.dossier_inventory import (
    MAX_INVENTORY_CONNECTIONS,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
)
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.dossier_validation import InvalidDossierError
from parcel_intel.domain.inventory_official_width import (
    WIDTH_LAW,
    WIDTH_ORDER_SEVERAL,
    OfficialWidthError,
    build_official_width,
    is_own_element,
    official_width_text_fingerprint,
)
from parcel_intel.domain.legal_width import (
    InvalidLegalWidthError,
    LegalWidth,
    LegalWidthCatalog,
    LegalWidthUnitRef,
    unit_legal_width,
)
from tests.fixtures.dossier.sintetico import dossier_sintetico, inventario_minimo
from tests.fixtures.inventario.sintetico import (
    MUNICIPIO,
    ORDEN,
    ORDEN_MODIFICACION,
    catalogo,
    coincidencia,
    elemento,
    normativa_real,
    orden,
    via,
)

SENTINEL = "valor-secreto-rechazado"
ORDER_TEXT = "10 m según la orden BOE-A-9999-1"


def _width(
    *matches: object, widths: LegalWidthCatalog | None = None, municipality: str = MUNICIPIO
) -> InventoryWidth | None:
    return build_official_width(
        municipality,
        list(matches),  # type: ignore[arg-type]
        widths,
        normativa_real(),
    ).width


# --- Pertenencia -------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("identifier", "name", "trail_type", "own"),
    [
        ("2818001", "V", "Vereda", True),
        ("2818001,3", "V", "Vereda", True),
        ("281800A", "V", "Abrevadero", True),
        ("2813201", "V", "Vereda", False),  # de otro término
        ("2818001,", "V", "Vereda", False),
        ("2818001a", "V", "Vereda", False),
        ("vp", "V", "Vereda", False),
        (None, "V", "Vereda", False),
        ("2818001", None, "Vereda", False),
        ("2818001", "V", None, False),
    ],
)
def test_pertenencia_por_cd_vp(
    identifier: str | None, name: str | None, trail_type: str | None, own: bool
) -> None:
    assert is_own_element(MUNICIPIO, elemento(identifier, name, trail_type)) is own


# --- Una fuente por vía ------------------------------------------------------------------
def test_con_alguna_anchura_de_orden_solo_salen_esas() -> None:
    """Un grupo con un elemento casado y otro sin casar: solo la orden, sin la ley."""
    curated = catalogo(
        via(
            "Vereda de Prueba",
            LegalWidth(1, "fijada_en_orden", 6),
            LegalWidth(2, "fijada_en_orden", 8),
        )
    )
    match = coincidencia(
        elemento("2818001,1", "Vereda de Prueba. Tramo 1º", "Vereda"),
        elemento("2818001", "Vereda de Prueba", "Vereda"),  # sin tramo: sin_casar
        elemento("2813201", "Vereda de Prueba", "Cordel"),  # ajeno
        name="Vereda de Prueba",
    )
    width = _width(match, widths=curated)
    assert width is not None
    [entry] = width.entries
    assert [v.source for v in entry.values] == ["orden"]
    assert entry.trail_type is None  # dos tipos en el grupo


def test_anchuras_repetidas_no_se_repiten_y_se_ordenan() -> None:
    curated = catalogo(
        via(
            "Vereda de Prueba",
            LegalWidth(1, "fijada_en_orden", 6),
            LegalWidth(2, "fijada_en_orden", 8),
        )
    )
    match = coincidencia(
        elemento("2818001,2", "Vereda de Prueba. Tramo 2º", "Vereda"),
        elemento("2818001,1", "Vereda de Prueba. Tramo 1º", "Vereda"),
        elemento("2818009,1", "Vereda de Prueba (Tramo 1)", "Vereda"),  # misma unidad
        name="Vereda de Prueba",
    )
    width = _width(match, widths=curated)
    assert width is not None
    assert [v.text for v in width.entries[0].values] == [
        f"Tramo 1 de la orden: 6 m según la orden {ORDEN}",
        f"Tramo 2 de la orden: 8 m según la orden {ORDEN}",
    ]


def test_ley_un_valor_por_tipo_en_orden_canada_cordel_vereda() -> None:
    match = coincidencia(
        elemento("2804302", "X", "Vereda"),
        elemento("2804301", "X", "Cañada"),
        elemento("2804303", "X", "Colada"),
        elemento("2804304", "X", "Vereda"),
    )
    width = _width(match, municipality="28043")
    assert width is not None
    [entry] = width.entries
    assert [v.quote[:2] for v in entry.values if v.quote] == ["a)", "c)"]
    assert all(v.text == WIDTH_LAW for v in entry.values)


def test_tipo_desconocido_en_elemento_propio_con_orden_falla_sin_el_valor() -> None:
    curated = catalogo(via("Vereda de Prueba"))
    match = coincidencia(elemento("2818002", "Otra", SENTINEL))
    with pytest.raises(OfficialWidthError) as caught:
        _width(match, widths=curated)
    assert (caught.value.field, caught.value.reason) == (
        "vía pecuaria",
        "tipo de vía no reconocido",
    )
    assert SENTINEL not in str(caught.value)
    # Sin orden en el municipio, o en un elemento ajeno, no se clasifica: sin dato.
    assert (
        _width(coincidencia(elemento("2804301", "Otra", "Colada-Abrevadero")), municipality="28043")
        is None
    )
    assert _width(coincidencia(elemento("2813203", "Otra", SENTINEL)), widths=curated) is None


def test_tipo_none_sin_dato() -> None:
    assert _width(coincidencia(elemento("2804301", "X", None)), municipality="28043") is None


def test_ambigua_con_una_sola_cifra_lleva_la_nota() -> None:
    modification = orden(ORDEN_MODIFICACION, kind="modificacion")
    curated = catalogo(
        via("Vereda de Prueba", LegalWidth(1, "fijada_en_orden", 9)),
        via("Vereda de Prueba", LegalWidth(1, "sin_anchura_en_orden"), order=modification),
    )
    width = _width(coincidencia(elemento("2818001", "Vereda de Prueba", "Vereda")), widths=curated)
    assert width is not None
    assert width.entries[0].note == WIDTH_ORDER_SEVERAL


def test_municipio_y_catalogo_de_otro_municipio() -> None:
    with pytest.raises(OfficialWidthError, match="municipio"):
        _width(municipality="280")
    with pytest.raises(OfficialWidthError, match="otro municipio"):
        _width(
            coincidencia(elemento("2804301", "X", "Vereda")),
            widths=catalogo(via("X")),
            municipality="28043",
        )
    assert _width() is None


def test_unit_legal_width() -> None:
    curated = catalogo(
        via("Una", LegalWidth(1, "fijada_en_orden", 6)),
        via("Dos", LegalWidth(1, "fijada_en_orden", 6), LegalWidth(2, "fijada_en_orden", 8)),
    )
    assert unit_legal_width(curated, LegalWidthUnitRef(ORDEN, "Una", None))[0].metres == 6
    assert unit_legal_width(curated, LegalWidthUnitRef(ORDEN, "Dos", 2))[0].metres == 8
    for unit in (
        LegalWidthUnitRef(ORDEN, "Una", 1),
        LegalWidthUnitRef(ORDEN, "Dos", None),
        LegalWidthUnitRef(ORDEN, "Dos", 3),
        LegalWidthUnitRef(ORDEN_MODIFICACION, "Una", None),
    ):
        with pytest.raises(InvalidLegalWidthError):
            unit_legal_width(curated, unit)


# --- Entidades ---------------------------------------------------------------------------
def _value(
    source: str = "orden", text: str = ORDER_TEXT, quote: str | None = None
) -> InventoryWidthValue:
    return InventoryWidthValue(source, text, quote, ("Fuente",))  # type: ignore[arg-type]


def test_valor_fuente_y_cita() -> None:
    with pytest.raises(InvalidDossierError, match="fuente"):
        _value("otra")
    with pytest.raises(InvalidDossierError, match="no lleva cita"):
        _value(quote="x")
    with pytest.raises(InvalidDossierError, match="cifra"):
        _value("ley", WIDTH_LAW, "hasta 20.5 metros")
    assert _value("ley", WIDTH_LAW, "literal con titular").quote


def test_entrada_y_anchura() -> None:
    law = _value("ley", WIDTH_LAW, "c) Veredas")
    with pytest.raises(InvalidDossierError, match="mezcla fuentes"):
        InventoryWidthEntry(None, None, None, (_value(), law))
    with pytest.raises(InvalidDossierError, match="más de 6"):
        InventoryWidthEntry(None, None, None, tuple(_value() for _ in range(7)))
    with pytest.raises(InvalidDossierError, match="nota: sin anchuras"):
        InventoryWidthEntry(None, None, WIDTH_ORDER_SEVERAL, ())
    with pytest.raises(InvalidDossierError, match="nombre"):
        InventoryWidthEntry("x" * 201, None, None, ())
    with pytest.raises(InvalidDossierError) as caught:
        InventoryWidthEntry(f"{SENTINEL} 99999A00109101", None, None, ())
    assert SENTINEL not in str(caught.value)
    with pytest.raises(InvalidDossierError, match="no es un InventoryWidthValue"):
        InventoryWidthEntry(None, None, None, ("x",))  # type: ignore[arg-type]
    empty = InventoryWidthEntry("V", "Vereda", None, ())
    full = InventoryWidthEntry("V", "Vereda", None, (_value(),))
    with pytest.raises(InvalidDossierError, match="vías: vacío"):
        InventoryWidth(())
    with pytest.raises(InvalidDossierError, match="ninguna con anchura"):
        InventoryWidth((empty,))
    with pytest.raises(InvalidDossierError, match=f"más de {MAX_INVENTORY_CONNECTIONS}"):
        InventoryWidth((full,) * (MAX_INVENTORY_CONNECTIONS + 1))
    with pytest.raises(InvalidDossierError, match="no es un InventoryWidthEntry"):
        InventoryWidth(("x",))  # type: ignore[arg-type]
    assert InventoryWidth((empty, full))


# --- Render ------------------------------------------------------------------------------
def _dd(width: InventoryWidth) -> str:
    document = render_dossier(dossier_sintetico(inventory=inventario_minimo(official_width=width)))
    start = document.index("<dt>Anchura oficial</dt><dd>") + len("<dt>Anchura oficial</dt><dd>")
    return document[start : document.index("</dd>", start)]


def test_render_cuatro_cabeceras_nota_cita_y_atribucion() -> None:
    law = InventoryWidthValue("ley", WIDTH_LAW, "c) Veredas <b>", ("Línea & 1", "Línea 2"))
    width = InventoryWidth(
        (
            InventoryWidthEntry("V «1»", "Vereda", WIDTH_ORDER_SEVERAL, (_value(), _value())),
            InventoryWidthEntry("V2", None, None, ()),
            InventoryWidthEntry(None, "Cañada", None, (law,)),
            InventoryWidthEntry(None, None, None, ()),
        )
    )
    attribution = '<ul class="atribucion"><li>Fuente</li></ul></li>'
    assert _dd(width) == (
        "<ul>"
        f"<li>Vía pecuaria «{html.escape('V «1»')}» (Vereda)<ul>"
        f"<li>{html.escape(WIDTH_ORDER_SEVERAL)}</li>"
        f"<li>{ORDER_TEXT}{attribution}<li>{ORDER_TEXT}{attribution}"
        "</ul></li>"
        "<li>Vía pecuaria «V2»<ul><li>sin dato en las fuentes consultadas</li></ul></li>"
        f"<li>Una vía pecuaria (Cañada)<ul><li>{html.escape(WIDTH_LAW)}"
        "<blockquote>c) Veredas &lt;b&gt;</blockquote>"
        '<ul class="atribucion"><li>Línea &amp; 1</li><li>Línea 2</li></ul></li></ul></li>'
        "<li>Una vía pecuaria<ul><li>sin dato en las fuentes consultadas</li></ul></li>"
        "</ul>"
    )


def test_huella_de_los_textos_es_canonica() -> None:
    keys = [line.split("|", 1)[0] for line in official_width_text_fingerprint().split("\n")]
    assert keys == sorted(keys)
    assert len(keys) == 11
