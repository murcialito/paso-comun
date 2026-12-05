"""Divulgación del tipo de vía pecuaria (historia #522). La cita del art. 4 es la del catálogo
normativo real; las variantes rotas son sintéticas y lo dicen en su nombre."""

import subprocess
import sys

import pytest

from parcel_intel.domain import published_type_text as ptt
from parcel_intel.domain.inventory_official_width import LAW_PHRASES
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE
from parcel_intel.domain.published_type_text import (
    NO_TYPE_TEXT,
    TYPE_CLASS_BY_DS_TIPO,
    TYPE_TEXT_CLASSES,
    PublishedTypeSource,
    PublishedTypeText,
    PublishedTypeTextError,
    check_published_type_texts,
    check_type_text_citation,
    compute_published_type_text_hash,
    published_type_text,
    render_type_text,
)
from tests.fixtures.inventario.sintetico import (
    normativa_con_texto_art4,
    normativa_real,
    normativa_sin_art4,
)


@pytest.fixture(scope="module")
def source() -> PublishedTypeSource:
    return check_type_text_citation(normativa_real())


def test_la_tabla_cubre_exactamente_los_ds_tipo_de_adr_0029() -> None:
    assert set(TYPE_CLASS_BY_DS_TIPO) == set(LIVESTOCK_TRAIL_TYPE_ROLE)
    assert set(TYPE_CLASS_BY_DS_TIPO.values()) == set(TYPE_TEXT_CLASSES) - {"sin_dato"}
    assert set(ptt.LAW_FIGURE_CLASSES.values()) == set(LAW_PHRASES)


def test_marca_de_los_textos() -> None:
    validation = ptt.PUBLISHED_TYPE_TEXT_VALIDATION
    assert validation is not None
    assert validation.text_hash == compute_published_type_text_hash()
    assert validation.validation_url.startswith(
        "https://github.com/murcialito/paso-comun/issues/522"
    )
    check_published_type_texts()
    with pytest.raises(PublishedTypeTextError, match="sin marca"):
        check_published_type_texts(None)
    assert {
        n
        for n in dir(ptt)
        if n.startswith("TYPE_TEXT_") and n not in {"TYPE_TEXT_CLASSES", "TYPE_TEXT_CITATION_ID"}
    } == set(ptt.PUBLISHED_TYPE_TEXTS)


@pytest.mark.parametrize(
    ("ds_tipo", "text_class"),
    sorted(TYPE_CLASS_BY_DS_TIPO.items()),
)
def test_cada_tipo_su_texto_y_la_fuente(
    source: PublishedTypeSource, ds_tipo: str, text_class: str
) -> None:
    result = published_type_text(ds_tipo, source)
    assert result.trail_type == ds_tipo
    assert result.text_class == text_class
    assert result.text == render_type_text(result.text_class)
    assert result.source == source


@pytest.mark.parametrize("value", [None, "", "  ", "Tipo-Inventado", "vereda", "Cañada Real"])
def test_tipo_ausente_o_desconocido_sin_dato(
    source: PublishedTypeSource, value: str | None
) -> None:
    assert published_type_text(value, source) == NO_TYPE_TEXT
    assert NO_TYPE_TEXT.text == "Tipo de vía: sin dato."


def test_normaliza_nfc_y_espacios(source: PublishedTypeSource) -> None:
    decomposed = "Cañada "  # «Cañada» en NFD con un espacio al final (sintético)
    assert published_type_text(decomposed, source).text_class == "canada"
    assert published_type_text(decomposed, source).trail_type == "Cañada"


def test_la_entidad_rechaza_lo_incoherente(source: PublishedTypeSource) -> None:
    with pytest.raises(PublishedTypeTextError, match="distinto del aprobado"):
        PublishedTypeText("Vereda", "vereda", "Otro texto.", source)
    with pytest.raises(PublishedTypeTextError, match="tipo distinto"):
        PublishedTypeText("Cordel", "vereda", ptt.TYPE_TEXT_VEREDA, source)
    with pytest.raises(PublishedTypeTextError, match="sin_dato"):
        PublishedTypeText("Vereda", "sin_dato", ptt.TYPE_TEXT_NO_DATA, None)
    with pytest.raises(PublishedTypeTextError, match="sin_dato"):
        PublishedTypeText("Vereda", "vereda", ptt.TYPE_TEXT_VEREDA, None)


def test_cifras_atadas_a_la_linea_literal_del_catalogo(source: PublishedTypeSource) -> None:
    assert source.url == "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241#a4"
    with pytest.raises(PublishedTypeTextError, match="no está en el catálogo"):
        check_type_text_citation(normativa_sin_art4())
    real = next(c for c in normativa_real().citations if c.citation_id == "ley-3-1995-art-04")
    changed = real.text.replace("37,5 metros", "38 metros")
    with pytest.raises(PublishedTypeTextError, match="línea completa la frase del tipo Cordel"):
        check_type_text_citation(normativa_con_texto_art4(changed))


def test_una_cifra_distinta_en_el_texto_se_detecta(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sintético: la plantilla de vereda con 25 m en vez de 20 m."""
    texts = {
        **ptt.PUBLISHED_TYPE_TEXTS,
        "TYPE_TEXT_VEREDA": ptt.TYPE_TEXT_VEREDA.replace("20 m", "25 m"),
    }
    monkeypatch.setattr(ptt, "PUBLISHED_TYPE_TEXTS", texts)
    with pytest.raises(PublishedTypeTextError, match="cifra del texto del tipo Vereda"):
        check_type_text_citation(normativa_real())


def test_importa_en_frio_sin_ciclos() -> None:
    for module in (
        "parcel_intel.domain.published_type_text",
        "parcel_intel.domain.livestock_trail_route",
    ):
        result = subprocess.run(
            [sys.executable, "-c", f"import {module}"], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr
