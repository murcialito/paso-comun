from datetime import datetime

import pytest

from parcel_intel.domain.candidate_review import ReviewerRoster
from parcel_intel.domain.indicio_review import (
    IndicioQualifier,
    IndicioReview,
    IndicioReviewSet,
    IndicioReviewState,
    InvalidIndicioReviewError,
    ReviewedIndicio,
    reconcile_indicios,
)
from parcel_intel.domain.review_transfer import ReviewTransfer
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    fingerprint_of,
    reviewables,
)

DOUBLE = ReviewerRoster(reviewers=("ana", "bea"))


def _review(
    tramo: str,
    indicio: str,
    by: str,
    status: str = "approved",
    at: str = "2026-12-03T10:00:00+01:00",
    sha: str | None = "auto",
    note: str | None = None,
) -> IndicioReview:
    if sha == "auto":
        sha = fingerprint_of(tramo) if status == "approved" else None
    return IndicioReview(
        tramo_id=tramo,
        indicio=indicio,
        status=status,  # type: ignore[arg-type]
        reviewed_by=by,
        reviewed_at=datetime.fromisoformat(at),
        indicio_sha256=sha,
        review_note=note,
    )


def _state(*reviews: IndicioReview, roster: ReviewerRoster | None = None) -> IndicioReviewState:
    return reconcile_indicios(
        INE, reviewables(), IndicioReviewSet(tuple(reviews), roster or ReviewerRoster())
    )


def _by_id(state: IndicioReviewState) -> dict[str, ReviewedIndicio]:
    return {i.tramo_id: i for i in state.indicios}


def test_sin_revisiones_todo_propuesto_en_orden_publicado() -> None:
    state = _state()
    assert [i.tramo_id for i in state.indicios] == [ID_A, ID_B, ID_C, ID_D]
    assert {i.status for i in state.indicios} == {"proposed"}
    assert state.is_current()
    assert state.indicios[0].label.startswith("km 0.0–1.2")
    assert state.indicios[2].label == "sin eje: sin_eje_via_no_pecuaria"


def test_una_aprobacion_vigente_en_transicion_es_simple() -> None:
    state = _state(_review(ID_A, INDICIO_AB, "ana"))
    item = _by_id(state)[ID_A]
    assert (item.status, item.mode) == ("approved", "simple")


def test_dos_aprobaciones_dos_rechazos_y_disputa() -> None:
    state = _state(
        _review(ID_A, INDICIO_AB, "ana"),
        _review(ID_A, INDICIO_AB, "bea", at="2026-12-03T11:00:00+01:00"),
        _review(ID_B, INDICIO_AB, "ana", "rejected", note="No se ve."),
        _review(
            ID_B, INDICIO_AB, "bea", "rejected", note="Tampoco.", at="2026-12-03T11:00:00+01:00"
        ),
        _review(ID_D, INDICIO_D, "ana"),
        _review(ID_D, INDICIO_D, "bea", "rejected", note="Dudoso.", at="2026-12-03T11:00:00+01:00"),
        roster=DOUBLE,
    )
    by_id = _by_id(state)
    assert (by_id[ID_A].status, by_id[ID_A].mode) == ("approved", "doble")
    assert (by_id[ID_B].status, by_id[ID_B].mode) == ("rejected", "doble")
    assert by_id[ID_D].status == "en_disputa"
    assert state.is_current()  # la disputa no caduca


def test_desempate_posterior_con_nota() -> None:
    state = _state(
        _review(ID_D, INDICIO_D, "ana"),
        _review(ID_D, INDICIO_D, "bea", "rejected", note="Dudoso.", at="2026-12-03T11:00:00+01:00"),
        _review(ID_D, INDICIO_D, "murcialito", note="Decido.", at="2026-12-04T09:00:00+01:00"),
        roster=DOUBLE,
    )
    item = _by_id(state)[ID_D]
    assert (item.status, item.mode) == ("approved", "desempate")


