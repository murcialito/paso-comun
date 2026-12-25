"""Tests de aceptación de la historia #289: ficha de inventario en el dossier de un tramo.

Todo con fichas y trazados SINTÉTICOS construidos en memoria
(`tests/fixtures/dossier/sintetico.py`); ninguno requiere red ni PostGIS.

Adaptaciones anotadas:
- ADR: el diseño proponía el 0062, ya ocupado (#218); el siguiente libre, mirando también
  las PR abiertas (0064 de #104), es el 0070. El test lo localiza por «Historias: #289».
- CSS: el diseño ponía las reglas nuevas en `DOSSIER_CSS`, pero CA1 exige que un dossier
  sin ficha de inventario sea byte a byte el de #190. Van en `INVENTORY_CSS`, que la
  plantilla solo añade a `<style>` si hay ficha. Las huellas `HTML_190` se calcularon con
  el código de `main` (efc019c) sobre las mismas variantes sintéticas, antes de #289. Las
  cuatro de la ficha de discrepancia se recalcularon en #846 («v3» por «v4») y en #1033 («v4»
  por «v5»): solo cambia la etiqueta.
- Redondeo (fe de erratas del arquitecto en la issue): 12,35 da «12,3» con
  `floor(v * 10 + 0.5)` sobre el `float`; los ejemplos del test son 0,04, 1234,5 y el
  trazado de tres partes.
"""

import dataclasses
import hashlib
import html
import math
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pytest

