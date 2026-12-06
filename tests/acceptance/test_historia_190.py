"""Tests de aceptación de la historia #190: dossier de un tramo (entidad, plantilla y ADR).

Todos usan la fixture SINTÉTICA de `tests/fixtures/dossier/sintetico.py`; ninguno requiere
red ni PostGIS.

Adaptación anotada: la cabecera del diseño fijaba `DOSSIER_SITE_URL` en la URL antigua de
Pages (`murcialito.github.io/paso-comun/`). El fundador pidió «enlace al sitio» (#107) y el
ADR 0053, aceptado el mismo día, sirve el sitio en `https://pasocomun.org/` y pide que una
pieza futura que necesite la URL absoluta («dossier, enlaces impresos») la defina una sola
vez con ese valor. Se usa el dominio propio; los tests importan la constante.

Las URL de la lista blanca de CA2 son la del sitio, las de las fuentes de la ficha, las de
las imágenes y las líneas de atribución de las citas normativas (la URL del BOE de cada
cita, que #189 pondrá ahí): todas como texto, nunca como recurso.
"""

import dataclasses
import html
import re
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from parcel_intel.domain import dossier as dossier_module
from parcel_intel.domain import dossier_render as render_module
from parcel_intel.domain.dossier import (
    DOSSIER_HEADER_VALIDATION,
    DOSSIER_MAX_BYTES,
    DOSSIER_SITE_NAME,
    DOSSIER_SITE_URL,
    DOSSIER_STRUCTURE_TEXTS,
    DOSSIER_SUPPORT_LINE,
    NO_IMAGE_SERIES_TEXT,
    SECTION_EVIDENCE,
    SECTION_IDENTIFICATION,
    SECTION_IMAGES,
    SECTION_NORMATIVE,
    SECTION_PROVENANCE,
    SECTION_WARNING,
    Dossier,
    DossierIdentification,
    DossierImage,
    DossierImageSeries,
    DossierImageWindow,
    DossierTooLargeError,
    InvalidDossierError,
    compute_dossier_header_hash,
)
from parcel_intel.domain.dossier_render import (
    DOSSIER_ALLOWED_ELEMENTS,
    DOSSIER_CSS,
    DOSSIER_IMAGE_SRC_PREFIXES,
    render_dossier,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.public_candidate_card import (
    CANDIDATE_LABEL,
    CANDIDATE_LAYER_NAME,
    CANDIDATE_TEMPLATE_BASE,
    CANDIDATE_TEMPLATE_WITH_CATASTRO,
    CATASTRO_WARNING_ADDENDUM,
)
from parcel_intel.domain.public_card import (
    CATASTRO_ATTRIBUTION,
    CRITERION_DESCRIPTION,
    KIND_LABEL,
    OMISSION_NOTICE,
    SOURCE_POLICY,
    TEMPLATES,
    UNKNOWN_YEAR,
    WARNING,
    banned_words_in,
)
from tests.fixtures.dossier.sintetico import (
    FECHA_GENERACION,
    JPEG_MINIMO,
    MUNICIPIO_CODIGO,
    MUNICIPIO_NOMBRE,
    PNG_MINIMO,
    PUBLIC_ID,
    TRAZO_DOS_PARTES,
    candidato_sintetico,
    dossier_sintetico,
    ficha_candidato,
    ficha_discrepancia,
    identificacion_sintetica,
    imagen,
    imagen_1956,
    mapa_sintetico,
    normativa_sintetica,
    provenance_imagen,
    serie_sintetica,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CENTINELA = "valor-secreto-rechazado"
REFERENCIA_SINTETICA = "99999A00109101"  # prefijo de municipio inexistente (lección de #96)


class _Html(HTMLParser):
    """Recoge, en orden, etiquetas con atributos y texto visible."""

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


def _variantes() -> list[Dossier]:
    """Con y sin imágenes, con y sin normativa, ficha con y sin addendum de Catastro y
    ficha de discrepancia."""
    out: list[Dossier] = []
    for card in (ficha_candidato(True), ficha_candidato(False), ficha_discrepancia()):
        for images in (None, serie_sintetica()):
            for normative in (None, normativa_sintetica()):
                out.append(dossier_sintetico(card=card, images=images, normative=normative))
    return out


def _completo() -> Dossier:
    return dossier_sintetico(
        identification=identificacion_sintetica(map=mapa_sintetico()),
        images=serie_sintetica(),
        normative=normativa_sintetica(),
    )


def _section(document: str, section_id: str) -> str:
    match = re.search(rf'<section id="{section_id}"[^>]*>(.*?)</section>', document, re.DOTALL)
    assert match is not None, section_id
    return match.group(1)


def test_ca1_html_completo_y_determinista() -> None:
    """CA1. Dado un `Dossier` completo (identificación, ficha de tramo, fecha de generación)
    cuando se llama a `render_dossier(dossier)` entonces devuelve un `str` HTML completo
    (`<!doctype html>`, `lang="es"`) y dos llamadas con los mismos argumentos devuelven
    exactamente el mismo texto (sin reloj ni aleatoriedad; la fecha entra como argumento)."""
    dossier = _completo()
    first = render_dossier(dossier)
    assert isinstance(first, str)
    assert first.startswith("<!doctype html>\n")
    assert '<html lang="es">' in first
    assert first.rstrip().endswith("</html>")
    assert render_dossier(dossier) == first
    assert render_dossier(_completo()) == first
    # La fecha sale del argumento, no del reloj.
    other = render_dossier(dataclasses.replace(dossier, generated_on=date(2001, 2, 3)))
    assert '<time datetime="2001-02-03">03/02/2001</time>' in other
    assert date.today().isoformat() not in other or date.today() == FECHA_GENERACION


def test_ca2_sin_recursos_externos_ni_codigo() -> None:
    """CA2. Dado el HTML generado cuando se inspecciona entonces no contiene `<script`,
    atributos `on*`, `http://` ni `https://` en `src`, `href` de recursos, `<link>`,
    `@import` ni `url(` (el único enlace permitido es el `<a href>` al sitio de la
    cabecera): el fichero se abre sin red. [Se prueba con una lista blanca de URL: solo la
    del sitio.]"""
    for dossier in [*_variantes(), _completo()]:
        document = render_dossier(dossier)
        parsed = _parse(document)
        lowered = document.lower()
        assert "<script" not in lowered
        assert "<link" not in lowered
        assert "@import" not in lowered
        assert "url(" not in lowered
        assert "xmlns" not in lowered
        hrefs: list[str | None] = []
        for tag, attrs in parsed.tags:
            assert tag in DOSSIER_ALLOWED_ELEMENTS, tag
            for name, value in attrs.items():
                assert not name.lower().startswith("on"), name
                if name == "src":
                    assert value is not None and value.startswith(DOSSIER_IMAGE_SRC_PREFIXES)
                if name == "href":
                    hrefs.append(value)
                if name not in {"src", "href"} and value is not None:
                    assert "http://" not in value and "https://" not in value, (tag, name)
        assert hrefs == [DOSSIER_SITE_URL]
        assert "url(" not in DOSSIER_CSS and "@import" not in DOSSIER_CSS
        assert "@font-face" not in DOSSIER_CSS

        allowed = {DOSSIER_SITE_URL}
        allowed |= {item.url for item in dossier.card.sources}
        if dossier.images is not None:
            allowed |= {i.provenance.url for w in dossier.images.windows for i in w.images}
        if dossier.normative is not None:
            allowed |= {line for c in dossier.normative.citations for line in c.attribution}
        visible = "\n".join(parsed.texts)
        found = set(re.findall(r"https?://[^\s<>\"]+", visible))
        assert found <= allowed, found - allowed


def test_ca3_valores_interpolados_escapados() -> None:
    """CA3. Dado un valor interpolado con `<`, `>`, `&` o comillas (p. ej. en el municipio
    o en un texto de la ficha) cuando se renderiza entonces aparece escapado y no inyecta
    etiquetas ni atributos."""
    hostil = 'Pueblo <script>alert("x")</script> & \'c\' "d" <b onclick=x>'
    card = dataclasses.replace(ficha_candidato(True), text=f"Texto {hostil}")
    image = imagen(alt_text=f'alt" onerror="x {hostil[:40]}', attribution=hostil)
    window = DossierImageWindow(10, 10, (((0.0, 0.0), (5.0, 5.0)),), (image,), ())
    dossier = dossier_sintetico(
        identification=identificacion_sintetica(municipality_name=hostil),
        card=card,
        images=DossierImageSeries((window,)),
    )
    document = render_dossier(dossier)
    assert "<script" not in document
    assert "<b " not in document
    assert html.escape(hostil, quote=True) in document
    parsed = _parse(document)
    for tag, attrs in parsed.tags:
        assert tag in DOSSIER_ALLOWED_ELEMENTS
        assert not any(name.startswith("on") for name in attrs), (tag, attrs)
    alts = [attrs["alt"] for tag, attrs in parsed.tags if tag == "img"]
    assert alts == [image.alt_text]
    assert hostil in "".join(parsed.texts)


def test_ca4_cabecera_y_orden_de_secciones() -> None:
    """CA4. Dado el HTML cuando se lee en orden entonces tiene la cabecera («Paso Común»,
    enlace al sitio, fecha de generación y la línea fija literal) y después las secciones en
    este orden: (1) identificación del tramo, (2) ficha de evidencia, (3) serie de imágenes,
    (4) normativa (solo si se aporta), (5) aviso, (6) procedencia y atribuciones. Sin nombre
    de persona, contacto ni firma."""
    document = render_dossier(_completo())
    header = re.search(r'<header class="cabecera">(.*?)</header>', document, re.DOTALL)
    assert header is not None
    body = header.group(1)
    assert f"<h1>{DOSSIER_SITE_NAME}</h1>" in body
    assert DOSSIER_SITE_NAME == "Paso Común"
    assert f'<a href="{DOSSIER_SITE_URL}">{DOSSIER_SITE_URL}</a>' in body
    assert '<time datetime="2026-11-28">28/11/2026</time>' in body
    assert DOSSIER_SUPPORT_LINE == (
        "Material de apoyo generado por Paso Común; quien lo presente lo hace en su nombre"
    )
    assert html.escape(DOSSIER_SUPPORT_LINE) in body
    order = [
        document.index(f"<h2>{title}</h2>")
        for title in (
            SECTION_IDENTIFICATION,
            SECTION_EVIDENCE,
            SECTION_IMAGES,
            SECTION_NORMATIVE,
            SECTION_WARNING,
            SECTION_PROVENANCE,
        )
    ]
    assert document.index("</header>") < order[0]
    assert order == sorted(order)
    ids = re.findall(r'<section id="([a-z]+)"', document)
    assert ids == ["identificacion", "ficha", "imagenes", "normativa", "aviso", "procedencia"]
    lowered = document.lower().replace("@media", "").replace("@page", "")
    for word in ("firma", "firmado", "teléfono", "correo", "e-mail", "contacto"):
        # Con límites de palabra: el aviso dice «afirma».
        assert re.search(rf"\b{word}\b", lowered) is None, word
    assert "@" not in lowered
    # La entidad no tiene campos para persona, contacto ni firma.
    names = {f.name for f in dataclasses.fields(Dossier)}
    # #289 (CA11) añade `inventory`, la ficha de inventario opcional (ADR 0070).
    assert names == {
        "identification",
        "card",
        "generated_on",
        "images",
        "normative",
        "inventory",
        "historic_frames",  # #628: sección opcional de fotogramas históricos
    }


def test_ca5_identificacion_minima_sin_referencias() -> None:
    """CA5. Dado un tramo cuando se renderiza la identificación entonces muestra solo
    municipio, tipo de indicio, identificador público del trazado y fecha, y no aparece
    referencia catastral (patrón de 14/20 caracteres de Catastro), nombre de propietario ni
    dato de titularidad: la entidad `Dossier` no tiene campos donde meterlos."""
    dossier = _completo()
    document = render_dossier(dossier)
    section = _section(document, "identificacion")
    terms = re.findall(r"<dt>(.*?)</dt>", section)
    assert terms == ["Municipio", "Tipo de indicio", "Identificador público", "Fecha de generación"]
    assert f"{MUNICIPIO_NOMBRE} ({MUNICIPIO_CODIGO})" in section
    assert f"<code>{PUBLIC_ID}</code>" in section
    assert html.escape(dossier.card.label) in section
    assert CADASTRAL_REFERENCE_RE.search(document) is None
    assert banned_words_in(document) == ()
    ident_fields = {f.name for f in dataclasses.fields(DossierIdentification)}
    assert ident_fields == {"municipality_code", "municipality_name", "public_id", "map"}
    for model in (Dossier, DossierIdentification, DossierImage):
        for field in dataclasses.fields(model):
            assert not re.search(r"owner|titular|propiet|cadastral|refcat", field.name), field
    with pytest.raises(InvalidDossierError):
        identificacion_sintetica(municipality_name=f"Pueblo {REFERENCIA_SINTETICA}")
    # El id del candidato nunca entra.
    assert candidato_sintetico(con_catastro=True).candidate_id not in document


def test_ca6_ficha_literal_sin_duplicar_textos() -> None:
    """CA6. Dado un `PublicCandidateCard` (o un `PublicCard`) cuando se renderiza la ficha
    entonces el HTML contiene literalmente su etiqueta, texto, nivel de confianza en
    palabras y método, sin reescribirlos ni añadir campos nuevos; los textos de la ficha no
    se duplican en el código del dossier (se toman de la ficha)."""
    for card in (ficha_candidato(True), ficha_candidato(False)):
        section = _section(render_dossier(dossier_sintetico(card=card)), "ficha")
        assert f'<p class="etiqueta">{html.escape(card.label)}</p>' in section
        assert f"<p>{html.escape(card.text)}</p>" in section
        assert f"<dd>{card.confidence_level}</dd>" in section
        assert f"<dd>{html.escape(card.method)}</dd>" in section
        assert re.findall(r"<dt>(.*?)</dt>", section) == ["Confianza", "Método"]
    sources = "\n".join(
        (ROOT / "src/parcel_intel/domain" / name).read_text(encoding="utf-8")
        for name in ("dossier.py", "dossier_render.py")
    )
    validated = [
        CANDIDATE_LABEL,
        CANDIDATE_LAYER_NAME,
        CANDIDATE_TEMPLATE_BASE,
        CANDIDATE_TEMPLATE_WITH_CATASTRO,
        CATASTRO_WARNING_ADDENDUM,
        WARNING,
        CATASTRO_ATTRIBUTION,
        CRITERION_DESCRIPTION,
        OMISSION_NOTICE,
        UNKNOWN_YEAR,
        *KIND_LABEL.values(),
        *TEMPLATES.values(),
        *(policy.attribution for policy in SOURCE_POLICY.values()),
    ]
    for text in validated:
        # Ni entero ni sus primeras palabras (por si se partiera la cadena).
        assert text not in sources, text
        assert text[:40] not in sources, text


def test_ca7_aviso_integro_y_visible() -> None:
    """CA7. Dado cualquier dossier, con o sin imágenes y con o sin normativa, cuando se
    renderiza entonces el `WARNING` de `domain/public_card.py` (más el addendum de Catastro
    si la ficha lo lleva) aparece íntegro y visible (no oculto por CSS ni solo en pie de
    página) en el cuerpo, y con la sección 4 presente o no."""
    for dossier in _variantes():
        document = render_dossier(dossier)
        main = re.search(r"<main>(.*)</main>", document, re.DOTALL)
        assert main is not None
        aviso = _section(main.group(1), "aviso")
        assert f"<p>{html.escape(dossier.card.warning)}</p>" in aviso
        assert html.escape(WARNING) in aviso
        assert "<footer" not in document
        assert " style=" not in document
        assert " hidden" not in document
        assert 'aria-hidden="true"' not in aviso
    with_catastro = render_dossier(dossier_sintetico(card=ficha_candidato(True)))
    addendum = CATASTRO_WARNING_ADDENDUM.format(fecha="25/11/2026")
    assert addendum in _section(with_catastro, "aviso")
    css = DOSSIER_CSS.replace(" ", "").lower()
    for rule in ("display:none", "visibility:hidden", "opacity:0", "font-size:0"):
        assert rule not in css, rule
    assert ".aviso{border:" in css


def test_ca8_serie_de_imagenes_incrustada() -> None:
    """CA8. Dado un `Dossier` con una serie de imágenes (contrato `DossierImage`: bytes,
    tipo MIME, texto alternativo, periodo o año, atribución literal, fuente, resolución)
    cuando se renderiza entonces cada imagen se incrusta como data URI con su `alt`, su
    atribución literal y su año, en orden cronológico; una franja sin cobertura se muestra
    con el texto declarado en la entrada; sin imágenes, la sección declara que no hay serie
    (no desaparece en silencio). Esta historia no lee caché ni decodifica imágenes (#193)."""
    import base64

    series = serie_sintetica()
    document = render_dossier(dossier_sintetico(images=series))
    section = _section(document, "imagenes")
    parsed = _parse(section)
    imgs = [attrs for tag, attrs in parsed.tags if tag == "img"]
    first, second = series.windows
    expected = [imagen_1956(), imagen(), *second.images]
    assert [a["alt"] for a in imgs] == [i.alt_text for i in expected]
    assert [a["src"] for a in imgs] == [
        f"data:{i.mime_type};base64,{base64.b64encode(i.content).decode('ascii')}" for i in expected
    ]
    for image in expected:
        assert f"<figcaption>{image.period} · {html.escape(image.attribution)}</figcaption>" in (
            section
        )
    assert section.index("1956-1957 ·") < section.index("2023 ·")
    assert "<li>1975: sin cobertura de ese vuelo</li>" in section
    assert f'<p class="nota">{series.notes[0]}</p>' in section
    empty = _section(render_dossier(dossier_sintetico()), "imagenes")
    assert f"<p>{NO_IMAGE_SERIES_TEXT}</p>" in empty
    assert "<img" not in empty
    # El dominio no decodifica: una firma JPEG con relleno basta.
    assert JPEG_MINIMO.startswith(b"\xff\xd8\xff") and PNG_MINIMO.startswith(b"\x89PNG")
    source = (ROOT / "src/parcel_intel/domain/dossier_render.py").read_text(encoding="utf-8")
    assert "open(" not in source and "zlib" not in source


def test_ca9_normativa_opcional() -> None:
    """CA9. Dado un `Dossier` sin normativa cuando se renderiza entonces la sección 4 no
    aparece y no deja huella (ni título vacío); con un bloque de normativa ya redactado
    (texto + citas) aparece entre las secciones 3 y 5."""
    without = render_dossier(dossier_sintetico(images=serie_sintetica()))
    assert 'id="normativa"' not in without
    assert SECTION_NORMATIVE not in without
    body = without[without.index("<body>") :]
    assert "cita" not in body
    assert "<h2></h2>" not in body
    block = normativa_sintetica()
    with_block = render_dossier(dossier_sintetico(normative=block))
    section = _section(with_block, "normativa")
    assert f"<p>{block.intro}</p>" in section
    citation = block.citations[0]
    assert f"<h3>{citation.heading}</h3>" in section
    assert f'<blockquote class="cita-literal">{citation.literal}</blockquote>' in section
    for line in citation.attribution:
        assert f"<li>{line}</li>" in section
    assert (
        with_block.index('<section id="imagenes">')
        < with_block.index('<section id="normativa">')
        < with_block.index('<section id="aviso"')
    )


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: dossier_sintetico(generated_on="2026-11-28"), id="fecha-texto"),
        pytest.param(
            lambda: dossier_sintetico(generated_on=datetime(2026, 11, 28, 10, 0)),
            id="fecha-datetime",
        ),
        pytest.param(lambda: imagen(attribution="  "), id="atribucion-vacia"),
        pytest.param(lambda: imagen(mime_type="image/gif"), id="mime-gif"),
        pytest.param(
            lambda: dossier_sintetico(card=dataclasses.replace(ficha_candidato(True), sources=())),
            id="ficha-sin-fuentes",
        ),
    ],
)
def test_ca10_datos_invalidos_lanzan_error(build: object) -> None:
    """CA10. Dado `Dossier` o sus partes con datos inválidos (fecha de generación no
    `date`, atribución vacía en una imagen, MIME fuera de `image/png`/`image/jpeg`, ficha
    sin fuentes) cuando se construye entonces lanza un error de dominio claro: no se
    produce HTML parcial."""
    assert callable(build)
    with pytest.raises(InvalidDossierError) as error:
        build()
    assert str(error.value).startswith("dossier: ")
    assert error.value.field and error.value.reason


