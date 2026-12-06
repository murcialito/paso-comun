"""Lector estricto de `curated/archivo/<ine>/pares.json` (historia #623, ADR 0112)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_archive.files import MAX_BYTES, CuratedArchiveCatalog
from parcel_intel.ports.errors import ArchiveCatalogFileError

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "archivo"


def _fixture() -> dict[str, object]:
    data: dict[str, object] = json.loads((FIXTURES / "28043" / "pares.json").read_text("utf-8"))
    return data


def _records(document: dict[str, object]) -> list[dict[str, object]]:
    records = document["fichas"]
    assert isinstance(records, list)
    return records


def _write_text(root: Path, text: str | bytes, code: str = "28043") -> None:
    path = root / code / "pares.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


def _error(root: Path, document: dict[str, object] | str | bytes, code: str = "28043") -> str:
    text = document if isinstance(document, str | bytes) else json.dumps(document)
    _write_text(root, text, code)
    with pytest.raises(ArchiveCatalogFileError) as excinfo:
        CuratedArchiveCatalog(root).catalog(code)
    assert str(excinfo.value).startswith("Catálogo de archivo no válido ")
    return excinfo.value.detail


def test_lee_las_fixtures() -> None:
    reader = CuratedArchiveCatalog(FIXTURES)
    catalog = reader.catalog("28043")
    assert catalog is not None
    assert [c.fund for c in catalog.citations] == [
        "mesta",
        "mesta",
        "chancilleria",
        "chancilleria",
        "chancilleria",
        "ensenada",
    ]
    assert catalog.citations[5].locality == "5835"
    assert reader.catalog("28019") is not None
    assert reader.catalog("28013") is None


def test_sin_fichero_y_fuera_del_ambito(tmp_path: Path) -> None:
    reader = CuratedArchiveCatalog(tmp_path / "no_existe")
    assert reader.catalog("28157") is None
    with pytest.raises(ArchiveCatalogFileError) as excinfo:
        reader.catalog("28079")
    assert excinfo.value.detail == "fuera del ámbito"


def test_valor_por_defecto_de_la_raiz() -> None:
    assert CuratedArchiveCatalog().path("28043") == Path("curated/archivo/28043/pares.json")


@pytest.mark.parametrize(
    ("text", "detail"),
    [
        ("{", "no es JSON válido"),
        ('{"formato": 1, "formato": 2}', "el documento: tiene una clave JSON repetida"),
        ("[]", "el documento: debe ser un objeto JSON"),
        (b"\xff\xfe", "no es UTF-8"),
    ],
)
def test_json_no_valido(tmp_path: Path, text: str | bytes, detail: str) -> None:
    assert _error(tmp_path, text).startswith(detail)


def test_tope_de_bytes(tmp_path: Path) -> None:
    assert _error(tmp_path, " " * (MAX_BYTES + 1)) == f"pasa de {MAX_BYTES} bytes"


def test_clave_duplicada_en_una_ficha(tmp_path: Path) -> None:
    text = json.dumps(_fixture()).replace('"tema": ', '"tema": "pastos", "tema": ', 1)
    assert _error(tmp_path, text) == "el documento: tiene una clave JSON repetida"


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"formato": "catalogo_archivo@2"}, "el documento: formato: debe ser catalogo_archivo@1"),
        ({"municipio": 28043}, "el documento: municipio: debe ser texto"),
        ({"municipio": "28019"}, "el documento: municipio: no coincide con su carpeta"),
        ({"licencia": "CC BY 4.0"}, "el documento: licencia: no es la de PARES"),
        ({"fichas": {}}, "el documento: fichas: debe ser una lista"),
    ],
)
def test_documento_no_valido(tmp_path: Path, change: dict[str, object], detail: str) -> None:
    document = _fixture()
    document.update(change)
    assert _error(tmp_path, document) == detail


def test_falta_una_clave_del_documento(tmp_path: Path) -> None:
    document = _fixture()
    del document["licencia"]
    assert _error(tmp_path, document) == "el documento: faltan licencia"


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"signatura": 5}, "ficha 1: signatura: debe ser texto"),
        ({"id_ficha": 6323643}, "ficha 1: id_ficha: debe ser texto"),
        ({"municipios": "28043"}, "ficha 1: municipios: debe ser una lista de textos"),
        ({"municipios": [28043]}, "ficha 1: municipios: debe ser una lista de textos"),
        ({"consultado": "05/12/2026"}, "ficha 1: consultado: debe ser una fecha AAAA-MM-DD"),
        ({"consultado": "2026-13-05"}, "ficha 1: consultado: debe ser una fecha AAAA-MM-DD"),
        ({"archivo": "BNE"}, "ficha 1: archivo: valor no reconocido"),
    ],
)
def test_ficha_no_valida(tmp_path: Path, change: dict[str, object], detail: str) -> None:
    document = _fixture()
    _records(document)[0].update(change)
    assert _error(tmp_path, document).startswith(detail)


def test_ficha_que_no_es_objeto_o_le_falta_una_clave(tmp_path: Path) -> None:
    document = _fixture()
    _records(document)[1] = "DIVERSOS-MESTA,67,N.7"  # type: ignore[call-overload]
    assert _error(tmp_path, document) == "ficha 2: debe ser un objeto JSON"
    document = _fixture()
    del _records(document)[1]["tema"]
    del _records(document)[1]["url"]
    assert _error(tmp_path, document) == "ficha 2: faltan tema, url"


def test_la_barrera_va_antes_que_la_forma(tmp_path: Path) -> None:
    """Paso (3) antes del (4): un DNI en la signatura dice «forma de DNI», no «no tiene la
    forma de su fondo»; y la barrera cubre también el documento."""
    document = _fixture()
    _records(document)[0]["signatura"] = "12345678Z"
    assert _error(tmp_path, document) == "ficha 1: signatura: contiene una forma de DNI, NIE o NIF"
    document = _fixture()
    _records(document)[0]["municipios"] = ["28043", "persona@correo.es"]
    assert _error(tmp_path, document) == "ficha 1: municipios: contiene un correo"
    document = _fixture()
    document["licencia"] = "Licencia de Ejemplo S.A."
    assert _error(tmp_path, document) == "el documento: licencia: contiene un nombre de sociedad"


def test_mensajes_sin_terminos_de_titularidad() -> None:
    source = (
        Path(__file__).resolve().parents[3] / "src/parcel_intel/adapters/curated_archive/files.py"
    ).read_text("utf-8")
    for term in ("propiedad de", "titular", "dueño", "a nombre de", "parcela de"):
        assert term not in source.lower()
