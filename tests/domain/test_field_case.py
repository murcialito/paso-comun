"""Tests del dominio de los casos de campo (historia #547, ADR 0125). Fixtures sintéticas."""

from datetime import UTC, datetime

import pytest

from parcel_intel.domain import published_candidate
from parcel_intel.domain.candidate_review import CandidateReviewSet, reconcile
from parcel_intel.domain.field_case import (
    DISCARD_REASONS,
    EXCLUSION_REASONS,
    CollectionSummary,
    FieldCase,
    FieldCaseFile,
    InvalidFieldCaseError,
    candidate_geometry_publishable,
    derive_field_cases,
    field_case_role,
    last_checked_month,
    metric_case_geometry,
    stale_field_cases,
)
from parcel_intel.domain.field_check import (
    CheckedElement,
    FieldCheck,
    FieldCheckSet,
    reconcile_field_checks,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet, reconcile_indicios
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    INDICIO_AB,
    INE,
    fingerprint_of,
    reviewables,
)

SHA = "a" * 64
LINE = MultiLineGeometry((((460000.0, 4436000.0), (460010.5, 4436000.0)),), 25830)
AT = datetime(2026, 12, 1, 10, tzinfo=UTC)


def _summary(positives: int = 0, negatives: int = 0) -> CollectionSummary:
    return CollectionSummary(
        positives,
        negatives,
        tuple((r, 0) for r in EXCLUSION_REASONS),
        tuple((r, 0) for r in DISCARD_REASONS),
    )


def _case(element_id: str = "0123456789abcdef", **changes: object) -> FieldCase:
    values: dict[str, object] = {
        "collection": "candidatos",
        "element_id": element_id,
        "geometry": LINE,
        "label": "positivo",
        "month": "2026-10",
        "role": "revisora",
        "fingerprint": SHA,
    }
    values.update(changes)
    return FieldCase(**values)  # type: ignore[arg-type]


def _check(
    tramo: str,
    alias: str,
    result: str = "comprobado_en_campo",
    month: str = "2026-12",
    sha: str | None = None,
) -> FieldCheck:
    return FieldCheck(
        collection="indicios",
        element_id=tramo,
        result=result,  # type: ignore[arg-type]
        month=month,
        fingerprint=sha if sha is not None else fingerprint_of(tramo),
        checked_by=alias,
        registered_at=AT,
        record_id="0123456789abcdef",
        indicio=INDICIO_AB,
    )


def test_metric_case_geometry_redondea_quita_repetidos_y_abre_lineas() -> None:
    geometry = metric_case_geometry(
        [
            [(1.04, 2.0), (1.0, 2.01), (5.0, 6.0)],  # los dos primeros caen en el mismo punto
            [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)],  # cerrada: se abre
            [(3.0, 3.0), (3.02, 3.0)],  # degenerada al redondear
        ]
    )
    assert geometry == MultiLineGeometry(
        (((1.0, 2.0), (5.0, 6.0)), ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))), 25830
    )
    assert metric_case_geometry([]) is None
    assert metric_case_geometry([[(1.0, 1.0)]]) is None
    assert metric_case_geometry([[(float("nan"), 1.0), (2.0, 2.0)]]) is None


def test_field_case_valida_sin_repetir_valores() -> None:
    assert _case().key == ("candidatos", "0123456789abcdef")
    for changes, reason in (
        ({"label": "dudoso"}, "etiqueta"),
        ({"month": "2026-13"}, "mes"),
        ({"role": "ana"}, "rol"),
        ({"fingerprint": "XYZ"}, "huella"),
        ({"geometry": MultiLineGeometry((((1.25, 1.0), (2.0, 2.0)),), 25830)}, "decimal"),
        ({"geometry": MultiLineGeometry((((1.0, 1.0), (2.0, 2.0)),), 4326)}, "EPSG"),
        ({"geometry": MultiLineGeometry((((1.0, 1.0), (1.0, 1.0)),), 25830)}, "repetidos"),
        ({"geometry": MultiLineGeometry((), 25830)}, "sin líneas"),
    ):
        with pytest.raises(InvalidFieldCaseError, match=reason) as error:
            _case(**changes)
        assert "ana" not in str(error.value) and "XYZ" not in str(error.value)
    with pytest.raises(InvalidFieldCaseError, match="^caso: id"):
        _case("no-es-un-id")


