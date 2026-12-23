"""Revisión de candidatos a corte en el dominio (historia #168). Datos sintéticos."""

import dataclasses
from datetime import UTC, date, datetime
from typing import Any

import pytest

from parcel_intel.domain.candidate_review import (
    CANDIDATE_TIEBREAKERS,
    MAX_NOTE_LENGTH,
    TRANSITION,
    CandidateFingerprints,
    CandidateQualifier,
    CandidateReview,
    CandidateReviewSet,
    InvalidCandidateReviewError,
    ReviewedCandidate,
    ReviewerRoster,
    StaleCandidateApprovalError,
    candidate_fingerprint,
    check_candidate_approvals_current,
    fingerprints_of,
    is_provisional_review,
    reconcile,
    resolve_reviews,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.geometry import MultiLineGeometry
from tests.fixtures.candidatos_revision import generar

WHEN = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
CANDIDATES = generar.candidates()
APPROVED = CANDIDATES["aprobado"]
CID = APPROVED.candidate_id


def _approved(candidate: CutCandidate = APPROVED, **changes: Any) -> CandidateReview:
    review = CandidateReview(
        candidate.candidate_id,
        "approved",
        reviewed_by="revisora",
        reviewed_at=WHEN,
        candidate_sha256=candidate_fingerprint(candidate),
    )
    return dataclasses.replace(review, **changes) if changes else review


# -- CandidateReview -------------------------------------------------------------------


def test_revisiones_validas() -> None:
    CandidateReview(CID, "proposed")
    CandidateReview(CID, "proposed", review_note="Pendiente de imágenes.")
    _approved()
    _approved(review_note="Visto con la ortofoto.")
    CandidateReview(CID, "rejected", reviewed_by="r", reviewed_at=WHEN, review_note="Se ve.")
    CandidateReview(
        CID,
        "rejected",
        reviewed_by="r",
        reviewed_at=WHEN,
        review_note="Se ve.",
        candidate_sha256="f" * 64,
    )


@pytest.mark.parametrize("candidate_id", ["", "ABCDEF0123456789", "abc", "g" * 16, "a" * 17])
def test_id_no_valido_no_se_repite_en_el_mensaje(candidate_id: str) -> None:
    with pytest.raises(InvalidCandidateReviewError) as error:
        CandidateReview(candidate_id, "proposed")
    assert str(error.value).startswith("revisión:")
    if candidate_id:
        assert candidate_id not in str(error.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"reviewed_by": None},
        {"reviewed_by": "-mal"},
        {"reviewed_at": None},
        {"reviewed_at": datetime(2026, 11, 28, 10, 0)},
        {"candidate_sha256": None},
        {"candidate_sha256": "A" * 64},
        {"status": "otro"},
    ],
)
def test_aprobado_incompleto(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidCandidateReviewError) as error:
        _approved(**changes)
    assert str(error.value).startswith(f"{CID}:")


@pytest.mark.parametrize(
    "changes",
    [
        {"reviewed_by": None},
        {"reviewed_at": None},
        {"review_note": None},
        {"review_note": " "},
        {"candidate_sha256": "corto"},
    ],
)
def test_rechazado_incompleto(changes: dict[str, Any]) -> None:
    base = CandidateReview(CID, "rejected", reviewed_by="r", reviewed_at=WHEN, review_note="n")
    with pytest.raises(InvalidCandidateReviewError, match=CID):
        dataclasses.replace(base, **changes)


@pytest.mark.parametrize(
    "changes",
    [{"reviewed_by": "r"}, {"reviewed_at": WHEN}, {"candidate_sha256": "0" * 64}],
)
def test_propuesto_no_admite_datos_de_revision(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidCandidateReviewError, match="propuesto"):
        dataclasses.replace(CandidateReview(CID, "proposed"), **changes)


