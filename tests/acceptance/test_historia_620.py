"""Historia #620: citar los tres documentos de la Gazeta de Madrid del piloto."""

import json
import re
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_normative.historical_documents import (
    CuratedHistoricalDocuments,
)
from parcel_intel.domain.historical_document import HISTORICAL_DOCUMENT_LICENCE
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.errors import HistoricalDocumentFileError

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "normativa"
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURE_HASHES = ROOT / "tests" / "fixtures" / "gazeta_madrid" / "documentos_no_leidos.txt"


def _real() -> dict[str, object]:
    data: dict[str, object] = json.loads(
        (CURATED / "documentos_historicos.json").read_text("utf-8")
    )
    return data


def _docs(document: dict[str, object]) -> list[dict[str, object]]:
    docs = document["documentos"]
    assert isinstance(docs, list)
    return docs


def _failure(root: Path, document: object) -> str:
    (root / "documentos_historicos.json").write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HistoricalDocumentFileError) as excinfo:
        CuratedHistoricalDocuments(root).catalog()
    return excinfo.value.detail


def test_ca1_lector_devuelve_las_entradas_con_todos_los_campos() -> None:
    """CA1. Dado un fichero `curated/normativa/documentos_historicos.json` válido
    (`documentos_historicos@1`) cuando se carga con el lector entonces se obtienen sus
    entradas con: `id`, `identificador` (BOE-…), `titulo_listado`, `fecha_documento`,
    `numero_boletin`, `paginas`, `url` (https://www.boe.es/datos/pdfs/…), `pdf_sha256`
    (64 hex), `consultado`, `licencia` (literal `asumido` + aviso legal del BOE) y
    `lectura`."""
    catalog = CuratedHistoricalDocuments(CURATED).catalog()
    assert catalog is not None
    for document in catalog.documents:
        assert re.fullmatch(r"BOE-[AB]-[0-9]{4}-[0-9]+", document.identifier)
        assert document.url.startswith("https://www.boe.es/datos/pdfs/")
        assert re.fullmatch(r"[0-9a-f]{64}", document.pdf_sha256)
        assert document.licence == HISTORICAL_DOCUMENT_LICENCE
        assert document.licence.startswith("asumido")
        assert "aviso_legal" in document.licence
        assert document.listing_title and document.bulletin_number and document.pages
        assert document.reading.state in {"leido", "no_legible", "no_leido"}


def test_ca2_lectura_es_un_objeto_cerrado(tmp_path: Path) -> None:
    """CA2. Dado `lectura` cuando se valida entonces es un objeto cerrado `{estado:
    leido|no_legible|no_leido, leido_por, leido_en (con fecha), cita_breve (≤ 300
    caracteres, opcional), menciona: [municipios INE del ámbito]}`; un documento `no_leido`
    no puede llevar `menciona` ni `cita_breve`, y `leido` exige `leido_por` y `leido_en`."""
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "no_leido", "cita_breve": "algo"}
    assert "cita_breve" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "no_leido", "menciona": []}
    assert "menciona" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "leido", "leido_en": "2026-12-05", "menciona": []}
    assert "leido_por" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "leido", "leido_por": "ana", "menciona": []}
    assert "leido_en" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {
        "estado": "leido",
        "leido_por": "ana",
        "leido_en": "2026-12-05",
        "cita_breve": "x" * 301,
        "menciona": [],
    }
    assert "cita_breve" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {
        "estado": "leido",
        "leido_por": "ana",
        "leido_en": "2026-12-05",
        "menciona": ["28001"],
    }
    assert "fuera del ámbito" in _failure(tmp_path, document)
    document = _real()
    _docs(document)[0]["lectura"] = {"estado": "no_leido", "otra": 1}
    assert "1 clave desconocida" in _failure(tmp_path, document)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("identificador", "BOE-X-1850-365"),
        ("url", "https://example.org/a.pdf"),
        ("pdf_sha256", "12"),
        ("fecha_documento", "1850-02-30"),
        ("titulo_listado", "Titular 12345678Z"),
        ("titulo_listado", "escribir a persona@correo.es"),
        ("titulo_listado", "Parcela 1234567VK1234S0001AB"),
    ],
)
def test_ca3_fichero_mal_formado_falla_entero_sin_repetir_el_valor(
    tmp_path: Path, key: str, value: str
) -> None:
    """CA3. Dado un fichero con una clave fuera de la lista blanca, un identificador, URL,
    huella o fecha mal formados, un id repetido, un municipio fuera del ámbito o un texto
    con forma de referencia catastral, DNI/NIF o correo cuando se carga entonces falla
    entero con campo y motivo, sin repetir el valor."""
    document = _real()
    _docs(document)[0][key] = value
    detail = _failure(tmp_path, document)
    assert key in detail or key == "fecha_documento"
    assert value not in detail
    document = _real()
    _docs(document)[0]["clave_extra_secreta"] = "x"
    detail = _failure(tmp_path, document)
    assert "clave_extra_secreta" not in detail
    document = _real()
    _docs(document)[1]["id"] = _docs(document)[0]["id"]
    assert "repetido" in _failure(tmp_path, document)


