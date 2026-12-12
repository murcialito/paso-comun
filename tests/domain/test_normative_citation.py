"""Tests unitarios de `domain/normative_citation.py` (historias #187 y #767). Datos
sintéticos."""

from datetime import date
from typing import Any, get_args

import pytest

from parcel_intel.domain.legal_status import BOCM_LICENSE
from parcel_intel.domain.normative_citation import (
    BOCM_DATE_LABEL,
    BOCM_GENERAL_PROVISION_RANKS,
    BOCM_GENERAL_PROVISION_SECTION,
    BOCM_INFORMATIVE_NOTICE,
    BOCM_NORMATIVE_LICENSE,
    BOE_DATE_LABEL,
    BOE_INFORMATIVE_NOTICE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE_NOTICE,
    MAX_TEXT_LENGTH,
    InvalidNormativeCitationError,
    NormativeCatalog,
    NormativeCitation,
    bocm_xml_url,
    build_catalog,
    catalog_fingerprint,
    citation_attribution,
    citation_payload,
    is_citation_id,
    text_fingerprint,
)
from parcel_intel.domain.trail import SourceKind
from tests.fixtures.normativa import generar


def _citation(**overrides: Any) -> NormativeCitation:
    text = overrides.pop("text", "Texto sintético de prueba.")
    fields: dict[str, Any] = {
        "citation_id": "sintetica-art-01",
        "norm_title": "Ley sintética 9/2090",
        "identifier": "BOE-A-9999-1",
        "article": "Artículo 1",
        "norm_date": date(2090, 3, 23),
        "last_updated": date(2090, 3, 23),
        "text": text,
        "url": "https://www.boe.es/buscar/act.php?id=BOE-A-9999-1",
        "retrieved_at": date(2090, 3, 23),
        "license": BOE_REUSE_LICENSE,
        "catalog_version": 1,
        "text_sha256": text_fingerprint(text),
        "source_kinds": ("via_pecuaria_oficial",),
    }
    fields.update(overrides)
    return NormativeCitation(**fields)


def test_fechas_iguales_y_url_sin_ancla_valen() -> None:
    citation = _citation()
    assert citation.note is None


@pytest.mark.parametrize("anchor", ["a2", "da1", "dt", "a10bis"])
def test_anclas_validas(anchor: str) -> None:
    _citation(url=f"https://www.boe.es/buscar/act.php?id=BOE-A-9999-1#{anchor}")


@pytest.mark.parametrize("anchor", ["", "A2", "a-2", "a2/x"])
def test_anclas_no_validas(anchor: str) -> None:
    with pytest.raises(InvalidNormativeCitationError, match="url"):
        _citation(url=f"https://www.boe.es/buscar/act.php?id=BOE-A-9999-1#{anchor}")


def test_ultima_actualizacion_anterior_a_la_norma() -> None:
    with pytest.raises(InvalidNormativeCitationError, match="ultima_actualizacion: anterior"):
        _citation(last_updated=date(2090, 3, 22))


@pytest.mark.parametrize("version", [0, -1, True])
def test_version_de_cita_no_valida(version: object) -> None:
    with pytest.raises(InvalidNormativeCitationError, match="version_catalogo"):
        _citation(catalog_version=version)


@pytest.mark.parametrize(
    "kinds",
    [
        (),
        ("vereda",),
        ("via_pecuaria_oficial", "via_pecuaria_oficial"),
        ("via_pecuaria_oficial", "catastro_vt"),
    ],
)
def test_tipos_de_fuente_no_validos(kinds: tuple[str, ...]) -> None:
    with pytest.raises(InvalidNormativeCitationError, match="tipos_fuente"):
        _citation(source_kinds=kinds)


@pytest.mark.parametrize("citation_id", ["", "Art-1", "art--1", "-art", "art_1", "a" * 81])
def test_id_no_valido_no_se_repite(citation_id: str) -> None:
    assert not is_citation_id(citation_id)
    with pytest.raises(InvalidNormativeCitationError) as info:
        _citation(citation_id=citation_id)
    assert str(info.value).startswith("cita: id: ")


def test_texto_demasiado_largo() -> None:
    text = "x" * (MAX_TEXT_LENGTH + 1)
    with pytest.raises(InvalidNormativeCitationError, match="texto: pasa de"):
        _citation(text=text, text_sha256=text_fingerprint(text))