@pytest.mark.parametrize(
    ("note", "secret"),
    [
        ("x" * (MAX_NOTE_LENGTH + 1), "x" * (MAX_NOTE_LENGTH + 1)),
        ("Junto a 99999A00109102", "99999A00109102"),
        ("ver https://example.invalid/?poligono=9", "poligono=9"),
        ("Parece una USURPACION", "USURPACION"),
        ("Lo cerró el titular", "titular"),
        ("", ""),
    ],
)
def test_nota_no_valida_sin_repetir_el_valor(note: str, secret: str) -> None:
    with pytest.raises(InvalidCandidateReviewError) as error:
        CandidateReview(CID, "proposed", review_note=note)
    if secret:
        assert secret not in str(error.value)


def test_nota_de_500_caracteres_vale() -> None:
    CandidateReview(CID, "proposed", review_note="x" * MAX_NOTE_LENGTH)


# -- Huella ------------------------------------------------------------------------------


def test_huella_64_hex_y_estable() -> None:
    fingerprint = candidate_fingerprint(APPROVED)
    assert len(fingerprint) == 64 and set(fingerprint) <= set("0123456789abcdef")
    assert candidate_fingerprint(dataclasses.replace(APPROVED)) == fingerprint


def _changed(**changes: Any) -> CutCandidate:
    return dataclasses.replace(APPROVED, **changes)


@pytest.mark.parametrize(
    "variant",
    [
        _changed(confidence=0.51),
        _changed(evidence=(Measurement("longitud_tramo_m", 1.0, "m"),)),
        _changed(signals=(dataclasses.replace(APPROVED.signals[0], no_data_fraction=0.1),)),
        _changed(
            subject=dataclasses.replace(
                APPROVED.subject,
                source=dataclasses.replace(APPROVED.subject.source, data_date=date(2020, 1, 1)),
            )
        ),
        _changed(subject=dataclasses.replace(APPROVED.subject, trail_id="VP-OTRO")),
        _changed(
            stretch=MultiLineGeometry(
                ((APPROVED.stretch.lines[0][0], (460200.0, 4436000.01)),), 25830
            )
        ),
    ],
)
def test_la_huella_cambia_con_lo_que_se_juzga(variant: CutCandidate) -> None:
    assert candidate_fingerprint(variant) != candidate_fingerprint(APPROVED)


def test_la_huella_no_cambia_con_procedencia_ni_registros_base_ni_ruido_bajo_redondeo() -> None:
    later = dataclasses.replace(
        APPROVED.subject.source.provenance, url="https://example.invalid/otra"
    )
    variants = [
        _changed(discrepancy_ids=("ffffffffffffffff",)),
        _changed(
            subject=dataclasses.replace(
                APPROVED.subject,
                source=dataclasses.replace(APPROVED.subject.source, provenance=later),
            )
        ),
        _changed(signals=(dataclasses.replace(APPROVED.signals[0], provenance=()),)),
        _changed(confidence=0.5000001),
    ]
    for variant in variants:
        assert candidate_fingerprint(variant) == candidate_fingerprint(APPROVED)


# -- reconcile ---------------------------------------------------------------------------


