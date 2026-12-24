"""Datos SINTÉTICOS de los traslados del backoffice (historia #942, ADR 0164): revisiones,
comprobaciones y traslados de `curated/` en memoria, con los ids de los paquetes de indicios de
`tests/fixtures/backoffice_indicios/paquetes/28043`. El lado anterior es de otro criterio (ids
viejos que ya no están en el índice), como en #847 y #905."""

from datetime import UTC, datetime, timedelta

from parcel_intel.domain.candidate_review import CandidateReview, CandidateReviewSet
from parcel_intel.domain.field_check import FieldCheck, FieldCheckSet
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer

INE = "28043"
SHA_OLD, SHA_MID, SHA_NEW, SHA_OTHER = "1" * 64, "2" * 64, "3" * 64, "4" * 64
BASE = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

# Ids del fixture de paquetes de indicios (indicio, tramo).
TARGET = "a1b2c3d4e5f60718"  # destino de la cadena A -> B -> C
SAME_ID = "b2c3d4e5f6071829"  # mismo id, huella nueva
SECOND = "d4e5f60718293041"  # destino de un rechazo con huella vieja
UNCOPIED = "c3d4e5f607182930-2"  # destino que no recibe copia (la aprobación caducó)
INDICIO_C = "aa00bb11cc22dd33"
INDICIO_D = "dd44ee55ff660077"
ORIGIN_A, ORIGIN_B = "a000000000000001", "b000000000000001"  # ids viejos (otro criterio)
ORIGIN_R, ORIGIN_X = "a000000000000002", "a000000000000003"
CAND_OLD, CAND_MID, CAND_NEW = "a0000000000000c1", "b0000000000000c2", "c0000000000000c3"


def at(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


def indicio_review(
    tramo: str, indicio: str, status: str, sha: str | None, who: str, minutes: int,
    qualifiers: tuple[str, ...] = (),
) -> IndicioReview:  # fmt: skip
    return IndicioReview(
        tramo_id=tramo, indicio=indicio, status=status,  # type: ignore[arg-type]
        reviewed_by=who, reviewed_at=at(minutes), indicio_sha256=sha,
        review_note=None if status == "approved" else "No se ve el corte en la ortofoto.",
        qualifiers=qualifiers,  # type: ignore[arg-type]
    )  # fmt: skip


def candidate_review(
    candidate: str, status: str, sha: str | None, who: str, minutes: int,
    qualifiers: tuple[str, ...] = (),
) -> CandidateReview:  # fmt: skip
    return CandidateReview(
        candidate_id=candidate, status=status,  # type: ignore[arg-type]
        reviewed_by=who, reviewed_at=at(minutes), candidate_sha256=sha,
        review_note="Nota de la revisora." if status != "proposed" else None,
        origin="por_revisora", qualifiers=qualifiers,  # type: ignore[arg-type]
    )  # fmt: skip


def field_check(
    collection: str, element: str, sha: str, who: str, minutes: int, indicio: str | None = None
) -> FieldCheck:
    return FieldCheck(
        collection=collection,  # type: ignore[arg-type]
        element_id=element, result="comprobado_en_campo", month="2026-11", fingerprint=sha,
        checked_by=who, registered_at=at(minutes), record_id="0123456789abcdef", indicio=indicio,
    )  # fmt: skip


def transfer(
    collection: str, origin: str, origin_sha: str, target: str, target_sha: str,
    origin_indicio: str | None = None, target_indicio: str | None = None,
) -> ReviewTransfer:  # fmt: skip
    return ReviewTransfer(
        collection, origin, origin_indicio, origin_sha, target, target_indicio, target_sha, 0.9,  # type: ignore[arg-type]
    )  # fmt: skip


class IndicioSource:
    def __init__(self, value: IndicioReviewSet) -> None:
        self._value = value

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        return self._value


class CandidateSource:
    def __init__(self, value: CandidateReviewSet) -> None:
        self._value = value

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        return self._value


class CheckSource:
    def __init__(self, value: FieldCheckSet) -> None:
        self._value = value

    def checks(self, municipality_code: str) -> FieldCheckSet:
        return self._value


def indicio_scenario() -> tuple[IndicioReviewSet, FieldCheckSet]:
    """Cadena A -> B -> C, mismo id con huella nueva, un rechazo con huella vieja que viaja, una
    aprobación caducada que no viaja y un origen `sin_traslado`."""
    reviews = (
        # Cadena: la aprobación sobre A (huella vigente en A) llega a C pasando por B.
        indicio_review(
            ORIGIN_A, INDICIO_C, "approved", SHA_OLD, "Ana-Rev", 0,
            ("estrechamiento_requiere_deslinde",),
        ),
        # Mismo id: la aprobación con la huella vieja de SAME_ID viaja al mismo id con huella nueva.
        indicio_review(SAME_ID, INDICIO_C, "approved", SHA_OLD, "ana-rev", 5),
        # Un rechazo con huella vieja siempre viaja.
        indicio_review(ORIGIN_R, INDICIO_D, "rejected", SHA_MID, "Luis", 10),
        # Aprobación caducada (huella distinta de la del origen): no viaja.
        indicio_review(ORIGIN_X, INDICIO_D, "approved", SHA_OTHER, "Luis", 20),
    )  # fmt: skip
    transfers = (
        transfer("indicios", ORIGIN_A, SHA_OLD, ORIGIN_B, SHA_MID, INDICIO_C, INDICIO_C),
        transfer("indicios", ORIGIN_B, SHA_MID, TARGET, SHA_NEW, INDICIO_C, INDICIO_C),
        transfer("indicios", SAME_ID, SHA_OLD, SAME_ID, SHA_NEW, INDICIO_C, INDICIO_C),
        transfer("indicios", ORIGIN_R, SHA_MID, SECOND, SHA_NEW, INDICIO_D, INDICIO_D),
        transfer("indicios", ORIGIN_X, SHA_OLD, UNCOPIED, SHA_NEW, UNCOPIED, UNCOPIED),
    )  # fmt: skip
    review_set = IndicioReviewSet(
        reviews=reviews,
        transfers=transfers,
        no_transfers=(NoTransfer("indicios", "a0000000000000ff", "sin_pareja"),),
    )
    checks = FieldCheckSet(
        checks=(field_check("indicios", ORIGIN_A, SHA_OLD, "Ana-Rev", 30, INDICIO_C),),
        transfers=transfers,
    )
    return review_set, checks