def test_huella_en_mayusculas_se_rechaza() -> None:
    text = "Texto sintético de prueba."
    with pytest.raises(InvalidNormativeCitationError, match="64 hexadecimales"):
        _citation(text_sha256=text_fingerprint(text).upper())


def test_nota_vacia_se_rechaza() -> None:
    with pytest.raises(InvalidNormativeCitationError, match="nota"):
        _citation(note="  ")


def test_huella_del_texto_es_sha256_utf8_sin_normalizar() -> None:
    assert text_fingerprint("ñ") == generar.sha256_text("ñ")
    assert text_fingerprint("ñ") != text_fingerprint("ñ")


def test_payload_y_huella_coinciden_con_el_oraculo_independiente() -> None:
    cites = generar.citations()
    citations = [
        _citation(
            citation_id=c["id"],
            norm_title=c["norma"],
            article=c["articulo"],
            norm_date=date.fromisoformat(c["fecha_norma"]),
            last_updated=date.fromisoformat(c["ultima_actualizacion"]),
            text=c["texto"],
            url=c["url"],
            retrieved_at=date.fromisoformat(c["consultado"]),
            source_kinds=tuple(c["tipos_fuente"]),
            note=c.get("nota"),
        )
        for c in cites
    ]
    assert catalog_fingerprint(1, citations) == generar.catalog_fingerprint(1, cites)
    assert catalog_fingerprint(1, citations[::-1]) == catalog_fingerprint(1, citations)
    payload = citation_payload(citations[1])
    assert payload["nota"] is None
    assert set(payload) == set(cites[0]) | {"nota", "rango", "apartado"}


def test_catalogo_vacio_y_por_fuente() -> None:
    catalog = build_catalog(1, [])
    assert catalog.citations == ()
    # una por fuente (minutas desde #221, Loup y Aguirre desde #536)
    assert len(catalog.by_source()) == len(get_args(SourceKind))
    assert catalog.fingerprint == generar.catalog_fingerprint(1, [])


def test_catalogo_rechaza_repetidos_version_orden_y_huella() -> None:
    a = _citation(citation_id="a")
    b = _citation(citation_id="b")
    with pytest.raises(InvalidNormativeCitationError, match="a: id: repetido"):
        build_catalog(1, [a, a])
    with pytest.raises(InvalidNormativeCitationError, match="version_catalogo"):
        build_catalog(2, [a])
    with pytest.raises(InvalidNormativeCitationError, match="ordenadas"):
        NormativeCatalog(1, (b, a), catalog_fingerprint(1, [a, b]))
    with pytest.raises(InvalidNormativeCitationError, match="huella calculada"):
        NormativeCatalog(1, (a, b), "0" * 64)
    with pytest.raises(InvalidNormativeCitationError, match="version"):
        NormativeCatalog(0, (), catalog_fingerprint(0, []))


def test_for_source_con_cita_de_dos_tipos() -> None:
    a = _citation(citation_id="a", source_kinds=("catastro_vt", "via_pecuaria_oficial"))
    b = _citation(citation_id="b", source_kinds=("catastro_vt",))
    catalog = build_catalog(1, [b, a])
    assert [c.citation_id for c in catalog.for_source("catastro_vt")] == ["a", "b"]
    assert [c.citation_id for c in catalog.for_source("via_pecuaria_oficial")] == ["a"]
    assert catalog.for_source("mtn50_historico") == ()


# --- BOCM (historia #767, ADR 0137) ------------------------------------------------------
_BOCM_ID = "BOCM-20900324-1"
_BOCM_URL = f"https://www.bocm.es/boletin/CM_Orden_BOCM/2090/03/24/{_BOCM_ID}.xml"


def _bocm(**overrides: Any) -> NormativeCitation:
    fields: dict[str, Any] = {
        "citation_id": "sintetico-bocm-art-01",
        "identifier": _BOCM_ID,
        "norm_date": date(2090, 3, 20),
        "last_updated": date(2090, 3, 24),
        "url": _BOCM_URL,
        "retrieved_at": date(2099, 1, 1),
        "license": BOCM_NORMATIVE_LICENSE,
        "source": "BOCM",
        "rank": "DECRETO",
        "section": BOCM_GENERAL_PROVISION_SECTION,
    }
    fields.update(overrides)
    return _citation(**fields)


