"""Historia #188: contenido del catálogo de citas normativas (Ley 3/1995 y Ley 8/1998).

Un test por criterio sobre el catálogo REAL `curated/normativa/catalogo.json`. Sin red salvo
el cotejo con el BOE de CA3, marcado `integration` y `fuera_de_ci`.
"""

import re
import urllib.request
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.domain.normative_citation import (
    BOE_REUSE_LICENSE,
    NormativeCatalog,
    catalog_fingerprint,
    text_fingerprint,
)
from parcel_intel.domain.public_card import BANNED_WORDS, banned_words_in
from parcel_intel.domain.trail import SourceKind

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
IDS = [
    "decreto-7-2021-art-26",  # #767: BOCM (ADR 0137)
    "decreto-7-2021-art-27",
    "ley-3-1995-art-01",
    "ley-3-1995-art-02",
    "ley-3-1995-art-04",
    "ley-3-1995-art-05",
    "ley-3-1995-art-07",
    "ley-3-1995-art-08",
    "ley-3-1995-art-09",
    "ley-3-1995-art-10",
    "ley-3-1995-art-11",
    "ley-3-1995-art-12",
    "ley-3-1995-art-13",
    "ley-3-1995-art-16",
    "ley-3-1995-art-17",
    "ley-8-1998-art-03",
    "ley-8-1998-art-05",
    "ley-8-1998-art-10",
    "ley-8-1998-art-13",
    "ley-8-1998-art-14",
    "ley-8-1998-art-15",
    "ley-8-1998-art-16",
    "ley-8-1998-art-20",
    "ley-8-1998-art-23",
    "ley-8-1998-art-24",
    "ley-8-1998-art-46",
    "ley-8-1998-art-50",
    "ley-8-1998-art-56",
]
# Fecha de consulta de cada cita: las cuatro de #188 el 2026-11-28; el art. 4 (#290), el
# 2026-11-29; los arts. 1, 16 y 17 (#526), el 2026-12-05; las citas de #528, el 2026-12-06.
_ANTERIORES = frozenset(
    {
        "ley-3-1995-art-01",
        "ley-3-1995-art-02",
        "ley-3-1995-art-04",
        "ley-3-1995-art-07",
        "ley-3-1995-art-08",
        "ley-3-1995-art-16",
        "ley-3-1995-art-17",
        "ley-8-1998-art-03",
    }
)
RETRIEVED = (
    {cid: date(2026, 11, 28) for cid in IDS}
    | {"ley-3-1995-art-04": date(2026, 11, 29)}
    | {
        cid: date(2026, 12, 5)
        for cid in ("ley-3-1995-art-01", "ley-3-1995-art-16", "ley-3-1995-art-17")
    }
    | {cid: date(2026, 12, 6) for cid in IDS if cid not in _ANTERIORES}
    | {cid: date(2026, 12, 12) for cid in IDS if cid.startswith("decreto-7-2021-")}
)
OTHER_KINDS: tuple[SourceKind, ...] = (
    "catastro_vt",
    "ign_red_transporte",
    "planimetria_historica",
    "mtn50_historico",
)


def _catalog() -> NormativeCatalog:
    return CuratedNormativeCatalogFile(REPO / "curated" / "normativa").catalog()


def test_ca1_catalogo_real_carga_version_4_con_huellas_y_orden() -> None:
    """Dado el catálogo real `curated/normativa/catalogo.json` cuando corre el test de CA8
    de #187 entonces carga sin errores, con `version` 2, todas las citas con
    `version_catalogo` 2, `huella_catalogo` y `texto_sha256` correctas y orden por `id`.

    Actualizado por #290 (CA9): la cita del art. 4 sube el catálogo a la versión 3; por #526
    (CA7), las citas de los arts. 1, 16 y 17 lo suben a la versión 4; #528, a la 5, y #767
    (citas del BOCM, ADR 0137), a la 6."""
    catalog = _catalog()
    assert catalog.version == 6
    assert all(c.catalog_version == 6 for c in catalog.citations)
    assert all(c.text_sha256 == text_fingerprint(c.text) for c in catalog.citations)
    assert catalog.fingerprint == catalog_fingerprint(6, catalog.citations)
    ids = [c.citation_id for c in catalog.citations]
    assert ids == sorted(ids)


def test_ca2_cinco_citas_solo_para_via_pecuaria_oficial() -> None:
    """Dado el catálogo cuando se carga entonces contiene exactamente las citas
    `ley-3-1995-art-02`, `ley-3-1995-art-07`, `ley-3-1995-art-08`, `ley-8-1998-art-03`, cada
    una asociada solo a `via_pecuaria_oficial`, y `for_source` devuelve las cuatro para
    `via_pecuaria_oficial` y ninguna para las demás fuentes.

    Actualizado por #290 (CA9): cinco citas, con `ley-3-1995-art-04`."""
    catalog = _catalog()
    assert [c.citation_id for c in catalog.citations] == IDS
    assert all(c.source_kinds == ("via_pecuaria_oficial",) for c in catalog.citations)
    assert [c.citation_id for c in catalog.for_source("via_pecuaria_oficial")] == IDS
    for kind in OTHER_KINDS:
        assert catalog.for_source(kind) == ()


