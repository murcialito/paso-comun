"""Historia #623: catálogo curado de citas de archivo de PARES (ADR 0112).

Los ficheros curados de prueba se escriben en `tmp_path` a partir de las fixtures de
`tests/fixtures/archivo/` (el desarrollo no escribe en `curated/`); el comando recibe
siempre `--curated` (lección de #540). CA8 lee el catálogo real de `curated/archivo/`.
"""

import copy
import json
import re
import shutil
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_archive.files import CuratedArchiveCatalog
from parcel_intel.cli import main as cli
from parcel_intel.domain.archive_citation import (
    ARCHIVE_OF_FUND,
    ArchiveCatalog,
    ArchiveCitation,
    ArchiveFund,
    document_date_problem,
    format_archive_citation,
    signature_problem,
)
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.errors import ArchiveCatalogFileError

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "archivo"
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
CURATED = ROOT / "curated" / "archivo"
CONSULTED = date(2026, 12, 5)

_FUND_OF_LABEL: dict[str, ArchiveFund] = {
    "Mesta": "mesta",
    "Mesta (otra sección)": "mesta",
    "Chancillería": "chancilleria",
    "Ensenada": "ensenada",
}


def _fixture(code: str = "28043") -> dict[str, object]:
    data: dict[str, object] = json.loads((FIXTURES / code / "pares.json").read_text("utf-8"))
    return data


def _records(document: dict[str, object]) -> list[dict[str, object]]:
    records = document["fichas"]
    assert isinstance(records, list)
    return records


def _write(root: Path, document: dict[str, object], code: str = "28043") -> Path:
    path = root / code / "pares.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def _read_error(tmp_path: Path, document: dict[str, object]) -> str:
    _write(tmp_path, document)
    with pytest.raises(ArchiveCatalogFileError) as excinfo:
        CuratedArchiveCatalog(tmp_path).catalog("28043")
    return excinfo.value.detail


