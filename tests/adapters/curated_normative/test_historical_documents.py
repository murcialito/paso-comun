"""Lector estricto de `documentos_historicos.json` (historia #620)."""

import copy
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_normative.historical_documents import (
    MAX_BYTES,
    CuratedHistoricalDocuments,
)
from parcel_intel.ports.errors import HistoricalDocumentFileError

REAL = Path(__file__).resolve().parents[3] / "curated" / "normativa"


def _real() -> dict[str, object]:
    data: dict[str, object] = json.loads((REAL / "documentos_historicos.json").read_text("utf-8"))
    return data


def _docs(document: dict[str, object]) -> list[dict[str, object]]:
    docs = document["documentos"]
    assert isinstance(docs, list)
    return docs


def _error(root: Path, content: object) -> str:
    text = content if isinstance(content, str | bytes) else json.dumps(content)
    if isinstance(text, bytes):
        (root / "documentos_historicos.json").write_bytes(text)
    else:
        (root / "documentos_historicos.json").write_text(text, encoding="utf-8")
    with pytest.raises(HistoricalDocumentFileError) as excinfo:
        CuratedHistoricalDocuments(root).catalog()
    return excinfo.value.detail


def test_loads_real_file_twice_identically() -> None:
    reader = CuratedHistoricalDocuments(REAL)
    first, second = reader.catalog(), reader.catalog()
    assert first is not None
    assert first == second
    assert len(first.documents) == 3


def test_missing_file_is_none(tmp_path: Path) -> None:
    assert CuratedHistoricalDocuments(tmp_path).catalog() is None


def test_unknown_key_is_counted_not_named(tmp_path: Path) -> None:
    document = _real()
    _docs(document)[0]["secreto_xyz"] = "valor"
    detail = _error(tmp_path, document)
    assert "1 clave desconocida" in detail
    assert "secreto_xyz" not in detail


@pytest.mark.parametrize(
    ("key", "value", "field"),
    [
        ("identificador", "BOE-A-9999", "identificador"),
        ("url", "http://www.boe.es/datos/pdfs/BOE//1850/5658/A00001-00001.pdf", "url"),
        ("pdf_sha256", "ZZ", "pdf_sha256"),
        ("fecha_documento", "26/01/1850", "fecha_documento"),
        ("consultado", "2026-13-40", "consultado"),
        ("titulo_listado", "x" * 400, "titulo_listado"),
        ("titulo_listado", "Ref 1234567VK1234S0001AB", "titulo_listado"),
        ("titulo_listado", "Escribir a alguien@example.org", "titulo_listado"),
        ("titulo_listado", "Documento de 12345678Z", "titulo_listado"),
    ],
)
def test_bad_field_fails_with_field_and_no_value(
    tmp_path: Path, key: str, value: str, field: str
) -> None:
    document = _real()
    _docs(document)[0][key] = value
    detail = _error(tmp_path, document)
    assert detail.startswith(f"documento 1: {field}")
    assert value not in detail


def test_repeated_id_and_unknown_municipality(tmp_path: Path) -> None:
    document = _real()
    _docs(document)[1]["id"] = _docs(document)[0]["id"]
    assert "id: repetido" in _error(tmp_path, document)
    document = _real()
    lectura = _docs(document)[1]["lectura"]
    assert isinstance(lectura, dict)
    lectura["menciona"] = ["28001"]
    assert "fuera del ámbito" in _error(tmp_path, document)


def test_reading_rules_surface(tmp_path: Path) -> None:
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "no_leido", "menciona": []}
    assert "documento 1: lectura:" in _error(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "leido", "menciona": []}
    assert "leido_por" in _error(tmp_path, document)
    document = _real()
    lectura = _docs(document)[0]["lectura"]
    assert isinstance(lectura, dict)
    lectura["cita_breve"] = "x" * 301
    assert "cita_breve" in _error(tmp_path, document)


def test_unread_document_is_accepted(tmp_path: Path) -> None:
    document = copy.deepcopy(_real())
    for entry in _docs(document):
        entry["lectura"] = {"estado": "no_leido"}
    (tmp_path / "documentos_historicos.json").write_text(json.dumps(document), encoding="utf-8")
    catalog = CuratedHistoricalDocuments(tmp_path).catalog()
    assert catalog is not None
    assert all(d.reading.state == "no_leido" for d in catalog.documents)


def test_structure_and_encoding_failures(tmp_path: Path) -> None:
    assert "JSON" in _error(tmp_path, "{no")
    assert "UTF-8" in _error(tmp_path, b"\xff\xfe")
    assert "repetida" in _error(tmp_path, '{"formato": "x", "formato": "y"}')
    assert "formato" in _error(tmp_path, {"formato": "otro@1", "documentos": []})
    assert "lista" in _error(tmp_path, {"formato": "documentos_historicos@1", "documentos": {}})
    assert "objeto" in _error(tmp_path, [])
    assert str(MAX_BYTES) in _error(tmp_path, " " * (MAX_BYTES + 1))
    document = _real()
    _docs(document)[0]["numero_boletin"] = 5658
    assert "debe ser texto" in _error(tmp_path, document)