from parcel_intel.domain import candidate_inventory as candidate_inventory_module
from parcel_intel.domain import dossier as dossier_module
from parcel_intel.domain import dossier_inventory as inventory_module
from parcel_intel.domain import dossier_render as render_module
from parcel_intel.domain import dossier_validation as validation_module
from parcel_intel.domain.candidate_evaluation import has_cadastral_reference_shape
from parcel_intel.domain.dossier import (
    DOSSIER_SITE_URL,
    DOSSIER_STRUCTURE_TEXTS,
    DOSSIER_SUPPORT_LINE,
    NO_IMAGE_SERIES_TEXT,
    SECTION_IMAGES,
    Dossier,
    InvalidDossierError,
)
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_inventory import (
    AERIAL_TEXT,
    FIELD_CHECK_TEXT,
    INVENTORY_TEXT_VALIDATION,
    INVENTORY_TEXTS,
    MAX_INVENTORY_CONNECTIONS,
    NO_DATA_TEXT,
    VISIT_TEXT,
    InventoryConnection,
    InventorySheet,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
    compute_inventory_text_hash,
    format_length_m,
    stretch_length_m,
)
from parcel_intel.domain.dossier_render import DOSSIER_ALLOWED_ELEMENTS, render_dossier
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import WARNING, banned_words_in
from tests.fixtures.dossier.sintetico import (
    ANCHURA_ATRIBUCION,
    ANCHURA_TEXTO,
    ANCHURA_TIPO,
    ANCHURA_VIA,
    CODIGO_CON_NOMBRE,
    CONEXION_IGN,
    CONEXION_VIA,
    MUNICIPIO_CODIGO,
    MUNICIPIO_NOMBRE,
    TRAZADO_TRES_PARTES,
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

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CENTINELA = "Garcia"  # nombre hostil: no debe salir en ningún mensaje
REFERENCIA_SINTETICA = "99999A00109101"  # prefijo de municipio inexistente (lección de #96)

HTML_190: dict[tuple[str, str, str], str] = {
    ("cand_catastro", "sin_img", "sin_norm"): (
        "bd2e51cb7161d1b63a9c886017894b222b2e9c73f9c1bd67ebdc8528da9bf079"
    ),
    ("cand_catastro", "sin_img", "norm"): (
        "281e683406a606c40ad28d47ca609f95c995e771e3ae7e1e33416eda87535965"
    ),
    ("cand_catastro", "img", "sin_norm"): (
        "bc2c85a6fd1108d8ac84fef28a9be20464a4a2ec79ffada2babeeb093f0775cd"
    ),
    ("cand_catastro", "img", "norm"): (
        "4ea881c4a3f186d18b356725e57efc59e140e3a346bba25ae2326abdf1616662"
    ),
    ("cand_sin", "sin_img", "sin_norm"): (
        "0edde1639652a5e51930bafb1b19fd2fe1f9e7450c06c935ce20865cfc94d76f"
    ),
    ("cand_sin", "sin_img", "norm"): (
        "54e30fa65b2fe3198b043d59f952fdf02d4b21372511ff087a29e358e3ec4212"
    ),
    ("cand_sin", "img", "sin_norm"): (
        "a30dd31f5fde92f623f71bf74e3fd76c9826ec8066c11023a515459faa3a7660"
    ),
    ("cand_sin", "img", "norm"): (
        "15330c11b979a6018738e692d0236c46aeff3baa6cfd94b59bed73e8afd414ff"
    ),
    ("disc", "sin_img", "sin_norm"): (
        "c3182067e71d283fe7d54903db8259e4adc7549e608663955832e41920cc71bc"
    ),
    ("disc", "sin_img", "norm"): (
        "e95bbb14729330e87c0060e7ab125adafe7e4c4833fcb24437a02761a2699aec"
    ),
    ("disc", "img", "sin_norm"): (
        "11f7c86a541961976ec36b101f6c0fed0fdc2ce0f926a29905c6af8bf58e8167"
    ),
    ("disc", "img", "norm"): ("a9ed94dbd5ec93075646609184865c4c0c00365b64d2db78093ec988a7594544"),
}
"""sha256 del HTML que producía #190 (código de `main` en efc019c) por variante. Las cuatro
`disc` se recalcularon en #542: la ficha de discrepancia cita el criterio, que pasó a
«discrepancia_trazados v2» (ADR 0102), y otra vez en #703, a «v3» (ADR 0126); es el único
cambio del HTML."""


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.texts: list[str] = []
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        if tag not in {"meta", "img", "polyline", "line"}:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if "style" not in self.stack:
            self.texts.append(data)


def _parse(document: str) -> _Html:
    parser = _Html()
    parser.feed(document)
    parser.close()
    return parser


def _section(document: str, section_id: str) -> str:
    match = re.search(rf'<section id="{section_id}"[^>]*>(.*?)</section>', document, re.DOTALL)
    assert match is not None, section_id
    return match.group(1)


def _block(section: str, heading: str) -> str:
    """Contenido entre el `<h3>` del bloque y el siguiente `<h3>` (o el final)."""
    match = re.search(rf"<h3>{re.escape(heading)}</h3>(.*?)(?=<h3>|\Z)", section, re.DOTALL)
    assert match is not None, heading
    return match.group(1)


def _rows(block: str) -> dict[str, tuple[str | None, str]]:
    """Rótulo → (clase del `dd`, contenido del `dd`)."""
    found = re.findall(r'<dt>(.*?)</dt><dd(?: class="([^"]*)")?>(.*?)</dd>(?=\n)', block)
    return {html.unescape(term): (css or None, value) for term, css, value in found}


def _completo(**cambios: object) -> Dossier:
    base = dossier_sintetico(
        identification=identificacion_sintetica(map=mapa_sintetico()),
        images=serie_sintetica(),
        normative=normativa_sintetica(),
        inventory=inventario_completo(),
    )
    return dataclasses.replace(base, **cambios)  # type: ignore[arg-type]


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


# --- CA1 -------------------------------------------------------------------------
def test_ca1_seccion_entre_ficha_e_imagenes_y_sin_huella_si_no_hay() -> None:
    """CA1. Dado un `Dossier` de #190 con una `InventorySheet` cuando se renderiza entonces
    aparece una sección «Ficha de inventario» (id `inventario`) entre la ficha de evidencia
    (2) y la serie de imágenes (3); sin `InventorySheet` la sección no aparece y no deja
    huella (el HTML es byte a byte el de #190); con una ficha de discrepancia (`PublicCard`)
    en lugar de tramo, `Dossier` rechaza la ficha de inventario con `InvalidDossierError`."""
    for images in (None, serie_sintetica()):
        document = render_dossier(_completo(images=images))
        ids = re.findall(r'<section id="([a-z]+)"', document)
        assert ids.index("ficha") + 1 == ids.index("inventario")
        assert ids.index("inventario") + 1 == ids.index("imagenes")
        assert ids.count("inventario") == 1
        assert "<h2>Ficha de inventario</h2>" in _section_raw(document, "inventario")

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
        assert dossier.inventory is None
        document = render_dossier(dossier)
        assert hashlib.sha256(document.encode("utf-8")).hexdigest() == expected
        assert 'id="inventario"' not in document
        assert ".casilla" not in document and ".leyenda" not in document

    with pytest.raises(InvalidDossierError) as caught:
        dossier_sintetico(card=ficha_discrepancia(), inventory=inventario_minimo())
    assert caught.value.field == "inventario"
    assert "tramo a verificar" in caught.value.reason


def _section_raw(document: str, section_id: str) -> str:
    match = re.search(rf'<section id="{section_id}">.*?</section>', document, re.DOTALL)
    assert match is not None
    return match.group(0)


# --- CA2 -------------------------------------------------------------------------
def test_ca2_datos_basicos() -> None:
    """CA2. Dado el bloque **Datos básicos** cuando se renderiza entonces muestra: código de
    inventario (el de #288; sin código, «sin dato en las fuentes consultadas»), localización
    (municipio y código INE de la identificación), documentación (las fuentes y fechas ya
    incluidas en la ficha, tal cual, sin campos nuevos) y los tramos (número de partes del
    trazado). Señalización, limitaciones de paso y observaciones salen como casilla en
    blanco con el texto neutro «a rellenar por quien verifique sobre el terreno»."""
    dossier = _completo()
    rows = _rows(_block(_section(render_dossier(dossier), "inventario"), "Datos básicos"))
    assert list(rows) == [
        "Código de inventario",
        "Localización",
        "Documentación",
        "Tramos",
        "Señalización",
        "Limitaciones de paso",
        "Observaciones",
    ]
    assert rows["Código de inventario"] == (None, f"<code>{html.escape(CODIGO_CON_NOMBRE)}</code>")
    assert rows["Localización"] == (None, f"{MUNICIPIO_NOMBRE} ({MUNICIPIO_CODIGO})")
    assert rows["Tramos"] == (None, "3 partes")
    for label in ("Señalización", "Limitaciones de paso", "Observaciones"):
        assert rows[label] == ("casilla", FIELD_CHECK_TEXT)

    documentation = rows["Documentación"][1]
    items = re.findall(r"<li>(.*?)</li>", documentation)
    assert len(items) == len(dossier.card.sources) >= 2
    for item, source in zip(items, dossier.card.sources, strict=True):
        year = str(source.data_year) if source.data_year is not None else "año no declarado"
        day = source.retrieved_at
        assert html.unescape(item) == (
            f"{source.label}: {source.source}; Año del dato: {year}; "
            f"Fecha de descarga: {day.day:02d}/{day.month:02d}/{day.year}"
        )
        assert source.url not in item  # la URL ya va en «Procedencia y atribuciones»

    without_code = dossier_sintetico(inventory=inventario_minimo())
    rows = _rows(_block(_section(render_dossier(without_code), "inventario"), "Datos básicos"))
    assert rows["Código de inventario"] == (None, NO_DATA_TEXT)
    assert rows["Tramos"] == (None, "1 parte")


# --- CA3 -------------------------------------------------------------------------
def test_ca3_descripcion_del_recorrido() -> None:
    """CA3. Dado el bloque **Descripción del recorrido** y un trazado en EPSG:25830 de una o
    varias partes cuando se renderiza entonces inicio y fin salen con coordenadas X/Y en
    metros enteros (primer punto de la primera parte y último de la última, en el orden de
    entrada; redondeo de la mitad hacia arriba) y el CRS escrito; las conexiones y
    coincidencias con capas (vías pecuarias, red del IGN) salen como lista tal como se le
    entregan, o «sin dato en las fuentes consultadas» si no hay ninguna entrada (nunca
    vacío). Parajes sale «sin dato en las fuentes consultadas»."""
    rows = _rows(
        _block(_section(render_dossier(_completo()), "inventario"), "Descripción del recorrido")
    )
    assert list(rows) == [
        "Inicio",
        "Fin",
        "Sistema de referencia",
        "Parajes",
        "Conexiones y coincidencias con las capas consultadas",
    ]
    assert rows["Inicio"][1] == "X: 450000 m · Y: 4435000 m"
    assert rows["Fin"][1] == "X: 451012 m · Y: 4436005 m"
    assert rows["Sistema de referencia"][1] == "ETRS89 / UTM huso 30N (EPSG:25830)"
    assert rows["Parajes"][1] == NO_DATA_TEXT
    connections = rows["Conexiones y coincidencias con las capas consultadas"][1]
    assert connections == f"<ul><li>{CONEXION_VIA}</li><li>{CONEXION_IGN}</li></ul>"

    # Orden de entrada (no se reordena) y redondeo de la mitad hacia arriba.
    reversed_sheet = inventario_completo(
        stretch_m=(
            ((450000.5, 4435000.49), (450100.0, 4435000.0)),
            ((450200.0, 4435000.0), (450299.5, 4435010.5)),
        ),
        connections=(
            InventoryConnection("red_ign", CONEXION_IGN),
            InventoryConnection("via_pecuaria", CONEXION_VIA),
        ),
    )
    document = render_dossier(dossier_sintetico(inventory=reversed_sheet))
    rows = _rows(_block(_section(document, "inventario"), "Descripción del recorrido"))
    assert rows["Inicio"][1] == "X: 450001 m · Y: 4435000 m"
    assert rows["Fin"][1] == "X: 450300 m · Y: 4435011 m"
    connections = rows["Conexiones y coincidencias con las capas consultadas"][1]
    assert connections == f"<ul><li>{CONEXION_IGN}</li><li>{CONEXION_VIA}</li></ul>"

    empty = render_dossier(dossier_sintetico(inventory=inventario_minimo()))
    rows = _rows(_block(_section(empty, "inventario"), "Descripción del recorrido"))
    assert rows["Conexiones y coincidencias con las capas consultadas"][1] == NO_DATA_TEXT


# --- CA4 -------------------------------------------------------------------------
def test_ca4_caracteristicas_tecnicas() -> None:
    """CA4. Dado el bloque **Características técnicas** cuando se renderiza entonces la
    longitud la calcula el dominio (suma de las partes, metros con coma decimal y un
    decimal, p. ej. «1.234,5 m»; con tres partes y N ≥ 2 puntos por parte se comprueba el
    cálculo: el trazado de ejemplo del diseño da «1.713,0 m»); la anchura oficial muestra lo
    que traiga el hueco `official_width` (lo rellenará #290) o «sin dato en las fuentes
    consultadas»; anchura real, pavimento, pendientes, obras y transitabilidad salen «a
    rellenar tras la visita»."""
    # Oráculo calculado a mano: 500 + (600 + 600) + 13 = 1713 (los 100 m de hueco no cuentan).
    assert [len(part) for part in TRAZADO_TRES_PARTES] == [2, 3, 2]
    assert stretch_length_m(TRAZADO_TRES_PARTES) == 1713.0
    assert format_length_m(1234.5) == "1.234,5"
    assert format_length_m(0.04) == "0,0"

    rows = _rows(
        _block(_section(render_dossier(_completo()), "inventario"), "Características técnicas")
    )
    assert list(rows) == [
        "Longitud",
        "Anchura oficial",
        "Anchura real (máxima y mínima)",
        "Pavimento",
        "Pendientes",
        "Obras",
        "Transitabilidad",
    ]
    assert rows["Longitud"] == (None, "1.713,0 m, medida sobre el trazado del tramo")
    # Forma de #290 (ADR 0085): una entrada por vía con su anchura y su atribución.
    width = rows["Anchura oficial"][1]
    assert width == (
        f"<ul><li>Vía pecuaria «{html.escape(ANCHURA_VIA)}» ({ANCHURA_TIPO})<ul>"
        f"<li>{html.escape(ANCHURA_TEXTO)}"
        '<ul class="atribucion">'
        + "".join(f"<li>{html.escape(a)}</li>" for a in ANCHURA_ATRIBUCION)
        + "</ul></li></ul></li></ul>"
    )
    for label in ("Anchura real (máxima y mínima)", "Pavimento", "Pendientes", "Obras"):
        assert rows[label] == ("casilla", VISIT_TEXT)
    assert rows["Transitabilidad"] == ("casilla", VISIT_TEXT)

    minimal = render_dossier(dossier_sintetico(inventory=inventario_minimo()))
    rows = _rows(_block(_section(minimal, "inventario"), "Características técnicas"))
    assert rows["Anchura oficial"] == (None, NO_DATA_TEXT)
    assert rows["Longitud"][1] == "100,0 m, medida sobre el trazado del tramo"


# --- CA5 -------------------------------------------------------------------------
def test_ca5_entorno_y_fotografia_aerea() -> None:
    """CA5. Dado el bloque **Entorno y elementos funcionales** cuando se renderiza entonces
    sale con la leyenda «a rellenar tras la visita» y una casilla por campo (entorno;
    elementos funcionales) con ese mismo texto, nunca vacía (CA7); el bloque **Fotografía
    aérea** remite con texto a la sección de imágenes del dossier (o, si el dossier no trae
    serie, dice que no la incluye), sin duplicar imágenes ni URLs y sin enlaces internos."""
    document = render_dossier(_completo())
    section = _section(document, "inventario")
    block = _block(section, "Entorno y elementos funcionales")
    assert f'<p class="leyenda">{VISIT_TEXT}</p>' in block
    rows = _rows(block)
    assert rows == {
        "Entorno": ("casilla", VISIT_TEXT),
        "Elementos funcionales (fuentes, abrevaderos, puentes…)": ("casilla", VISIT_TEXT),
    }

    aerial = _block(section, "Fotografía aérea")
    assert aerial.strip() == f"<p>{AERIAL_TEXT.format(seccion=SECTION_IMAGES)}</p>"
    assert f"«{SECTION_IMAGES}»" in aerial
    for forbidden in ("<img", "<svg", "<a ", "href", "data:image"):
        assert forbidden not in section, forbidden
    assert "http" not in aerial and "<code>" not in aerial

    no_series = render_dossier(_completo(images=None))
    aerial = _block(_section(no_series, "inventario"), "Fotografía aérea")
    assert aerial.strip() == f"<p>{NO_IMAGE_SERIES_TEXT}</p>"


# --- CA6 -------------------------------------------------------------------------
def test_ca6_sin_forma_de_obtencion_ni_definicion_de_limitaciones() -> None:
    """CA6. Dado el bloque «forma de obtención del camino» cuando se inspecciona el HTML y
    el código entonces no existe ningún encabezado, campo ni texto con ese concepto
    (calificación jurídica: le toca al ayuntamiento); y la definición de «limitaciones de
    paso» de la guía no se copia: el texto de esa casilla es solo el neutro de CA2 y ningún
    texto fijo contiene palabras de `banned_words_in` ni la forma de una referencia
    catastral."""
    concept = re.compile(r"forma\s+de\s+obtencion|\bobtencion\b")
    document = render_dossier(_completo())
    body = document[document.index("<body>") :]
    assert not concept.search(_fold(html.unescape(body)))
    for module in (inventory_module, render_module):
        assert module.__file__ is not None
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert not concept.search(_fold(source)), module.__name__

    rows = _rows(_block(_section(document, "inventario"), "Datos básicos"))
    assert rows["Limitaciones de paso"] == ("casilla", FIELD_CHECK_TEXT)
    for key, text in INVENTORY_TEXTS.items():
        assert banned_words_in(text) == (), key
        assert not re.search(r"\busurpa", _fold(text)), key
        assert CADASTRAL_REFERENCE_RE.search(text) is None, key
        assert not has_cadastral_reference_shape(text), key


# --- CA7 -------------------------------------------------------------------------
def test_ca7_ningun_campo_vacio_en_una_ficha_minima() -> None:
    """CA7. Dado cualquier campo sin dato (código, conexiones, anchura oficial, etc.) cuando
    se renderiza entonces nunca sale vacío ni inventado: o el dato, o «sin dato en las
    fuentes consultadas», o «a rellenar tras la visita» / «a rellenar por quien verifique
    sobre el terreno» según el caso; un test recorre todos los campos de una ficha
    mínima."""
    dossier = dossier_sintetico(inventory=inventario_minimo())
    section = _section(render_dossier(dossier), "inventario")
    all_rows = re.findall(r'<dt>(.*?)</dt><dd(?: class="([^"]*)")?>(.*?)</dd>', section)
    assert len(all_rows) == 21
    pending = {NO_DATA_TEXT, VISIT_TEXT, FIELD_CHECK_TEXT}
    computed = {
        "Localización": f"{MUNICIPIO_NOMBRE} ({MUNICIPIO_CODIGO})",
        "Tramos": "1 parte",
        "Inicio": "X: 450000 m · Y: 4435000 m",
        "Fin": "X: 450100 m · Y: 4435000 m",
        "Sistema de referencia": "ETRS89 / UTM huso 30N (EPSG:25830)",
        "Longitud": "100,0 m, medida sobre el trazado del tramo",
    }
    expected_pending = {
        "Código de inventario": NO_DATA_TEXT,
        "Señalización": FIELD_CHECK_TEXT,
        "Limitaciones de paso": FIELD_CHECK_TEXT,
        "Observaciones": FIELD_CHECK_TEXT,
        "Parajes": NO_DATA_TEXT,
        "Conexiones y coincidencias con las capas consultadas": NO_DATA_TEXT,
        "Anchura oficial": NO_DATA_TEXT,
        "Anchura real (máxima y mínima)": VISIT_TEXT,
        "Pavimento": VISIT_TEXT,
        "Pendientes": VISIT_TEXT,
        "Obras": VISIT_TEXT,
        "Transitabilidad": VISIT_TEXT,
        "Entorno": VISIT_TEXT,
        "Elementos funcionales (fuentes, abrevaderos, puentes…)": VISIT_TEXT,
    }
    seen: set[str] = set()
    for raw_term, css, value in all_rows:
        term = html.unescape(raw_term)
        seen.add(term)
        assert re.sub(r"<[^>]+>", "", value).strip(), term  # nunca vacío
        if term in expected_pending:
            assert value == expected_pending[term], term
            assert value in pending
            if value != NO_DATA_TEXT:
                assert css == "casilla", term
        elif term in computed:
            assert value == computed[term], term
        else:
            assert term == "Documentación"
            assert value.startswith("<ul><li>") and value.endswith("</li></ul>")
    assert seen == {*computed, *expected_pending, "Documentación"}
    assert "<dd></dd>" not in section and '<dd class="casilla"></dd>' not in section


# --- CA8 -------------------------------------------------------------------------
def _invalid_cases() -> list[tuple[str, object]]:
    one = (((450000.0, 4435000.0), (450100.0, 4435000.0)),)
    return [
        ("sin partes", lambda: InventorySheet(stretch_m=())),
        ("parte de un punto", lambda: InventorySheet(stretch_m=(((450000.0, 4435000.0),),))),
        (
            "coordenada nan",
            lambda: InventorySheet(stretch_m=(((math.nan, 4435000.0), (450100.0, 4435000.0)),)),
        ),
        (
            "coordenada inf",
            lambda: InventorySheet(stretch_m=(((450000.0, math.inf), (450100.0, 4435000.0)),)),
        ),
        (
            "coordenada bool",
            lambda: InventorySheet(stretch_m=(((True, 4435000.0), (450100.0, 4435000.0)),)),
        ),
        ("grados de EPSG:4326", lambda: InventorySheet(stretch_m=(((-3.5, 40.1), (-3.4, 40.1)),))),
        (
            "y fuera de rango",
            lambda: InventorySheet(stretch_m=(((450000.0, 100.0), (450100.0, 4435000.0)),)),
        ),
        (
            "código con referencia catastral",
            lambda: dossier_sintetico(
                inventory=InventorySheet(one, inventory_code=f"COL-001-{REFERENCIA_SINTETICA}")
            ),
        ),
        (
            "código con otra forma",
            lambda: dossier_sintetico(inventory=InventorySheet(one, inventory_code="COL-1")),
        ),
        (
            "código de otro municipio",
            lambda: dossier_sintetico(inventory=InventorySheet(one, inventory_code="CHI-001")),
        ),
        (
            "código que sin guiones tiene forma de referencia",
            lambda: dossier_sintetico(
                inventory=InventorySheet(one, inventory_code="COL-001-Carrasca")
            ),
        ),
        (
            "código con nombre hostil y forma de referencia",
            lambda: dossier_sintetico(
                inventory=InventorySheet(one, inventory_code=f"COL-001-{CENTINELA} 9X")
            ),
        ),
        ("conexión vacía", lambda: InventoryConnection("via_pecuaria", "  ")),
        (
            "conexión con palabra vetada",
            lambda: InventoryConnection("red_ign", f"Camino de {CENTINELA}, usurpado"),
        ),
        (
            "conexión con referencia",
            lambda: InventoryConnection("red_ign", f"Junto a {REFERENCIA_SINTETICA}"),
        ),
        ("conexión de tipo desconocido", lambda: InventoryConnection("otro", "T")),  # type: ignore[arg-type]
        (
            "más de 12 conexiones",
            lambda: InventorySheet(
                one,
                connections=tuple(
                    InventoryConnection("red_ign", f"Conexión {k}")
                    for k in range(MAX_INVENTORY_CONNECTIONS + 1)
                ),
            ),
        ),
        (
            "anchura sin atribución",
            lambda: InventoryWidthValue("orden", ANCHURA_TEXTO, None, ()),
        ),
        (
            "ficha que no es de tramo",
            lambda: dossier_sintetico(card=ficha_discrepancia(), inventory=inventario_completo()),
        ),
        (
            "inventario que no es InventorySheet",
            lambda: dossier_sintetico(inventory="ficha"),
        ),
    ]


@pytest.mark.parametrize("case", _invalid_cases(), ids=lambda c: c[0])
def test_ca8_datos_invalidos_lanzan_error_sin_el_valor(case: tuple[str, object]) -> None:
    """CA8. Dado datos inválidos (trazado sin partes o con una parte de menos de 2 puntos,
    coordenadas no finitas o `bool`, coordenadas fuera del rango de EPSG:25830 del diseño
    —p. ej. grados de EPSG:4326—, código con referencia catastral, con forma distinta de la
    de #288, con prefijo de otro municipio o cuyo texto sin espacios ni guiones tiene la
    forma de una referencia catastral, texto vacío o con palabras vetadas en una conexión,
    más de 12 conexiones, ficha para una ficha que no es de tramo) cuando se construye
    entonces lanza `InvalidDossierError` con campo y motivo, sin repetir el valor rechazado
    (lección de #168)."""
    _, build = case
    assert callable(build)
    with pytest.raises(InvalidDossierError) as caught:
        build()
    error = caught.value
    assert error.field and error.reason
    assert str(error) == f"dossier: {error.field}: {error.reason}"
    message = str(error)
    for secret in (CENTINELA, REFERENCIA_SINTETICA, "Carrasca", "CHI", "COL-1", "-3.5", "nan"):
        assert secret not in message, secret
    assert CADASTRAL_REFERENCE_RE.search(message) is None


def test_ca8_motivos_concretos() -> None:
    """CA8 (motivos). Cada caso nombra su campo y su motivo."""
    one = (((450000.0, 4435000.0), (450100.0, 4435000.0)),)
    with pytest.raises(InvalidDossierError) as caught:
        InventorySheet(stretch_m=(((-3.5, 40.1), (-3.4, 40.1)),))
    assert caught.value.field == "inventario: trazado, parte 1, punto 1"
    assert caught.value.reason == "fuera del rango de EPSG:25830"
    with pytest.raises(InvalidDossierError) as caught:
        dossier_sintetico(inventory=InventorySheet(one, inventory_code="COL-001-Carrasca"))
    assert caught.value.field == "inventario: código"
    assert "referencia catastral" in caught.value.reason
    with pytest.raises(InvalidDossierError) as caught:
        dossier_sintetico(inventory=InventorySheet(one, inventory_code="CHI-001"))
    assert caught.value.reason == "prefijo distinto del fijado para el municipio"
    with pytest.raises(InvalidDossierError) as caught:
        InventorySheet(
            one,
            connections=tuple(InventoryConnection("red_ign", f"C {k}") for k in range(13)),
        )
    assert caught.value.field == "inventario: conexiones"
    # El código válido con nombre del diseño sí pasa.
    assert dossier_sintetico(inventory=InventorySheet(one, inventory_code=CODIGO_CON_NOMBRE))


# --- CA9 -------------------------------------------------------------------------
def _dossiers_with_inventory() -> list[Dossier]:
    out: list[Dossier] = []
    for card in (ficha_candidato(True), ficha_candidato(False)):
        for images in (None, serie_sintetica()):
            for normative in (None, normativa_sintetica()):
                for sheet in (inventario_minimo(), inventario_completo()):
                    out.append(
                        dossier_sintetico(
                            card=card, images=images, normative=normative, inventory=sheet
                        )
                    )
    out.append(_completo())
    return out


def test_ca9_sigue_cumpliendo_190_y_pasa_las_comprobaciones_de_191() -> None:
    """CA9. Dado cualquier dossier con inventario cuando se renderiza entonces sigue
    cumpliendo los CA de #190 (determinista, sin `<script`, sin URLs fuera de la lista
    blanca, escapado, `WARNING` y `DOSSIER_SUPPORT_LINE` exactamente una vez, elementos en
    `DOSSIER_ALLOWED_ELEMENTS`), sin referencia catastral, nombres ni titularidad; el
    dossier pasa las comprobaciones de #191 (`check_dossier` devuelve tupla vacía) sin
    cambiar sus reglas, también con la ficha completa del diseño (código con nombre, tres
    partes, dos conexiones con cifras y anchura oficial)."""
    for dossier in _dossiers_with_inventory():
        document = render_dossier(dossier)
        assert render_dossier(dossier) == document
        lowered = document.lower()
        for forbidden in ("<script", "<link", "@import", "url(", "xmlns"):
            assert forbidden not in lowered
        parsed = _parse(document)
        hrefs = []
        for tag, attrs in parsed.tags:
            assert tag in DOSSIER_ALLOWED_ELEMENTS, tag
            for name, value in attrs.items():
                assert not name.lower().startswith("on"), name
                if name == "href":
                    hrefs.append(value)
        assert hrefs == [DOSSIER_SITE_URL]
        allowed = {DOSSIER_SITE_URL} | {item.url for item in dossier.card.sources}
        if dossier.images is not None:
            allowed |= {i.provenance.url for w in dossier.images.windows for i in w.images}
        if dossier.normative is not None:
            allowed |= {line for c in dossier.normative.citations for line in c.attribution}
        assert dossier.inventory is not None
        if dossier.inventory.official_width is not None:
            allowed |= {
                url
                for entry in dossier.inventory.official_width.entries
                for value in entry.values
                for line in value.attribution
                for url in re.findall(r"https?://[^\s<>\"]+", line)
            }
        visible = "\n".join(parsed.texts)
        found = set(re.findall(r"https?://[^\s<>\"]+", visible))
        assert found <= allowed, found - allowed
        assert document.count(html.escape(WARNING)) == 1
        assert document.count(html.escape(DOSSIER_SUPPORT_LINE)) == 1
        assert CADASTRAL_REFERENCE_RE.search(document) is None
        assert banned_words_in(_section(document, "inventario")) == ()
        assert check_dossier(document) == ()

    # Escapado: un valor hostil en una conexión y en la anchura no inyecta etiquetas.
    hostil = "Vereda <script>alert(\"x\")</script> & 'c' <b onclick=x>"
    sheet = inventario_completo(
        connections=(InventoryConnection("via_pecuaria", hostil),),
        official_width=InventoryWidth(
            (
                InventoryWidthEntry(
                    hostil,
                    None,
                    None,
                    (InventoryWidthValue("orden", f"{hostil} BOE-A-9999-1", None, (hostil,)),),
                ),
            )
        ),
    )
    document = render_dossier(dossier_sintetico(inventory=sheet))
    assert "<script" not in document and "<b " not in document
    assert html.escape(hostil, quote=True) in _section(document, "inventario")


# --- CA10 ------------------------------------------------------------------------
def test_ca10_adr_textos_a_revisar_y_capas() -> None:
    """CA10. Dado el repo cuando se revisa entonces un ADR nuevo (borrador en el diseño)
    documenta la sección, lista los textos fijos nuevos como «a revisar por el fundador» con
    `INVENTORY_TEXT_VALIDATION` pendiente (`None`; huella a fijar al aprobarlos: si no es
    `None`, su `text_hash` coincide con `compute_inventory_text_hash()`), y `lint-imports`
    y mypy estricto pasan con los módulos en `domain/` solo con stdlib."""
    adrs = [p for p in (ROOT / "docs/adr").glob("*.md") if "Historias: #289" in p.read_text()]
    assert len(adrs) == 1, adrs
    text = adrs[0].read_text(encoding="utf-8")
    for needle in (
        "Ficha de inventario",
        "a revisar por el fundador",
        "INVENTORY_TEXT_VALIDATION",
        "compute_inventory_text_hash()",
        "Alternativas descartadas",
        "dossier_validation",
        "MAX_INVENTORY_CONNECTIONS",
    ):
        assert needle in text, needle
    for literal in INVENTORY_TEXTS.values():
        assert literal in text, literal
    numbers = [p.name[:4] for p in (ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md")]
    assert len(numbers) == len(set(numbers))

    if INVENTORY_TEXT_VALIDATION is not None:
        assert INVENTORY_TEXT_VALIDATION.text_hash == compute_inventory_text_hash()
    assert re.fullmatch(r"[0-9a-f]{64}", compute_inventory_text_hash())
    # Los textos nuevos no se mezclan con los de ADR 0061.
    assert len(DOSSIER_STRUCTURE_TEXTS) == 27

    allowed_roots = {"dataclasses", "hashlib", "math", "re", "typing", "parcel_intel"}
    for module in (inventory_module, validation_module, dossier_module, render_module):
        assert module.__file__ is not None
        source = Path(module.__file__).read_text(encoding="utf-8")
        roots = set(re.findall(r"^(?:from|import) ([a-z_0-9]+)", source, re.MULTILINE))
        assert roots <= allowed_roots | {"base64", "html", "collections", "datetime"}, roots
        assert set(re.findall(r"^from parcel_intel\.([a-z_]+)", source, re.MULTILINE)) <= {"domain"}
    validation_source = Path(str(validation_module.__file__)).read_text(encoding="utf-8")
    assert not re.search(r"^(?:from|import) parcel_intel", validation_source, re.M)  # hoja


# --- CA11 ------------------------------------------------------------------------
def _domain_imports(module_name: str) -> set[str]:
    path = ROOT / "src/parcel_intel/domain" / f"{module_name}.py"
    source = path.read_text(encoding="utf-8")
    return set(re.findall(r"^from parcel_intel\.domain\.([a-z_0-9]+) import", source, re.M))


def test_ca11_tests_de_190_y_288_sin_ciclos() -> None:
    """CA11. Dado el repo cuando se ejecutan los tests de #190 y #288 entonces pasan; el
    único cambio admitido en ellos es añadir `inventory` al conjunto de campos de `Dossier`
    que fija el CA4 de #190; los mensajes de `InventoryCode.from_text` no cambian; y ningún
    módulo de `domain/` importa a otro que lo importe a él (sin ciclo `dossier` ↔
    `dossier_inventory`)."""
    names = {f.name for f in dataclasses.fields(Dossier)}
    assert names == {
        "identification",
        "card",
        "generated_on",
        "images",
        "normative",
        "inventory",
        "historic_frames",  # #628: sección opcional de fotogramas históricos
    }
    assert dossier_module.InvalidDossierError is validation_module.InvalidDossierError
    assert dossier_module.MAX_SHORT_TEXT is validation_module.MAX_SHORT_TEXT

    # Mensajes de `from_text` (los de #288, literales).
    cid = "0123456789abcdef"
    messages = {
        "COL-1": f"{cid}: codigo: no cumple ^<prefijo>-[0-9]{{3,}}(-<nombre>)?$",
        "CHI-001": f"{cid}: codigo: prefijo distinto del fijado para el municipio",
        "COL-0001": f"{cid}: codigo: número con ceros de más",
        "COL-000": f"{cid}: codigo: número debe ser positivo",
        "COL-001-": f"{cid}: codigo: nombre vacío",
        "COL-001-Camino_raro": (
            f"{cid}: codigo: nombre con caracteres no admitidos "
            "(letras, dígitos, espacio, guion, apóstrofo)"
        ),
        f"COL-001-Junto {REFERENCIA_SINTETICA}": (
            f"{cid}: codigo: nombre con una referencia catastral o un localizador de parcela"
        ),
    }
    for text, expected in messages.items():
        with pytest.raises(candidate_inventory_module.InvalidInventoryCodeError) as caught:
            candidate_inventory_module.InventoryCode.from_text(cid, text, "28043")
        assert str(caught.value) == expected, text
    with pytest.raises(candidate_inventory_module.InvalidInventoryCodeError) as caught:
        candidate_inventory_module.InventoryCode.from_text(cid, "COL-001", "99999")
    assert str(caught.value) == f"{cid}: codigo: el municipio no tiene prefijo fijado"

    # Sin ciclos entre los módulos de `domain/`.
    domain = ROOT / "src/parcel_intel/domain"
    graph = {p.stem: _domain_imports(p.stem) for p in domain.glob("*.py")}
    assert "dossier_inventory" in graph["dossier"]
    assert "dossier" not in graph["dossier_inventory"]
    assert graph["dossier_validation"] == set()

    def reaches(start: str, target: str) -> bool:
        seen: set[str] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for nxt in graph.get(node, set()):
                if nxt == target:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return False

    for module in ("dossier", "dossier_inventory", "dossier_validation", "candidate_inventory"):
        assert not reaches(module, module), module