def test_una_sola_con_doble_obligatoria_sigue_propuesta() -> None:
    state = _state(_review(ID_A, INDICIO_AB, "ana"), roster=DOUBLE)
    assert _by_id(state)[ID_A].status == "proposed"


def test_aprobacion_con_otra_huella_caduca() -> None:
    state = _state(_review(ID_A, INDICIO_AB, "ana", sha="0" * 64))
    item = _by_id(state)[ID_A]
    assert item.status == "stale"
    assert item.stale_approvals()[0].indicio_sha256 == "0" * 64
    assert state.stale_ids() == (ID_A,)
    assert not state.is_current()


def test_huerfana_id_anterior_nombra_el_tramo_que_lo_resuelve() -> None:
    old = "ffffffffffffffff"  # está en ids_anteriores de ID_D
    state = _state(_review(old, INDICIO_D, "ana", sha="1" * 64))
    (orphan,) = state.orphans
    assert (orphan.reason, orphan.related) == ("id_anterior", (ID_D,))
    assert not state.is_current()


def test_huerfana_tramo_sustituido_lista_los_tramos_actuales_del_indicio() -> None:
    state = _state(_review("9999999999999999", INDICIO_AB, "ana", sha="1" * 64))
    (orphan,) = state.orphans
    assert (orphan.reason, orphan.related) == ("tramo_sustituido", (ID_A, ID_B))


def test_huerfana_indicio_retirado() -> None:
    state = _state(_review("8888888888888888", "7777777777777777", "ana", sha="1" * 64))
    (orphan,) = state.orphans
    assert (orphan.reason, orphan.related) == ("indicio_retirado", ())


def test_una_huerfana_no_se_traslada_a_otro_tramo() -> None:
    state = _state(_review("9999999999999999", INDICIO_AB, "ana", sha="1" * 64))
    assert {i.status for i in state.indicios} == {"proposed"}


def test_indicio_que_no_coincide_con_el_tramo_publicado_falla_sin_valores() -> None:
    with pytest.raises(InvalidIndicioReviewError) as error:
        _state(_review(ID_A, INDICIO_D, "ana"))
    assert str(error.value) == f"{ID_A}: indicio no coincide con el tramo publicado"


def test_mismo_revisor_dos_veces_falla() -> None:
    with pytest.raises(InvalidIndicioReviewError, match="reviewed_by repetido"):
        _state(_review(ID_A, INDICIO_AB, "Ana"), _review(ID_A, INDICIO_AB, "ana"))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"tramo_id": "nada"}, "revisión: tramo no cumple"),
        ({"indicio": "nada"}, f"{ID_A}: indicio no cumple"),
        ({"indicio_sha256": None}, "necesita huella_sha256"),
        ({"indicio_sha256": "ABC"}, "64 hex"),
        ({"reviewed_at": datetime(2026, 12, 3)}, "zona horaria"),
        ({"reviewed_by": "no valido!"}, "reviewed_by"),
        ({"review_note": "contiene 28043A12345678"}, "review_note"),
    ],
)
def test_revision_invalida(kwargs: dict[str, object], message: str) -> None:
    base: dict[str, object] = {
        "tramo_id": ID_A,
        "indicio": INDICIO_AB,
        "status": "approved",
        "reviewed_by": "ana",
        "reviewed_at": datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        "indicio_sha256": "a" * 64,
    }
    base.update(kwargs)
    with pytest.raises(InvalidIndicioReviewError, match=message) as error:
        IndicioReview(**base)  # type: ignore[arg-type]
    for value in ("nada", "no valido!", "28043A12345678"):
        assert value not in str(error.value)


def test_rechazo_sin_nota_falla() -> None:
    with pytest.raises(InvalidIndicioReviewError, match="necesita review_note"):
        IndicioReview(
            tramo_id=ID_A,
            indicio=INDICIO_AB,
            status="rejected",
            reviewed_by="ana",
            reviewed_at=datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        )


# --- Historia #759 (ADR 0133 §6 y §7): rechazos heredados de los orígenes de un tramo unido ---


