"""Dominio del catálogo de citas de archivo (historia #623, ADR 0112)."""

import ast
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain import archive_citation
from parcel_intel.domain.archive_citation import (
    ARCHIVE_FUNDS,
    ARCHIVE_NAMES,
    ARCHIVE_OF_FUND,
    DESCRIPTION_URL_PREFIX,
    ENSENADA_URL,
    PARES_LICENCE,
    ArchiveCatalog,
    ArchiveCitation,
    InvalidArchiveCitationError,
    archive_text_problem,
    document_date_problem,
    format_archive_citation,
    shared_citation_problems,
    signature_problem,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS

CONSULTED = date(2026, 12, 5)


def _mesta(**changes: object) -> ArchiveCitation:
    citation = ArchiveCitation(
        fund="mesta",
        archive="AHN",
        signature="DIVERSOS-MESTA,688,Exp.5",
        record_id="6323643",
        locality=None,
        url=DESCRIPTION_URL_PREFIX + "6323643",
        document_date="1865-1918",
        theme="deslinde_amojonamiento",
        municipalities=("28043",),
        observations=(),
        consulted_on=CONSULTED,
        licence=PARES_LICENCE,
    )
    return replace(citation, **changes)  # type: ignore[arg-type]


def _ensenada(**changes: object) -> ArchiveCitation:
    return _mesta(
        **{
            "fund": "ensenada",
            "archive": "AGS",
            "signature": "AGS_CE_RG_L613_0744 a 0818",
            "record_id": None,
            "locality": "5835",
            "url": ENSENADA_URL,
            "document_date": "1750-1759",
            "theme": "respuestas_generales",
            **changes,
        }
    )


def _chancilleria(**changes: object) -> ArchiveCitation:
    return _mesta(
        **{
            "fund": "chancilleria",
            "archive": "ARCHV",
            "signature": "PERGAMINOS,CARPETA,170,1",
            "record_id": "543283",
            "url": DESCRIPTION_URL_PREFIX + "543283",
            "document_date": "1295-09-29",
            "theme": "limites_terminos",
            "municipalities": ("28019", "28043", "28180"),
            **changes,
        }
    )


def test_tablas_cerradas() -> None:
    assert ARCHIVE_FUNDS == ("mesta", "chancilleria", "ensenada")
    assert set(ARCHIVE_OF_FUND) == set(ARCHIVE_FUNDS)
    assert set(ARCHIVE_NAMES) == set(ARCHIVE_OF_FUND.values())


@pytest.mark.parametrize(
    ("fund", "signature"),
    [
        ("mesta", "DIVERSOS-MESTA,67,N.7"),
        ("mesta", "DIVERSOS-MESTA,249,N.18a"),
        ("mesta", "DIVERSOS-MESTA,1287,Exp.52"),
        ("mesta", "CONSEJOS,25750,Exp.9"),
        ("chancilleria", "REGISTRO DE EJECUTORIAS,CAJA 2068,39"),
        ("chancilleria", "PERGAMINOS,CARPETA,170,1"),
        ("chancilleria", "PL CIVILES,PÉREZ ALONSO (F),CAJA 3599,3"),
        ("chancilleria", "PL CIVILES,FERNANDO ALONSO (O),CAJA 163,6"),
        ("ensenada", "AGS_CE_RG_L547_0003 a 0092"),
        ("ensenada", "AGS_CE_RG_L547_0003 a 0003"),
    ],
)
def test_signaturas_validas(fund: archive_citation.ArchiveFund, signature: str) -> None:
    assert signature_problem(fund, signature) is None


@pytest.mark.parametrize(
    ("fund", "signature", "problem"),
    [
        ("mesta", "REGISTRO DE EJECUTORIAS,CAJA 2068,39", "no tiene la forma de su fondo"),
        ("chancilleria", "DIVERSOS-MESTA,67,N.7", "no tiene la forma de su fondo"),
        ("chancilleria", "PL CIVILES,UNO DOS TRES CUATRO CINCO (F),CAJA 1,1", "no tiene"),
        ("chancilleria", "PL CIVILES,PÉREZ (X),CAJA 1,1", "no tiene la forma de su fondo"),
        ("mesta", " DIVERSOS-MESTA,67,N.7", "no tiene la forma de su fondo"),
        ("ensenada", "AGS_CE_RG_L547_0092 a 0003", "rango de imágenes invertido"),
    ],
)
def test_signaturas_no_validas(
    fund: archive_citation.ArchiveFund, signature: str, problem: str
) -> None:
    result = signature_problem(fund, signature)
    assert result is not None and result.startswith(problem)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("sin_fecha", None),
        ("1295", None),
        ("1646-10", None),
        ("2024-02-29", None),
        ("2026", None),
        ("1750-1750", None),
        ("1750s", "no tiene la forma"),
        ("17500", "no tiene la forma"),
        ("0000", "año imposible"),
        ("1646-00", "mes imposible"),
        ("1646-13", "mes imposible"),
        ("1646-02-30", "día imposible"),
        ("1759-1750", "rango invertido"),
        ("2020-2027", "año posterior al de la consulta"),
        ("2027-01-01", "año posterior al de la consulta"),
    ],
)
def test_fecha_del_documento(text: str, problem: str | None) -> None:
    result = document_date_problem(text, CONSULTED)
    if problem is None:
        assert result is None
    else:
        assert result is not None and result.startswith(problem)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("DIVERSOS-MESTA,67,N.7", None),
        ("catalogo_archivo@1", None),
        (PARES_LICENCE, None),
        ("SALVANÉS", None),
        ("28043A00100001", "contiene una forma de referencia catastral"),
        ("https://x/?parcela=3", "contiene un localizador de parcela"),
        ("X1234567L", "contiene una forma de DNI, NIE o NIF"),
        ("a@b.es", "contiene un correo"),
        ("Pastos S.L.", "contiene un nombre de sociedad"),
    ],
)
def test_barrera_de_textos(text: str, problem: str | None) -> None:
    assert archive_text_problem(text) == problem