def test_ca11_procedencia_completa_y_omision() -> None:
    """CA11. Dada la procedencia cuando se renderiza la sección 6 entonces lista cada
    fuente de la ficha y de las imágenes con etiqueta, URL, fecha de descarga, licencia y
    atribución tal como exige `NOTICE`, y las políticas de licencia de `SOURCE_POLICY` se
    respetan (una fuente sin licencia de redistribución verificada se omite y se declara con
    `OMISSION_NOTICE`, igual que en las fichas)."""
    dossier = dossier_sintetico(images=serie_sintetica())
    section = _section(render_dossier(dossier), "procedencia")
    items = re.findall(r"<li>\n(.*?)</li>", section, re.DOTALL)
    card = dossier.card
    assert dossier.images is not None
    images = [
        i for w in dossier.images.windows for i in sorted(w.images, key=lambda x: x.period_start)
    ]
    assert len(items) == len(card.sources) + len(images)
    for item, source in zip(items, card.sources, strict=False):
        assert f"<p>{html.escape(source.label)}</p>" in item
        assert f"<code>{source.url}</code>" in item
        assert source.retrieved_at.strftime("%d/%m/%Y") in item
        assert f"<dd>{source.license}</dd>" in item
        assert f"<dd>{html.escape(source.attribution)}</dd>" in item
    for item, image in zip(items[len(card.sources) :], images, strict=True):
        assert f"<p>Imagen de comparación {image.period}</p>" in item
        assert f"<code>{image.provenance.url}</code>" in item
        assert image.provenance.retrieved_at.strftime("%d/%m/%Y") in item
        assert f"<dd>{image.provenance.license}</dd>" in item
        assert f"<dd>{html.escape(image.attribution)}</dd>" in item
    assert OMISSION_NOTICE not in section

    # Una ficha de publicación que omitió una fuente sin licencia: se declara.
    from parcel_intel.domain.discrepancy import TrailRef
    from parcel_intel.domain.public_candidate_card import build_candidate_card

    candidate = candidato_sintetico(con_catastro=True)
    sin_licencia = dataclasses.replace(
        candidate.subject.source,
        provenance=dataclasses.replace(candidate.subject.source.provenance, license=None),
    )
    omitted = build_candidate_card(
        dataclasses.replace(candidate, subject=TrailRef("VP-1", sin_licencia))
    )
    assert omitted.omission_notice == OMISSION_NOTICE
    document = render_dossier(dossier_sintetico(card=omitted))
    section = _section(document, "procedencia")
    assert f"<p>{OMISSION_NOTICE}</p>" in section
    assert "vías pecuarias (IDEM)" not in section
    assert len(re.findall(r"<li>\n", section)) == 1
    # Una ficha interna (sin omitir) con una fuente sin licencia no entra en un dossier.
    internal = build_candidate_card(
        dataclasses.replace(candidate, subject=TrailRef("VP-1", sin_licencia)),
        for_publication=False,
    )
    with pytest.raises(InvalidDossierError, match="licencia"):
        dossier_sintetico(card=internal)