def _united(*reviews: IndicioReview) -> IndicioReviewState:
    from tests.union_support import united_document

    return reconcile_indicios(
        INE, reviewables(united_document()), IndicioReviewSet(tuple(reviews), ReviewerRoster())
    )


def test_759_un_rechazo_sobre_el_origen_absorbido_cuenta_y_no_es_huerfano() -> None:
    from tests.union_support import ABSORBED_INDICIO, ABSORBED_ORIGIN_SHA, ABSORBED_TRAMO

    rejection = _review(
        ABSORBED_TRAMO, ABSORBED_INDICIO, "ana", "rejected", sha=ABSORBED_ORIGIN_SHA, note="Visto."
    )
    state = _united(rejection)
    united = _by_id(state)[ID_D]
    assert united.status == "rejected" and united.mode == "simple"
    assert united.inherited == (rejection,) and united.used == (rejection,)
    assert not united.origin_conflict
    assert state.orphans == ()


def test_759_un_rechazo_con_otro_indicio_queda_huerfano_como_hoy() -> None:
    from tests.union_support import ABSORBED_TRAMO

    rejection = _review(ABSORBED_TRAMO, INDICIO_AB, "ana", "rejected", note="Visto.")
    state = _united(rejection)
    assert _by_id(state)[ID_D].status == "proposed"
    (orphan,) = state.orphans
    assert orphan.reason == "id_anterior" and orphan.related == (ID_D,)


def test_759_una_aprobacion_de_otro_origen_es_huerfana_y_marca_conflicto() -> None:
    from tests.union_support import (
        ABSORBED_INDICIO,
        ABSORBED_ORIGIN_SHA,
        ABSORBED_TRAMO,
        KEPT_ORIGIN_SHA,
    )

    rejection = _review(ID_D, INDICIO_D, "ana", "rejected", sha=KEPT_ORIGIN_SHA, note="Visto.")
    approval = _review(ABSORBED_TRAMO, ABSORBED_INDICIO, "bea", sha=ABSORBED_ORIGIN_SHA)
    state = _united(rejection, approval)
    united = _by_id(state)[ID_D]
    assert united.status == "rejected"
    assert united.origin_conflict
    (orphan,) = state.orphans
    assert orphan.review == approval and orphan.reason == "id_anterior"
    assert not state.is_current()


def test_759_por_persona_vale_la_mas_reciente_y_en_empate_la_directa() -> None:
    from tests.union_support import ABSORBED_INDICIO, ABSORBED_TRAMO

    old = "2026-12-03T10:00:00+01:00"
    new = "2026-12-04T10:00:00+01:00"
    inherited = _review(ABSORBED_TRAMO, ABSORBED_INDICIO, "ana", "rejected", at=new, note="Visto.")
    direct = _review(ID_D, INDICIO_D, "ana", at=old)
    united = _by_id(_united(inherited, direct))[ID_D]
    assert united.reviews == (inherited,) and united.status == "rejected"
    direct_same = _review(ID_D, INDICIO_D, "ana", at=new)
    united = _by_id(_united(inherited, direct_same))[ID_D]
    assert united.reviews == (direct_same,) and united.inherited == ()
    assert united.status == "approved"


# --- Historia #760: calificativo «estrechamiento: requiere deslinde» -------------------------

_Q: IndicioQualifier = "estrechamiento_requiere_deslinde"


def _qualified(tramo: str, indicio: str, by: str, **kwargs: object) -> IndicioReview:
    from dataclasses import replace

    return replace(_review(tramo, indicio, by, **kwargs), qualifiers=(_Q,))  # type: ignore[arg-type]


def test_760_calificativo_solo_en_aprobaciones_de_la_lista_cerrada() -> None:
    from dataclasses import replace

    approved = _review(ID_A, INDICIO_AB, "ana")
    assert replace(approved, qualifiers=(_Q,)).qualifiers == (_Q,)
    rejected = _review(ID_A, INDICIO_AB, "ana", status="rejected", note="Motivo de prueba.")
    for bad, reason in (
        ((_Q,), "solo con una revisión aprobado"),
        (("otro",), None),
        ((_Q, _Q), None),
    ):
        base = rejected if reason else approved
        with pytest.raises(InvalidIndicioReviewError) as caught:
            replace(base, qualifiers=bad)  # type: ignore[arg-type]
        assert "otro" not in str(caught.value)


