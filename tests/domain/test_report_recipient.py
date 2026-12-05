"""Tests del dominio de competencia y destinatarios de los informes (historia #568)."""

import itertools
from dataclasses import replace
from datetime import date
from typing import Any, get_args

import pytest

from parcel_intel.domain.report_recipient import (
    COMPETENCE_AREAS,
    COMPETENCE_PRIORITY,
    COPY_TO_MUNICIPALITY,
    SOURCE_COMPETENCE,
    CompetenceResolutionError,
    InvalidRecipientError,
    Recipient,
    RecipientCatalog,
    RecipientProvenance,
    assign_recipients,
    resolve_competence,
    text_problem,
)
from parcel_intel.domain.trail import SourceKind

PROVENANCE = RecipientProvenance(
    url="https://example.org/sintetica", consulted_on=date(2099, 1, 1), licence="licencia"
)


def _entity(**overrides: Any) -> Recipient:
    fields: dict[str, Any] = {
        "recipient_id": "entidad-vias",
        "kind": "entidad",
        "name": "Entidad sintética",
        "unit": "Unidad sintética",
        "parent_body": "Órgano sintético",
        "competences": ("vias_pecuarias",),
        "municipalities": ("99001", "99002"),
        "provenance": PROVENANCE,
    }
    fields.update(overrides)
    return Recipient(**fields)


def _town(code: str, **overrides: Any) -> Recipient:
    fields: dict[str, Any] = {
        "recipient_id": f"ayto-{code}",
        "kind": "ayuntamiento",
        "name": f"Ayuntamiento de Sintético {code}",
        "unit": None,
        "parent_body": None,
        "competences": ("caminos_municipales",),
        "municipalities": (code,),
        "provenance": PROVENANCE,
    }
    fields.update(overrides)
    return Recipient(**fields)


CATALOG = RecipientCatalog(recipients=(_town("99001"), _entity(), _town("99002")))


# --- Tablas cerradas -----------------------------------------------------------------


def test_la_tabla_cubre_exactamente_las_fuentes_conocidas() -> None:
    # Una SourceKind nueva hace fallar este test: obliga a decidir su competencia y el ADR.
    assert set(SOURCE_COMPETENCE) == set(get_args(SourceKind))
    assert SOURCE_COMPETENCE["ign_red_transporte"] is None
    assert SOURCE_COMPETENCE["via_pecuaria_oficial"] == "vias_pecuarias"


def test_la_prioridad_es_una_permutacion_de_las_areas() -> None:
    assert sorted(COMPETENCE_PRIORITY) == sorted(COMPETENCE_AREAS)
    assert set(COPY_TO_MUNICIPALITY) == set(COMPETENCE_AREAS)
    assert COPY_TO_MUNICIPALITY["caminos_municipales"] is False


def test_la_tabla_es_inmutable() -> None:
    with pytest.raises(TypeError):
        SOURCE_COMPETENCE["catastro_vt"] = None  # type: ignore[index]


# --- resolve_competence --------------------------------------------------------------


def test_prioridad_independiente_del_orden_y_de_repeticiones() -> None:
    sources: list[SourceKind] = list(get_args(SourceKind))
    results = {
        resolve_competence(order[0], list(order[1:]) * 2)
        for order in itertools.permutations(sources)
    }
    assert len(results) == 1
    (only,) = results
    assert only.area == "vias_pecuarias"
    assert only.deciding_source == "via_pecuaria_oficial"
    assert only.considered_sources == tuple(sorted(sources))


def test_la_fuente_decisiva_es_la_menor_de_las_que_dan_el_area() -> None:
    competence = resolve_competence("mtn50_historico", ["planimetria_historica", "catastro_vt"])
    assert competence.deciding_source == "catastro_vt"


def test_una_tabla_de_prueba_con_dph_gana_a_caminos() -> None:
    table = {"catastro_vt": "caminos_municipales", "mtn50_historico": "dominio_publico_hidraulico"}
    competence = resolve_competence("catastro_vt", ["mtn50_historico"], table=table)  # type: ignore[arg-type]
    assert competence.area == "dominio_publico_hidraulico"
    assert competence.deciding_source == "mtn50_historico"


def test_fuente_ausente_de_la_tabla_falla_aunque_otra_decida() -> None:
    table: dict[SourceKind, Any] = {"via_pecuaria_oficial": "vias_pecuarias"}
    with pytest.raises(CompetenceResolutionError) as info:
        resolve_competence("via_pecuaria_oficial", ["catastro_vt"], table=table)
    assert info.value.reason == "fuente_sin_competencia_definida"


def test_solo_fuentes_que_no_deciden_falla() -> None:
    with pytest.raises(CompetenceResolutionError) as info:
        resolve_competence("ign_red_transporte")
    assert info.value.reason == "sin_fuente_con_competencia"


# --- assign_recipients ---------------------------------------------------------------


def test_via_pecuaria_con_copia_al_ayuntamiento() -> None:
    assignment = assign_recipients(resolve_competence("via_pecuaria_oficial"), "99002", CATALOG)
    assert assignment.principal.recipient_id == "entidad-vias"
    assert [r.recipient_id for r in assignment.informative_copies] == ["ayto-99002"]
    assert assignment.municipality_code == "99002"


def test_camino_municipal_sin_copia() -> None:
    assignment = assign_recipients(resolve_competence("catastro_vt"), "99001", CATALOG)
    assert assignment.principal.recipient_id == "ayto-99001"
    assert assignment.informative_copies == ()