def test_ca12_adr_del_formato_y_capas() -> None:
    """CA12. Dado el repo cuando se revisa entonces existe el ADR del formato (HTML
    autocontenido e imprimible, `@media print`, sin dependencias, alternativas descartadas:
    PDF generado, Markdown, plantillas Jinja), enlazado en `docs/adr/`, y `lint-imports` y
    mypy estricto pasan con el módulo en `domain/` solo con stdlib."""
    adrs = [p for p in (ROOT / "docs/adr").glob("*.md") if "Historias: #190" in p.read_text()]
    assert len(adrs) == 1, adrs
    text = adrs[0].read_text(encoding="utf-8")
    for needle in (
        "autocontenido",
        "imprimible",
        "@media print",
        "PDF generado",
        "Markdown",
        "Jinja",
        "Alternativas descartadas",
        "sin dependencias",
    ):
        assert needle in text, needle
    numbers = [p.name[:4] for p in (ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md")]
    assert len(numbers) == len(set(numbers))
    allowed_roots = {
        "base64",
        "dataclasses",
        "datetime",
        "hashlib",
        "html",
        "math",
        "re",
        "typing",
        "collections",
        "parcel_intel",
    }
    for module in (dossier_module, render_module):
        assert module.__file__ is not None
        source = Path(module.__file__).read_text(encoding="utf-8")
        roots = set(re.findall(r"^(?:from|import) ([a-z_0-9]+)", source, re.MULTILINE))
        assert roots <= allowed_roots, roots - allowed_roots
        assert set(re.findall(r"^from parcel_intel\.([a-z_]+)", source, re.MULTILINE)) == {"domain"}


def test_ca13_aviso_linea_fija_y_url_una_vez() -> None:
    """CA13 (arquitecto). Dado cualquier dossier válido (con y sin imágenes, con y sin
    normativa, ficha con y sin addendum de Catastro) cuando se renderiza entonces
    `html.escape(WARNING)` y `html.escape(DOSSIER_SUPPORT_LINE)` aparecen **exactamente una
    vez** cada uno, y `DOSSIER_SITE_URL` aparece solo en el `href` y el texto del enlace de
    la cabecera (la ficha de la sección 2 no repite el aviso: va solo en la 5). Es lo que
    exigirá #191 (CA8)."""
    for dossier in [*_variantes(), _completo()]:
        document = render_dossier(dossier)
        assert document.count(html.escape(WARNING)) == 1
        assert document.count(html.escape(DOSSIER_SUPPORT_LINE)) == 1
        assert document.count(DOSSIER_SITE_URL) == 2
        assert f'<a href="{DOSSIER_SITE_URL}">{DOSSIER_SITE_URL}</a>' in document
        assert html.escape(WARNING) not in _section(document, "ficha")


def test_ca14_dos_vistas_trazo_de_dos_partes_y_orden() -> None:
    """CA14 (arquitecto). Dado un tramo con **dos ventanas**, una de ellas con un trazo de
    **dos partes**, e imágenes entregadas fuera de orden (2023 antes de 1956-1957) cuando se
    renderiza entonces sale un bloque por ventana, en el orden de entrada, con las imágenes
    de cada una en orden de `period_start` y un `<polyline>` por parte del trazo superpuesto
    a cada imagen (lección de 0001: N ≥ 2). Todas las coordenadas numéricas de los SVG se
    escriben con un decimal exacto (`12.0`, nunca `12` ni `12.25`)."""
    series = serie_sintetica()
    assert [i.period_start for i in series.windows[0].images] == [2023, 1956]
    assert len(series.windows[0].stretch_px) == 2
    document = render_dossier(
        dossier_sintetico(
            images=series, identification=identificacion_sintetica(map=mapa_sintetico())
        )
    )
    section = _section(document, "imagenes")
    blocks = re.split(r"<h3>Vista \d de \d</h3>", section)[1:]
    assert re.findall(r"<h3>(Vista \d de \d)</h3>", section) == ["Vista 1 de 2", "Vista 2 de 2"]
    assert len(blocks) == 2
    figures_1 = re.findall(r'<figure class="imagen">(.*?)</figure>', blocks[0], re.DOTALL)
    assert [re.search(r"<figcaption>([^ ]+) ", f).group(1) for f in figures_1] == [  # type: ignore[union-attr]
        "1956-1957",
        "2023",
    ]
    for figure in figures_1:
        assert len(re.findall(r'<polyline class="trazo"', figure)) == 2
        assert '"12.0,40.2 100.5,80.0 200.0,81.0"' in figure
        assert '"210.0,90.0 300.0,150.8"' in figure
    figures_2 = re.findall(r'<figure class="imagen">(.*?)</figure>', blocks[1], re.DOTALL)
    assert len(figures_2) == 1
    assert len(re.findall(r"<polyline", figures_2[0])) == 1
    svgs = re.findall(r"<svg\b(.*?)</svg>", document, re.DOTALL)
    assert len(svgs) == 4  # mapa + tres imágenes
    for svg in svgs:
        attributes = re.findall(r'(viewBox|points|x1|y1|x2|y2|x|y)="([^"]*)"', svg)
        assert attributes
        for _, value in attributes:
            for number in re.findall(r"-?[0-9][0-9.]*", value):
                assert re.fullmatch(r"-?[0-9]+\.[0-9]", number), number
    assert TRAZO_DOS_PARTES[0][0] == (12.0, 40.25)


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: imagen(content=JPEG_MINIMO), id="firma-no-png"),
        pytest.param(lambda: imagen_1956(content=PNG_MINIMO), id="firma-no-jpeg"),
        pytest.param(lambda: imagen(content=b""), id="vacia"),
        pytest.param(lambda: imagen(provenance=provenance_imagen(license=None)), id="sin-licencia"),
        pytest.param(
            lambda: imagen(provenance=provenance_imagen(license=" ")), id="licencia-blanca"
        ),
        pytest.param(
            lambda: imagen(
                provenance=provenance_imagen(redistribution=Redistribution.INTERNAL_ONLY)
            ),
            id="no-publica",
        ),
        pytest.param(lambda: imagen(resolution_m=0.0), id="resolucion-cero"),
        pytest.param(lambda: imagen(resolution_m=-1.0), id="resolucion-negativa"),
        pytest.param(lambda: imagen(resolution_m=float("nan")), id="resolucion-nan"),
    ],
)
def test_ca15_imagen_invalida_y_tope_de_tamano(build: object) -> None:
    """CA15 (arquitecto). Dado un `DossierImage` cuyos bytes no empiezan por la firma de su
    MIME (`\\x89PNG\\r\\n\\x1a\\n` para PNG, `\\xff\\xd8\\xff` para JPEG), vacíos, con
    procedencia sin licencia o no marcada `Redistribution.PUBLIC`, o con resolución no
    positiva cuando se construye entonces lanza `InvalidDossierError` (amplía CA10). Dado un
    dossier cuyo HTML pasa de `DOSSIER_MAX_BYTES` (8.000.000 bytes en UTF-8) cuando se
    renderiza entonces `render_dossier` lanza `DossierTooLargeError` con el tamaño y el
    tope, y no devuelve HTML."""
    assert callable(build)
    with pytest.raises(InvalidDossierError):
        build()