def test_760_cuenta_y_lista_solo_aprobaciones_vigentes() -> None:
    stale = _qualified(ID_B, INDICIO_AB, "ana", sha="0" * 64)
    state = _state(_qualified(ID_A, INDICIO_AB, "ana"), stale, _review(ID_D, INDICIO_D, "ana"))
    assert state.count_qualifier(_Q) == 1
    assert [i.tramo_id for i in state.with_qualifier(_Q)] == [ID_A]
    by_id = _by_id(state)
    assert by_id[ID_B].qualifiers == () and by_id[ID_D].qualifiers == ()
    assert by_id[ID_C].qualifiers == ()


def test_760_doble_revision_basta_con_una_aprobacion_con_calificativo() -> None:
    state = _state(
        _qualified(ID_A, INDICIO_AB, "ana"),
        _review(ID_A, INDICIO_AB, "bea", at="2026-12-03T11:00:00+01:00"),
        roster=DOUBLE,
    )
    item = _by_id(state)[ID_A]
    assert item.status == "approved" and item.qualifiers == (_Q,)


# --- Historia #820: calificativos informativos y prioridad baja ------------------------------


def test_820_los_informativos_van_al_final_con_el_resto_en_su_orden() -> None:
    from dataclasses import replace

    a = replace(_review(ID_A, INDICIO_AB, "ana"), qualifiers=("desplazado_transitable",))
    b = replace(_review(ID_B, INDICIO_AB, "ana"), qualifiers=("estrechamiento_requiere_deslinde",))
    state = _state(a, b)
    assert [i.tramo_id for i in state.by_priority()] == [ID_B, ID_C, ID_D, ID_A]
    assert _by_id(state)[ID_A].is_low_priority and not _by_id(state)[ID_B].is_low_priority


def test_820_una_aprobacion_caducada_no_baja_la_prioridad() -> None:
    from dataclasses import replace

    stale = replace(
        _review(ID_A, INDICIO_AB, "ana", sha="0" * 64), qualifiers=("acceso_dificil_sin_ocupacion",)
    )
    state = _state(stale)
    assert [i.tramo_id for i in state.by_priority()] == [ID_A, ID_B, ID_C, ID_D]


# -- Traslados (historia #847, ADR 0148) ------------------------------------------------------

OLD_TRAMO, OLD_INDICIO = "a000000000000001", "c000000000000001"


def _moved(target_id: str = ID_A, target_indicio: str = INDICIO_AB) -> ReviewTransfer:
    return ReviewTransfer(
        "indicios", OLD_TRAMO, OLD_INDICIO, "1" * 64, target_id, target_indicio,
        fingerprint_of(target_id) if target_id in (ID_A, ID_B, ID_C, ID_D) else "2" * 64, 1.0,
    )  # fmt: skip


def _old(status: str = "approved", sha: str | None = "1" * 64) -> IndicioReview:
    return _review(
        OLD_TRAMO, OLD_INDICIO, "ana", status=status, sha=sha,
        note="Motivo." if status == "rejected" else None,
    )  # fmt: skip


def _with(*reviews: IndicioReview, transfers: tuple[ReviewTransfer, ...]) -> IndicioReviewState:
    return reconcile_indicios(
        INE, reviewables(), IndicioReviewSet(tuple(reviews), transfers=transfers)
    )


def test_traslado_vigente_aprueba_el_destino_y_no_deja_huerfana() -> None:
    state = _with(_old(), transfers=(_moved(),))
    item = _by_id(state)[ID_A]
    assert item.status == "approved" and len(item.transferred) == 1
    assert item.transferred[0].tramo_id == ID_A and item.transferred[0].reviewed_by == "ana"
    assert state.orphans == ()