def test_reconcile_estados_huerfanas_y_orden() -> None:
    report = generar.report()
    stale = generar.stale_variant(CANDIDATES["caducado"])
    reviews = [
        _approved(),
        CandidateReview(
            CANDIDATES["rechazado"].candidate_id,
            "rejected",
            reviewed_by="r",
            reviewed_at=WHEN,
            review_note="Se ve.",
        ),
        CandidateReview(CANDIDATES["propuesto"].candidate_id, "proposed"),
        _approved(stale),
        CandidateReview("0" * 16, "proposed"),
    ]
    state = reconcile(report, list(reversed(reviews)))
    by_id = {item.candidate.candidate_id: item for item in state.candidates}
    assert [c.candidate.candidate_id for c in state.candidates] == sorted(by_id)
    assert by_id[CID].status == "approved"
    assert by_id[CANDIDATES["rechazado"].candidate_id].status == "rejected"
    assert by_id[CANDIDATES["propuesto"].candidate_id].status == "proposed"
    assert by_id[CANDIDATES["caducado"].candidate_id].status == "stale"
    assert by_id[CANDIDATES["sin_revision"].candidate_id].reviews == ()
    assert by_id[CANDIDATES["sin_revision"].candidate_id].used == ()
    assert by_id[CANDIDATES["sin_revision"].candidate_id].status == "proposed"
    assert [o.candidate_id for o in state.orphans] == ["0" * 16]
    assert state.stale_ids() == (CANDIDATES["caducado"].candidate_id,)
    assert state.approved() == (APPROVED,)
    assert not state.is_current()
    with pytest.raises(StaleCandidateApprovalError) as error:
        check_candidate_approvals_current(state)
    assert error.value.stale_ids == (CANDIDATES["caducado"].candidate_id,)
    assert error.value.orphan_ids == ("0" * 16,)


def test_reconcile_vigente_y_vacio() -> None:
    state = reconcile(generar.report(), [_approved()])
    assert state.is_current()
    check_candidate_approvals_current(state)
    empty = reconcile(dataclasses.replace(generar.report(), candidates=()), [])
    assert empty.candidates == () and empty.orphans == () and empty.is_current()


def test_rechazado_no_caduca() -> None:
    rejected = CandidateReview(
        CID,
        "rejected",
        reviewed_by="r",
        reviewed_at=WHEN,
        review_note="n",
        candidate_sha256="f" * 64,
    )
    assert reconcile(generar.report(), [rejected]).is_current()


def test_reconcile_rechaza_ids_repetidos() -> None:
    with pytest.raises(InvalidCandidateReviewError, match=f"{CID}: candidate_id repetido"):
        reconcile(generar.report(), [_approved(), CandidateReview(CID, "proposed")])


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Aprobación provisional de prueba", True),
        ("PROVISIONAL", True),
        ("revisión De Prueba", True),
        ("Comparado con la ortofoto: el trazado no se distingue.", False),
        ("", False),
        (None, False),
    ],
)
def test_is_provisional_review(note: str | None, expected: bool) -> None:
    assert is_provisional_review(note) is expected


# -- Doble revisión (historia #237) ------------------------------------------------------


def _by(user: str, status: str = "approved", **changes: Any) -> CandidateReview:
    review = _approved(reviewed_by=user, origin="por_revisora")
    if status == "rejected":
        review = dataclasses.replace(
            review, status="rejected", candidate_sha256=None, review_note="Se ve."
        )
    return dataclasses.replace(review, **changes) if changes else review


DOUBLE = ReviewerRoster(("revisora-a", "revisora-b"))


def _one(*reviews: CandidateReview, roster: ReviewerRoster = DOUBLE) -> ReviewedCandidate:
    state = reconcile(generar.report(), CandidateReviewSet(reviews, roster))
    return next(c for c in state.candidates if c.candidate.candidate_id == CID)


def test_origen_por_revisora_no_admite_propuesto_ni_origen_desconocido() -> None:
    with pytest.raises(InvalidCandidateReviewError, match="no puede ser propuesto"):
        CandidateReview(CID, "proposed", origin="por_revisora")
    with pytest.raises(InvalidCandidateReviewError, match="origen de revisión desconocido"):
        CandidateReview(CID, "proposed", origin="otro")  # type: ignore[arg-type]
    assert CandidateReview(CID, "proposed").origin == "heredada"


@pytest.mark.parametrize(
    ("reviewers", "expected"),
    [
        (("revisora-a", "-mal"), "la revisora 2 no es un usuario de GitHub válido"),
        (("revisora-a", 7), "la revisora 2 no es un usuario de GitHub válido"),
        (("Revisora-A", "revisora-a"), "la revisora 2 está repetida"),
        (["revisora-a"], "debe ser una lista"),
    ],
)
def test_revisoras_no_validas(reviewers: Any, expected: str) -> None:
    with pytest.raises(InvalidCandidateReviewError, match=expected) as error:
        ReviewerRoster(reviewers)
    assert str(error.value).startswith("revisoras: ")
    assert "mal" not in str(error.value) and "Revisora-A" not in str(error.value)