def test_ca15_tope_de_tamano() -> None:
    """CA15 (arquitecto), segunda parte: el tope de `DOSSIER_MAX_BYTES` en `render_dossier`."""
    assert DOSSIER_MAX_BYTES == 8_000_000
    big = imagen(content=b"\x89PNG\r\n\x1a\n" + b"\x00" * 6_100_000)
    window = DossierImageWindow(10, 10, (((0.0, 0.0), (5.0, 5.0)),), (big,), ())
    dossier = dossier_sintetico(images=DossierImageSeries((window,)))
    with pytest.raises(DossierTooLargeError) as error:
        render_dossier(dossier)
    assert error.value.max_bytes == DOSSIER_MAX_BYTES
    assert error.value.size_bytes > DOSSIER_MAX_BYTES
    assert str(error.value.size_bytes) in str(error.value)
    assert str(DOSSIER_MAX_BYTES) in str(error.value)


def _rechazos() -> list[object]:
    largo = CENTINELA * 20
    con_centinela = imagen(alt_text=CENTINELA, attribution=f"Atribución {CENTINELA}")
    return [
        lambda: identificacion_sintetica(municipality_name=largo),
        lambda: identificacion_sintetica(municipality_name=f"{CENTINELA} {REFERENCIA_SINTETICA}"),
        lambda: imagen(alt_text=largo),
        lambda: dataclasses.replace(con_centinela, content=JPEG_MINIMO),
        lambda: dataclasses.replace(con_centinela, content=b""),
        lambda: dataclasses.replace(con_centinela, mime_type="image/gif"),  # type: ignore[arg-type]
        lambda: dataclasses.replace(con_centinela, provenance=provenance_imagen(license=None)),
        lambda: dataclasses.replace(
            con_centinela,
            provenance=provenance_imagen(redistribution=Redistribution.INTERNAL_ONLY),
        ),
        lambda: dataclasses.replace(con_centinela, resolution_m=0.0),
        lambda: dataclasses.replace(con_centinela, attribution=" "),
        lambda: dossier_sintetico(
            identification=DossierIdentification(MUNICIPIO_CODIGO, CENTINELA, PUBLIC_ID),
            generated_on=CENTINELA,
        ),
        lambda: dossier_sintetico(
            identification=DossierIdentification(MUNICIPIO_CODIGO, CENTINELA, PUBLIC_ID),
            card=dataclasses.replace(ficha_candidato(True), sources=()),
        ),
    ]