def _run(capsys: pytest.CaptureFixture[str], curated: Path, *argv: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(["catalogo-archivo", "--curated", str(curated), *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _registry_rows() -> list[dict[str, str]]:
    """Filas `| 28… |` de la tabla «CA2 — Qué hay en los 7 municipios» de la sección PARES."""
    text = REGISTRY.read_text("utf-8")
    section = text[text.index("## PARES:") :]
    section = section[section.index("### CA2 — Qué hay en los 7 municipios") :]
    section = section[: section.index("\n### ", 1)]
    rows: list[dict[str, str]] = []
    for line in section.splitlines():
        if not line.startswith("| 28"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        ine, fund_label, archive, signature, raw_date, raw_id = cells[:6]
        fund = _FUND_OF_LABEL[fund_label]
        document_date = {"1750s": "1750-1759", "sin fecha": "sin_fecha"}.get(raw_date, raw_date)
        identifier = raw_id.removeprefix("localidad ").strip()
        rows.append(
            {
                "ine": ine,
                "fund": fund,
                "archive": archive,
                "signature": signature,
                "date": document_date,
                "id": identifier,
            }
        )
    return rows


def _row_problems(catalog: ArchiveCatalog, rows: list[dict[str, str]]) -> list[str]:
    known = {(r["ine"], r["fund"], r["signature"], r["id"], r["date"]) for r in rows}
    problems = []
    for position, citation in enumerate(catalog.citations, 1):
        key = (
            catalog.municipality_code,
            citation.fund,
            citation.signature,
            citation.key[1],
            citation.document_date,
        )
        if key not in known:
            problems.append(f"{catalog.municipality_code} ficha {position}: no está en REGISTRY")
        if citation.consulted_on < CONSULTED:
            problems.append(f"{catalog.municipality_code} ficha {position}: consulta anterior")
    return problems


def test_ca1_ficha_mesta_valida_entidad_congelada_y_cita(tmp_path: Path) -> None:
    """CA1. Dado un fichero `curated/archivo/<ine>/pares.json` (`catalogo_archivo@1`) válido con
    una ficha del fondo `mesta`, cuando se lee con el lector, entonces se obtiene una entidad
    congelada con `fondo`, `archivo`, `signatura`, `id_ficha`, `url`, `fecha_documento` (texto:
    `AAAA`, `AAAA-MM`, `AAAA-MM-DD`, `AAAA-AAAA` o `sin_fecha`), `tema`, `municipios`,
    `observaciones`, `consultado` y `licencia`, y la fórmula de cita se compone solo con esos
    campos."""
    document = _fixture()
    document["fichas"] = _records(document)[:1]
    _write(tmp_path, document)
    catalog = CuratedArchiveCatalog(tmp_path).catalog("28043")
    assert catalog is not None
    (citation,) = catalog.citations
    assert citation.fund == "mesta"
    assert citation.archive == "AHN"
    assert citation.signature == "DIVERSOS-MESTA,688,Exp.5"
    assert citation.record_id == "6323643"
    assert citation.locality is None
    assert citation.url.endswith("/description/6323643")
    assert citation.document_date == "1865-1918"
    assert citation.theme == "deslinde_amojonamiento"
    assert citation.municipalities == ("28043",)
    assert citation.observations == ()
    assert citation.consulted_on == CONSULTED
    assert "Real Decreto 1495/2011" in citation.licence
    with pytest.raises(FrozenInstanceError):
        citation.signature = "otra"  # type: ignore[misc]
    for text in ("1865", "1865-03", "1865-03-02", "1865-1918", "sin_fecha"):
        assert document_date_problem(text, CONSULTED) is None
    # Solo los campos de la entidad: una cita con otro tema, observaciones o municipios
    # (que no entran en la fórmula) da exactamente la misma cita.
    other = ArchiveCitation(
        fund=citation.fund,
        archive=citation.archive,
        signature=citation.signature,
        record_id=citation.record_id,
        locality=None,
        url=citation.url,
        document_date="1900",
        theme="otro_territorial",
        municipalities=("28043", "28180"),
        observations=("sin_cotejar",),
        consulted_on=citation.consulted_on,
        licence=citation.licence,
    )
    assert format_archive_citation(other) == format_archive_citation(citation)
    assert format_archive_citation(citation) == (
        "MINISTERIO DE CULTURA, Archivo Histórico Nacional, DIVERSOS-MESTA,688,Exp.5. "
        "Disponible en: https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/"
        "6323643 [consulta: 05/12/2026]"
    )


@pytest.mark.parametrize("key", ["titulo", "descripcion", "nota", "propietario"])
def test_ca2_clave_fuera_de_la_lista_blanca_falla_sin_nombrarla(tmp_path: Path, key: str) -> None:
    """CA2. Dado un fichero con una clave fuera de la lista blanca (p. ej. `titulo`,
    `descripcion`, `nota` libre, `propietario`), en el documento o en una ficha, cuando se lee,
    entonces falla el fichero entero (todo o nada) y el mensaje nombra la posición («ficha 3») y
    cuántas claves sobran, nunca el nombre de la clave ni su valor (una clave también puede
    llevar datos)."""
    secret = "Valor Secreto"
    in_record = _fixture()
    _records(in_record)[2][key] = secret
    _records(in_record)[2]["Juan Nadie"] = secret
    detail = _read_error(tmp_path, in_record)
    assert detail.startswith("ficha 3:")
    assert "2 claves desconocidas" in detail
    assert key not in detail and "Juan Nadie" not in detail and secret not in detail
    # Todo o nada: no hay catálogo parcial.
    assert "ficha 1" not in detail

    in_document = _fixture()
    in_document[key] = secret
    detail = _read_error(tmp_path, in_document)
    assert detail.startswith("el documento:")
    assert "1 clave desconocida" in detail
    assert key not in detail and secret not in detail


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("signatura", "DIVERSOS-MESTA,688,Exp.5 12345678Z", "contiene una forma de DNI, NIE o NIF"),
        ("signatura", "PERGAMINOS 28043A00109101", "contiene una forma de referencia catastral"),
        ("fecha_documento", "algo@ejemplo.es", "contiene un correo"),
        ("signatura", "REGISTRO DE EJECUTORIAS Ganados SL", "contiene un nombre de sociedad"),
        ("url", "https://x.es/?refcat=1", "contiene un localizador de parcela"),
    ],
)
def test_ca3_formas_vetadas_fallan_sin_repetir_el_valor(
    tmp_path: Path, field: str, value: str, message: str
) -> None:
    """CA3. Dado un campo con forma de referencia catastral o localizador de parcela, DNI/NIE/NIF,
    correo o sociedad, cuando se lee, entonces falla sin repetir el valor y el mensaje dice qué
    forma tiene («contiene una forma de DNI, NIE o NIF»). La marca `catalogo_archivo@1` no cuenta
    como correo (lección de #568)."""
    document = _fixture()
    _records(document)[1][field] = value
    detail = _read_error(tmp_path, document)
    assert detail == f"ficha 2: {field}: {message}"
    assert value not in detail
    # La marca de formato no cuenta como correo: el fichero válido se lee.
    _write(tmp_path, _fixture())
    assert CuratedArchiveCatalog(tmp_path).catalog("28043") is not None


@pytest.mark.parametrize(
    ("field", "value"),
    [("tema", "titulo_libre"), ("tema", "Deslinde"), ("fondo", "nobleza"), ("fondo", "AHN")],
)
def test_ca4_tema_o_fondo_fuera_de_la_lista_cerrada_falla(
    tmp_path: Path, field: str, value: str
) -> None:
    """CA4. Dado un `tema` fuera de la lista cerrada (`deslinde_amojonamiento`, `clasificacion`,
    `paso_ganados`, `pastos`, `roturaciones`, `limites_terminos`, `respuestas_generales`,
    `otro_territorial`) o un `fondo` fuera de `mesta`, `chancilleria`, `ensenada`, cuando se lee,
    entonces falla."""
    document = _fixture()
    _records(document)[0][field] = value
    detail = _read_error(tmp_path, document)
    assert detail.startswith(f"ficha 1: {field}: valor no reconocido")


_BASE = "https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/"


@pytest.mark.parametrize(
    ("position", "changes"),
    [
        (0, {"url": _BASE + "6323644"}),
        (0, {"url": "http://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/6323643"}),
        (0, {"url": "https://pares.mcu.es/ParesBusquedas20/catalogo/description/6323643"}),
        (0, {"url": _BASE + "6323643?nm="}),
        (0, {"url": _BASE + "6323643#ficha"}),
        (0, {"url": "https://otro.es/description/6323643"}),
        (0, {"id_ficha": "06323643", "url": _BASE + "06323643"}),
        (5, {"url": "https://pares.cultura.gob.es/catastro/servlets/ImageServlet"}),
        (5, {"localidad": "Colmenar"}),
    ],
)
def test_ca5_url_que_no_es_la_persistente_falla(
    tmp_path: Path, position: int, changes: dict[str, str]
) -> None:
    """CA5. Dado un `id_ficha` y una `url` que no es
    `https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/<id>` con el mismo id (o,
    en `ensenada`, `https://pares.cultura.gob.es/catastro/` con `localidad` numérica y sin
    `id_ficha`), cuando se lee, entonces falla; ninguna otra URL ni dominio se admite (tampoco
    `http://`, `pares.mcu.es`, parámetros ni fragmento)."""
    document = _fixture()
    _records(document)[position].update(changes)
    detail = _read_error(tmp_path, document)
    assert detail.startswith(f"ficha {position + 1}:")
    for value in changes.values():
        assert value not in detail


def test_ca5_ensenada_con_id_ficha_falla(tmp_path: Path) -> None:
    """CA5 (Ensenada sin `id_ficha`)."""
    document = _fixture()
    record = _records(document)[5]
    del record["localidad"]
    record["id_ficha"] = "5835"
    assert "id_ficha: no se admite en ensenada" in _read_error(tmp_path, document)
    record["localidad"] = "5835"
    assert "exactamente una de id_ficha o localidad" in _read_error(tmp_path, document)


def test_ca6_fichas_compartidas_y_misma_fecha_en_dos_fondos(tmp_path: Path) -> None:
    """CA6. Dada una misma ficha citada en dos municipios (`municipios` con ≥ 2 códigos INE del
    ámbito, ordenados, sin repetir y con el del fichero) o dos fichas con fecha igual y fondo
    distinto (la ejecutoria en `DIVERSOS-MESTA` y en la Chancillería), cuando se lee, entonces se
    admiten y se conservan como entradas distintas; un `id_ficha` (o `localidad`) repetido dentro
    del mismo fondo y fichero falla, igual que una `signatura` repetida en el mismo fondo."""
    _write(tmp_path, _fixture())
    catalog = CuratedArchiveCatalog(tmp_path).catalog("28043")
    assert catalog is not None
    shared = catalog.citations[4]
    assert shared.municipalities == ("28019", "28043", "28180")
    mesta, chancilleria = catalog.citations[1], catalog.citations[2]
    assert mesta.document_date == chancilleria.document_date == "1610-02-17"
    assert mesta.fund != chancilleria.fund
    assert len(catalog.citations) == 6

    for municipalities in (["28043", "28019"], ["28019", "28019", "28043"], ["28019", "99999"]):
        document = _fixture()
        _records(document)[4]["municipios"] = municipalities
        assert _read_error(tmp_path, document).startswith("ficha 5: municipios:")
    document = _fixture()
    _records(document)[4]["municipios"] = ["28019", "28180"]
    assert "no incluye el municipio del fichero" in _read_error(tmp_path, document)

    repeated_id = _fixture()
    record = copy.deepcopy(_records(repeated_id)[0])
    record["signatura"] = "DIVERSOS-MESTA,688,Exp.6"
    _records(repeated_id).append(record)
    assert _read_error(tmp_path, repeated_id) == (
        "ficha 7: id_ficha: repetido en el mismo fondo (ficha 1)"
    )

    repeated_locality = _fixture()
    record = copy.deepcopy(_records(repeated_locality)[5])
    record["signatura"] = "AGS_CE_RG_L613_0819 a 0820"
    _records(repeated_locality).append(record)
    assert "ficha 7: localidad: repetido en el mismo fondo" in _read_error(
        tmp_path, repeated_locality
    )

    repeated_signature = _fixture()
    record = copy.deepcopy(_records(repeated_signature)[0])
    record["id_ficha"] = "1"
    record["url"] = _BASE + "1"
    _records(repeated_signature).append(record)
    assert _read_error(tmp_path, repeated_signature) == (
        "ficha 7: signatura: repetida en el mismo fondo (ficha 1)"
    )


def test_ca7_observaciones_cerradas(tmp_path: Path) -> None:
    """CA7. Dada una ficha con `observaciones` (lista, sin repetir, de valores de la lista cerrada
    `ficha_contradictoria`, `misma_unidad_en_otro_fondo`, `sin_cotejar`; puede ir vacía), cuando
    se lee, entonces se conserva; cualquier otro texto falla."""
    document = _fixture()
    _records(document)[0]["observaciones"] = ["ficha_contradictoria", "sin_cotejar"]
    _write(tmp_path, document)
    catalog = CuratedArchiveCatalog(tmp_path).catalog("28043")
    assert catalog is not None
    assert catalog.citations[0].observations == ("ficha_contradictoria", "sin_cotejar")
    assert catalog.citations[3].observations == ()

    for bad in (["sin cotejar"], ["sin_cotejar", "sin_cotejar"], "sin_cotejar", ["Una nota"]):
        document = _fixture()
        _records(document)[0]["observaciones"] = bad
        detail = _read_error(tmp_path, document)
        assert detail.startswith("ficha 1: observaciones:")
        assert "Una nota" not in detail


def test_ca8_catalogo_real_casa_con_la_tabla_de_registry() -> None:
    """CA8. Dado el catálogo real del piloto (7 municipios), cuando se ejecuta el test de datos,
    entonces cada fichero presente valida, cada municipio es del ámbito y coincide con su
    carpeta, y cada entrada es una de las filas de la tabla de `REGISTRY.md` «PARES», CA2 (mismo
    municipio, fondo, signatura, id de la ficha o número de localidad y fecha; «1750s» =
    `1750-1759`, «sin fecha» = `sin_fecha`), con `consultado` ≥ 2026-12-05. Si falta un fichero,
    el municipio sale «sin catálogo» (no es fallo). Hoy no hay ninguno: el test pasa y se activa
    solo cuando el fundador suba la primera carga."""
    rows = _registry_rows()
    assert len(rows) == 59
    if CURATED.is_dir():
        folders = {p.name for p in CURATED.iterdir() if p.is_dir()}
        assert folders <= set(HITO_MUNICIPALITY_CODES), "carpeta fuera del ámbito"
    reader = CuratedArchiveCatalog(CURATED)
    problems: list[str] = []
    for code in HITO_MUNICIPALITY_CODES:
        catalog = reader.catalog(code)  # un fichero no válido lanza aquí
        if catalog is None:
            continue
        assert catalog.municipality_code == code
        problems.extend(_row_problems(catalog, rows))
    assert problems == []


def test_ca8_el_cotejo_detecta_lo_que_no_esta_en_registry(tmp_path: Path) -> None:
    """CA8 (el cotejo no es vacío): las fixtures casan con la tabla; una ficha cambiada no."""
    rows = _registry_rows()
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    reader = CuratedArchiveCatalog(tmp_path)
    for code in ("28043", "28019"):
        catalog = reader.catalog(code)
        assert catalog is not None
        assert _row_problems(catalog, rows) == []
    document = _fixture()
    _records(document)[0]["fecha_documento"] = "1865"
    _records(document)[1]["consultado"] = "2026-12-04"
    _write(tmp_path, document)
    catalog = reader.catalog("28043")
    assert catalog is not None
    assert _row_problems(catalog, rows) == [
        "28043 ficha 1: no está en REGISTRY",
        "28043 ficha 2: consulta anterior",
    ]
    assert reader.catalog("28013") is None


def test_ca9_comando_imprime_recuentos_y_citas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado `catalogo-archivo --municipio 28043 [--ambito] [--curated curated/archivo]`,
    cuando se ejecuta, entonces imprime por municipio el recuento por fondo y una línea por ficha
    con la cita compuesta, sin red ni LLM y sin escribir nada, y sale con 1 si algún fichero no
    valida (el lote sigue). Sin `--municipio` ni `--ambito` sale con 1."""
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    code, out, err = _run(capsys, tmp_path, "--municipio", "28043", "--municipio", "28013")
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0] == "28043: 6 fichas (mesta 2, chancilleria 3, ensenada 1)"
    assert lines[1] == (
        "  mesta deslinde_amojonamiento 1865-1918: MINISTERIO DE CULTURA, Archivo Histórico "
        "Nacional, DIVERSOS-MESTA,688,Exp.5. Disponible en: https://pares.cultura.gob.es/"
        "ParesBusquedas20/catalogo/description/6323643 [consulta: 05/12/2026]"
    )
    assert lines[3] == "    observaciones: misma_unidad_en_otro_fondo, sin_cotejar"
    assert lines[-1] == "28013: sin catálogo"
    assert sum(1 for line in lines if "MINISTERIO DE CULTURA" in line) == 6
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before

    broken = _fixture("28019")
    _records(broken)[0]["titulo"] = "x"
    _write(tmp_path, broken, "28019")
    code, out, err = _run(capsys, tmp_path, "--ambito")
    assert code == 1
    assert "FALLO 28019: ficha 1: 1 clave desconocida" in err
    assert "28043: 6 fichas" in out and "28157: sin catálogo" in out

    code, _, err = _run(capsys, tmp_path)
    assert code == 1 and "--municipio" in err
    code, _, err = _run(capsys, tmp_path, "--municipio", "99999")
    assert code == 1 and "FALLO 99999: fuera del ámbito" in err


def test_ca10_composicion_de_la_cita_por_archivo(tmp_path: Path) -> None:
    """CA10. Dada la composición de la cita, cuando el campo `consultado` es `2026-12-05`,
    entonces la cita termina en `[consulta: 05/12/2026]` y contiene «MINISTERIO DE CULTURA», el
    nombre completo del archivo («Archivo Histórico Nacional», «Archivo de la Real Chancillería
    de Valladolid» o «Archivo General de Simancas») y la URL de la ficha, tal como pide el
    portal; en `ensenada`, la URL del micrositio seguida de `(localidad <n>)`."""
    _write(tmp_path, _fixture())
    catalog = CuratedArchiveCatalog(tmp_path).catalog("28043")
    assert catalog is not None
    names = {
        "mesta": "Archivo Histórico Nacional",
        "chancilleria": "Archivo de la Real Chancillería de Valladolid",
        "ensenada": "Archivo General de Simancas",
    }
    for citation in catalog.citations:
        text = format_archive_citation(citation)
        assert text.startswith(f"MINISTERIO DE CULTURA, {names[citation.fund]}, ")
        assert text.endswith("[consulta: 05/12/2026]")
        if citation.fund == "ensenada":
            assert "Disponible en: https://pares.cultura.gob.es/catastro/ (localidad 5835) " in text
        else:
            assert f"Disponible en: {citation.url} [" in text


@pytest.mark.parametrize(
    ("position", "changes", "field"),
    [
        (0, {"signatura": "DIVERSOS-MESTA 688 Exp.5"}, "signatura"),
        (2, {"signatura": "PL CIVILES,Pérez (F),CAJA 1,1"}, "signatura"),
        (5, {"signatura": "AGS_CE_RG_L613_0818 a 0744"}, "signatura"),
        (0, {"archivo": "ARCHV"}, "archivo"),
        (5, {"tema": "pastos"}, "tema"),
        (0, {"tema": "respuestas_generales"}, "tema"),
        (0, {"fecha_documento": "1865-13"}, "fecha_documento"),
        (0, {"fecha_documento": "1865-02-30"}, "fecha_documento"),
        (0, {"fecha_documento": "1918-1865"}, "fecha_documento"),
        (0, {"fecha_documento": "2027"}, "fecha_documento"),
        (0, {"fecha_documento": "1750s"}, "fecha_documento"),
    ],
)
def test_ca11_signatura_archivo_tema_y_fecha_de_su_fondo(
    tmp_path: Path, position: int, changes: dict[str, str], field: str
) -> None:
    """CA11. Dada una ficha cuya `signatura` no tiene la forma de su fondo (tabla cerrada
    `SIGNATURE_PATTERNS`, ver Diseño), cuyo `archivo` no es el de su fondo (`mesta`→`AHN`,
    `chancilleria`→`ARCHV`, `ensenada`→`AGS`), o una de `ensenada` cuyo `tema` no es
    `respuestas_generales` (o un `respuestas_generales` fuera de `ensenada`), o una
    `fecha_documento` imposible (mes 13, día 30 de febrero, rango invertido, año posterior al de
    `consultado`), cuando se lee, entonces falla sin repetir el valor. Las 59 filas de la tabla de
    REGISTRY cumplen las formas (test con la tabla parseada)."""
    document = _fixture()
    _records(document)[position].update(changes)
    detail = _read_error(tmp_path, document)
    assert detail.startswith(f"ficha {position + 1}: {field}:")
    for value in changes.values():
        assert value not in detail

    rows = _registry_rows()
    assert len(rows) == 59
    for row in rows:
        fund: ArchiveFund = row["fund"]  # type: ignore[assignment]
        assert ARCHIVE_OF_FUND[fund] == row["archive"], row["signature"]
        assert signature_problem(fund, row["signature"]) is None, row["signature"]
        assert document_date_problem(row["date"], CONSULTED) is None, row["date"]
        assert re.fullmatch(r"[1-9][0-9]*", row["id"]), row["id"]


def test_ca12_coherencia_de_las_fichas_compartidas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. Dados varios ficheros con una ficha compartida (p. ej. `PERGAMINOS,CARPETA,170,1` en
    28043, 28019 y 28180), cuando `catalogo-archivo` lee esos municipios (o `--ambito`), entonces
    comprueba que en cada fichero presente de sus `municipios` está la misma ficha (mismo fondo e
    id o localidad) con los mismos `archivo`, `signatura`, `url`, `fecha_documento`, `tema` y
    `municipios`; si no, imprime `INCOHERENCIA <ine> ficha <k> ↔ <ine2>: <campo>` en stderr (sin
    valores) y sale con 1. Un municipio citado cuyo fichero no existe o no se ha pedido no se
    comprueba."""
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    # Coherentes (28180 no tiene fichero; `consultado` y `observaciones` pueden diferir).
    code, _, err = _run(capsys, tmp_path, "--ambito")
    assert code == 0, err

    other = _fixture("28019")
    _records(other)[3]["tema"] = "pastos"
    _records(other)[3]["fecha_documento"] = "1296"
    del _records(other)[2]  # falta CAJA 1807,47
    _write(tmp_path, other, "28019")
    code, _, err = _run(capsys, tmp_path, "--ambito")
    assert code == 1
    problems = [line for line in err.splitlines() if line.startswith("INCOHERENCIA")]
    assert problems == [
        "INCOHERENCIA 28019 ficha 3 ↔ 28043: fecha_documento",
        "INCOHERENCIA 28019 ficha 3 ↔ 28043: tema",
        "INCOHERENCIA 28043 ficha 4 ↔ 28019: falta",
        "INCOHERENCIA 28043 ficha 5 ↔ 28019: fecha_documento",
        "INCOHERENCIA 28043 ficha 5 ↔ 28019: tema",
    ]
    assert "1296" not in err and "pastos" not in err

    # Solo se comprueban los municipios pedidos.
    code, _, err = _run(capsys, tmp_path, "--municipio", "28043")
    assert code == 0, err