def test_field_case_file_comprueba_orden_unicidad_y_resumen() -> None:
    first, second = _case("0000000000000001"), _case("0000000000000002")
    good = FieldCaseFile(
        INE, (first, second), (("indicios", _summary()), ("candidatos", _summary(2)))
    )
    assert good.collection_summary("candidatos").positives == 2
    with pytest.raises(InvalidFieldCaseError, match="ordenados"):
        FieldCaseFile(INE, (second, first), (("indicios", _summary()), ("candidatos", _summary(2))))
    with pytest.raises(InvalidFieldCaseError, match="repetido"):
        FieldCaseFile(INE, (first, first), (("indicios", _summary()), ("candidatos", _summary(2))))
    with pytest.raises(InvalidFieldCaseError, match="no cuadra"):
        FieldCaseFile(INE, (first,), (("indicios", _summary()), ("candidatos", _summary(2))))
    with pytest.raises(InvalidFieldCaseError, match="municipio"):
        FieldCaseFile("280", (), (("indicios", _summary()), ("candidatos", _summary())))
    with pytest.raises(InvalidFieldCaseError, match="motivos"):
        CollectionSummary(0, 0, (), tuple((r, 0) for r in DISCARD_REASONS))


def test_rol_y_ultimo_mes() -> None:
    assert field_case_role("simple") == field_case_role("doble") == "revisora"
    assert field_case_role("desempate") == "desempate"
    element = CheckedElement(
        "indicios",
        ID_A,
        fingerprint_of(ID_A),
        (
            _check(ID_A, "uno", month="2026-10"),
            _check(ID_A, "dos", "no_comprobable", "2026-11"),
            _check(ID_A, "tres", month="2026-12", sha="e" * 64),
        ),
    )
    assert last_checked_month(element) == "2026-10"
    only_not = CheckedElement(
        "indicios", ID_A, fingerprint_of(ID_A), (_check(ID_A, "dos", "no_comprobable"),)
    )
    assert last_checked_month(only_not) is None


def test_geometria_de_candidato_publicable_lee_las_constantes_en_cada_llamada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = candidatos.candidates()
    assert candidate_geometry_publishable(found["aprobado"])
    assert not candidate_geometry_publishable(found["rechazado"])  # Catastro
    monkeypatch.setattr(published_candidate, "CANDIDATE_PUBLISHABLE_MUNICIPALITIES", {})
    assert not candidate_geometry_publishable(found["aprobado"])


def test_stale_field_cases() -> None:
    case = _case()
    file = FieldCaseFile(INE, (case,), (("indicios", _summary()), ("candidatos", _summary(1))))
    assert stale_field_cases(file, {case.key: SHA}) == ()
    assert stale_field_cases(file, {case.key: "b" * 64}) == (case,)
    assert stale_field_cases(file, {}) == (case,)


def _derive(
    reviews: tuple[IndicioReview, ...], checks: tuple[FieldCheck, ...]
) -> tuple[dict[str, str], list[str]]:
    items = reviewables()
    state = reconcile_indicios(INE, items, IndicioReviewSet(reviews))
    field = reconcile_field_checks(INE, items, None, FieldCheckSet(checks))
    lines = {item.tramo_id: LINE for item in items}
    derivation = derive_field_cases(INE, state, lines, None, field)
    reasons: dict[str, str] = {e.element_id: e.reason for e in derivation.exclusions}
    return reasons, [c.element_id for c in derivation.file.cases]


def _approve(tramo: str, sha: str | None = None) -> IndicioReview:
    return IndicioReview(
        tramo, INDICIO_AB, "approved", "rev-x", AT, sha if sha else fingerprint_of(tramo)
    )


def test_derive_prioridad_de_motivos_y_universo() -> None:
    reasons, cases = _derive(
        (_approve(ID_A), _approve(ID_B, "e" * 64)),
        (_check(ID_A, "uno", "no_comprobable"), _check(ID_A, "dos"), _check(ID_B, "uno")),
    )
    assert cases == [ID_A]  # comprobado + no_comprobable vigentes: manda comprobado
    assert reasons == {ID_B: "revision_caducada"}  # C y D sin nada: no se cuentan

    reasons, cases = _derive(
        (_approve(ID_A), _approve(ID_B)),
        (_check(ID_A, "uno", sha="e" * 64),),
    )
    assert cases == [] and reasons == {ID_A: "sin_campo", ID_B: "sin_comprobar"}


def test_derive_sin_geometria_lineal_va_antes_que_el_campo() -> None:
    items = reviewables()
    state = reconcile_indicios(INE, items, IndicioReviewSet((_approve(ID_A),)))
    field = reconcile_field_checks(INE, items, None, FieldCheckSet(()))
    derivation = derive_field_cases(INE, state, {ID_A: None}, None, field)
    assert [(e.element_id, e.reason) for e in derivation.exclusions] == [
        (ID_A, "sin_geometria_lineal")
    ]


def test_derive_rechaza_otro_municipio() -> None:
    items = reviewables()
    state = reconcile_indicios(INE, items, IndicioReviewSet(()))
    field = reconcile_field_checks(INE, items, None, FieldCheckSet(()))
    candidate_state = reconcile(candidatos.report(), CandidateReviewSet(()))
    with pytest.raises(InvalidFieldCaseError, match="otro municipio"):
        derive_field_cases("28013", state, {}, candidate_state, field)
