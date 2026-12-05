"""Tests del lector estricto de `curated/informes/destinatarios.json` (historia #568)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_recipients import CuratedRecipientCatalog, parse_catalog
from parcel_intel.adapters.curated_recipients.files import MAX_BYTES
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.ports.errors import RecipientCatalogFileError
from parcel_intel.ports.recipient_catalog import RecipientCatalogSource

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "informes" / "destinatarios.json"
SENTINEL = "valor-secreto-rechazado"

Doc = dict[str, Any]


def _fixture() -> Doc:
    document: Doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return document


def _write(tmp_path: Path, content: str | bytes) -> CuratedRecipientCatalog:
    path = tmp_path / "destinatarios.json"
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return CuratedRecipientCatalog(tmp_path)


def _reject(tmp_path: Path, document: Doc) -> RecipientCatalogFileError:
    reader = _write(tmp_path, json.dumps(document, ensure_ascii=False))
    with pytest.raises(RecipientCatalogFileError) as info:
        reader.catalog()
    assert SENTINEL not in str(info.value)
    assert not CADASTRAL_REFERENCE_RE.search(info.value.detail)
    return info.value


def test_la_fixture_es_valida_e_implementa_el_port() -> None:
    reader: RecipientCatalogSource = CuratedRecipientCatalog(FIXTURE.parent)
    catalog = reader.catalog()
    assert [r.recipient_id for r in catalog.recipients] == [
        "ayto-99001",
        "ayto-99002",
        "entidad-sintetica-vias",
    ]
    entity = catalog.recipients[2]
    assert entity.unit == "Unidad sintética de vías"
    assert entity.parent_body == "Dirección sintética de prueba"
    assert entity.municipalities == ("99001", "99002")
    assert entity.provenance.consulted_on.isoformat() == "2099-01-01"


def test_catalogo_vacio_es_valido() -> None:
    catalog = parse_catalog('{"formato": "destinatarios@1", "destinatarios": []}')
    assert catalog.recipients == ()


def test_fichero_ausente_falla(tmp_path: Path) -> None:
    with pytest.raises(RecipientCatalogFileError, match="no existe"):
        CuratedRecipientCatalog(tmp_path).catalog()


def test_no_utf8_falla(tmp_path: Path) -> None:
    with pytest.raises(RecipientCatalogFileError, match="UTF-8"):
        _write(tmp_path, b'{"formato": "\xff"}').catalog()


def test_demasiado_grande_falla(tmp_path: Path) -> None:
    with pytest.raises(RecipientCatalogFileError, match="bytes"):
        _write(tmp_path, " " * (MAX_BYTES + 1)).catalog()


def test_json_no_valido_falla(tmp_path: Path) -> None:
    with pytest.raises(RecipientCatalogFileError, match="no es JSON"):
        _write(tmp_path, "{" + SENTINEL).catalog()


def test_clave_json_duplicada_falla(tmp_path: Path) -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace(
        '"id": "ayto-99001",', f'"id": "ayto-99001", "id": "{SENTINEL}",'
    )
    reader = _write(tmp_path, text)
    with pytest.raises(RecipientCatalogFileError) as info:
        reader.catalog()
    assert "clave JSON repetida" in info.value.detail
    assert SENTINEL not in str(info.value)


def _set(path: list[Any], value: Any) -> Callable[[Doc], None]:
    def mutate(document: Doc) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _drop(path: list[Any]) -> Callable[[Doc], None]:
    def mutate(document: Doc) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return mutate


MUTATIONS: dict[str, tuple[Callable[[Doc], None], str]] = {
    "formato": (_set(["formato"], SENTINEL), "el documento: formato"),
    "clave_arriba": (_set(["extra"], SENTINEL), "el documento: 1 claves desconocidas"),
    "sin_destinatarios": (_drop(["destinatarios"]), "el documento: faltan destinatarios"),
    "destinatarios_no_lista": (_set(["destinatarios"], SENTINEL), "destinatarios: debe ser"),
    "no_objeto": (_set(["destinatarios", 1], SENTINEL), "destinatario 2: debe ser un objeto"),
    "falta_id": (_drop(["destinatarios", 0, "id"]), "destinatario 1: faltan id"),
    "id_no_texto": (_set(["destinatarios", 0, "id"], 7), "destinatario 1: id: debe ser texto"),
    "id_forma": (_set(["destinatarios", 0, "id"], SENTINEL.upper()), "destinatario 1: id:"),
    "tipo": (_set(["destinatarios", 0, "tipo"], SENTINEL), "destinatario 1: tipo:"),
    "competencia": (
        _set(["destinatarios", 0, "competencias"], [SENTINEL]),
        "destinatario 1: competencias:",
    ),
    "competencias_no_lista": (
        _set(["destinatarios", 0, "competencias"], SENTINEL),
        "destinatario 1: competencias: debe ser una lista",
    ),
    "municipio_numero": (
        _set(["destinatarios", 0, "municipios"], [99001]),
        "destinatario 1: municipios:",
    ),
    "municipio_forma": (
        _set(["destinatarios", 0, "municipios"], [SENTINEL]),
        "destinatario 1: municipios:",
    ),
    "organo_en_ayuntamiento": (
        _set(["destinatarios", 1, "organo"], "Órgano sintético"),
        "destinatario 2: organo:",
    ),
    "unidad_null": (_set(["destinatarios", 2, "unidad"], None), "destinatario 3: unidad: debe"),
    "clave_desconocida": (
        _set(["destinatarios", 1, "correo"], SENTINEL),
        "destinatario 2: 1 claves desconocidas",
    ),
    "procedencia_clave": (
        _set(["destinatarios", 1, "procedencia", "nota"], SENTINEL),
        "destinatario 2: procedencia: 1 claves desconocidas",
    ),
    "procedencia_fecha": (
        _set(["destinatarios", 1, "procedencia", "consultado"], SENTINEL),
        "destinatario 2: procedencia: consultado:",
    ),
    "procedencia_url": (
        _set(["destinatarios", 1, "procedencia", "url"], "http://" + SENTINEL),
        "destinatario 2: procedencia.url:",
    ),
    "nombre_con_correo": (
        _set(["destinatarios", 2, "nombre"], SENTINEL + "@example.org"),
        "destinatario 3: nombre: contiene un correo",
    ),
    "nombre_con_referencia": (
        _set(["destinatarios", 2, "nombre"], "Entidad 99999A00109101"),
        "destinatario 3: nombre: contiene una forma de referencia catastral",
    ),
    "unidad_con_titularidad": (
        _set(["destinatarios", 2, "unidad"], "Titularidad " + SENTINEL),
        "destinatario 3: unidad: contiene un término de titularidad",
    ),
    "id_repetido": (
        _set(["destinatarios", 2, "id"], "ayto-99001"),
        "destinatario 3: id: repetido (destinatario 2)",
    ),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_cada_motivo_rechaza_el_fichero_entero(tmp_path: Path, name: str) -> None:
    mutate, expected = MUTATIONS[name]
    document = _fixture()
    mutate(document)
    error = _reject(tmp_path, document)
    assert expected in error.detail
    assert "99999A00109101" not in str(error)