def test_ca3_huellas_y_palabras_clave_de_naturaleza_juridica() -> None:
    """Dado el texto literal de cada cita cuando se compara con el BOE entonces coincide
    carácter a carácter, incluida la errata «inalineables». Sin red, el test comprueba las
    huellas y que los artículos de naturaleza jurídica (art. 2 y art. 3) contienen «bienes de
    dominio público», «imprescriptibles» e «inembargables»."""
    by_id = {c.citation_id: c for c in _catalog().citations}
    for citation in by_id.values():
        assert citation.text_sha256 == text_fingerprint(citation.text)
    for cid in ("ley-3-1995-art-02", "ley-8-1998-art-03"):
        text = by_id[cid].text
        for phrase in ("bienes de dominio público", "imprescriptibles", "inembargables"):
            assert phrase in text
    assert "inalineables" in by_id["ley-3-1995-art-02"].text
    assert "\n" in by_id["ley-3-1995-art-08"].text  # párrafos unidos con \n


# #780: citas cuyo texto vigente es el consolidado (ADR 0060): la procedencia declara
# `act.php` y `ultima_actualizacion`, no el XML original. Art. 5 de la Ley 8/1998: versión
# vigente desde 30-12-2023 (Ley 16/2023, art. 2.1); el original dice «Patronato».
CONSOLIDADA = {"ley-8-1998-art-05": "a5"}
# Art. 50 de la Ley 8/1998: `xml.php` trae «Levantar acta de» y la consolidada (act.php) «actas»
# (corrección de errores posterior). La API consolidada no sirve (bloque `a5-2`, omite el
# apartado 3.a), así que se coteja con `xml.php` aplicando esa corrección conocida.
CORRECCIONES = {"ley-8-1998-art-50": ("Levantar acta de", "Levantar actas de")}
CONSOLIDADA_API = (
    "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/{boe_id}/texto/bloque/{block}"
)


