"""Historia #1125: vocabulario público único para los tramos por comprobar."""

import json
import re
from collections.abc import Iterator
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest

from parcel_intel.adapters.kit_campo import formats
from parcel_intel.domain import (
    indicio_images,
    indicio_informative_texts,
    indicio_planning_context,
    indicio_public_review_texts,
    indicio_union_texts,
    kit_campo,
    named_place,
    notice,
    public_candidate_card,
    public_card,
    published_strip_texts,
    strip_parcel_sources,
    withdrawn_context,
)
from tests.fixtures.historia_1125.huellas import current

pytestmark = pytest.mark.acceptance

SITE = Path(__file__).parents[2] / "site"
BEFORE = Path(__file__).parents[1] / "fixtures" / "historia_1125" / "huellas_antes.json"

VETADO = re.compile(
    r"indicio|\ba verificar|candidato|\bcortes?\b|cortad[oa]s?|cerrad[oa]s?|denuncia|sospecha", re.I
)
VETADO_PAGINAS = re.compile(r"indicio|\ba verificar|candidato", re.I)

_JS_TOKEN = re.compile(
    r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`", re.S
)


def js_texts(path: Path) -> Iterator[str]:
    """Literales que se leen: con espacios o con mayúscula inicial. Se saltan comentarios,
    mensajes de consola y listas de clases CSS."""
    source = path.read_text(encoding="utf-8")
    for match in _JS_TOKEN.finditer(source):
        token = match.group()
        if token.startswith(("//", "/*")):
            continue
        line = source[source.rfind("\n", 0, match.start()) + 1 : match.start()]
        if "console." in line or "registrarUna(" in line:
            continue
        text = re.sub(r"\$\{[^}]*\}", "", token[1:-1])
        words = text.split()
        classes = all(re.fullmatch(r"[a-z0-9_-]+|[.#\[].*", w) for w in words)
        if not words or (classes and any(c in text for c in "-_.#[")):
            continue
        if len(words) > 1 or words[0][:1].isupper():
            yield text


class _Visible(HTMLParser):
    """Texto de la página y atributos que se leen; también el JSON-LD."""

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self._skip = tag == "style" or (
            tag == "script" and values.get("type") != "application/ld+json"
        )
        for key in ("alt", "title", "aria-label", "content", "placeholder"):
            if values.get(key):
                self.texts.append(str(values[key]))

    def handle_endtag(self, tag: str) -> None:
        self._skip = False

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.texts.append(data)


def html_texts(path: Path) -> list[str]:
    parser = _Visible()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.texts


def data_texts(value: object) -> Iterator[str]:
    """Valores de texto de lo publicado, sin claves, URL ni identificadores de método."""
    if isinstance(value, dict):
        for child in value.values():
            yield from data_texts(child)
    elif isinstance(value, list):
        for child in value:
            yield from data_texts(child)
    elif isinstance(value, str) and not value.startswith("http") and value != "candidatos":
        yield re.sub(r"\bcandidato_corte v\d+|\b\w+@\d+", "", value)


def test_ca1_el_visor_no_usa_el_vocabulario_retirado() -> None:
    """CA1. Dado el visor (`site/index.html` y los JS con sus textos, incluidos los de avisos
    apagados y el recorrido), cuando se recorren sus textos visibles, entonces ninguno contiene
    «indicio», «a verificar», «candidato», «corte»/«cortado», «cerrado», «denuncia» ni
    «sospecha». Los identificadores (ids de capa, claves, clases CSS, rutas, nombres de método)
    no cuentan."""
    texts = [("index.html", t) for t in html_texts(SITE / "index.html")]
    for path in sorted(SITE.glob("*.js")):
        texts += [(path.name, t) for t in js_texts(path)]
    assert len(texts) > 200
    assert [(f, t) for f, t in texts if VETADO.search(t)] == []


def test_ca2_los_datos_publicados_usan_el_glosario() -> None:
    """CA2. Dados los `.geojson` y `.procedencia.json` de `site/datos/candidatos/` y
    `site/datos/discrepancias/`, cuando se miran los valores de texto (`etiqueta`, `texto`,
    `aviso`, textos alternativos, avisos de imágenes, `nombre_capa`, `fuente`,
    `contexto_retirado`, `informativo`, `revision`, `medicion.texto`), entonces cumplen CA1.
    Única excepción: el identificador del método de la medición (`candidato_corte v2`) y las
    claves internas. Las URL y las citas literales de fuentes no cuentan."""
    for folder in ("candidatos", "discrepancias"):
        files = sorted((SITE / "datos" / folder).glob("*json"))
        assert files
        for path in files:
            document = json.loads(path.read_text(encoding="utf-8"))
            bad = {t for t in data_texts(document) if VETADO.search(t)}
            assert bad == set(), path.name


def test_ca3_gpx_y_kit_de_campo_usan_el_glosario() -> None:
    """CA3. Dado un GPX generado en el visor o un kit de campo del CLI, cuando se abre, entonces
    nombre de capa, nombre por defecto y aviso usan el glosario, y el aviso sigue diciendo que no
    es un dictamen ni un deslinde; `gpx.js` y `adapters/kit_campo/formats.py` siguen siendo copia
    literal."""
    gpx = (SITE / "gpx.js").read_text(encoding="utf-8")
    assert f'"{formats.KIT_NOTICE}"' in gpx
    assert "no son un dictamen ni un deslinde" in formats.KIT_NOTICE
    names = [
        kit_campo.DEFAULT_NAME["discrepancias"],
        kit_campo.DEFAULT_NAME["candidatos"],
        kit_campo.LAYER_TITLE["discrepancias"],
        kit_campo.LAYER_TITLE["candidatos"],
    ]
    assert names == [
        "Tramo por comprobar",
        "Tramo por comprobar",
        "Tramos por comprobar",
        "Tramos por comprobar revisados por una persona",
    ]
    for name in names:
        assert f'"{name}"' in gpx
    assert not VETADO.search(formats.KIT_NOTICE + kit_campo.QFIELD_WARNING)


def test_ca4_nombres_de_capa_sin_parentesis_y_aviso_global_visible() -> None:
    """CA4. Dada la leyenda y el panel de capas, cuando se ven, entonces los nombres de capa no
    llevan «(no son un dictamen)», y el aviso global del visor sigue visible sin encender nada y
    dice que lo que está por comprobar no es un dictamen. Cada ficha de tramo conserva su aviso,
    su confianza y su evidencia. El estado de los caminos sigue naciendo apagado."""
    index = (SITE / "index.html").read_text(encoding="utf-8")
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert "(no son un dictamen)" not in index + config
    assert "lo que está por comprobar no es un dictamen" in index
    for layer in ("discrepancias", "candidatos"):
        checkbox = re.search(rf'<input[^>]*id="capa-{layer}"[^>]*>', index)
        assert checkbox and "checked" not in checkbox.group()
        block = config[config.index(f'id: "{layer}",') :][:1500]
        assert "visibleInicial: false" in block
    for path in (SITE / "datos" / "discrepancias").glob("*.geojson"):
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            props = feature["properties"]
            assert props["aviso"] == public_card.WARNING
            assert props["confianza"] and props["evidencia"]


def test_ca5_solo_cambian_textos_y_sus_huellas() -> None:
    """CA5. Dado el sitio republicado, cuando se compara con el de `main`, entonces solo cambian
    valores de texto y sus huellas: mismos tramos, ids, geometrías, confianza, evidencia,
    convergencia, estado jurídico, imágenes y URL, y `huella_indicio@1` es la misma para cada
    tramo."""
    # Solo los tramos que siguen publicados: una decisión posterior puede quitar o añadir.
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    now = current(SITE / "datos")
    for name, tramos in before.items():
        common = tramos.keys() & now.get(name, {}).keys()
        assert common, name
        assert {k: now[name][k] for k in common} == {k: tramos[k] for k in common}, name


def test_ca6_las_marcas_tienen_la_huella_nueva_y_referencia_a_1125() -> None:
    """CA6. Dadas las marcas de validación afectadas (`TextValidation` en Python; `TRAMOS_`,
    `INFORMATIVOS_`, `RECORRIDO_`, `HISTORIA_`, `RELATOS_TEXTOS_VALIDACION` y demás en
    `config.js` si cambia su texto), cuando corren los tests, entonces todas tienen la huella
    nueva, con fecha y referencia a #1125, y las copias visor/dominio coinciden. Ninguna marca
    que hoy es `null` se rellena, y ningún interruptor se enciende."""
    marks = [
        (public_card.VALIDATION, public_card.compute_text_hash),
        (indicio_union_texts.UNION_TEXT_VALIDATION, indicio_union_texts.compute_union_text_hash),
        (
            public_candidate_card.CANDIDATE_VALIDATION,
            public_candidate_card.compute_candidate_text_hash,
        ),
        (
            indicio_images.INDICIO_IMAGES_TEXT_VALIDATION,
            indicio_images.compute_indicio_images_text_hash,
        ),
        (
            indicio_public_review_texts.INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION,
            indicio_public_review_texts.compute_indicio_public_review_text_hash,
        ),
        (
            indicio_informative_texts.INDICIO_INFORMATIVE_TEXT_VALIDATION,
            indicio_informative_texts.compute_indicio_informative_text_hash,
        ),
        (
            indicio_planning_context.PLANNING_CONTEXT_TEXT_VALIDATION,
            indicio_planning_context.compute_planning_context_text_hash,
        ),
        (notice.NOTICE_TEXT_VALIDATION, notice.compute_notice_text_hash),
        (named_place.NAMED_PLACE_TEXT_VALIDATION, named_place.compute_named_place_text_hash),
        (
            withdrawn_context.WITHDRAWN_CONTEXT_TEXT_VALIDATION,
            withdrawn_context.compute_withdrawn_context_text_hash,
        ),
        (
            published_strip_texts.STRIP_INDICIO_TEXT_VALIDATION,
            published_strip_texts.compute_strip_indicio_text_hash,
        ),
        (
            strip_parcel_sources.STRIP_PARCELS_TEXT_VALIDATION,
            strip_parcel_sources.compute_strip_parcels_text_hash,
        ),
    ]
    for mark, compute in marks:
        assert mark is not None
        assert mark.text_hash == compute()
        assert mark.validated_by_founder == date(2026, 12, 30)
        assert "/issues/1125#issuecomment-" in mark.validation_url
    config = (SITE / "config.js").read_text(encoding="utf-8")
    for name in ("INFORMATIVOS_", "RECORRIDO_TEXTOS_", "HISTORIA_TEXTOS_"):
        block = config[config.index(f"export const {name}VALIDACION") :][:300]
        assert '"2026-12-30"' in block and "#1125" in block
    assert indicio_informative_texts.INDICIO_INFORMATIVE_TEXT_VALIDATION is not None
    assert indicio_informative_texts.INDICIO_INFORMATIVE_TEXT_VALIDATION.text_hash in config
    for name in ("AVISOS_TEXTOS_", "AVISOS_USO_TEXTOS_", "MEDICION_TEXTOS_"):
        assert f"export const {name}VALIDACION = null;" in config
    assert "receptor: null," in config


def test_ca7_las_paginas_no_usan_indicio_a_verificar_ni_candidato() -> None:
    """CA7. Dadas las páginas de `site/*/` y `site/llms.txt`, cuando se leen, entonces no
    contienen «indicio», «a verificar» ni «candidato», y se retira el párrafo de
    la ayuda «Cómo leer el mapa» que explica que «indicio» significa «por comprobar»."""
    pages = sorted(SITE.glob("*/*.html"))
    assert len(pages) >= 8
    for path in pages:
        bad = [t for t in html_texts(path) if VETADO_PAGINAS.search(t)]
        assert bad == [], path.name
    assert not VETADO_PAGINAS.search((SITE / "llms.txt").read_text(encoding="utf-8"))
    leer = (SITE / "index.html").read_text(encoding="utf-8")  # ayuda de la leyenda (#1131)
    assert "quieren decir lo mismo" not in leer