def test_revisoras_fecha_y_regimen() -> None:
    assert not TRANSITION.double_required()
    assert not ReviewerRoster(("revisora-a",)).double_required()
    assert DOUBLE.double_required()
    assert ReviewerRoster((), date(2026, 12, 1)).effective_from == date(2026, 12, 1)
    with pytest.raises(InvalidCandidateReviewError, match="vigente_desde"):
        ReviewerRoster((), datetime(2026, 12, 1, tzinfo=UTC))  # datetime es un date
    assert CandidateReviewSet() == CandidateReviewSet((), TRANSITION)


def test_tabla_de_resolucion() -> None:
    later = WHEN.replace(hour=12)
    old = "e" * 64
    assert (_one().status, _one().used, _one().mode) == ("proposed", (), None)
    assert _one(CandidateReview(CID, "proposed")).status == "proposed"
    assert (_one(_by("a"), roster=TRANSITION).mode, _one(_by("a")).status) == (
        "simple",
        "proposed",
    )
    assert _one(_by("a", candidate_sha256=old)).status == "stale"
    assert _one(_by("a"), _by("b")).mode == "doble"
    assert _one(_by("a"), _by("b", candidate_sha256=old)).status == "stale"
    assert _one(_by("a", "rejected"), _by("b", "rejected")).mode == "doble"
    disputed = _one(_by("a", candidate_sha256=old), _by("b", "rejected"))
    assert (disputed.status, disputed.mode, len(disputed.used)) == ("en_disputa", None, 2)
    tiebreak = _one(
        _by("a"), _by("b", "rejected"), _by("Murcialito", reviewed_at=later, review_note="Visto.")
    )
    assert (tiebreak.status, tiebreak.mode) == ("approved", "desempate")
    # La nota es opcional en las dos primeras y obligatoria en la de desempate.
    with pytest.raises(InvalidCandidateReviewError, match="necesita review_note"):
        _one(_by("a"), _by("b", "rejected"), _by("murcialito", reviewed_at=later, review_note=None))


def test_desempate_con_mayusculas_y_rechazo_y_aprobacion_caducada() -> None:
    later = WHEN.replace(hour=12)
    note = {"review_note": "Desempate."}
    rejected = _one(
        _by("a"), _by("b", "rejected"), _by("MURCIALITO", "rejected", reviewed_at=later)
    )
    assert (rejected.status, rejected.mode) == ("rejected", "desempate")
    stale = _one(
        _by("a"),
        _by("b", "rejected"),
        _by("murcialito", reviewed_at=later, candidate_sha256="e" * 64, **note),
    )
    assert (stale.status, stale.mode) == ("stale", None)
    assert stale.stale_approvals()[-1].reviewed_by == "murcialito"
    assert "murcialito" in CANDIDATE_TIEBREAKERS


def test_validaciones_de_conjunto() -> None:
    with pytest.raises(InvalidCandidateReviewError, match="reviewed_by repetido") as error:
        _one(_by("Revisora-Sintetica-A"), _by("revisora-sintetica-a", "rejected"))
    assert "evisora" not in str(error.value)
    # Una heredada propuesta y las de las revisoras conviven.
    assert _one(CandidateReview(CID, "proposed"), _by("a"), _by("b")).status == "approved"
    # Dos heredadas del mismo candidato siguen siendo «candidate_id repetido».
    with pytest.raises(InvalidCandidateReviewError, match="candidate_id repetido"):
        _one(_approved(), CandidateReview(CID, "proposed"))


