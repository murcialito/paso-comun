import copy
from datetime import date
from typing import Any

import pytest

from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import (
    RELATO_SOURCE_POLICIES,
    RELATO_VETOED_TERMS,
    InvalidRelatoError,
    parse_relato,
    relato_fingerprint,
    relato_text_problem,
    select_publishable,
)


def _source(kind: str = "boe") -> dict[str, Any]:
    policy = RELATO_SOURCE_POLICIES[kind]  # type: ignore[index]
    return {
        "tipo": kind,
        "nombre": "Fuente de prueba",
        "url": policy.url_prefixes[0] + "documento",
        "consultado": "2026-12-29",
        "licencia": policy.license,
    }


def _payload() -> dict[str, Any]:
    return {
        "formato": "relato@1",
        "clave": "red",
        "titulo": "Una red",
        "fragmentos": [
            {"tipo": "documentado", "texto": "Texto de prueba.", "fuentes": [_source()]}
        ],
    }


@pytest.mark.parametrize("kind", sorted(RELATO_SOURCE_POLICIES))
def test_cada_tipo_admite_su_licencia_y_prefijo(kind: str) -> None:
    payload = _payload()
    payload["fragmentos"][0]["fuentes"] = [_source(kind)]
    assert parse_relato(payload).fragments[0].sources[0].kind == kind


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tipo", "catastro"),
        ("tipo", "osm"),
        ("tipo", "web"),
        ("licencia", "CC BY-SA 9"),
        ("url", "https://example.org/x"),
        ("url", "http://www.boe.es/x"),
        ("consultado", "29/12/2026"),
    ],
)
def test_fuente_rechazada_sin_repetir_el_valor(field: str, value: str) -> None:
    payload = _payload()
    payload["fragmentos"][0]["fuentes"][0][field] = value
    with pytest.raises(InvalidRelatoError) as caught:
        parse_relato(payload)
    assert caught.value.location == "fragmento 1: fuente 1"
    assert field in caught.value.detail
    assert value not in str(caught.value)


@pytest.mark.parametrize(
    "text",
    [
        "Es ilegal.",
        "La finca de al lado.",
        "Una SOCIEDAD vecina.",
        "Lo guarda el propietario.",
        "Está a nombre de alguien.",
        "Referencia 28043A01200034 del lugar.",
        "Ver <b>aquí</b>.",
        "Ver www.ejemplo.es",
        "Un tramo Por Comprobar.",
        "Hay una intrusion.",
        "Doble  espacio.",
        "Con\u200bcero.",
        "Con\u00a0duro.",
        " Borde.",
    ],
)
def test_texto_hostil(text: str) -> None:
    assert relato_text_problem(text, 600) is not None


@pytest.mark.parametrize("term", RELATO_VETOED_TERMS)
def test_terminos_vetados(term: str) -> None:
    assert relato_text_problem(f"Algo {term.upper()} aquí.", 600) is not None


@pytest.mark.parametrize(
    "text",
    [
        "La vía corta el arroyo.",
        "La valla del apeadero.",
        "Un paraje cerrado entre lomas.",
    ],
)
def test_usos_neutros_no_se_vetan(text: str) -> None:
    assert relato_text_problem(text, 600) is None


def test_corte_no_se_veta_y_la_atribucion_admite_autor() -> None:
    assert relato_text_problem("El camino de la Corte.", 600) is None
    payload = _payload()
    payload["fragmentos"][0]["fuentes"][0]["nombre"] = "Don Domingo de Aguirre, 1775"
    assert parse_relato(payload).fragments[0].sources[0].name.startswith("Don")


@pytest.mark.parametrize(
    ("change", "value"),
    [
        ("fragmentos", []),
        ("titulo", "x" * 81),
        ("clave", "vp-mal"),
        ("formato", "relato@2"),
    ],
)
def test_limites(change: str, value: object) -> None:
    payload = _payload()
    payload[change] = value
    with pytest.raises(InvalidRelatoError):
        parse_relato(payload)


def test_fragmento_sin_fuente_y_con_cinco() -> None:
    for sources in ([], [_source()] * 5):
        payload = _payload()
        payload["fragmentos"][0]["fuentes"] = sources
        with pytest.raises(InvalidRelatoError, match="fragmento 1: campo fuentes"):
            parse_relato(payload)


def test_huella_estable_y_sensible() -> None:
    base = relato_fingerprint(parse_relato(_payload()))
    assert relato_fingerprint(parse_relato(_payload())) == base
    comma = _payload()
    comma["fragmentos"][0]["texto"] = "Texto, de prueba."
    other_source = copy.deepcopy(_payload())
    other_source["fragmentos"][0]["fuentes"][0]["url"] += "2"
    assert relato_fingerprint(parse_relato(comma)) != base
    assert relato_fingerprint(parse_relato(other_source)) != base


def test_select_publishable() -> None:
    relato = parse_relato(_payload())
    mark = TextValidation(date(2027, 1, 2), "u", relato_fingerprint(relato))
    result = select_publishable([relato], {"red": mark}, frozenset())
    assert result.relatos == (relato,)
    assert result.data_date == date(2027, 1, 2)
    stale = TextValidation(date(2027, 1, 2), "u", "0" * 64)
    result = select_publishable([relato], {"red": stale}, frozenset())
    assert (result.relatos, result.unmarked) == ((), ("red",))
    assert result.data_date == date(2026, 12, 29)
    with pytest.raises(InvalidRelatoError, match="sin fichero"):
        select_publishable([relato], {"vp-2800001": mark}, frozenset())
