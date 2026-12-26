"""Historia #1090: las huérfanas listadas siguen la cadena de traslados (@3 -> @4 -> @5).
Datos sintéticos."""

import dataclasses
from datetime import UTC, datetime

import pytest

from parcel_intel.application.list_indicio_reviews import MunicipalIndicioReviewListing
from parcel_intel.domain.indicio_review import (
    IndicioReviewSet,
    IndicioReviewState,
    reconcile_indicios,
)
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer, chain_listed_reasons
from tests.application.test_import_indicio_decisions import _prior
from tests.fixtures.campo import INE
from tests.fixtures.indicios_revision import ID_A, reviewables

pytestmark = pytest.mark.acceptance

A3 = "1111111111111111"
B4 = "2222222222222222"
C5 = "3333333333333333"
OLD = "7777777777777777"
SHA = "a" * 64


def _t(origin: str, target: str) -> ReviewTransfer:
    return ReviewTransfer("indicios", origin, OLD, SHA, target, OLD, SHA, 1.0)


def _state(
    ids: tuple[str, ...], transfers: tuple[ReviewTransfer, ...], listed: tuple[str, ...]
) -> IndicioReviewState:
    t9 = datetime(2026, 12, 9, 10, tzinfo=UTC)
    reviews = tuple(dataclasses.replace(_prior("ana", t9), tramo_id=i, indicio=OLD) for i in ids)
    no = tuple(NoTransfer("indicios", i, "sin_pareja") for i in listed)
    return reconcile_indicios(
        INE, reviewables(), IndicioReviewSet(reviews, transfers=transfers, no_transfers=no)
    )


def test_ca1_cadena_a_b_con_b_listado_cuenta_como_listada() -> None:
    """CA1. Una revisión sobre el id A, trasladada A→B en un fichero y con B en `sin_traslado`
    de un fichero posterior, cuenta como huérfana listada (no bloqueante). Vale con cadenas de
    cualquier longitud."""
    state = _state((A3,), (_t(A3, B4), _t(B4, C5)), (C5,))
    assert not state.blocking_orphans()
    assert [(o.review.tramo_id, r) for o, r in state.listed_orphans()] == [(A3, "sin_pareja")]
    assert chain_listed_reasons(
        (_t(A3, B4),), (NoTransfer("indicios", B4, "sin_pareja"),), "indicios"
    ) == {
        A3: "sin_pareja",
        B4: "sin_pareja",
    }


def test_ca2_eslabon_final_sin_listar_sigue_bloqueando() -> None:
    """CA2. Una revisión cuyo eslabón final no está en ningún `sin_traslado` sigue siendo
    huérfana bloqueante."""
    state = _state((A3,), (_t(A3, B4), _t(B4, C5)), ())
    assert [o.review.tramo_id for o in state.blocking_orphans()] == [A3]
    assert not state.listed_orphans()


def test_ca3_aprobacion_caducada_sigue_fallando() -> None:
    """CA3. Una aprobación caducada (huella distinta) sigue fallando igual que hoy."""
    t9 = datetime(2026, 12, 9, 10, tzinfo=UTC)
    stale = dataclasses.replace(_prior("ana", t9), indicio_sha256="b" * 64)
    state = reconcile_indicios(INE, reviewables(), IndicioReviewSet((stale,)))
    assert state.stale_ids() == (ID_A,)
    assert not state.is_current()


def test_ca4_exportar_y_cierre_no_fallan_con_la_cadena_sintetica() -> None:
    """CA4. `exportar-decisiones` (paso `revision-indicios`) y `cierre-piloto` dejan de fallar
    por esas huérfanas (listado con la cadena sintética @3→@4→@5)."""
    state = _state((A3,), (_t(A3, B4), _t(B4, C5)), (C5,))
    listing = MunicipalIndicioReviewListing(INE, "listado", state=state)
    assert not listing.failed
    assert listing.listed_by_reason == (("sin_pareja", 1),)


def test_ca5_misma_logica_de_cadena_que_transfer_problem() -> None:
    """CA5. La misma lógica de cadena es la de `transfer_problem`."""
    from parcel_intel.domain.review_transfer import transfer_problem

    transfers = (_t(A3, B4), _t(B4, C5))
    listed = set(
        chain_listed_reasons(transfers, (NoTransfer("indicios", C5, "sin_pareja"),), "indicios")
    )
    assert transfer_problem(transfers, {}, {A3}, listed) is None
    assert transfer_problem(transfers, {}, {A3}, ()) is not None