def test_huerfanas_por_candidato_y_revisora_y_estado() -> None:
    orphan = generar.orphan_id()
    reviews = (
        _by("revisora-b", candidate_id=orphan),
        _by("Revisora-A", candidate_id=orphan),
        _by("a"),
        _by("b", "rejected"),
    )
    state = reconcile(generar.report(), CandidateReviewSet(reviews, DOUBLE))
    assert [o.reviewed_by for o in state.orphans] == ["Revisora-A", "revisora-b"]
    assert state.disputed_ids() == (CID,)
    assert state.roster == DOUBLE
    assert state.approved() == ()
    # Una secuencia suelta es transición.
    assert reconcile(generar.report(), [_approved()]).roster == TRANSITION


# --- Huellas y resolución sin candidatos (historia #708) ---------------------------------------


def test_fingerprints_of_ordena_por_id_y_usa_la_huella() -> None:
    report = generar.report()
    fingerprints = fingerprints_of(report)
    ids = [candidate_id for candidate_id, _ in fingerprints.entries]
    assert ids == sorted(c.candidate_id for c in report.candidates)
    assert fingerprints.as_dict()[CID] == candidate_fingerprint(APPROVED)


@pytest.mark.parametrize(
    "entries",
    [
        (("b" * 16, "0" * 64), ("a" * 16, "0" * 64)),  # sin ordenar
        (("a" * 16, "0" * 64), ("a" * 16, "1" * 64)),  # repetido
        (("A" * 16, "0" * 64),),  # id no válido
        (("a" * 16, "X" * 64),),  # huella no válida
        (("a" * 16, "0" * 63),),
    ],
)
def test_candidate_fingerprints_rechaza_sin_repetir_valores(
    entries: tuple[tuple[str, str], ...],
) -> None:
    with pytest.raises(InvalidCandidateReviewError) as error:
        CandidateFingerprints("28043", entries)
    assert "XXXX" not in str(error.value)


def test_resolve_reviews_coincide_con_reconcile_y_lanza_las_mismas_excepciones() -> None:
    report = generar.report()
    review = _approved()
    state = reconcile(report, [review])
    resolved = resolve_reviews(fingerprints_of(report), [review])
    assert [
        (c.candidate.candidate_id, c.fingerprint, c.status, c.mode) for c in state.candidates
    ] == [(r.candidate_id, r.fingerprint, r.status, r.mode) for r in resolved]
    twice = [review, review]
    with pytest.raises(InvalidCandidateReviewError) as expected:
        reconcile(report, twice)
    with pytest.raises(InvalidCandidateReviewError) as found:
        resolve_reviews(fingerprints_of(report), twice)
    assert str(found.value) == str(expected.value)


# -- Traslados (historia #847, ADR 0148) ------------------------------------------------------


def _moved_set(*reviews: CandidateReview, target: CutCandidate = APPROVED) -> CandidateReviewSet:
    from parcel_intel.domain.review_transfer import ReviewTransfer

    transfer = ReviewTransfer(
        "candidatos", "f000000000000001", None, "1" * 64, target.candidate_id, None,
        candidate_fingerprint(target), 0.9,
    )  # fmt: skip
    return CandidateReviewSet(tuple(reviews), transfers=(transfer,))


def test_traslado_de_candidato_copia_la_revision_entera() -> None:
    old = _approved(candidate_id="f000000000000001", candidate_sha256="1" * 64)
    old = dataclasses.replace(old, review_note="Visto con la ortofoto.")
    state = reconcile(generar.report(), _moved_set(old))
    (item,) = (c for c in state.candidates if c.candidate.candidate_id == CID)
    assert item.status == "approved" and state.orphans == ()
    (used,) = item.used
    assert used == dataclasses.replace(
        old, candidate_id=CID, candidate_sha256=candidate_fingerprint(APPROVED)
    )


