from dataclasses import replace
from datetime import datetime
from fractions import Fraction

import pytest

from parcel_intel.domain.candidate_review import ReviewerRoster
from parcel_intel.domain.indicio_review import (
    IndicioReview,
    IndicioReviewSet,
    reconcile_indicios,
)
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.domain.rule_mining import (
    ACTIVE_RULES,
    TARGET_REJECTED,
    ActiveRule,
    MiningThresholds,
    ReviewAccounting,
    RuleMiningError,
    account_reviews,
    evaluate_active_rule,
    impact_of,
    mine_target,
    stretch_records,
    target_names,
)
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_D,
    INDICIO_AB,
    INE,
    fingerprint_of,
    reviewables,
)
from tests.rule_mining_support import records

AT = "2026-12-03T10:00:00+01:00"
DOUBLE = ReviewerRoster(reviewers=("ana", "bea"))


def _review(
    tramo: str, indicio: str, by: str, status: str = "approved", sha: str | None = "auto"
) -> IndicioReview:
    if sha == "auto":
        sha = fingerprint_of(tramo) if status == "approved" else None
    return IndicioReview(
        tramo_id=tramo,
        indicio=indicio,
        status=status,  # type: ignore[arg-type]
        reviewed_by=by,
        reviewed_at=datetime.fromisoformat(AT),
        indicio_sha256=sha,
        review_note="Motivo." if status == "rejected" else None,
    )


def _account(
    *reviews: IndicioReview,
    roster: ReviewerRoster | None = None,
    transfers: tuple[ReviewTransfer, ...] = (),
) -> ReviewAccounting:
    review_set = IndicioReviewSet(tuple(reviews), roster or ReviewerRoster(), transfers)
    state = reconcile_indicios(INE, reviewables(), review_set)
    accounting = account_reviews(state, review_set)
    assert accounting.read == len(reviews) == accounting.total
    return accounting


# --- CA1: cada revisión en una sola clase -----------------------------------------------


def test_una_decision_vigente_es_unida() -> None:
    result = _account(
        _review(ID_A, INDICIO_AB, "ana"), _review(ID_B, INDICIO_AB, "ana", "rejected")
    )
    assert (result.read, result.united) == (2, 2)


def test_una_aprobacion_con_otra_huella_es_caducada() -> None:
    assert _account(_review(ID_A, INDICIO_AB, "ana", sha="7" * 64)).stale == 1


def test_con_doble_revision_la_primera_no_decide_y_la_discrepancia_es_disputa() -> None:
    first = _account(_review(ID_A, INDICIO_AB, "ana"), roster=DOUBLE)
    assert (first.not_decisive, first.united) == (1, 0)
    dispute = _account(
        _review(ID_A, INDICIO_AB, "ana"),
        _review(ID_A, INDICIO_AB, "bea", "rejected"),
        roster=DOUBLE,
    )
    assert dispute.in_dispute == 2


def test_las_tres_huerfanas_por_motivo() -> None:
    result = _account(
        _review("f1f1f1f1f1f1f1f1", "f2f2f2f2f2f2f2f2", "ana", sha="1" * 64),  # indicio retirado
        _review("f3f3f3f3f3f3f3f3", INDICIO_AB, "ana", sha="1" * 64),  # tramo sustituido
        _review("ffffffffffffffff", "f4f4f4f4f4f4f4f4", "ana", sha="1" * 64),  # id anterior
    )
    assert (
        result.orphan_retired_indicio,
        result.orphan_replaced_stretch,
        result.orphan_previous_id,
    ) == (1, 1, 1)
    assert result.united == 0


def test_un_rechazo_heredado_de_un_origen_absorbido_va_a_unida_heredada() -> None:
    """Lección de #930 y ADR 0133 §6: el tramo unido cuenta como rechazado una vez y la
    revisión de su origen no es huérfana ni unida a la vez."""
    from tests.union_support import (
        ABSORBED_INDICIO,
        ABSORBED_ORIGIN_SHA,
        ABSORBED_TRAMO,
        united_document,
    )

    rejection = _review(
        ABSORBED_TRAMO, ABSORBED_INDICIO, "ana", "rejected", sha=ABSORBED_ORIGIN_SHA
    )
    direct = _review(ID_A, INDICIO_AB, "ana")
    review_set = IndicioReviewSet((rejection, direct), ReviewerRoster())
    state = reconcile_indicios(INE, reviewables(united_document()), review_set)
    result = account_reviews(state, review_set)
    assert (result.read, result.united_inherited, result.united) == (2, 1, 1)
    assert result.orphan_replaced_stretch + result.orphan_retired_indicio == 0
    by_id = {i.tramo_id: i for i in state.indicios}
    assert by_id[ID_D].status == "rejected"
    assert sum(1 for i in state.indicios if i.status == "rejected") == 1  # contado una vez