@pytest.mark.parametrize("index", range(12))
def test_ca16_mensajes_sin_el_valor_rechazado(index: int) -> None:
    """CA16 (arquitecto). Dado cualquier rechazo de CA10 y CA15 provocado con un valor
    centinela (`valor-secreto-rechazado` en el nombre del municipio, en el texto alternativo
    o en una atribución, y una referencia catastral sintética en el nombre del municipio)
    cuando se lee el mensaje del error entonces nombra el campo y el motivo, pero no
    contiene el valor rechazado (lección de #168)."""
    build = _rechazos()[index]
    assert callable(build)
    with pytest.raises(InvalidDossierError) as error:
        build()
    message = str(error.value)
    assert CENTINELA not in message
    assert REFERENCIA_SINTETICA not in message
    assert CADASTRAL_REFERENCE_RE.search(message) is None
    assert error.value.field in message and error.value.reason in message
    assert message == f"dossier: {error.value.field}: {error.value.reason}"


def test_ca17_marca_de_la_cabecera_y_textos_estructurales() -> None:
    """CA17 (arquitecto). Dado el texto de la cabecera cuando corre el test de la marca
    entonces `compute_dossier_header_hash()` coincide con
    `DOSSIER_HEADER_VALIDATION.text_hash` (patrón de #16 y #169, enlace al comentario del
    fundador en #107); y ningún texto de `DOSSIER_STRUCTURE_TEXTS` contiene palabras de
    `banned_words_in` ni la forma de una referencia catastral (`CADASTRAL_REFERENCE_RE`)."""
    assert compute_dossier_header_hash() == DOSSIER_HEADER_VALIDATION.text_hash
    assert DOSSIER_HEADER_VALIDATION.validated_by_founder == date(2026, 11, 27)
    assert DOSSIER_HEADER_VALIDATION.validation_url.startswith(
        "https://github.com/murcialito/paso-comun/issues/107#issuecomment-"
    )
    assert len(DOSSIER_STRUCTURE_TEXTS) == 27
    assert len(set(DOSSIER_STRUCTURE_TEXTS)) == len(DOSSIER_STRUCTURE_TEXTS)
    for text in DOSSIER_STRUCTURE_TEXTS:
        assert banned_words_in(text) == (), text
        assert CADASTRAL_REFERENCE_RE.search(text) is None, text
    for text in (DOSSIER_SITE_NAME, DOSSIER_SUPPORT_LINE):
        assert banned_words_in(text) == ()