def test_cita_del_bocm_valida() -> None:
    citation = _bocm()
    assert citation.source == "BOCM"
    assert citation.rank == "DECRETO"


@pytest.mark.parametrize("rank", BOCM_GENERAL_PROVISION_RANKS)
def test_rangos_admitidos_del_bocm(rank: str) -> None:
    _bocm(rank=rank)


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"source": "DOGC"}, "fuente"),
        ({"identifier": "BOE-A-9999-1"}, "identificador"),
        ({"identifier": "BOCM-20900230-1", "url": _BOCM_URL}, "identificador"),
        ({"url": _BOCM_URL.replace(".xml", ".PDF")}, "url"),
        ({"url": _BOCM_URL + "#a1"}, "url"),
        ({"url": "https://www.bocm.es/bocm-20900324-1"}, "url"),
        ({"url": _BOCM_URL.replace("/24/", "/25/")}, "url"),
        ({"license": BOE_REUSE_LICENSE}, "licencia"),
        ({"license": BOCM_LICENSE}, "licencia"),
        ({"rank": None}, "rango"),
        ({"rank": "RESOLUCIÓN"}, "rango"),
        ({"rank": "ANUNCIO"}, "rango"),
        ({"rank": "decreto"}, "rango"),
        ({"section": None}, "apartado"),
        ({"section": "C) Otras Disposiciones"}, "apartado"),
        ({"section": "a) disposiciones generales"}, "apartado"),
        ({"last_updated": date(2090, 3, 23)}, "ultima_actualizacion"),
    ],
)
def test_cita_del_bocm_no_valida(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(InvalidNormativeCitationError) as info:
        _bocm(**overrides)
    assert str(info.value).startswith(f"sintetico-bocm-art-01: {field}: ")
    for value in overrides.values():
        if isinstance(value, str) and value not in {BOCM_GENERAL_PROVISION_SECTION}:
            assert value not in str(info.value)


@pytest.mark.parametrize(("field", "value"), [("rank", "DECRETO"), ("section", "x")])
def test_cita_del_boe_con_rango_o_apartado_se_rechaza(field: str, value: str) -> None:
    with pytest.raises(InvalidNormativeCitationError) as info:
        _citation(**{field: value})
    assert ("rango" if field == "rank" else "apartado") in str(info.value)
    assert value not in str(info.value).split(": ", 2)[2]


def test_url_del_xml_del_bocm() -> None:
    assert bocm_xml_url(_BOCM_ID) == _BOCM_URL
    with pytest.raises(InvalidNormativeCitationError, match="identificador"):
        bocm_xml_url("BOCM-2090-1")


def test_licencia_del_bocm_distinta_de_la_del_estado_juridico() -> None:
    assert BOCM_NORMATIVE_LICENSE != BOCM_LICENSE
    assert "art. 13" in BOCM_NORMATIVE_LICENSE


def test_atribucion_por_fuente() -> None:
    boe = citation_attribution(_citation())
    assert (boe.source_notice, boe.date_label) == (BOE_SOURCE_NOTICE, BOE_DATE_LABEL)
    assert boe.informative_notice == BOE_INFORMATIVE_NOTICE
    bocm = citation_attribution(_bocm())
    assert bocm.source_notice == "Fuente: BOCM"
    assert bocm.date_label == BOCM_DATE_LABEL
    assert bocm.url == _BOCM_URL
    assert bocm.retrieved_at == date(2099, 1, 1)
    assert bocm.last_updated == date(2090, 3, 24)
    assert bocm.informative_notice == BOCM_INFORMATIVE_NOTICE


def test_payload_del_bocm_y_oraculo() -> None:
    raw = generar.bocm_citation()
    citation = _bocm(text=raw["texto"], norm_title=raw["norma"], article=raw["articulo"])
    payload = citation_payload(citation)
    assert (payload["fuente"], payload["rango"], payload["apartado"]) == (
        "BOCM",
        "DECRETO",
        BOCM_GENERAL_PROVISION_SECTION,
    )
    assert payload == raw | {"nota": None, "version_catalogo": 1}
    assert catalog_fingerprint(1, [citation]) == generar.catalog_fingerprint(1, [raw])
    boe = citation_payload(_citation())
    assert (boe["fuente"], boe["rango"], boe["apartado"]) == ("BOE", None, None)