def _boe_consolidated_article(boe_id: str, block: str) -> str:
    """Última `<version>` del bloque consolidado, párrafos `parrafo` unidos con `\\n`."""
    request = urllib.request.Request(  # noqa: S310 - URL fija del BOE
        CONSOLIDADA_API.format(boe_id=boe_id, block=block), headers={"Accept": "application/xml"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        root = ET.fromstring(response.read())
    versions = root.findall(".//bloque/version")
    assert versions, "la API consolidada no devolvió ninguna versión"
    return "\n".join("".join(p.itertext()) for p in versions[-1] if p.get("class") == "parrafo")


def _boe_article(boe_id: str, number: int) -> str:
    url = f"https://www.boe.es/diario_boe/xml.php?id={boe_id}"
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - URL fija del BOE
        root = ET.fromstring(response.read())
    texto = root.find("texto")
    assert texto is not None
    paragraphs = [(p.get("class"), "".join(p.itertext())) for p in texto]
    start = next(
        i
        for i, (cls, value) in enumerate(paragraphs)
        if cls == "articulo" and value.startswith(f"Artículo {number}.")
    )
    body: list[str] = []
    for cls, value in paragraphs[start + 1 :]:
        # El art. 4 de la Ley 3/1995 (#290) va seguido de «TÍTULO I» y «CAPÍTULO I»
        # (`titulo_num`, `capitulo_tit`...), no de otro artículo: el cuerpo son solo párrafos.
        if not (cls or "").startswith("parrafo"):
            break
        body.append(value)
    return "\n".join(body)


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.fuera_de_ci
def test_ca3_texto_coincide_con_el_xml_del_boe() -> None:
    """[integración] Dado el texto literal de cada cita cuando se compara con el texto del
    artículo en el XML del BOE (párrafos unidos con `\\n`, sin el título) entonces coincide
    carácter a carácter, incluida la errata «inalineables»."""
    for citation in _catalog().citations:
        if citation.source != "BOE":  # las del BOCM las coteja #767 (CA6)
            continue
        number = int(citation.citation_id.rsplit("-", 1)[1])
        consolidated = citation.citation_id in CONSOLIDADA
        body = (
            _boe_consolidated_article(citation.identifier, CONSOLIDADA[citation.citation_id])
            if consolidated
            else _boe_article(citation.identifier, number)
        )
        if citation.citation_id in CORRECCIONES:
            body = body.replace(*CORRECCIONES[citation.citation_id])
        source = "API consolidada (última versión)" if consolidated else "XML original (xml.php)"
        if "(apartado" in citation.article:  # cita parcial (#526): sus párrafos, literales
            assert all(line in body.split("\n") for line in citation.text.split("\n")), (
                citation.citation_id,
                source,
            )
        else:
            assert citation.text == body, f"{citation.citation_id}: difiere de {source}"


def test_ca3_cotejo_con_la_version_declarada_historia_780() -> None:
    """#780 CA3/CA5. Dada una cita cuyo texto difiera de su fuente cuando falla la prueba
    entonces el mensaje nombra la cita y la fuente comparada; el art. 5 de la Ley 8/1998 se
    coteja con la consolidada y el catálogo no cambia (huella sin tocar)."""
    assert set(CONSOLIDADA) == {"ley-8-1998-art-05"}
    by_id = {c.citation_id: c for c in _catalog().citations}
    art5 = by_id["ley-8-1998-art-05"]
    assert art5.text_sha256 == text_fingerprint(art5.text)
    assert "órgano competente consultivo en materia de medio ambiente" in art5.text
    assert "Patronato de la Red" not in art5.text
    assert art5.url.endswith("#a5")


def test_ca4_procedencia_de_cada_cita() -> None:
    """Dado cada cita cuando se lee entonces lleva `identificador`, `fecha_norma`,
    `ultima_actualizacion` leída de la página consolidada, `consultado` con la fecha real de
    la lectura, `url` con ancla `#a<n>` y la licencia cerrada de ADR 0060.

    Actualizado por #290 (CA9): la fecha de consulta es la de cada cita; por #767, el
    test cubre las citas del BOE (las del BOCM las comprueba `test_historia_767`)."""
    expected = {
        "ley-3-1995": ("BOE-A-1995-7241", date(1995, 3, 23), date(2009, 12, 23)),
        "ley-8-1998": ("BOE-A-1998-20648", date(1998, 6, 15), date(2026, 6, 15)),
    }
    for citation in _catalog().citations:
        if citation.source != "BOE":
            continue
        boe_id, norm_date, updated = expected[citation.citation_id.rsplit("-art-", 1)[0]]
        number = int(citation.citation_id.rsplit("-", 1)[1])
        assert citation.identifier == boe_id
        assert citation.norm_date == norm_date
        assert citation.last_updated == updated
        assert citation.retrieved_at == RETRIEVED[citation.citation_id]
        assert citation.url == f"https://www.boe.es/buscar/act.php?id={boe_id}#a{number}"
        assert citation.license == BOE_REUSE_LICENSE


def test_ca4_registry_anota_la_consolidada_del_art_5_historia_780() -> None:
    """#780 CA4. Dado `REGISTRY.md` (sección BOE) cuando se lee entonces anota que
    `ley-8-1998-art-05` es la versión consolidada de Ley 16/2023, vigente desde 30-12-2023, y
    por qué difiere del XML original."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### Contenido del catálogo — historia #188")
    section = text[start : text.index("\n## ", start)]
    for needle in ("ley-8-1998-art-05", "Ley 16/2023", "30-12-2023", "Patronato", "#780"):
        assert needle in section, needle


def test_ca5_registry_recoge_lecturas_y_decisiones() -> None:
    """Dado `REGISTRY.md` cuando se lee entonces la sección BOE recoge las dos leyes leídas,
    el BOCM de la Ley 8/1998 (nº 147 de 23-06-1998), la decisión de no citar Ley 33/2003 ni
    Ley 7/1985 con su motivo (y la lectura del art. 79 de la Ley 7/1985), y los canales leídos
    y no legibles."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### Contenido del catálogo — historia #188")
    section = text[start : text.index("\n## ", start)]
    for needle in (
        "BOE-A-1995-7241",
        "BOE-A-1998-20648",
        "núm. 147",
        "23-06-1998",
        "Ley 33/2003",
        "Ley 7/1985",
        "artículo 79",
        "no se cita",
        "no acreditan",
        "no legibles",
        "fecha_actualizacion",
    ):
        assert needle in section, needle


def test_ca6_palabras_vetadas_solo_en_el_texto_literal() -> None:
    """Dado el catálogo cuando se buscan palabras de `BANNED_WORDS` entonces solo aparecen,
    si aparecen, dentro de `texto`; `norma`, `articulo` y `nota` no las contienen, y ninguna
    cita lleva referencia catastral, finca, tramo ni municipio."""
    assert BANNED_WORDS
    catalog = _catalog()
    for citation in catalog.citations:
        for field in (citation.norm_title, citation.article, citation.note or ""):
            assert banned_words_in(field) == ()
    raw = (REPO / "curated" / "normativa" / "catalogo.json").read_text(encoding="utf-8")
    assert not re.search(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\b", raw)
    for key in ('"finca"', '"tramo"', '"municipio"', '"referencia_catastral"'):
        assert key not in raw