def test_sin_destinatario_nombra_area_y_municipio() -> None:
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(resolve_competence("via_pecuaria_oficial"), "99009", CATALOG)
    assert info.value.reason == "sin_destinatario"
    assert "vias_pecuarias" in str(info.value) and "99009" in str(info.value)


def test_falta_el_ayuntamiento_de_la_copia() -> None:
    catalog = RecipientCatalog(recipients=(_entity(), _town("99001")))
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(resolve_competence("via_pecuaria_oficial"), "99002", catalog)
    assert info.value.reason == "sin_destinatario"
    assert "caminos_municipales" in str(info.value)


def test_ambiguo_nunca_elige() -> None:
    catalog = RecipientCatalog(
        recipients=(_entity(), _entity(recipient_id="entidad-bis"), _town("99001"))
    )
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(resolve_competence("via_pecuaria_oficial"), "99001", catalog)
    assert info.value.reason == "destinatario_ambiguo"


def test_copia_que_no_es_ayuntamiento_falla() -> None:
    other = _entity(recipient_id="mancomunidad", competences=("caminos_municipales",), unit=None)
    catalog = RecipientCatalog(recipients=(_entity(), other))
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(resolve_competence("via_pecuaria_oficial"), "99001", catalog)
    assert info.value.reason == "copia_no_es_ayuntamiento"


def test_nunca_el_mismo_destinatario_como_principal_y_copia() -> None:
    both = _entity(competences=("vias_pecuarias", "caminos_municipales"))
    catalog = RecipientCatalog(recipients=(both,))
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(resolve_competence("via_pecuaria_oficial"), "99001", catalog)
    # La copia debe ser un ayuntamiento: la entidad no se repite como copia.
    assert info.value.reason == "copia_no_es_ayuntamiento"


def test_codigo_de_municipio_no_valido() -> None:
    with pytest.raises(InvalidRecipientError):
        assign_recipients(resolve_competence("catastro_vt"), "9900", CATALOG)


# --- Catálogo ------------------------------------------------------------------------


def test_el_catalogo_se_ordena_por_id_y_no_admite_repetidos() -> None:
    assert [r.recipient_id for r in CATALOG.recipients] == [
        "ayto-99001",
        "ayto-99002",
        "entidad-vias",
    ]
    with pytest.raises(InvalidRecipientError, match="id: repetido"):
        RecipientCatalog(recipients=(_entity(), _entity()))


def test_candidatos_por_area_y_municipio() -> None:
    assert CATALOG.candidates_for("vias_pecuarias", "99001") == (_entity(),)
    assert CATALOG.candidates_for("montes_utilidad_publica", "99001") == ()


# --- Validación de Recipient ---------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"recipient_id": "Con-Mayusculas"}, "id"),
        ({"recipient_id": "a" * 65}, "id"),
        ({"kind": "persona"}, "tipo"),
        ({"name": ""}, "nombre"),
        ({"name": " Entidad"}, "nombre"),
        ({"unit": ""}, "unidad"),
        ({"parent_body": "Órgano titular"}, "organo"),
        ({"competences": ()}, "competencias"),
        ({"competences": ("caminos",)}, "competencias"),
        ({"competences": ("vias_pecuarias", "vias_pecuarias")}, "competencias"),
        ({"competences": ("caminos_municipales", "vias_pecuarias")}, "competencias"),
        ({"municipalities": ()}, "municipios"),
        ({"municipalities": ("9900A",)}, "municipios"),
        ({"municipalities": ("99002", "99001")}, "municipios"),
        ({"municipalities": ("99001", "99001")}, "municipios"),
    ],
)
def test_entidad_no_valida(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(InvalidRecipientError) as info:
        _entity(**overrides)
    assert str(info.value).startswith(f"{field}:")


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"competences": ("vias_pecuarias",)}, "competencias"),
        ({"municipalities": ("99001", "99002")}, "municipios"),
        ({"name": "Concejo de Sintético"}, "nombre"),
        ({"name": "Ayuntamiento de "}, "nombre"),
        ({"unit": "Unidad"}, "unidad"),
        ({"parent_body": "Órgano"}, "organo"),
    ],
)
def test_ayuntamiento_no_valido(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(InvalidRecipientError) as info:
        _town("99001", **overrides)
    assert str(info.value).startswith(f"{field}:")


@pytest.mark.parametrize(
    "value",
    [
        "contacto@example.org",
        "Llamar al 918 123 456",
        "+34 612345678",
        "Ver 99999A00109101",
        "https://example.org/?parcela=3",
        "Propietario sintético",
        "A NOMBRE DE alguien",
        "Dueño",
    ],
)
def test_textos_vetados_sin_repetir_el_valor(value: str) -> None:
    assert text_problem(value) is not None
    with pytest.raises(InvalidRecipientError) as info:
        _entity(name=value)
    assert value not in str(info.value)


def test_textos_institucionales_validos() -> None:
    for value in (
        "Comunidad de Madrid",
        "Dirección General de Agricultura, Ganadería y Alimentación",
        "Área de Vías Pecuarias",
        "Ayuntamiento de Villarejo de Salvanés",
        "https://www.comunidad.madrid/node/4928",
        "sin licencia declarada en la página (dato institucional público)",
    ):
        assert text_problem(value) is None


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"url": "http://example.org/"}, "procedencia.url"),
        ({"url": "https://"}, "procedencia.url"),
        ({"url": "https://example.org/a b"}, "procedencia.url"),
        ({"licence": ""}, "procedencia.licencia"),
        ({"consulted_on": "2099-01-01"}, "procedencia.consultado"),
    ],
)
def test_procedencia_no_valida(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(InvalidRecipientError) as info:
        replace(PROVENANCE, **overrides)
    assert str(info.value).startswith(f"{field}:")