def test_la_original_de_un_traslado_no_es_huerfana_ni_unida_a_la_vez() -> None:
    old_tramo, old_indicio = "a000000000000001", "c000000000000001"
    transfer = ReviewTransfer(
        "indicios", old_tramo, old_indicio, "1" * 64, ID_A, INDICIO_AB, fingerprint_of(ID_A), 1.0
    )
    original = _review(old_tramo, old_indicio, "ana", sha="1" * 64)
    result = _account(original, transfers=(transfer,))
    assert (result.united_by_transfer, result.united, result.total) == (1, 0, 1)
    assert sum(result.classes()[k] for k in result.classes() if k.startswith("huerfana")) == 0


def test_una_segunda_lectura_de_los_mismos_ficheros_da_el_mismo_recuento() -> None:
    """Las revisiones se comparan por valor: el caso de uso lee los ficheros dos veces."""
    first = (_review(ID_A, INDICIO_AB, "ana"), _review(ID_B, INDICIO_AB, "ana", "rejected"))
    review_set = IndicioReviewSet(first, ReviewerRoster())
    state = reconcile_indicios(INE, reviewables(), review_set)
    again = IndicioReviewSet(tuple(replace(r) for r in first), ReviewerRoster())
    assert all(a is not b and a == b for a, b in zip(first, again.reviews, strict=True))
    assert account_reviews(state, again) == account_reviews(state, review_set)
    assert account_reviews(state, again).united == 2


def test_sin_revisiones_el_recuento_es_cero() -> None:
    assert _account() == ReviewAccounting()


def test_los_recuentos_se_suman() -> None:
    one = ReviewAccounting(read=2, united=1, stale=1)
    assert (one + one).read == 4 and (one + one).total == 4


# --- CA2: señales y objetivos ------------------------------------------------------------


def test_los_calificativos_son_objetivo_y_nunca_senal() -> None:
    names = target_names()
    assert names[0] == TARGET_REJECTED and len(names) == 5
    assert all(not n.startswith("calificativo") for n in ("confianza", "tipo"))
    state = reconcile_indicios(
        INE,
        reviewables(),
        IndicioReviewSet((_review(ID_A, INDICIO_AB, "ana"),), ReviewerRoster()),
    )
    for record in stretch_records(state):
        assert not any("calificativo" in key for key in record.signals)


# --- CA3: umbrales, clases y redundancia --------------------------------------------------


def _rows(
    rejected: dict[str, str], approved: dict[str, str], n_rejected: int, n_approved: int
) -> tuple:  # type: ignore[type-arg]
    return records(
        [("rejected", rejected, ())] * n_rejected + [("approved", approved, ())] * n_approved
    )