def test_cita_valida_y_clave() -> None:
    assert _mesta().key == ("mesta", "6323643")
    assert _ensenada().key == ("ensenada", "5835")


@pytest.mark.parametrize(
    ("build", "changes", "field"),
    [
        (_mesta, {"archive": "AGS"}, "archivo"),
        (_mesta, {"fund": "nobleza"}, "fondo"),
        (_mesta, {"theme": "otro"}, "tema"),
        (_mesta, {"theme": "respuestas_generales"}, "tema"),
        (_ensenada, {"theme": "pastos"}, "tema"),
        (_mesta, {"signature": "DIVERSOS-MESTA,688,Exp.5 12345678Z"}, "signatura"),
        (_mesta, {"record_id": None}, "id_ficha"),
        (_mesta, {"locality": "1"}, "localidad"),
        (_mesta, {"url": DESCRIPTION_URL_PREFIX + "1"}, "url"),
        (_ensenada, {"record_id": "1"}, "id_ficha"),
        (_ensenada, {"locality": None}, "localidad"),
        (_ensenada, {"locality": "0"}, "localidad"),
        (_ensenada, {"url": ENSENADA_URL + "?l=5835"}, "url"),
        (_mesta, {"document_date": "1865-13"}, "fecha_documento"),
        (_mesta, {"municipalities": ()}, "municipios"),
        (_mesta, {"municipalities": ("2804",)}, "municipios"),
        (_mesta, {"municipalities": ("28079",)}, "municipios"),
        (_mesta, {"municipalities": ("28043", "28043")}, "municipios"),
        (_mesta, {"municipalities": ("28043", "28019")}, "municipios"),
        (_mesta, {"observations": ("nota",)}, "observaciones"),
        (_mesta, {"observations": ("sin_cotejar", "sin_cotejar")}, "observaciones"),
        (_mesta, {"observations": ("sin_cotejar", "ficha_contradictoria")}, "observaciones"),
        (_mesta, {"licence": "CC BY 4.0"}, "licencia"),
    ],
)
def test_cita_no_valida(build: object, changes: dict[str, object], field: str) -> None:
    assert callable(build)
    with pytest.raises(InvalidArchiveCitationError) as excinfo:
        build(**changes)
    assert str(excinfo.value).startswith(f"{field}:")
    for value in changes.values():
        if isinstance(value, str) and len(value) > 3:
            assert value not in str(excinfo.value)


def test_formato_de_la_cita() -> None:
    assert format_archive_citation(_ensenada()) == (
        "MINISTERIO DE CULTURA, Archivo General de Simancas, AGS_CE_RG_L613_0744 a 0818. "
        "Disponible en: https://pares.cultura.gob.es/catastro/ (localidad 5835) "
        "[consulta: 05/12/2026]"
    )
    assert format_archive_citation(_chancilleria(consulted_on=date(2027, 1, 9))).endswith(
        "PERGAMINOS,CARPETA,170,1. Disponible en: "
        "https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/543283 "
        "[consulta: 09/01/2027]"
    )


def test_catalogo_agrupa_por_fondo_en_orden() -> None:
    catalog = ArchiveCatalog("28043", (_ensenada(), _chancilleria(), _mesta()))
    groups = catalog.by_fund()
    assert list(groups) == list(ARCHIVE_FUNDS)
    assert [c.fund for fund in ARCHIVE_FUNDS for c in groups[fund]] == [
        "mesta",
        "chancilleria",
        "ensenada",
    ]


def test_catalogo_no_valido() -> None:
    with pytest.raises(InvalidArchiveCitationError, match="^municipio: fuera del ámbito$"):
        ArchiveCatalog("28079", ())
    with pytest.raises(InvalidArchiveCitationError, match="no incluye el municipio"):
        ArchiveCatalog("28013", (_mesta(),))


def test_coherencia_de_fichas_compartidas() -> None:
    a = ArchiveCatalog("28043", (_mesta(), _chancilleria()))
    b = ArchiveCatalog(
        "28019", (_chancilleria(observations=("sin_cotejar",), consulted_on=date(2026, 12, 6)),)
    )
    assert shared_citation_problems({"28043": a, "28019": b}) == ()
    c = ArchiveCatalog(
        "28019",
        (_chancilleria(municipalities=("28019", "28043"), document_date="1296"),),
    )
    assert shared_citation_problems({"28043": a, "28019": c}) == (
        "INCOHERENCIA 28019 ficha 1 ↔ 28043: fecha_documento",
        "INCOHERENCIA 28019 ficha 1 ↔ 28043: municipios",
        "INCOHERENCIA 28043 ficha 2 ↔ 28019: fecha_documento",
        "INCOHERENCIA 28043 ficha 2 ↔ 28019: municipios",
    )
    empty = ArchiveCatalog("28019", ())
    assert shared_citation_problems({"28043": a, "28019": empty}) == (
        "INCOHERENCIA 28043 ficha 2 ↔ 28019: falta",
    )
    assert shared_citation_problems({"28043": a}) == ()


def test_modulo_solo_stdlib_y_sin_terminos_de_titularidad() -> None:
    source = Path(archive_citation.__file__).read_text("utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("parcel_intel.") or node.module.startswith(
                "parcel_intel.domain."
            )
    lowered = source.lower()
    assert [term for term in OWNERSHIP_TERMS if term in lowered] == []
