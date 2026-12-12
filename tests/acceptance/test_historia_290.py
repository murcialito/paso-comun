"""Historia #290: ficha de inventario — anchura oficial citada (ADR 0085).

Un test por criterio. Todos sin red, con fixtures sintéticas, el dato curado real de 28052
y el catálogo normativo real. Ninguno es de integración.

- CA11: el fundador aprobó los once textos tal cual en la PR (#382, 2026-11-30), así que el
  test comprueba ahora la marca de aprobación, su huella y que el ADR la recoge.
"""

import ast
import dataclasses
import hashlib
import html
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_widths.files import CuratedLegalWidthCatalog
from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.domain import inventory_official_width as module
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_inventory import (
    MAX_INVENTORY_CONNECTIONS,
    MAX_INVENTORY_WIDTH_VALUES,
    NO_DATA_TEXT,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
)
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.dossier_validation import InvalidDossierError
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.inventory_connections import (
    ConnectionLayerElement,
    LivestockTrailMatch,
    compute_connections,
)
from parcel_intel.domain.inventory_official_width import (
    LAW_CITATION_ID,
    LAW_PHRASES,
    OFFICIAL_WIDTH_TEXT_VALIDATION,
    OFFICIAL_WIDTH_TEXTS,
    WIDTH_LAW,
    WIDTH_ORDER_SEVERAL,
    OfficialWidthError,
    build_official_width,
    compute_official_width_text_hash,
)
from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_REUSE_LICENSE,
    LegalWidth,
    LegalWidthCatalog,
    associate_legal_widths,
    describe_legal_width,
    match_idem_section,
)
from parcel_intel.domain.normative_citation import (
    BOE_INFORMATIVE_NOTICE,
    BOE_SOURCE_NOTICE,
    NormativeCatalog,
    catalog_fingerprint,
    text_fingerprint,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.ports.errors import LegalWidthCatalogFileError, NormativeCatalogFileError
from tests.acceptance.test_historia_289 import HTML_190
from tests.fixtures.dossier.sintetico import (
    dossier_sintetico,
    ficha_candidato,
    ficha_discrepancia,
    identificacion_sintetica,
    inventario_completo,
    inventario_minimo,
    mapa_sintetico,
    normativa_sintetica,
    serie_sintetica,
)
from tests.fixtures.inventario.sintetico import (
    MUNICIPIO,
    ORDEN,
    ORDEN_MODIFICACION,
    PDF,
    anchuras_reales,
    capa_28052,
    catalogo,
    coincidencia,
    elemento,
    normativa_con_texto_art4,
    normativa_real,
    normativa_sin_art4,
    orden,
    textos_aprobados,
    via,
)
from tests.legal_width_support import idem_trail

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
NEW_MODULES = (
    ROOT / "src/parcel_intel/domain/inventory_official_width.py",
    ROOT / "src/parcel_intel/application/compute_inventory_official_width.py",
)
SENTINEL = "valor-secreto-rechazado"


def _one(
    element_id: str,
    name: str,
    trail_type: str,
    widths: LegalWidthCatalog | None,
    *,
    municipality: str = MUNICIPIO,
    normative: NormativeCatalog | None = None,
) -> InventoryWidth | None:
    match = coincidencia(elemento(element_id, name, trail_type))
    return build_official_width(municipality, [match], widths, normative or normativa_real()).width


def _values(width: InventoryWidth | None) -> tuple[InventoryWidthValue, ...]:
    assert width is not None
    [entry] = width.entries
    return entry.values


def _law_line(trail_type: str) -> str:
    [citation] = [c for c in normativa_real().citations if c.citation_id == LAW_CITATION_ID]
    [line] = [line for line in citation.text.split("\n") if line == LAW_PHRASES[trail_type]]
    return line


# --- CA1 ---------------------------------------------------------------------------------
def test_ca1_fijada_en_orden_cita_la_orden_y_no_la_ley() -> None:
    """CA1. Dado un tramo que coincide con una vía pecuaria casada por #283 con estado
    `fijada_en_orden`, cuando se calcula la anchura oficial, entonces el texto es el de
    `describe_legal_width` («X m según la orden <BOE-A-…>») y la atribución lleva el
    identificador de la orden, su URL y la licencia/atribución del BOE tal como están en el
    dato curado; no sale ningún tope de ley para esa vía."""
    width = LegalWidth(1, "fijada_en_orden", 20.89)
    curated = catalogo(via("Vereda de Prueba", width))
    [value] = _values(_one("2818001", "Vereda de Prueba", "Vereda", curated))
    assert value.source == "orden"
    assert value.text == describe_legal_width(width, orden()) == f"20,89 m según la orden {ORDEN}"
    assert value.quote is None
    assert value.attribution == (
        f"Orden {ORDEN}, de 08/10/1969: https://www.boe.es/buscar/doc.php?id={ORDEN}",
        f"Texto de la orden (PDF): {PDF}",
        BOE_ATTRIBUTION,
        BOE_REUSE_LICENSE,
    )
    assert WIDTH_LAW not in value.text


# --- CA2 ---------------------------------------------------------------------------------
def test_ca2_pendiente_de_deslinde_nunca_la_cifra_sola() -> None:
    """CA2. Dado una vía casada con estado `pendiente_de_deslinde`, cuando se calcula,
    entonces el texto incluye que «la anchura quedará definitivamente fijada al practicarse
    el deslinde» (la redacción de `describe_legal_width`), nunca la cifra sola y nunca con
    palabra que la dé por definitiva."""
    pending = orden(survey_clause=True)
    curated = catalogo(
        via("Vereda de Prueba", LegalWidth(1, "pendiente_de_deslinde", 37.61), order=pending)
    )
    [value] = _values(_one("2818001", "Vereda de Prueba", "Vereda", curated))
    phrase = "la anchura quedará definitivamente fijada al practicarse el deslinde"
    assert phrase in value.text
    assert value.text != "37,61 m"
    assert value.text.startswith("37,61 m según la orden ")
    rest = value.text.replace(phrase, "").casefold()
    assert "definitiv" not in rest and "oficial" not in rest


# --- CA3 ---------------------------------------------------------------------------------
def test_ca3_ambigua_todas_las_candidatas_y_tramo_de_la_orden() -> None:
    """CA3. Dado un tramo de la IDEM cuya clave (nombre normalizado, tramo) coincide con dos o
    más unidades del dato curado (`ambigua`; p. ej. la misma vía en una orden de clasificación
    y en una de modificación, fixture sintética), cuando se calcula, entonces salen las
    anchuras de todas las candidatas con cifra (cada una con su orden y, si la tiene, «Tramo n
    de la orden»), precedidas del texto fijo `WIDTH_ORDER_SEVERAL` y sin elegir ninguna; las
    candidatas `sin_anchura_en_orden` no salen y, si no queda ninguna, se aplica CA5. Si casa
    una sola unidad (`casada`) sale solo esa, con «Tramo n de la orden» cuando la orden da
    anchura por tramos (p. ej. «Vereda de la Blanca. Tramo 2º» de 28052 → «Tramo 2 de la
    orden: 20,89 m según la orden BOE-A-1974-44784; …»). Un tramo de la IDEM sin número frente
    a una vía curada con anchuras por tramo es `sin_casar` (CA5): nunca se muestran las
    anchuras de todos los tramos por coincidir el nombre."""
    modification = orden(ORDEN_MODIFICACION, kind="modificacion")
    ambiguous = catalogo(
        via("Vereda de Prueba", LegalWidth(1, "fijada_en_orden", 20.89)),
        via("Vereda de Prueba", LegalWidth(1, "fijada_en_orden", 15), order=modification),
    )
    match = match_idem_section(MUNICIPIO, "2818001", "Vereda de Prueba", "Vereda", ambiguous)
    assert match.outcome == "ambigua"
    width = _one("2818001", "Vereda de Prueba", "Vereda", ambiguous)
    assert width is not None
    [entry] = width.entries
    assert entry.note == WIDTH_ORDER_SEVERAL
    assert [v.text for v in entry.values] == [
        f"20,89 m según la orden {ORDEN}",
        f"15 m según la orden {ORDEN_MODIFICACION}",
    ]
    document = render_dossier(dossier_sintetico(inventory=inventario_minimo(official_width=width)))
    assert document.index(html.escape(WIDTH_ORDER_SEVERAL)) < document.index("20,89 m")

    # Con tramos: «Tramo n de la orden» delante, en cada candidata.
    by_section = catalogo(
        via(
            "Vereda de Prueba",
            LegalWidth(1, "fijada_en_orden", 6.69),
            LegalWidth(2, "fijada_en_orden", 20.89),
        ),
        via(
            "Vereda de Prueba",
            LegalWidth(1, "fijada_en_orden", 6),
            LegalWidth(2, "fijada_en_orden", 20),
            order=modification,
        ),
    )
    values = _values(_one("2818001,2", "Vereda de Prueba. Tramo 2º", "Vereda", by_section))
    assert [v.text for v in values] == [
        f"Tramo 2 de la orden: 20,89 m según la orden {ORDEN}",
        f"Tramo 2 de la orden: 20 m según la orden {ORDEN_MODIFICACION}",
    ]

    # Una candidata sin anchura no sale; si no queda ninguna, la ley (CA5).
    partial = catalogo(
        via("Vereda de Prueba", LegalWidth(1, "fijada_en_orden", 20.89)),
        via("Vereda de Prueba", LegalWidth(1, "sin_anchura_en_orden"), order=modification),
    )
    [value] = _values(_one("2818001", "Vereda de Prueba", "Vereda", partial))
    assert value.text == f"20,89 m según la orden {ORDEN}"
    none_left = catalogo(
        via("Vereda de Prueba", LegalWidth(1, "sin_anchura_en_orden")),
        via("Vereda de Prueba", LegalWidth(1, "sin_anchura_en_orden"), order=modification),
    )
    width = _one("2818001", "Vereda de Prueba", "Vereda", none_left)
    assert width is not None
    [entry] = width.entries
    assert entry.note is None
    assert [(v.source, v.quote) for v in entry.values] == [("ley", _law_line("Vereda"))]

    # Casada con tramos, dato real de 28052.
    real = anchuras_reales("28052")
    [value] = _values(
        _one("2805203,2", "Vereda de la Blanca. Tramo 2º", "Vereda", real, municipality="28052")
    )
    assert value.text.startswith("Tramo 2 de la orden: 20,89 m según la orden BOE-A-1974-44784; ")
    width = _one("2805203,2", "Vereda de la Blanca. Tramo 2º", "Vereda", real, municipality="28052")
    assert width is not None and width.entries[0].note is None

    # Sin número de tramo frente a una vía por tramos: sin_casar → la ley, nunca los dos tramos.
    [value] = _values(_one("2805203", "Vereda de la Blanca", "Vereda", real, municipality="28052"))
    assert value.source == "ley"
    assert "6,69" not in value.text and "20,89" not in value.text


# --- CA4 ---------------------------------------------------------------------------------
def test_ca4_variable_con_minimo_sin_maximo() -> None:
    """CA4. Dado una vía casada con estado `variable_con_minimo`, cuando se calcula, entonces
    sale «variable, mínimo X m según la orden …; la determina el deslinde» (sin inventar un
    máximo)."""
    curated = catalogo(via("Vereda de Prueba", LegalWidth(1, "variable_con_minimo", minimum_m=10)))
    [value] = _values(_one("2818001", "Vereda de Prueba", "Vereda", curated))
    assert value.text == f"variable, mínimo 10 m según la orden {ORDEN}; la determina el deslinde"
    assert "máximo" not in value.text.casefold()


# --- CA5 ---------------------------------------------------------------------------------
def _assert_law(value: InventoryWidthValue, trail_type: str) -> None:
    citation = next(c for c in normativa_real().citations if c.citation_id == LAW_CITATION_ID)
    assert value.source == "ley"
    assert value.text == WIDTH_LAW
    assert value.quote == _law_line(trail_type)
    assert value.attribution == (
        f"{citation.norm_title}, {citation.article}: {citation.url}",
        "Consultado el 29/11/2026; última actualización del texto consolidado: 23/12/2009",
        BOE_SOURCE_NOTICE,
        citation.license,
        BOE_INFORMATIVE_NOTICE,
    )


@pytest.mark.parametrize(
    ("case", "element_id", "name", "trail_type"),
    [
        ("sin orden en el municipio", "2804301", "Vereda de Prueba", "Vereda"),
        ("sin coincidencia de nombre", "2818001", "Vereda Distinta", "Vereda"),
        ("tramo contradictorio", "2818001,2", "Vereda de Prueba. Tramo 1º", "Vereda"),
        ("elemento de otro municipio", "2813201", "Vereda de Prueba", "Vereda"),
        ("sin CD_VP válido", "vp-1", "Vereda de Prueba", "Vereda"),
        ("tipo con espacios", "2818001", "Cañada Distinta", " Cañada "),
        ("cordel", "2818001", "Cordel Distinto", "Cordel"),
    ],
)
def test_ca5_tope_de_ley_por_tipo(case: str, element_id: str, name: str, trail_type: str) -> None:
    """CA5. Dado una vía cuyo resultado es `sin_casar` (sin orden en el municipio, sin
    coincidencia de nombre, tramo contradictorio, elemento de otro municipio según CA15, o sin
    `CD_VP` válido), `ambigua` sin candidata con cifra, o casada con `sin_anchura_en_orden`, y
    cuyo tipo (`tipo` de la capa, NFC y sin espacios de borde) es `Cañada`, `Cordel` o
    `Vereda`, cuando se calcula, entonces la anchura sale del art. 4 de la Ley 3/1995: el
    texto fijo `WIDTH_LAW` (máximo que fija la ley para ese tipo de vía, no la anchura de este
    tramo) y, en cita literal, la línea del catálogo de citas (`ley-3-1995-art-04`) de ese
    tipo, con su norma, artículo, URL, fecha de consulta, última actualización y los avisos
    del BOE de `citation_attribution`."""
    curated = catalogo(
        via(
            "Vereda de Prueba",
            LegalWidth(1, "fijada_en_orden", 20),
            LegalWidth(2, "fijada_en_orden", 30),
        )
    )
    municipality = "28043" if case == "sin orden en el municipio" else MUNICIPIO
    widths = None if municipality == "28043" else curated
    [value] = _values(_one(element_id, name, trail_type, widths, municipality=municipality))
    _assert_law(value, trail_type.strip())


def test_ca5_casada_sin_anchura_en_orden_sale_por_la_ley() -> None:
    """CA5 (casada con `sin_anchura_en_orden`)."""
    curated = catalogo(via("Vereda de Prueba", LegalWidth(1, "sin_anchura_en_orden")))
    [value] = _values(_one("2818001", "Vereda de Prueba", "Vereda", curated))
    _assert_law(value, "Vereda")


# --- CA6 ---------------------------------------------------------------------------------
def test_ca6_coladas_y_anejos_sin_orden_sin_dato() -> None:
    """CA6. Dado un tramo que coincide con una colada, un abrevadero, un descansadero o una
    majada (sin tope legal) sin anchura de orden, cuando se calcula, entonces sale «sin dato
    en las fuentes consultadas» y no se inventa ninguna cifra ni se aplica el tope de otro
    tipo. Si ninguna vía coincidente tiene anchura, `official_width` es `None`; si alguna la
    tiene, la vía sin ella sale en su entrada con «sin dato en las fuentes consultadas»."""
    for trail_type in ("Colada", "Abrevadero", "Descansadero", "Majada"):
        assert _one("2804301", "Prueba", trail_type, None, municipality="28043") is None
    curated = catalogo(via("Vereda de Prueba"))
    for trail_type in ("Colada", "Abrevadero", "Descansadero-Abrevadero"):
        assert _one("2818002", "Otra", trail_type, curated) is None

    colada = coincidencia(elemento("2804302", "Colada del Prueba", "Colada"))
    vereda = coincidencia(elemento("2804301", "Vereda del Prueba", "Vereda"))
    result = build_official_width("28043", [colada, vereda], None, normativa_real())
    assert result.width is not None
    first, second = result.width.entries
    assert (first.trail_name, first.trail_type, first.values) == ("Colada del Prueba", "Colada", ())
    assert [v.source for v in second.values] == ["ley"]
    document = render_dossier(
        dossier_sintetico(inventory=inventario_minimo(official_width=result.width))
    )
    assert (
        "<li>Vía pecuaria «Colada del Prueba» (Colada)<ul>"
        f"<li>{html.escape(NO_DATA_TEXT)}</li></ul></li>"
    ) in document


# --- CA7 ---------------------------------------------------------------------------------
X0, Y0 = 460_000.0, 4_435_000.0


def _rect(x1: float, y1: float, x2: float, y2: float) -> tuple[tuple[float, float], ...]:
    corners = ((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))
    return tuple((X0 + x, Y0 + y) for x, y in corners)


def _strip(
    x1: float, y1: float, x2: float, y2: float, name: str, ident: str
) -> ConnectionLayerElement:
    return ConnectionLayerElement(
        layer="vias_pecuarias",
        identifier=ident,
        name=name,
        trail_type="Vereda",
        shape=Geometry(rings=(_rect(x1, y1, x2, y2),), srid=25830),
    )


class _ExplodingWidths:
    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        raise AssertionError("no debe leer la anchura curada")


class _ExplodingNormative:
    def catalog(self) -> NormativeCatalog:
        raise AssertionError("no debe leer el catálogo normativo")


def test_ca7_sin_coincidencia_none_sin_leer_ficheros() -> None:
    """CA7. Dado un tramo sin coincidencia con ninguna vía pecuaria (solo enlaza en un
    extremo, o no hay vías), o un municipio sin la capa de vías, cuando se calcula, entonces
    `official_width` queda en `None` sin leer ningún fichero curado y la ficha imprime «sin
    dato en las fuentes consultadas»; un enlace en un extremo no da anchura."""
    stretch = (((X0, Y0), (X0 + 400, Y0)),)
    # La vía cruza en perpendicular al final: enlaza en el extremo, no coincide.
    crossing = _strip(390, -200, 410, 200, "Vereda de Prueba", "2804301")
    linked = compute_connections(stretch, (crossing,), None)
    assert any("conecta con la vía pecuaria" in c.description for c in linked.connections)
    no_layer = compute_connections(stretch, None, ())
    no_vias = compute_connections(stretch, (), None)
    use_case = ComputeInventoryOfficialWidthUseCase(_ExplodingWidths(), _ExplodingNormative())
    for result in (linked, no_layer, no_vias):
        assert result.livestock_matches == ()
        assert use_case.execute("28043", result.livestock_matches).width is None
    document = render_dossier(dossier_sintetico(inventory=inventario_minimo(official_width=None)))
    assert f"<dt>Anchura oficial</dt><dd>{html.escape(NO_DATA_TEXT)}</dd>" in document


# --- CA8 ---------------------------------------------------------------------------------
def test_ca8_una_entrada_por_via_en_el_orden_y_con_tope() -> None:
    """CA8. Dado un tramo que coincide con varias vías pecuarias, cuando se calcula, entonces
    hay una entrada por vía, en el orden de las conexiones de #292, cada una con el nombre
    oficial de la vía (el de la capa, que pasa los mismos filtros de #292: si no los pasa,
    «una vía pecuaria»), su tipo y su fuente; solo entran las vías cuya línea de coincidencia
    se muestra (las que caen en «Y n coincidencias o conexiones más» no), así que nunca hay
    más de `MAX_INVENTORY_CONNECTIONS` entradas, y una vía con más de
    `MAX_INVENTORY_WIDTH_VALUES` (6) anchuras hace fallar el cálculo con su motivo en vez de
    recortar."""
    stretch = (((X0, Y0), (X0 + 2100, Y0)),)
    vias = tuple(
        _strip(i * 160, -10, i * 160 + 100, 10, f"Vereda {i:02d}", f"28043{i:02d}")
        for i in range(13)
    )
    result = compute_connections(stretch, vias, None)
    shown = [c.description for c in result.connections if c.description.startswith("Coincide")]
    assert len(shown) == 11 and len(result.livestock_matches) == 11
    assert [m.name for m in result.livestock_matches] == [f"Vereda {i:02d}" for i in range(11)]
    width = build_official_width("28043", result.livestock_matches, None, normativa_real()).width
    assert width is not None
    assert len(width.entries) == 11 <= MAX_INVENTORY_CONNECTIONS
    assert [e.trail_name for e in width.entries] == [f"Vereda {i:02d}" for i in range(11)]
    assert all(e.trail_type == "Vereda" and e.values[0].source == "ley" for e in width.entries)

    # Un nombre que no pasa los filtros sale como «una vía pecuaria».
    bad = coincidencia(elemento("2804301", "Vereda del dueño", "Vereda"))
    result_bad = build_official_width("28043", [bad], None, normativa_real())
    assert result_bad.names_withheld == 1
    assert result_bad.width is not None
    assert result_bad.width.entries[0].trail_name is None
    document = render_dossier(
        dossier_sintetico(inventory=inventario_minimo(official_width=result_bad.width))
    )
    assert "<li>Una vía pecuaria (Vereda)<ul>" in document
    assert "dueño" not in document

    # Más de 6 anchuras en una vía: fallo, no recorte.
    many = catalogo(
        via("Vereda de Prueba", *(LegalWidth(k, "fijada_en_orden", 10 + k) for k in range(1, 8)))
    )
    elements = [
        elemento(f"2818001,{k}", f"Vereda de Prueba. Tramo {k}º", "Vereda") for k in range(1, 8)
    ]
    with pytest.raises(OfficialWidthError) as caught:
        build_official_width(
            MUNICIPIO, [coincidencia(*elements, name="Vereda de Prueba")], many, normativa_real()
        )
    assert f"más de {MAX_INVENTORY_WIDTH_VALUES}" in caught.value.reason
    six = coincidencia(*elements[:6], name="Vereda de Prueba")
    assert (
        len(_entry(build_official_width(MUNICIPIO, [six], many, normativa_real()).width).values)
        == 6
    )


def _entry(width: InventoryWidth | None) -> InventoryWidthEntry:
    assert width is not None
    [entry] = width.entries
    return entry


# --- CA9 ---------------------------------------------------------------------------------
def test_ca9_catalogo_normativo_version_3_con_el_art_4() -> None:
    """CA9. Dado el catálogo de citas, cuando se añade la cita del art. 4 con su texto
    literal, entonces `curated/normativa/catalogo.json` sube a `version: 3` (y
    `version_catalogo` de todas), recalcula `huella_catalogo` y `texto_sha256`, la fuente es
    `via_pecuaria_oficial`, y el test de CA8 de #187 sigue en verde. Los tests de #188 que
    fijan la versión 2, las cuatro citas y la fecha de consulta se actualizan a la versión 3,
    las cinco citas y la fecha de consulta de cada una, y su `test_ca3` de integración
    (cotejo con el XML del BOE) cubre también la nueva."""
    catalog = CuratedNormativeCatalogFile(ROOT / "curated" / "normativa").catalog()
    assert catalog.version == 6  # #528 la sube a 5 y #767 a 6, sin cambiar el art. 4
    assert all(c.catalog_version == 6 for c in catalog.citations)
    assert catalog.fingerprint == catalog_fingerprint(6, catalog.citations)
    [citation] = [c for c in catalog.citations if c.citation_id == LAW_CITATION_ID]
    assert citation.text_sha256 == text_fingerprint(citation.text)
    assert citation.source_kinds == ("via_pecuaria_oficial",)
    assert citation.identifier == "BOE-A-1995-7241"
    assert citation.article == "Artículo 4. Tipos de vías pecuarias"
    assert citation.url == "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241#a4"
    assert citation.norm_date == date(1995, 3, 23)
    assert citation.last_updated == date(2009, 12, 23)
    assert citation.retrieved_at == date(2026, 11, 29)
    assert citation.note is None
    assert len(citation.text.split("\n")) == 6
    assert citation.text.startswith("1. Las vías pecuarias se denominan, con carácter general:")
    assert citation.text.endswith(
        "la anchura de las coladas será determinada por dicho acto de clasificación."
    )
    source = (ROOT / "tests/acceptance/test_historia_188.py").read_text(encoding="utf-8")
    assert '"ley-3-1995-art-04"' in source and "catalog.version == 6" in source  # #767: versión 6


# --- CA10 --------------------------------------------------------------------------------
def _all_real_values() -> list[InventoryWidthValue]:
    real = anchuras_reales("28052")
    values: list[InventoryWidthValue] = []
    for feature in capa_28052():
        width = _one(feature["id"], feature["nombre"], feature["tipo"], real, municipality="28052")
        if width is not None:
            values.extend(width.entries[0].values)
    return values


def test_ca10_texto_sin_referencias_ni_propietarios_y_cifras_con_su_fuente() -> None:
    """CA10. Dado un texto de anchura de cualquier origen, cuando se construye la entrada de
    la ficha, entonces no tiene la forma de una referencia catastral ni de un localizador de
    parcela, no nombra a ningún propietario, y las cifras salen con coma decimal y sin más de
    dos decimales. La cifra sale siempre acompañada de su fuente; no hay camino de código que
    muestre una cifra sin ella."""
    values = _all_real_values()
    assert {v.source for v in values} == {"orden", "ley"}
    for value in values:
        for text in (value.text, value.quote or "", *value.attribution):
            assert CADASTRAL_REFERENCE_RE.search(text) is None
            assert PARCEL_LOCATOR_RE.search(text) is None
        assert banned_words_in(value.text) == ()
        for text in (value.text, value.quote or ""):
            assert not re.search(r"\d\.\d", text) and not re.search(r",\d{3}", text)
        assert value.attribution
        if value.source == "orden":
            assert re.search(r"BOE-A-\d{4}-\d+", value.text)
        else:
            assert value.quote is not None and re.search(r"\d", value.quote)
            assert not re.search(r"\d+(?:,\d+)? m(?:etros)?\b", value.text)

    attribution = ("Fuente",)
    for text in ("20.89 m según la orden BOE-A-9999-1", "20,891 m según la orden BOE-A-9999-1"):
        with pytest.raises(InvalidDossierError, match="cifra"):
            InventoryWidthValue("orden", text, None, attribution)
    with pytest.raises(InvalidDossierError, match="identificador BOE"):
        InventoryWidthValue("orden", "20,89 m", None, attribution)
    with pytest.raises(InvalidDossierError, match="exige su cita"):
        InventoryWidthValue("ley", WIDTH_LAW, None, attribution)
    with pytest.raises(InvalidDossierError, match="atribución"):
        InventoryWidthValue("orden", "20,89 m según la orden BOE-A-9999-1", None, ())
    with pytest.raises(InvalidDossierError, match="palabras vetadas"):
        InventoryWidthValue("orden", "20,89 m del propietario BOE-A-9999-1", None, attribution)
    with pytest.raises(InvalidDossierError, match="referencia catastral"):
        InventoryWidthValue("orden", "99999A00109101 BOE-A-9999-1", None, attribution)
    with pytest.raises(InvalidDossierError) as caught:
        InventoryWidthValue("orden", f"{SENTINEL} 20.89 BOE-A-9999-1", None, attribution)
    assert SENTINEL not in str(caught.value)


# --- CA11 --------------------------------------------------------------------------------
class _Widths:
    def __init__(self, catalog: LegalWidthCatalog | None) -> None:
        self.catalog = catalog
        self.calls: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        self.calls.append(municipality_code)
        return self.catalog


class _Normative:
    def catalog(self) -> NormativeCatalog:
        return normativa_real()


def test_ca11_textos_solo_con_el_visto_bueno_y_su_huella(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA11. Dado el texto fijo nuevo de esta historia (`OFFICIAL_WIDTH_TEXTS`), cuando se
    genera la ficha, entonces solo se usa si su marca de aprobación del fundador
    (`OFFICIAL_WIDTH_TEXT_VALIDATION`: fecha, URL de su comentario y huella) coincide con la
    huella calculada; el caso de uso lanza `OfficialWidthError` si no; sin ella, la historia
    no se da por completa y la PR queda esperando el visto bueno (como #289)."""
    assert set(OFFICIAL_WIDTH_TEXTS) == {
        "WIDTH_TRAIL",
        "WIDTH_TRAIL_NO_TYPE",
        "WIDTH_TRAIL_UNNAMED",
        "WIDTH_TRAIL_UNNAMED_NO_TYPE",
        "WIDTH_ORDER_SECTION",
        "WIDTH_ORDER_SEVERAL",
        "WIDTH_LAW",
        "WIDTH_ORDER_RECORD",
        "WIDTH_ORDER_PDF",
        "WIDTH_LAW_RECORD",
        "WIDTH_RETRIEVED",
    }
    digest = compute_official_width_text_hash()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert OFFICIAL_WIDTH_TEXT_VALIDATION is not None
    assert OFFICIAL_WIDTH_TEXT_VALIDATION.text_hash == digest
    assert OFFICIAL_WIDTH_TEXT_VALIDATION.validated_by_founder == date(2026, 11, 30)
    assert OFFICIAL_WIDTH_TEXT_VALIDATION.validation_url == (
        "https://github.com/murcialito/paso-comun/pull/382#issuecomment-7279646984"
    )
    adrs = [p for p in (ROOT / "docs/adr").glob("*.md") if "Historias: #290" in p.read_text()]
    assert len(adrs) == 1, adrs
    adr = adrs[0].read_text(encoding="utf-8")
    assert "visto bueno del fundador" in adr
    assert OFFICIAL_WIDTH_TEXT_VALIDATION.validation_url in adr
    assert digest in adr
    for text in OFFICIAL_WIDTH_TEXTS.values():
        assert banned_words_in(text) == ()
        for term in ("finca", "cumple", "incumple", "propiedad", "titular", "definitiva"):
            assert term not in text.casefold()

    matches = (coincidencia(elemento("2804301", "Vereda de Prueba", "Vereda")),)
    use_case = ComputeInventoryOfficialWidthUseCase(_Widths(None), _Normative())
    monkeypatch.setattr(module, "OFFICIAL_WIDTH_TEXT_VALIDATION", None)
    with pytest.raises(OfficialWidthError) as caught:
        use_case.execute("28043", matches)
    assert caught.value.field == "textos fijos"
    with textos_aprobados():
        assert use_case.execute("28043", matches).width is not None
        monkeypatch.setitem(OFFICIAL_WIDTH_TEXTS, "WIDTH_LAW", WIDTH_LAW + " Cambiado.")
        with pytest.raises(OfficialWidthError, match="huella"):
            use_case.execute("28043", matches)


# --- CA12 --------------------------------------------------------------------------------
HTML_BEFORE_290: dict[str, str] = {
    "minimo": "2f84bb6e50fad0592267d73c153cad62ca67c4b00fecc4ec4f7eb7ca6d376305",
    "completo_sin_anchura": "643f6b244ad6e06eb41f9cbd45123b22d70016629583cef4b0c5e8b5d38611b9",
    "sin_catastro_minimo": "9178d39aa98865cdcd2bbec57e9c083f3922903fec970ea5fed75fc489cce651",
}
"""sha256 del HTML que producía `main` en 4106571 (antes de #290) con ficha y sin anchura,
sacadas en un `git worktree` con un script fuera del repo (lección de #289)."""


def test_ca12_sin_anchura_el_html_es_el_de_antes() -> None:
    """CA12. Dado un dossier sin vías pecuarias coincidentes o sin ficha de inventario,
    cuando se genera, entonces el HTML es byte a byte el de antes de esta historia (huellas
    sha256 fijadas en un test, como el CA1 de #289)."""
    variants = {
        "cand_catastro": ficha_candidato(True),
        "cand_sin": ficha_candidato(False),
        "disc": ficha_discrepancia(),
    }
    for (card_name, image_name, norm_name), expected in HTML_190.items():
        dossier = dossier_sintetico(
            card=variants[card_name],
            images=serie_sintetica() if image_name == "img" else None,
            normative=normativa_sintetica() if norm_name == "norm" else None,
        )
        digest = hashlib.sha256(render_dossier(dossier).encode("utf-8")).hexdigest()
        assert digest == expected
    with_sheet = {
        "minimo": dossier_sintetico(inventory=inventario_minimo()),
        "completo_sin_anchura": dossier_sintetico(
            identification=identificacion_sintetica(map=mapa_sintetico()),
            images=serie_sintetica(),
            normative=normativa_sintetica(),
            inventory=dataclasses.replace(inventario_completo(), official_width=None),
        ),
        "sin_catastro_minimo": dossier_sintetico(
            card=ficha_candidato(False), inventory=inventario_minimo()
        ),
    }
    for name, dossier in with_sheet.items():
        digest = hashlib.sha256(render_dossier(dossier).encode("utf-8")).hexdigest()
        assert digest == HTML_BEFORE_290[name], name


# --- CA13 --------------------------------------------------------------------------------
def test_ca13_con_y_sin_datos_curados_y_fichero_no_valido(tmp_path: Path) -> None:
    """CA13. Dado un municipio con datos curados y otro sin ellos (28052 y 28043), cuando se
    calcula la anchura de un tramo con cada uno, entonces el primero usa la orden y el segundo
    el tope por tipo; un fichero curado no válido es un fallo (no «sin orden»), como en #283."""
    widths = CuratedLegalWidthCatalog(ROOT / "curated" / "vias_pecuarias")
    normative = CuratedNormativeCatalogFile(ROOT / "curated" / "normativa")
    use_case = ComputeInventoryOfficialWidthUseCase(widths, normative)
    with textos_aprobados():
        chinchon = use_case.execute(
            "28052",
            (coincidencia(elemento("2805204", "Vereda de la Carcabilla y Mojón Alto", "Vereda")),),
        )
        colmenar = use_case.execute(
            "28043", (coincidencia(elemento("2804301", "Vereda de Prueba", "Vereda")),)
        )
        assert [v.source for v in _entry(chinchon.width).values] == ["orden"]
        assert [v.source for v in _entry(colmenar.width).values] == ["ley"]

        broken = tmp_path / "curated"
        (broken / "28052").mkdir(parents=True)
        (broken / "28052" / "anchuras.json").write_text("{", encoding="utf-8")
        failing = ComputeInventoryOfficialWidthUseCase(CuratedLegalWidthCatalog(broken), normative)
        with pytest.raises(OfficialWidthError) as caught:
            failing.execute(
                "28052", (coincidencia(elemento("2805204", "Vereda de Prueba", "Vereda")),)
            )
        assert caught.value.field == "anchura legal 28052"
        assert isinstance(caught.value.__cause__, LegalWidthCatalogFileError)

        missing = ComputeInventoryOfficialWidthUseCase(
            widths, CuratedNormativeCatalogFile(tmp_path / "sin-catalogo")
        )
        with pytest.raises(OfficialWidthError) as caught:
            missing.execute("28043", (coincidencia(elemento("2804301", "V", "Vereda")),))
        assert caught.value.field == "catálogo normativo"
        assert isinstance(caught.value.__cause__, NormativeCatalogFileError)


# --- CA14 --------------------------------------------------------------------------------
def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_ca14_sin_red_sin_llm_sin_catastro_sin_escritura_y_sin_anchura_medida() -> None:
    """CA14. Dado el código nuevo, cuando se ejecuta, entonces no llama a red, no usa LLM, no
    lee Catastro ni ninguna capa interna, no escribe en `site/` ni en `data/derived/`, y la
    anchura medida de la capa (`NM_AREA/NM_LONG`) no aparece en ningún texto de la ficha."""
    for path in NEW_MODULES:
        imports = _imports(path)
        source = path.read_text(encoding="utf-8")
        for module_name in imports:
            assert module_name.split(".")[0] in {
                "parcel_intel",
                "hashlib",
                "re",
                "unicodedata",
                "collections",
                "dataclasses",
                "datetime",
                "types",
            }, module_name
            assert "adapters" not in module_name
            assert "catastro" not in module_name and "llm" not in module_name
        for needle in (
            "site/",
            "data/derived",
            "open(",
            "write_text",
            "NM_AREA",
            "NM_LONG",
            "area_m2",
            "length_m",
            "deepseek",
        ):
            assert needle not in source, (path.name, needle)
    # La ficha de las 23 vías reales: ninguna cifra que no sea de la orden o de la ley.
    for value in _all_real_values():
        figures = re.findall(r"\d+(?:,\d+)?(?= m\b)", value.text + " " + (value.quote or ""))
        allowed = {"6,69", "12", "20,89", "37,61", "75", "37,5", "20"}
        assert set(figures) <= allowed, figures


# --- CA15 --------------------------------------------------------------------------------
def test_ca15_pertenencia_por_prefijo_del_cd_vp() -> None:
    """CA15. Dado un elemento coincidente cuyo `id` publicado (el `CD_VP` de la IDEM) no
    empieza por el código INE del municipio del dossier (pieza de una vía de un vecino, p. ej.
    `2813201` «Cordel de la Galiana» en la capa de 28052), cuando se calcula, entonces no se
    asocia con la orden del municipio y sale por tipo (CA5) o sin dato (CA6). Un test recorre
    todas las features de `tests/fixtures/livestock_trails/*.xml` y comprueba que
    `CD_VP[:5] == CD_MUNI` en todas (la regla en la que se apoya la pertenencia; si un día
    falla, se revisa el ADR)."""
    real = anchuras_reales("28052")
    [value] = _values(_one("2813201", "Cordel de la Galiana", "Cordel", real, municipality="28052"))
    _assert_law(value, "Cordel")
    # Aunque el nombre coincidiera con una vía de la orden, un elemento ajeno no se asocia.
    [value] = _values(
        _one("2813201", "Vereda de Valdelazarza", "Vereda", real, municipality="28052")
    )
    assert value.source == "ley"
    assert (
        _one(
            "2813203",
            "Colada y Abrevadero de la Raya de Chinchón",
            "Tipo-Inventado",
            real,
            municipality="28052",
        )
        is None
    )

    total = 0
    for path in sorted((ROOT / "tests/fixtures/livestock_trails").glob("*.xml")):
        for element in ET.parse(path).getroot().iter():
            fields = {child.tag.rsplit("}", 1)[-1]: child.text or "" for child in element}
            if "CD_VP" in fields:
                total += 1
                assert fields["CD_VP"][:5] == fields.get("CD_MUNI"), path.name
    assert total > 100


# --- CA16 --------------------------------------------------------------------------------
def test_ca16_livestock_matches_sin_cambiar_las_conexiones() -> None:
    """CA16. Dado los tests de #292 (`test_historia_292.py`,
    `tests/domain/test_inventory_connections.py`,
    `tests/application/test_compute_inventory_connections.py`), cuando se añade
    `livestock_matches` a `ConnectionsResult`, entonces pasan sin cambios: `connections`,
    `missing_layers` y `names_withheld` no cambian. Y `livestock_matches` trae, en el orden de
    `connections`, una entrada por cada línea «Coincide con …vía pecuaria…» mostrada, con los
    elementos que participan en la coincidencia; ninguna por los enlaces en un extremo; nombre
    `None` si #292 lo retiró."""
    stretch = (((X0, Y0), (X0 + 1000, Y0)),)
    first = _strip(500, -10, 900, 10, "Vereda Segunda", "2804302")
    second_a = _strip(0, -10, 200, 10, "Vereda Primera", "2804301,1")
    second_b = _strip(200, -10, 400, 10, "Vereda Primera", "2804301,2")
    far = _strip(0, 300, 400, 320, "Vereda Primera", "2804301,3")  # mismo grupo, no participa
    linked = _strip(990, -200, 1010, 200, "Vereda Enlazada", "2804303")
    withheld = _strip(950, -10, 960, 10, "x", "2804304")  # demasiado corta: no coincide
    result = compute_connections(stretch, (first, second_a, second_b, far, linked, withheld), None)
    matches_text = [
        c.description for c in result.connections if c.description.startswith("Coincide con")
    ]
    assert len(matches_text) == len(result.livestock_matches) == 2
    assert [m.name for m in result.livestock_matches] == ["Vereda Primera", "Vereda Segunda"]
    assert [e.identifier for e in result.livestock_matches[0].elements] == [
        "2804301,1",
        "2804301,2",
    ]
    assert [e.identifier for e in result.livestock_matches[1].elements] == ["2804302"]
    assert all(m.name != "Vereda Enlazada" for m in result.livestock_matches)
    without = dataclasses.replace(result, livestock_matches=())
    assert without.connections == result.connections

    bad = _strip(0, -10, 400, 10, "Vereda del dueño", "2804305")
    retired = compute_connections(stretch, (bad,), None)
    assert retired.names_withheld == 1
    [match] = retired.livestock_matches
    assert match.name is None
    assert match.elements[0].name == "Vereda del dueño"  # el elemento, tal cual de la capa


# --- CA17 --------------------------------------------------------------------------------
def test_ca17_cita_ausente_o_sin_la_linea_falla_sin_el_texto() -> None:
    """CA17. Dado un catálogo normativo sin la cita `ley-3-1995-art-04`, o cuyo texto no
    contiene como línea completa la frase de un tipo, cuando una vía necesita el tope de ley,
    entonces el cálculo falla con `OfficialWidthError` nombrando la cita y el tipo (nunca el
    texto); la cifra de la ley no se redacta nunca desde una constante del código, solo se
    cita la línea del catálogo."""
    match = [coincidencia(elemento("2804301", "Vereda de Prueba", "Cañada"))]
    with pytest.raises(OfficialWidthError) as caught:
        build_official_width("28043", match, None, normativa_sin_art4())
    assert LAW_CITATION_ID in caught.value.field
    real_text = next(c.text for c in normativa_real().citations if c.citation_id == LAW_CITATION_ID)
    changed = real_text.replace(
        "a) Las cañadas son aquellas vías cuya anchura no exceda de los 75 metros.",
        "a) Las cañadas son aquellas vías cuya anchura no exceda de los 75 metros, salvo X.",
    )
    with pytest.raises(OfficialWidthError) as caught:
        build_official_width("28043", match, None, normativa_con_texto_art4(changed))
    assert LAW_CITATION_ID in caught.value.field and "Cañada" in caught.value.reason
    assert "75" not in str(caught.value) and "salvo" not in str(caught.value)
    # La misma frase en mitad de una línea no vale: debe ser una línea completa.
    inline = real_text.replace("\na) Las cañadas", " a) Las cañadas")
    with pytest.raises(OfficialWidthError):
        build_official_width("28043", match, None, normativa_con_texto_art4(inline))
    # Ninguna otra constante del módulo lleva una cifra de la ley.
    source = NEW_MODULES[0].read_text(encoding="utf-8")
    body = source[source.index("_CD_VP_RE") :]
    assert not re.search(r"\b(75|37,5|20) metros\b", body)


# --- CA18 --------------------------------------------------------------------------------
def test_ca18_match_idem_section_da_lo_mismo_que_associate_legal_widths() -> None:
    """CA18. Dado la extracción de `match_idem_section` en `domain/legal_width.py`, cuando se
    ejecutan los tests de #283 (`test_historia_283.py`, `tests/domain/test_legal_width.py`,
    `tests/application/test_associate_legal_widths.py`), entonces pasan sin cambios y
    `anchuras-legales` imprime lo mismo."""
    real = anchuras_reales("28052")
    assert real is not None
    trails = [idem_trail(f["id"], f["nombre"], f["tipo"], f["id"][:5]) for f in capa_28052()]
    own = [t for t in trails if t.trail_code[:5] == "28052"]
    matches, _ = associate_legal_widths("28052", own, real)
    assert matches == tuple(
        match_idem_section("28052", t.trail_code, t.name, t.trail_type, real)
        for t in sorted(own, key=lambda t: t.trail_code)
    )
    for test_file in (
        "tests/acceptance/test_historia_283.py",
        "tests/domain/test_legal_width.py",
        "tests/application/test_associate_legal_widths.py",
    ):
        assert "match_idem_section" not in (ROOT / test_file).read_text(encoding="utf-8")


# --- CA19 --------------------------------------------------------------------------------
def test_ca19_oraculo_con_la_capa_real_de_chinchon() -> None:
    """CA19. Dado los elementos de `site/datos/vias_pecuarias/28052.geojson` (id, `nombre`,
    `tipo`, copiados a una fixture) y el `anchuras.json` real de 28052, cuando se calcula la
    anchura de cada uno como única vía coincidente, entonces: «Vereda de la Blanca. Tramo 2º»
    (`2805203,2`) → orden, tramo 2, 20,89 m pendiente de deslinde; «Colada del Serranillo»
    (`2805210`) → orden, 12 m, sin «Tramo»; «Senda Galiana o Cañada de las Merinas. Tramo 1º»
    (`2805201,1`) → ley, línea a) de las cañadas; «Abrevadero-Descansadero de la Fuente del
    Valle» (`280520A`) → `None`; «Cordel de la Galiana» (`2813201`, de 28132) → ley, línea b)
    de los cordeles."""
    features = {f["id"]: f for f in capa_28052()}
    assert len(features) == 23
    real = anchuras_reales("28052")
    deslinde = (
        "; la orden dice que la anchura quedará definitivamente fijada al practicarse el deslinde"
    )

    def width_of(identifier: str) -> InventoryWidth | None:
        feature = features[identifier]
        return _one(identifier, feature["nombre"], feature["tipo"], real, municipality="28052")

    [blanca] = _values(width_of("2805203,2"))
    assert (blanca.source, blanca.text) == (
        "orden",
        "Tramo 2 de la orden: 20,89 m según la orden BOE-A-1974-44784" + deslinde,
    )
    [serranillo] = _values(width_of("2805210"))
    assert (serranillo.source, serranillo.text) == (
        "orden",
        "12 m según la orden BOE-A-1974-44784" + deslinde,
    )
    [senda] = _values(width_of("2805201,1"))
    _assert_law(senda, "Cañada")
    assert senda.quote is not None and senda.quote.startswith("a) Las cañadas")
    assert width_of("280520A") is None
    [galiana] = _values(width_of("2813201"))
    _assert_law(galiana, "Cordel")
    assert galiana.quote is not None and galiana.quote.startswith("b) Son cordeles")

    # Recuento anotado en REGISTRY.md: 9 por la orden, 8 por la ley y 6 sin dato.
    sources = [width_of(i) for i in features]
    counts = {
        "orden": sum(
            1 for w in sources if w is not None and w.entries[0].values[0].source == "orden"
        ),
        "ley": sum(1 for w in sources if w is not None and w.entries[0].values[0].source == "ley"),
        "sin dato": sum(1 for w in sources if w is None),
    }
    assert counts == {"orden": 9, "ley": 8, "sin dato": 6}

    # La ficha con todas las vías reales pasa las comprobaciones de #191.
    matches: list[LivestockTrailMatch] = [
        coincidencia(elemento(f["id"], f["nombre"], f["tipo"]))
        for f in list(features.values())[:12]
    ]
    width = build_official_width("28052", matches, real, normativa_real()).width
    assert width is not None
    document = render_dossier(
        dossier_sintetico(inventory=inventario_completo(official_width=width))
    )
    assert check_dossier(document) == ()
    assert "<blockquote>a) Las cañadas" in document