def test_ca18_ficha_de_discrepancia_y_catastro() -> None:
    """CA18 (arquitecto). Dado un `PublicCard` de discrepancia (#16) en lugar de un
    `PublicCandidateCard` cuando se renderiza entonces la sección 2 muestra su etiqueta,
    texto, confianza, criterio (`criterion`) y descripción del criterio
    (`criterion_description`) literales; y con un `PublicCandidateCard` con addendum de
    Catastro, la sección 5 muestra `card.warning` completo (aviso + addendum) y la 6 la
    atribución `CATASTRO_ATTRIBUTION` de su fuente."""
    card = ficha_discrepancia()
    section = _section(render_dossier(dossier_sintetico(card=card)), "ficha")
    assert f'<p class="etiqueta">{html.escape(card.label)}</p>' in section
    assert f"<p>{html.escape(card.text)}</p>" in section
    assert f"<dd>{card.confidence_level}</dd>" in section
    assert f"<dd>{html.escape(card.criterion)}</dd>" in section
    assert f"<p>{html.escape(card.criterion_description)}</p>" in section
    assert re.findall(r"<dt>(.*?)</dt>", section) == ["Confianza", "Criterio"]

    candidate_card = ficha_candidato(True)
    assert candidate_card.warning != WARNING
    document = render_dossier(dossier_sintetico(card=candidate_card))
    assert f"<p>{html.escape(candidate_card.warning)}</p>" in _section(document, "aviso")
    assert f"<dd>{html.escape(CATASTRO_ATTRIBUTION)}</dd>" in _section(document, "procedencia")