def test_traslado_de_candidato_no_lleva_propuestas_ni_aprobaciones_caducadas() -> None:
    stale = _approved(candidate_id="f000000000000001", candidate_sha256="7" * 64)
    state = reconcile(generar.report(), _moved_set(stale))
    (item,) = (c for c in state.candidates if c.candidate.candidate_id == CID)
    assert item.status == "proposed"
    assert [r.candidate_id for r in state.orphans] == ["f000000000000001"]
    proposed = CandidateReview("f000000000000001", "proposed")
    state = reconcile(generar.report(), _moved_set(proposed))
    assert [r.candidate_id for r in state.orphans] == ["f000000000000001"]


# --- Historia #839 (ADR 0156): calificativos informativos del rechazo -------------------------

DESPL: CandidateQualifier = "desplazado_transitable"


def test_calificativos_solo_en_un_rechazo_por_revisora() -> None:
    rejected = _by("revisora-a", "rejected", qualifiers=(DESPL,))
    assert rejected.qualifiers == (DESPL,)
    with pytest.raises(InvalidCandidateReviewError, match="solo con una revisión rechazado"):
        _by("revisora-a", qualifiers=(DESPL,))
    with pytest.raises(InvalidCandidateReviewError, match="solo en una revisión por revisora"):
        dataclasses.replace(rejected, origin="heredada")
    for qualifiers, reason in (
        (("estrechamiento_requiere_deslinde",), "fuera de la lista cerrada"),
        ((DESPL, DESPL), "calificativo repetido"),
        (("desdibujado_sin_ocupacion", DESPL), "fuera de orden"),
    ):
        with pytest.raises(InvalidCandidateReviewError, match=reason) as error:
            _by("revisora-a", "rejected", qualifiers=qualifiers)
        assert "estrechamiento" not in str(error.value)


def test_dos_rechazos_con_y_sin_calificativo_resuelven_rejected_en_doble() -> None:
    item = _one(_by("revisora-a", "rejected", qualifiers=(DESPL,)), _by("revisora-b", "rejected"))
    assert (item.status, item.mode) == ("rejected", "doble")
    assert item.qualifiers == (DESPL,)
    plain = _one(_by("revisora-a", "rejected"), _by("revisora-b", "rejected"))
    assert (plain.status, plain.mode) == (item.status, item.mode)
    assert plain.qualifiers == ()


def test_estado_cuenta_y_lista_por_calificativo() -> None:
    reviews = CandidateReviewSet((_by("revisora-a", "rejected", qualifiers=(DESPL,)),), TRANSITION)
    state = reconcile(generar.report(), reviews)
    assert state.with_qualifier(DESPL) == (CID,)
    assert state.count_qualifier(DESPL) == 1
    assert state.count_qualifier("desdibujado_sin_ocupacion") == 0
    assert CID not in [c.candidate_id for c in state.approved()]


def test_huerfana_listada_en_sin_traslado_no_bloquea_pero_la_no_listada_si() -> None:
    """Enmienda del ADR 0148 §4 (2026-12-23)."""
    from parcel_intel.domain.review_transfer import NoTransfer

    gone = dataclasses.replace(_approved(), candidate_id="1" * 16)
    other = dataclasses.replace(_approved(), candidate_id="2" * 16)
    listed = NoTransfer("candidatos", "1" * 16, "sin_pareja")
    review_set = CandidateReviewSet((_approved(), gone, other), TRANSITION, (), (listed,))
    state = reconcile(generar.report(), review_set)
    assert [(r.candidate_id, why) for r, why in state.listed_orphans()] == [
        ("1" * 16, "sin_pareja")
    ]
    assert [r.candidate_id for r in state.blocking_orphans()] == ["2" * 16]
    with pytest.raises(StaleCandidateApprovalError) as error:
        check_candidate_approvals_current(state)
    assert error.value.orphan_ids == ("2" * 16,)
    only_listed = reconcile(
        generar.report(), CandidateReviewSet((_approved(), gone), TRANSITION, (), (listed,))
    )
    check_candidate_approvals_current(only_listed)
