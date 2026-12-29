"""Tabla de ámbito por tandas (historia #963, ADR 0166)."""

from datetime import date

import pytest

from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain.scope import (
    CadastreCodeStatus,
    CadastreMunicipality,
    ScopeBatch,
    ScopeMunicipality,
    ScopeStage,
    UnknownScopeBatchError,
    check_scope,
)

PILOT_INE = ("28043", "28013", "28052", "28019", "28170", "28180", "28157")


def _cadastre(ine: str, code: str | None = None) -> CadastreMunicipality:
    return CadastreMunicipality(
        ine_code=ine,
        cadastre_code=code or ine,
        name=f"Municipio {ine}",
        cadastre_name=f"MUNICIPIO {ine}",
        status=CadastreCodeStatus.VERIFIED,
        evidence="sintética",
    )


def _batch(batch_id: str, stage: ScopeStage = ScopeStage.PUBLISHED) -> ScopeBatch:
    return ScopeBatch(batch_id, stage, date(2026, 12, 24), "test")


def test_la_tabla_de_hoy_es_el_piloto_publicado_y_el_lote_1() -> None:
    assert [b.batch_id for b in scope.SCOPE_BATCHES] == ["piloto", "lote-1"]
    assert scope.published_codes()[: len(PILOT_INE)] == PILOT_INE
    assert scope.batch_codes("lote-1") == ("28040", "28147", "28091")
    assert scope.all_scope_codes() == (*PILOT_INE, "28040", "28147", "28091")
    assert scope.unpublished_codes(PILOT_INE) == ()


def test_busqueda_por_ine_y_tanda_desconocida() -> None:
    assert scope.scope_municipality("28043") is not None
    assert scope.scope_municipality("99999") is None
    with pytest.raises(UnknownScopeBatchError, match="piloto"):
        scope.scope_batch("nada")


def test_unpublished_codes_sin_repetir_y_en_orden_de_entrada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        scope, "SCOPE_BATCHES", (*scope.SCOPE_BATCHES, _batch("b", ScopeStage.PREPARATION))
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_MUNICIPALITIES",
        (
            *scope.SCOPE_MUNICIPALITIES,
            ScopeMunicipality("b", _cadastre("28900")),
            ScopeMunicipality("b", _cadastre("28901")),
        ),
    )
    assert scope.unpublished_codes(["28901", "28043", "28900", "28901"]) == (
        ("28901", "b"),
        ("28900", "b"),
    )


def test_check_scope_acepta_una_tabla_valida() -> None:
    check_scope([_batch("a")], [ScopeMunicipality("a", _cadastre("28001"))])


@pytest.mark.parametrize(
    ("batches", "entries", "fragment"),
    [
        ([_batch("a"), _batch("a")], [ScopeMunicipality("a", _cadastre("28001"))], "repetida"),
        ([_batch("a")], [ScopeMunicipality("zz", _cadastre("28001"))], "no declarada"),
        (
            [_batch("a"), _batch("vacia")],
            [ScopeMunicipality("a", _cadastre("28001"))],
            "vacia no tiene municipios",
        ),
        (
            [_batch("a"), _batch("b")],
            [
                ScopeMunicipality("a", _cadastre("28001")),
                ScopeMunicipality("b", _cadastre("28001")),
            ],
            "INE repetido 28001",
        ),
        (
            [_batch("a")],
            [
                ScopeMunicipality("a", _cadastre("28001", "28777")),
                ScopeMunicipality("a", _cadastre("28002", "28777")),
            ],
            "Catastro repetido 28777",
        ),
    ],
)
def test_check_scope_rechaza_tablas_incoherentes(
    batches: list[ScopeBatch], entries: list[ScopeMunicipality], fragment: str
) -> None:
    with pytest.raises(ValueError, match=fragment):
        check_scope(batches, entries)


def test_id_de_tanda_y_decision_validos() -> None:
    with pytest.raises(ValueError, match="id de tanda"):
        ScopeBatch("Lote 1", ScopeStage.PREPARATION, date(2026, 12, 24), "x")
    with pytest.raises(ValueError, match="decisión"):
        ScopeBatch("lote-1", ScopeStage.PREPARATION, date(2026, 12, 24), " ")


def test_cadastre_codes_reexporta_las_entidades() -> None:
    assert cadastre_codes.CadastreMunicipality is CadastreMunicipality
    assert cadastre_codes.CadastreCodeStatus is CadastreCodeStatus


def _with_review_batch(monkeypatch: pytest.MonkeyPatch, stage: ScopeStage) -> None:
    # Sin el `lote-1` real (en revisión desde #990): el test fija su propia tabla.
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        (
            *(b for b in scope.SCOPE_BATCHES if b.batch_id != "lote-1"),
            ScopeBatch("lote-r", stage, date(2026, 12, 25), "x"),
        ),
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_MUNICIPALITIES",
        (
            *(e for e in scope.SCOPE_MUNICIPALITIES if e.batch_id != "lote-1"),
            ScopeMunicipality("lote-r", _cadastre("28900")),
        ),
    )


def test_las_tandas_en_revision_de_la_tabla_real_no_estan_publicadas() -> None:
    assert ScopeStage.REVIEW.value == "revision"
    for batch_id in scope.review_batch_ids():
        assert scope.scope_batch(batch_id).stage is ScopeStage.REVIEW
        assert not set(scope.review_batch_codes(batch_id)) & set(scope.published_codes())


def test_review_batch_codes_y_ids_solo_de_tandas_en_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_review_batch(monkeypatch, ScopeStage.REVIEW)
    assert scope.review_batch_ids() == ("lote-r",)
    assert scope.review_batch_codes("lote-r") == ("28900",)
    with pytest.raises(scope.ScopeBatchNotInReviewError) as error:
        scope.review_batch_codes("piloto")
    assert error.value.stage is ScopeStage.PUBLISHED
    with pytest.raises(UnknownScopeBatchError):
        scope.review_batch_codes("no-existe")
    # La guarda no cambia: una tanda en revisión sigue sin estar publicada.
    assert scope.unpublished_codes(["28900", "28043"]) == (("28900", "lote-r"),)
    assert "28900" not in scope.published_codes()


def test_una_tanda_en_preparacion_no_es_de_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_review_batch(monkeypatch, ScopeStage.PREPARATION)
    with pytest.raises(scope.ScopeBatchNotInReviewError, match="no está en revisión"):
        scope.review_batch_codes("lote-r")
    assert scope.review_batch_ids() == ()