def test_ca4_carga_determinista_sin_red_ni_texto_largo() -> None:
    """CA4. Dado un fichero válido cuando se carga dos veces entonces el resultado es
    idéntico; el lector no lee red ni los PDF y el fichero no contiene texto largo ni
    nombres de personas ni propietarios (tope de longitud por campo)."""
    reader = CuratedHistoricalDocuments(CURATED)
    assert reader.catalog() == reader.catalog()
    raw = (CURATED / "documentos_historicos.json").read_bytes()
    assert len(raw) < 20_000
    document = json.loads(raw)
    for entry in document["documentos"]:
        assert len(entry["titulo_listado"]) <= 300
        assert len(entry["lectura"].get("cita_breve", "")) <= 300
    assert not list(CURATED.glob("*.pdf"))


def test_ca5_fichero_real_con_tres_entradas_y_huellas_de_la_fixture() -> None:
    """CA5. Dado el fichero real `curated/normativa/documentos_historicos.json` de esta PR
    cuando se ejecuta el test entonces contiene las tres entradas con las huellas de
    `documentos_no_leidos.txt` y `estado: no_leido` salvo que el fundador haya pegado en
    esta issue la lectura (entonces refleja exactamente esa lectura)."""
    catalog = CuratedHistoricalDocuments(CURATED).catalog()
    assert catalog is not None
    assert len(catalog.documents) == 3
    fixture = FIXTURE_HASHES.read_text(encoding="utf-8")
    for document in catalog.documents:
        assert f"Referencia {document.identifier}" in fixture
        assert document.pdf_sha256 in fixture
        assert document.url in fixture
    by_id = {d.identifier: d for d in catalog.documents}
    # El fundador pegó la lectura de los tres en la issue (2026-12-05).
    assert all(d.reading.state == "leido" for d in catalog.documents)
    assert by_id["BOE-A-1850-365"].reading.mentions == ("28043",)
    assert by_id["BOE-A-1912-7453"].reading.mentions == ("28157", "28180")
    assert by_id["BOE-B-1958-7571"].reading.mentions == ()
    assert by_id["BOE-B-1958-7571"].pages == "4291-4303"
    assert all(
        set(d.reading.mentions or ()) <= set(HITO_MUNICIPALITY_CODES) for d in by_id.values()
    )


def test_ca6_registry_alineado_con_el_fichero() -> None:
    """CA6. Dado `REGISTRY.md` cuando se actualiza entonces la sección de la Gazeta queda
    alineada con el fichero y, si la lectura de BOE-B-1958-7571 menciona Valdelaguna, se
    anota ahí y en #585 como **dato a verificar**, sin concluir estado jurídico ni
    existencia de una vía."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### Gazeta de Madrid")
    section = text[start : text.index("\n---\n", start)]
    catalog = CuratedHistoricalDocuments(CURATED).catalog()
    assert catalog is not None
    for document in catalog.documents:
        assert document.identifier in section
    assert "Documentos leídos (historia #620" in section
    assert "no se refiere a Valdelaguna (Madrid)" in section
    assert "dato a verificar" in section
    assert "Pendiente, en local" not in section


@pytest.mark.skip(reason="pendiente-local: lectura real de los PDF por el fundador (CA7)")
def test_ca7_lectura_real_en_local() -> None:
    """CA7. [pendiente-local] Dado el fundador en su portátil cuando lee los tres PDF
    entonces pega la transcripción mínima en esta issue y una PR suya (guardia de
    `curated/**`) actualiza `lectura` de cada entrada."""