def _cond(*pairs: tuple[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple(pairs)


def test_una_condicion_buena_se_propone_con_sus_recuentos() -> None:
    rows = _rows({"confianza": "baja"}, {"confianza": "alta"}, 6, 8)
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    assert (result.cases, result.rest, result.base_rate) == (6, 8, Fraction(3, 7))
    (best,) = result.proposed
    assert best.condition == _cond(("confianza", "baja"))
    assert (best.covers_target, best.covers_rest, best.support) == (6, 0, 6)
    assert best.precision == 1 and result.empty_reason is None


def test_descartes_por_soporte_precision_y_redundancia_cada_condicion_en_una_clase() -> None:
    rows = records(
        [("rejected", {"confianza": "baja", "tipo": "solape"}, ())] * 5
        + [("rejected", {"confianza": "media", "tipo": "solape"}, ())] * 2  # soporte 2 < 5
        + [("approved", {"confianza": "media", "tipo": "solape"}, ())] * 5
        + [("approved", {"confianza": "alta", "tipo": "desplazamiento"}, ())] * 5
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    classes = result.classes
    assert classes[_cond(("confianza", "baja"))] == "propuesta"
    assert classes[_cond(("confianza", "media"))] == "descartada_por_soporte"
    assert classes[_cond(("tipo", "solape"))] == "descartada_por_precision"  # 7 de 17
    assert classes[_cond(("confianza", "alta"))] == "descartada_por_soporte"
    # la conjunción repite la cobertura de `confianza=baja`: redundante
    both = _cond(("confianza", "baja"), ("tipo", "solape"))
    assert classes[both] == "descartada_por_redundancia"
    assert (
        result.discarded_support
        + result.discarded_precision
        + result.discarded_redundancy
        + len(result.proposed)
        == result.evaluated
        == len(classes)
    )


def test_una_conjuncion_que_mejora_a_sus_partes_se_propone() -> None:
    rows = records(
        [("rejected", {"confianza": "baja", "tipo": "solape"}, ())] * 5
        + [("approved", {"confianza": "baja", "tipo": "desplazamiento"}, ())]
        + [("approved", {"confianza": "media", "tipo": "solape"}, ())] * 2
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds(min_precision=Fraction(1, 2)))
    pair = _cond(("confianza", "baja"), ("tipo", "solape"))
    assert result.stats[pair].precision == 1  # 5 de 5 supera a 5 de 6 y a 5 de 7
    assert result.classes[pair] == "propuesta"


def test_una_conjuncion_que_no_supera_estrictamente_a_sus_partes_es_redundante() -> None:
    rows = records(
        [("rejected", {"confianza": "baja", "tipo": "solape"}, ())] * 5
        + [("rejected", {"confianza": "baja", "tipo": "desplazamiento"}, ())] * 2
        + [("approved", {"confianza": "baja", "tipo": "solape"}, ())]
        + [("approved", {"confianza": "alta", "tipo": "solape"}, ())] * 3
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    pair = _cond(("confianza", "baja"), ("tipo", "solape"))
    assert result.stats[pair].support >= 5 and result.stats[pair].precision >= Fraction(3, 4)
    assert result.classes[pair] == "descartada_por_redundancia"  # 5 de 6 no supera 7 de 8
    assert result.classes[_cond(("confianza", "baja"))] == "propuesta"


def test_con_la_misma_cobertura_se_queda_la_de_menos_senales_y_la_primera_del_catalogo() -> None:
    rows = _rows(
        {"confianza": "baja", "tipo": "solape", "muy_corto": "si"},
        {"confianza": "alta", "tipo": "desplazamiento", "muy_corto": "no"},
        6,
        6,
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    proposed = {p.condition for p in result.proposed}
    assert proposed == {
        _cond(("confianza", "baja"))
    }  # tipo=solape y muy_corto=si repiten cobertura
    assert result.classes[_cond(("tipo", "solape"))] == "descartada_por_redundancia"
    assert result.classes[_cond(("muy_corto", "si"))] == "descartada_por_redundancia"


def test_los_valores_sin_dato_y_otro_nunca_forman_condicion() -> None:
    rows = _rows({"confianza": "otro", "longitud": "sin_dato"}, {"confianza": "alta"}, 8, 2)
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    flat = {pair for condition in result.classes for pair in condition}
    assert ("confianza", "otro") not in flat and ("longitud", "sin_dato") not in flat


def test_orden_por_precision_soporte_y_descripcion_y_tope() -> None:
    rows = records(
        [("rejected", {"confianza": "baja", "tipo": "solape"}, ())] * 6
        + [("rejected", {"confianza": "media", "tipo": "desplazamiento"}, ())] * 5
        + [("approved", {"confianza": "media", "tipo": "desplazamiento"}, ())] * 1
        + [("approved", {"confianza": "alta", "tipo": "ausente_en_fuente"}, ())] * 3
    )
    full = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    precisions = [p.precision for p in full.proposed]
    assert precisions == sorted(precisions, reverse=True)
    assert full.proposed[0].condition == _cond(("confianza", "baja"))
    capped = mine_target(TARGET_REJECTED, rows, MiningThresholds(maximum=1))
    assert len(capped.proposed) == 1
    assert capped.truncated == len(full.proposed) - 1 >= 1


def test_descartadas_cercanas_son_las_5_mejores_por_precision_con_soporte() -> None:
    rows = records(
        [("rejected", {"confianza": "baja"}, ())] * 6
        + [("approved", {"confianza": "baja"}, ())] * 4
        + [("approved", {"confianza": "alta"}, ())] * 10
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    assert result.proposed == () and result.empty_reason == "ninguna_supera_umbrales"
    near = result.near_misses
    assert near and near[0].condition == _cond(("confianza", "baja"))
    assert len(near) <= 5 and all(n.support >= 5 for n in near)
    assert [n.precision for n in near] == sorted((n.precision for n in near), reverse=True)


def test_pocos_casos_sale_vacio_sin_fallar() -> None:
    rows = _rows({"confianza": "baja"}, {"confianza": "alta"}, 4, 9)
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    assert result.proposed == () and result.empty_reason == "pocos_casos"
    sin_rechazos = mine_target(
        TARGET_REJECTED, _rows({}, {"confianza": "alta"}, 0, 9), MiningThresholds()
    )
    assert sin_rechazos.empty_reason == "pocos_casos" and sin_rechazos.cases == 0
    vacio = mine_target(TARGET_REJECTED, (), MiningThresholds())
    assert (vacio.cases, vacio.rest, vacio.base_rate) == (0, 0, None)


def test_el_objetivo_calificativo_cuenta_aprobados_con_el_calificativo_vigente() -> None:
    rows = records(
        [("approved", {"confianza": "baja"}, ("desplazado_transitable",))] * 6
        + [("approved", {"confianza": "alta"}, ())] * 3
        + [("rejected", {"confianza": "alta"}, ())] * 3
    )
    result = mine_target("calificativo:desplazado_transitable", rows, MiningThresholds())
    assert (result.cases, result.rest) == (6, 6)
    assert {p.condition for p in result.proposed} == {_cond(("confianza", "baja"))}


def test_los_tramos_no_decididos_no_son_ejemplos() -> None:
    rows = records(
        [("rejected", {"confianza": "baja"}, ())] * 6
        + [("proposed", {"confianza": "baja"}, ())] * 40
        + [("stale", {"confianza": "baja"}, ())] * 4
        + [("approved", {"confianza": "alta"}, ())] * 6
    )
    result = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    assert (result.cases, result.rest) == (6, 6)


def test_es_determinista() -> None:
    rows = _rows({"confianza": "baja", "tipo": "solape"}, {"confianza": "alta"}, 7, 9)
    first = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    second = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    assert first == second


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_support": 0},
        {"maximum": 0},
        {"min_precision": Fraction(0)},
        {"min_precision": Fraction(3, 2)},
    ],
)
def test_umbrales_no_validos(kwargs: dict[str, object]) -> None:
    with pytest.raises(RuleMiningError):
        MiningThresholds(**kwargs)  # type: ignore[arg-type]


# --- CA5: impacto -------------------------------------------------------------------------


def test_impacto_sobre_todos_los_tramos_de_la_entrada() -> None:
    rows = records(
        [("rejected", {"confianza": "baja"}, ())] * 3
        + [("approved", {"confianza": "baja"}, ())] * 2
        + [("proposed", {"confianza": "baja"}, ())] * 4
        + [("en_disputa", {"confianza": "baja"}, ())]
        + [("approved", {"confianza": "alta"}, ())] * 5
    )
    impact = impact_of(_cond(("confianza", "baja")), TARGET_REJECTED, rows)
    assert impact.would_change == 7  # cubiertos y no rechazados: 2 aprobados + 5 pendientes
    assert impact.matching_rejections == 3
    assert impact.lost_approvals == 2
    assert impact.pending_affected == 5


# --- CA7: reglas activas ------------------------------------------------------------------


def test_el_catalogo_de_reglas_activas_trae_cruce_cauce() -> None:
    assert [(r.method, r.story) for r in ACTIVE_RULES] == [("cruce_cauce@1", 1006)]


def test_regla_sin_la_senal_es_no_medible_sin_senal_nunca_se_omite() -> None:
    rows = _rows({"confianza": "baja"}, {"confianza": "alta"}, 6, 6)
    rejected = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    (rule,) = ACTIVE_RULES
    result = evaluate_active_rule(rule, "actual", rows, rejected)
    assert (result.result, result.reason) == ("no_medible", "sin_senal")


def test_regla_que_retira_sin_publicacion_previa_no_es_medible() -> None:
    rows = _rows({"confianza": "baja"}, {"confianza": "alta"}, 6, 6)
    rejected = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    rule = ActiveRule("regla@1", 1, _cond(("confianza", "baja")), removes=True)
    assert evaluate_active_rule(rule, "actual", rows, rejected).reason == "sin_publicacion_previa"
    measured = evaluate_active_rule(rule, "actual", rows, rejected, previous_to=("regla@1",))
    assert measured.result == "salio_como_candidata" and measured.covers_target == 6


def test_regla_medible_descartada_dice_por_que() -> None:
    rows = _rows({"confianza": "baja"}, {"confianza": "alta"}, 3, 6)
    rejected = mine_target(TARGET_REJECTED, rows, MiningThresholds())
    rule = ActiveRule("regla@1", 1, _cond(("confianza", "baja")), removes=False)
    assert evaluate_active_rule(rule, "actual", rows, rejected).result == "descartada_por_soporte"