def test_aprobacion_caducada_en_el_origen_no_viaja_y_sigue_huerfana() -> None:
    state = _with(_old(sha="7" * 64), transfers=(_moved(),))
    assert _by_id(state)[ID_A].status == "proposed"
    assert [o.review.tramo_id for o in state.orphans] == [OLD_TRAMO]


def test_rechazo_viaja_con_su_nota_aunque_no_tenga_huella() -> None:
    state = _with(_old("rejected", sha=None), transfers=(_moved(),))
    item = _by_id(state)[ID_A]
    assert item.status == "rejected" and item.used[0].review_note == "Motivo."


def test_destino_no_publicado_deja_la_original_huerfana() -> None:
    state = _with(_old(), transfers=(_moved("f000000000000001", "f000000000000001"),))
    assert [o.review.tramo_id for o in state.orphans] == [OLD_TRAMO]


def test_indicio_de_destino_distinto_del_publicado_falla_sin_valores() -> None:
    with pytest.raises(InvalidIndicioReviewError) as error:
        _with(_old(), transfers=(_moved(ID_A, "f000000000000001"),))
    assert "f000000000000001" not in str(error.value)


def test_huerfana_listada_en_sin_traslado_no_bloquea_pero_la_no_listada_si() -> None:
    """Enmienda del ADR 0148 §4 (2026-12-23), ampliada a indicios (#935)."""
    from parcel_intel.domain.review_transfer import NoTransfer

    gone, other = "8888888888888888", "9999999999999999"
    reviews = (
        _review(gone, "7777777777777777", "ana", sha="a" * 64),
        _review(other, "7777777777777777", "ana", sha="a" * 64),
    )
    listed = NoTransfer("indicios", gone, "sin_pareja")
    state = reconcile_indicios(
        INE, reviewables(), IndicioReviewSet(reviews, ReviewerRoster(), (), (listed,))
    )
    assert [(o.review.tramo_id, why) for o, why in state.listed_orphans()] == [(gone, "sin_pareja")]
    assert [o.review.tramo_id for o in state.blocking_orphans()] == [other]
    assert not state.is_current()
    only_listed = reconcile_indicios(
        INE, reviewables(), IndicioReviewSet(reviews[:1], ReviewerRoster(), (), (listed,))
    )
    assert only_listed.is_current() and len(only_listed.orphans) == 1


# -- Motivo de rechazo de lista cerrada (historia #1047) ----------------------------------------


def test_1047_el_motivo_solo_vale_con_un_rechazo_y_de_la_lista() -> None:
    from dataclasses import replace

    from parcel_intel.domain.indicio_review import (
        INDICIO_REJECTION_REASONS,
        rejection_reason_problem,
    )

    rechazo = _review(ID_A, INDICIO_AB, "ana", status="rejected", sha=None, note="Motivo.")
    assert rechazo.rejection_reason is None  # los rechazos de antes siguen valiendo
    for reason in INDICIO_REJECTION_REASONS:
        assert replace(rechazo, rejection_reason=reason).rejection_reason == reason
    with pytest.raises(InvalidIndicioReviewError, match="fuera de la lista cerrada"):
        replace(rechazo, rejection_reason="Cruza la finca")  # type: ignore[arg-type]
    aprobada = _review(ID_A, INDICIO_AB, "ana")
    with pytest.raises(InvalidIndicioReviewError, match="solo con una revisión rechazado"):
        replace(aprobada, rejection_reason="otro")
    assert rejection_reason_problem(None, False) is None
    assert rejection_reason_problem("otro", True) is None
    assert rejection_reason_problem(3, True) == "motivo fuera de la lista cerrada"


def test_1047_el_traslado_copia_el_motivo_con_la_revision_entera() -> None:
    from dataclasses import replace

    old = replace(_old("rejected", None), rejection_reason="cruce_de_cauce")
    state = _with(old, transfers=(_moved(),))
    copy = _by_id(state)[ID_A].transferred[0]
    assert copy.tramo_id == ID_A and copy.rejection_reason == "cruce_de_cauce"
