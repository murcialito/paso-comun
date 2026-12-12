"""Tests unitarios del lector de `curated/normativa/catalogo.json` (historia #187).
Fixtures sintéticas de `tests/fixtures/normativa/`."""

from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.ports.errors import NormativeCatalogFileError
from parcel_intel.ports.normative_catalog_source import NormativeCatalogSource
from tests.fixtures.normativa import generar


def _write(tmp_path: Path, content: str | bytes) -> CuratedNormativeCatalogFile:
    path = tmp_path / "catalogo.json"
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return CuratedNormativeCatalogFile(tmp_path)


def _doc_with(index: int, key: str, value: Any) -> str:
    cites = generar.citations()
    cites[index][key] = value
    return generar.render(generar.document(cites))


def test_implementa_el_port() -> None:
    source: NormativeCatalogSource = CuratedNormativeCatalogFile(generar.VALID_DIR)
    assert len(source.catalog().citations) == 3


def test_nota_null_cuenta_como_ausente(tmp_path: Path) -> None:
    catalog = _write(tmp_path, _doc_with(0, "nota", None)).catalog()
    assert all(c.note is None for c in catalog.citations if c.citation_id == "sintetica-art-10")


def test_tipos_de_fuente_desordenados_en_el_fichero_se_ordenan(tmp_path: Path) -> None:
    content = _doc_with(2, "tipos_fuente", ["via_pecuaria_oficial", "catastro_vt"])
    catalog = _write(tmp_path, content).catalog()
    assert catalog.citations[1].source_kinds == ("catastro_vt", "via_pecuaria_oficial")


@pytest.mark.parametrize(
    ("content", "detail"),
    [
        (b"\xff\xfe", "no es UTF-8"),
        ("[]", "el documento debe ser un objeto JSON"),
        ('{"version": 1, "huella_catalogo": "x"}', "faltan citas"),
        (
            '{"version": 1, "huella_catalogo": "x", "citas": {}}',
            "citas: debe ser una lista",
        ),
        ('{"version": 0, "huella_catalogo": "x", "citas": []}', "version: debe ser un entero >= 1"),
        ('{"version": true, "huella_catalogo": "x", "citas": []}', "version: debe ser un entero"),
        ('{"version": 1, "huella_catalogo": "x", "citas": [3]}', "cita 1 debe ser un objeto"),
    ],
)
def test_documento_no_valido(content: str | bytes, detail: str, tmp_path: Path) -> None:
    with pytest.raises(NormativeCatalogFileError, match=detail):
        _write(tmp_path, content).catalog()


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("fecha_norma", "2090-3-23", "fecha_norma: debe ser una fecha AAAA-MM-DD"),
        ("consultado", "2099-02-30", "consultado: debe ser una fecha AAAA-MM-DD"),
        ("texto", 3, "texto: debe ser texto"),
        ("version_catalogo", "1", "version_catalogo: debe ser un entero"),
        ("tipos_fuente", "catastro_vt", "tipos_fuente: debe ser una lista"),
        ("norma", None, "norma: debe ser texto"),
    ],
)
def test_campos_de_tipo_erroneo(key: str, value: Any, detail: str, tmp_path: Path) -> None:
    with pytest.raises(NormativeCatalogFileError) as info:
        _write(tmp_path, _doc_with(1, key, value)).catalog()
    assert f"sintetica-art-01: {detail}" in str(info.value)


def test_mensaje_nombra_el_fichero(tmp_path: Path) -> None:
    with pytest.raises(NormativeCatalogFileError) as info:
        _write(tmp_path, "{").catalog()
    assert info.value.path == str(tmp_path / "catalogo.json")
    assert str(tmp_path / "catalogo.json") in str(info.value)


# --- fuente, rango y apartado (historia #767, ADR 0137) ----------------------------------
def test_fuente_es_obligatoria(tmp_path: Path) -> None:
    cites = generar.citations()
    del cites[1]["fuente"]
    with pytest.raises(NormativeCatalogFileError, match="sintetica-art-01: faltan fuente"):
        _write(tmp_path, generar.render(generar.document(cites))).catalog()


@pytest.mark.parametrize("value", ["boe", "DOGC", 1, None])
def test_fuente_de_valor_cerrado(value: Any, tmp_path: Path) -> None:
    with pytest.raises(NormativeCatalogFileError) as info:
        _write(tmp_path, _doc_with(1, "fuente", value)).catalog()
    message = str(info.value)
    assert "sintetica-art-01: " in message and "fuente" in message
    if isinstance(value, str):
        assert value not in message.split("sintetica-art-01: ", 1)[1]


def test_cita_del_bocm_se_carga(tmp_path: Path) -> None:
    cites = [*generar.citations(), generar.bocm_citation()]
    catalog = _write(tmp_path, generar.render(generar.document(cites))).catalog()
    bocm = next(c for c in catalog.citations if c.source == "BOCM")
    assert (bocm.rank, bocm.section) == ("DECRETO", "A) Disposiciones Generales")
    assert all(c.rank is None and c.section is None for c in catalog.citations if c is not bocm)


@pytest.mark.parametrize(("key", "value"), [("rango", "RESOLUCIÓN"), ("apartado", "D) Anuncios")])
def test_bocm_fuera_de_la_lista_cerrada_se_rechaza(key: str, value: str, tmp_path: Path) -> None:
    raw = generar.bocm_citation()
    raw[key] = value
    with pytest.raises(NormativeCatalogFileError) as info:
        _write(tmp_path, generar.render(generar.document([raw]))).catalog()
    assert f"sintetico-bocm-art-01: {key}: " in str(info.value)
    assert value not in str(info.value)


def test_rango_en_cita_del_boe_se_rechaza(tmp_path: Path) -> None:
    with pytest.raises(NormativeCatalogFileError, match="sintetica-art-01: rango: "):
        _write(tmp_path, _doc_with(1, "rango", "DECRETO")).catalog()
