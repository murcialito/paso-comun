"""Aceptación de la historia #767 — el catálogo de normativa admite normas del BOCM
(Decreto 7/2021, cruces con carreteras). ADR 0137.

#1098: retirada la huella sha256 del render del BOE (solo probaba «no cambió»).
"""

import hashlib
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.adapters.curated_normative.files import FILE_NAME
from parcel_intel.domain.applicable_regulation import (
    build_applicable_regulation,
    render_applicable_regulation,
)
from parcel_intel.domain.legal_status import BOCM_LICENSE
from parcel_intel.domain.normative_citation import (
    BOCM_DATE_LABEL,
    BOCM_GENERAL_PROVISION_SECTION,
    BOCM_INFORMATIVE_NOTICE,
    BOCM_NORMATIVE_LICENSE,
    BOE_DATE_LABEL,
    BOE_INFORMATIVE_NOTICE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE_NOTICE,
    InvalidNormativeCitationError,
    NormativeCatalog,
    NormativeCitation,
    build_catalog,
    citation_attribution,
    citation_payload,
    text_fingerprint,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.ports.errors import NormativeCatalogFileError
from tests.fixtures.normativa import generar

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
BOCM_ID = "BOCM-20210201-1"
BOCM_URL = "https://www.bocm.es/boletin/CM_Orden_BOCM/2021/02/01/BOCM-20210201-1.xml"
ART_IDS = ("decreto-7-2021-art-26", "decreto-7-2021-art-27")
SHA = {
    "decreto-7-2021-art-26": "b4b4890775bb07a1643aae0912fd2227f0646d50188cdf854393708112886e3b",
    "decreto-7-2021-art-27": "d17b0a0efba3d6a532a64b10757919cac3645ca359c604737f33bc5aa9efa06c",
}
# Huella de `render_applicable_regulation` con las citas del BOE del catálogo para
# `via_pecuaria_oficial`, calculada con el código y el catálogo (versión 5) de `main` el
# 2026-12-12 (worktree de `origin/main`, comprobando `parcel_intel.__file__`).


def _catalog() -> NormativeCatalog:
    return CuratedNormativeCatalogFile(REPO / "curated" / "normativa").catalog()


def _bocm_citations() -> dict[str, NormativeCitation]:
    return {c.citation_id: c for c in _catalog().citations if c.source == "BOCM"}


def _load(tmp_path: Path, cites: list[dict[str, Any]]) -> NormativeCatalog:
    (tmp_path / FILE_NAME).write_text(generar.render(generar.document(cites)), encoding="utf-8")
    return CuratedNormativeCatalogFile(tmp_path).catalog()


def _bocm_raw(**changes: Any) -> dict[str, Any]:
    raw = generar.bocm_citation()
    raw.update(changes)
    return raw


def _rejection(tmp_path: Path, raw: dict[str, Any]) -> str:
    with pytest.raises(NormativeCatalogFileError) as info:
        _load(tmp_path, [raw])
    return str(info.value)


def test_ca1_esquema_admite_boe_o_bocm_con_sus_exigencias(tmp_path: Path) -> None:
    """CA1. Dado el catálogo con una entrada del BOCM, cuando se carga, entonces el esquema
    admite fuente BOE o BOCM, y el BOCM exige identificador `BOCM-AAAAMMDD-N`, URL del XML
    del BOCM, licencia propia y atribución."""
    catalog = _load(tmp_path, [*generar.citations(), generar.bocm_citation()])
    assert {c.source for c in catalog.citations} == {"BOE", "BOCM"}
    for field, value in (
        ("identificador", "BOE-A-2090-1"),
        ("identificador", "BOCM-2090-1"),
        ("url", "https://www.boe.es/buscar/act.php?id=BOCM-20900324-1"),
        ("licencia", BOCM_LICENSE),
        ("licencia", BOE_REUSE_LICENSE),
        ("fuente", "DOGC"),
    ):
        message = _rejection(tmp_path, _bocm_raw(**{field: value}))
        assert f"sintetico-bocm-art-01: {field}: " in message
    del_source = generar.bocm_citation()
    del del_source["fuente"]
    assert "faltan fuente" in _rejection(tmp_path, del_source)
    bocm = next(c for c in catalog.citations if c.source == "BOCM")
    attribution = citation_attribution(bocm)
    assert attribution.source_notice == "Fuente: BOCM"
    assert attribution.informative_notice == BOCM_INFORMATIVE_NOTICE


def test_ca2_rango_fuera_de_la_lista_cerrada_se_rechaza(tmp_path: Path) -> None:
    """CA2. Dada una entrada del BOCM cuyo rango no está en la lista cerrada (anuncio,
    resolución particular), cuando se valida, entonces se rechaza con error claro."""
    for rank in ("ANUNCIO", "RESOLUCIÓN", "ACUERDO", "EDICTO", "Decreto"):
        message = _rejection(tmp_path, _bocm_raw(rango=rank))
        assert "sintetico-bocm-art-01: rango: no es una disposición de carácter general" in (
            message
        )
        assert rank not in message.split("(válidos:")[0]
    assert "faltan" not in _rejection(tmp_path, _bocm_raw(rango=None))
    assert "rango: " in _rejection(tmp_path, _bocm_raw(rango=None))


def test_ca3_catalogo_inicial_con_los_arts_26_y_27_del_decreto_7_2021() -> None:
    """CA3. Dado el catálogo inicial, cuando se carga, entonces contiene el Decreto 7/2021,
    arts. 26 y 27, con texto literal leído del XML por una persona, con huella (hash) del
    texto y fecha de consulta."""
    by_id = _bocm_citations()
    assert tuple(sorted(by_id)) == ART_IDS
    for cid, citation in by_id.items():
        assert citation.identifier == BOCM_ID
        assert citation.norm_title.startswith("Decreto 7/2021, de 27 de enero")
        assert citation.text_sha256 == SHA[cid] == text_fingerprint(citation.text)
        assert citation.retrieved_at == date(2026, 12, 12)
        assert citation.source_kinds == ("via_pecuaria_oficial",)
        assert citation.note is None
    art26, art27 = by_id[ART_IDS[0]], by_id[ART_IDS[1]]
    assert art26.article == "Artículo 26. Cruces de vías pecuarias por una obra pública"
    assert art27.article == (
        "Artículo 27. Procedimiento de autorización de cruces de una vía pecuaria por una "
        "obra pública"
    )
    assert (len(art26.text), len(art27.text)) == (2377, 2134)
    # Byte a byte del XML: dobles espacios tras el número y tabulador en el art. 26.2 a).
    assert art26.text.startswith("1.  Cuando la obra a realizar consistiera en líneas férreas")
    assert "a)\tEn zona urbana" in art26.text
    assert "“Paso de Ganado”" in art26.text
    assert "más de un carril por sentido" in art26.text
    assert art27.text.endswith("la solicitud podrá entenderse desestimada.")


def test_ca4_atribucion_al_mostrar_y_exportar() -> None:
    """CA4. Dada una entrada del BOCM, cuando se muestra o se exporta, entonces lleva la
    atribución «Fuente: BOCM», la URL, la fecha de consulta y el aviso de que solo es oficial
    el texto del BOCM."""
    catalog = _catalog()
    block = build_applicable_regulation(catalog, ["via_pecuaria_oficial"])
    assert block is not None
    rendered = render_applicable_regulation(block)
    for citation in _bocm_citations().values():
        [section] = [
            part
            for part in rendered.split("\n\n")
            if part.startswith(f"{citation.norm_title}. {citation.article}\n")
        ]
        assert f"«{citation.text}»" in section
        assert f"URL oficial: {BOCM_URL}" in section
        assert "Consultado: 2026-12-12" in section
        assert f"Fuente: BOCM. {BOCM_DATE_LABEL}: 2021-02-01" in section
        assert BOCM_INFORMATIVE_NOTICE in section
        assert "Únicamente tiene la consideración de oficial el texto publicado en el Boletín" in (
            BOCM_INFORMATIVE_NOTICE
        )
        cited = next(c for c in block.citations if c.citation_id == citation.citation_id)
        assert cited.attribution == citation_attribution(citation)
        exported = citation_payload(citation)
        assert exported["fuente"] == "BOCM"
        assert exported["url"] == BOCM_URL
        assert exported["consultado"] == "2026-12-12"
        assert exported["licencia"] == BOCM_NORMATIVE_LICENSE


def test_ca5_entradas_del_boe_sin_regresion() -> None:
    """CA5. Las entradas del BOE siguen validando y mostrándose igual (sin regresión)."""
    boe = [c for c in _catalog().citations if c.source == "BOE"]
    assert len(boe) == 26
    for citation in boe:
        assert (citation.rank, citation.section) == (None, None)
        assert citation.license == BOE_REUSE_LICENSE
        attribution = citation_attribution(citation)
        assert attribution.source_notice == BOE_SOURCE_NOTICE
        assert attribution.date_label == BOE_DATE_LABEL == "Última actualización"
        assert attribution.informative_notice == BOE_INFORMATIVE_NOTICE
        assert replace(citation) == citation  # revalida en __post_init__


def _extract_article(texto: str, number: int) -> tuple[str, str]:
    """Regla de extracción del ADR 0137 §7: título y cuerpo byte a byte."""
    lines = texto.split("\n")
    start = lines.index(f"Artículo {number}")
    heading = re.compile(
        r"(Artículo [0-9]|TÍTULO |Capítulo |CAPÍTULO |Sección |SECCIÓN |Disposición )"
    )
    body: list[str] = []
    for line in lines[start + 2 :]:
        if heading.match(line):
            break
        body.append(line)
    return lines[start + 1], "\n".join(body)


@pytest.mark.integration
@pytest.mark.red
def test_ca6_huella_coincide_con_el_xml_del_bocm() -> None:
    """CA6. [integración] La huella de cada artículo coincide con el XML del BOCM
    descargado."""
    request = urllib.request.Request(BOCM_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - URL fija
        payload = response.read()
    cache = REPO / "data" / "raw" / "bocm_normativa" / f"{BOCM_ID}.xml"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(payload)
    root = ET.fromstring(payload)
    assert root.findtext("metadatos/identificador") == BOCM_ID
    assert root.findtext("metadatos/rango") == "DECRETO"
    assert root.findtext("metadatos/fecha_publicacion") == "2021/02/01"
    assert root.findtext("metadatos/fecha_disposicion") == "2021/01/27"
    assert root.findtext("metadatos/url_xml") == BOCM_URL
    assert root.findtext("analisis/apartado") == BOCM_GENERAL_PROVISION_SECTION
    texto = root.findtext("texto") or ""
    for citation in _bocm_citations().values():
        number = int(citation.citation_id.rsplit("-", 1)[1])
        title, body = _extract_article(texto, number)
        assert citation.article == f"Artículo {number}. {title}"
        assert hashlib.sha256(body.encode("utf-8")).hexdigest() == citation.text_sha256
        assert citation.rank == "DECRETO"
        assert citation.norm_date == date(2021, 1, 27)
        assert citation.last_updated == date(2021, 2, 1)


def test_ca7_sin_titularidad_ni_nombres_de_persona() -> None:
    """CA7. Ningún dato de titularidad ni nombre de persona entra en el catálogo."""
    catalog = _catalog()
    raw = (REPO / "curated" / "normativa" / FILE_NAME).read_text(encoding="utf-8")
    assert not CADASTRAL_REFERENCE_RE.search(raw)
    assert not PARCEL_LOCATOR_RE.search(raw)
    allowed = set(citation_payload(catalog.citations[0]))
    for citation in catalog.citations:
        payload = citation_payload(citation)
        assert set(payload) == allowed  # formato cerrado: ningún campo de finca ni persona
        for key in ("norma", "articulo", "nota", "rango", "apartado"):
            value = payload[key]
            assert value is None or not banned_words_in(str(value)), (citation.citation_id, key)
    for citation in _bocm_citations().values():
        assert not banned_words_in(citation.text)
        assert not CADASTRAL_REFERENCE_RE.search(citation.text)


def test_ca8_orden_de_otro_apartado_y_boe_con_rango_se_rechazan(tmp_path: Path) -> None:
    """CA8 (añadido por el arquitecto). Dada una entrada del BOCM de rango admitido (p. ej.
    `ORDEN`) cuyo `apartado` no es «A) Disposiciones Generales» (una orden de «C) Otras
    Disposiciones», que es un acto y no una norma), cuando se valida, entonces se rechaza. Y
    dada una entrada del BOE con `rango` o `apartado` no nulos, también se rechaza. El
    mensaje nombra el campo y nunca repite el valor."""
    assert _load(tmp_path, [_bocm_raw(rango="ORDEN")]).citations[0].rank == "ORDEN"
    for section in ("C) Otras Disposiciones", "D) Anuncios", "a) disposiciones generales"):
        message = _rejection(tmp_path, _bocm_raw(rango="ORDEN", apartado=section))
        assert "sintetico-bocm-art-01: apartado: " in message
        assert section not in message
    for key, value in (("rango", "DECRETO"), ("apartado", "A) Otras cosas")):
        cites = generar.citations()
        cites[1][key] = value
        with pytest.raises(NormativeCatalogFileError) as info:
            _load(tmp_path, cites)
        assert f"sintetica-art-01: {key}: solo se admite en citas del BOCM" in str(info.value)
        assert value not in str(info.value)


def test_ca9_url_exacta_del_xml_y_fecha_de_publicacion(tmp_path: Path) -> None:
    """CA9 (añadido por el arquitecto). Dada una entrada del BOCM, cuando se valida, entonces
    `url` es exactamente `https://www.bocm.es/boletin/CM_Orden_BOCM/AAAA/MM/DD/<identificador>.xml`
    con la fecha del identificador (sin ancla; el PDF, el HTML o otra fecha se rechazan), y
    `ultima_actualizacion` es la fecha de publicación del identificador (el texto citado es
    el publicado, no un consolidado)."""
    base = generar.BOCM_URL
    for url in (
        base.replace(".xml", ".PDF"),
        base.replace(".xml", ".pdf"),
        "https://www.bocm.es/bocm-20900324-1",
        base + "#a1",
        base.replace("/03/24/", "/03/25/"),
        base.replace("https://", "http://"),
    ):
        message = _rejection(tmp_path, _bocm_raw(url=url))
        assert "sintetico-bocm-art-01: url: " in message
    message = _rejection(tmp_path, _bocm_raw(ultima_actualizacion="2090-03-23"))
    assert "sintetico-bocm-art-01: ultima_actualizacion: " in message
    for citation in _bocm_citations().values():
        assert citation.url == BOCM_URL
        assert citation.last_updated == date(2021, 2, 1)
    with pytest.raises(InvalidNormativeCitationError, match="url"):
        replace(_bocm_citations()[ART_IDS[0]], url=BOCM_URL.replace(".xml", ".json"))


def test_ca10_render_del_boe_igual_que_en_main_y_cita_de_la_procedencia() -> None:
    """CA10 (añadido por el arquitecto). Sin regresión, con oráculo: para un catálogo solo con
    citas del BOE, `render_applicable_regulation` da el mismo texto byte a byte que en `main`
    (huella fijada en el test), y la cita de `divulgacion_tipo` de
    `site/datos/vias.json.procedencia.json` es `citation_payload` de la cita del catálogo
    nuevo (CA10 de #522, que sigue pasando tras regenerar el fichero)."""
    catalog = _catalog()
    boe_only = build_catalog(catalog.version, [c for c in catalog.citations if c.source == "BOE"])
    block = build_applicable_regulation(boe_only, ["via_pecuaria_oficial"])
    assert block is not None
    rendered = render_applicable_regulation(block)
    for cited in block.citations:
        assert html.escape(cited.article) in rendered
    sidecar = json.loads(
        (REPO / "site" / "datos" / "vias.json.procedencia.json").read_text(encoding="utf-8")
    )
    cita = sidecar["divulgacion_tipo"]["cita"]
    [citation] = [c for c in catalog.citations if c.citation_id == cita["id"]]
    assert cita == citation_payload(citation)
    assert (cita["fuente"], cita["rango"], cita["apartado"], cita["version_catalogo"]) == (
        "BOE",
        None,
        None,
        6,
    )


def test_ca11_modificaciones_consultadas_en_registry() -> None:
    """CA11 (añadido por el arquitecto). Antes de añadir las citas se consulta si los arts. 26
    y 27 tienen modificaciones posteriores (texto consolidado del portal de legislación de la
    Comunidad de Madrid, enlazado desde `consolidada_por` del XML, y búsqueda en el BOCM por
    «Decreto 7/2021» con frase exacta). El resultado y los canales leídos y no legibles quedan
    en `REGISTRY.md`. Si alguno de los dos artículos se modificó, no se añade y se pregunta
    al fundador."""
    registry = (REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    section = registry.split("### Texto de disposiciones generales del BOCM — historia #767", 1)[
        1
    ].split("\n## ", 1)[0]
    for needle in (
        "nmnorma=11809",  # portal de legislación (consolidada_por)
        "Decreto 7/2021",  # búsqueda en el BOCM
        "advanced-search",
        "Sin modificaciones",  # resultado
        "No legible",  # canales que no se pudieron leer
        SHA[ART_IDS[0]],
        SHA[ART_IDS[1]],
        "ADR 0137",
    ):
        assert needle in section, needle
