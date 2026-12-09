"""Marca pública de revisión y de campo de los tramos de indicio (historia #735, ADR 0129).

Sobre la fixture sintética de #563 (cuatro tramos: A, B, C y D) con revisiones y comprobaciones
escritas con los ayudantes de #565 y #655 y leídas con los adapters reales."""

from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.domain import indicio_public_review_texts as texts
from parcel_intel.domain.field_check import FieldCheckState, reconcile_field_checks
from parcel_intel.domain.field_check_texts import (
    FIELD_CHECK_TEXT_VALIDATION,
    UnapprovedFieldCheckTextError,
)
from parcel_intel.domain.indicio_public_review import (
    indicio_public_marks,
    public_review_mark,
)
from parcel_intel.domain.indicio_review import IndicioReviewState, reconcile_indicios
from parcel_intel.domain.public_card import TextValidation
from tests.fixtures.campo import check_entry, write_checks
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    fingerprint_of,
    review_entry,
    reviewables,
    write_reviews,
)

OK = TextValidation(
    validated_by_founder=date(2026, 12, 9),
    validation_url="https://example.invalid/sintetico",
    text_hash=texts.compute_indicio_public_review_text_hash(),
)


def _states(
    tmp_path: Path,
    reviews: list[dict[str, object]],
    checks: list[dict[str, object]] | None = None,
    reviewer: str = "revisora-uno",
) -> tuple[IndicioReviewState, FieldCheckState]:
    if reviews:
        write_reviews(tmp_path / "rev", reviewer, reviews)
    if checks:
        write_checks(tmp_path / "campo", "campista-uno", checks)
    items = reviewables()
    review_set = CuratedIndicioReviewFiles(tmp_path / "rev", tmp_path / "sin.json").reviews(INE)
    check_set = CuratedFieldCheckFiles(tmp_path / "campo").checks(INE)
    return (
        reconcile_indicios(INE, items, review_set),
        reconcile_field_checks(INE, items, None, check_set),
    )


def test_aprobado_vigente_da_revisado(tmp_path: Path) -> None:
    review, field = _states(tmp_path, [review_entry(ID_A, INDICIO_AB, "revisora-uno")])
    marks, notes = indicio_public_marks(review, field, OK)
    assert [(m.tramo_id, m.review) for m in marks] == [(ID_A, marks[0].review)] and marks[
        0
    ].review is not None
    assert marks[0].review.estado == "revisado"
    assert marks[0].review.texto == texts.REVIEWED_MARK_TEXT
    assert marks[0].field is None
    assert notes is not None
    assert (notes.reviewed, notes.unconfirmed, notes.unmarked, notes.field_marks) == (1, 0, 3, 0)
    assert notes.validation == OK


def test_rechazado_con_huella_vigente_da_sin_confirmar_y_sin_ella_no(tmp_path: Path) -> None:
    fingerprint = fingerprint_of(ID_A)
    entries = [
        review_entry(ID_A, INDICIO_AB, "revisora-uno", "rechazado", sha=fingerprint, note="x"),
        review_entry(ID_B, INDICIO_AB, "revisora-uno", "rechazado", sha=None, note="x"),
        review_entry(ID_D, INDICIO_D, "revisora-uno", "rechazado", sha="a" * 64, note="x"),
    ]
    review, field = _states(tmp_path, entries)
    by_id = {r.tramo_id: public_review_mark(r) for r in review.indicios}
    assert by_id == {ID_A: "sin_confirmar", ID_B: None, ID_C: None, ID_D: None}
    marks, notes = indicio_public_marks(review, field, OK)
    assert [m.tramo_id for m in marks] == [ID_A]
    assert marks[0].review is not None and marks[0].review.texto == texts.UNCONFIRMED_MARK_TEXT
    assert notes is not None and (notes.unconfirmed, notes.reviewed) == (1, 0)


def test_aprobacion_caducada_y_sin_revision_no_dan_marca(tmp_path: Path) -> None:
    entries = [review_entry(ID_A, INDICIO_AB, "revisora-uno", sha="b" * 64)]
    review, field = _states(tmp_path, entries)
    assert [public_review_mark(r) for r in review.indicios] == [None] * 4
    marks, notes = indicio_public_marks(review, field)  # sin marca: no la mira
    assert marks == ()
    assert notes is not None
    assert (notes.stale_reviews, notes.unmarked, notes.validation) == (1, 4, None)


def test_sin_revisiones_ni_comprobaciones_no_hay_notas(tmp_path: Path) -> None:
    review, field = _states(tmp_path, [])
    assert indicio_public_marks(review, field) == ((), None)


def test_revision_huerfana_cuenta_y_no_marca(tmp_path: Path) -> None:
    entries = [review_entry("e5f6071829304152", INDICIO_AB, "revisora-uno", sha="c" * 64)]
    review, field = _states(tmp_path, entries)
    marks, notes = indicio_public_marks(review, field)
    assert marks == ()
    assert notes is not None and notes.orphan_reviews == 1


def test_marca_de_campo_con_comprobacion_vigente(tmp_path: Path) -> None:
    checks = [
        check_entry(ID_A, INDICIO_AB, "campista-uno", month="2026-11"),
        check_entry(ID_B, INDICIO_AB, "campista-uno", result="no_comprobable"),
        check_entry(ID_D, INDICIO_D, "campista-uno", sha="d" * 64),
    ]
    review, field = _states(tmp_path, [], checks)
    marks, notes = indicio_public_marks(review, field)
    assert [m.tramo_id for m in marks] == [ID_A]
    assert marks[0].review is None
    assert marks[0].field is not None
    assert marks[0].field.texto == "Comprobado sobre el terreno, noviembre de 2026"
    assert notes is not None
    assert (notes.field_marks, notes.stale_checks, notes.reviewed) == (1, 1, 0)


def test_campo_en_sin_confirmar_solo_con_la_constante(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejected = review_entry(
        ID_A, INDICIO_AB, "revisora-uno", "rechazado", sha=fingerprint_of(ID_A), note="x"
    )
    review, field = _states(tmp_path, [rejected], [check_entry(ID_A, INDICIO_AB, "campista-uno")])
    (mark,) = indicio_public_marks(review, field, OK)[0]
    assert mark.review is not None and mark.field is None
    monkeypatch.setattr(texts, "FIELD_MARK_ON_UNCONFIRMED", True)
    approved = TextValidation(
        OK.validated_by_founder, OK.validation_url, texts.compute_indicio_public_review_text_hash()
    )
    (mark,) = indicio_public_marks(review, field, approved)[0]
    assert mark.review is not None and mark.field is not None


def test_sin_la_marca_de_los_textos_falla_solo_si_hay_marca_que_dar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    review, field = _states(tmp_path, [review_entry(ID_A, INDICIO_AB, "revisora-uno")])
    monkeypatch.setattr(texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", None)
    with pytest.raises(texts.UnapprovedIndicioPublicReviewTextError):
        indicio_public_marks(review, field)  # marca vigente del módulo: None
    wrong = TextValidation(OK.validated_by_founder, OK.validation_url, "0" * 64)
    with pytest.raises(texts.UnapprovedIndicioPublicReviewTextError):
        indicio_public_marks(review, field, wrong)


def test_sin_la_marca_de_campo_falla_solo_si_hay_marca_de_campo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    review, field = _states(tmp_path, [], [check_entry(ID_A, INDICIO_AB, "campista-uno")])
    assert FIELD_CHECK_TEXT_VALIDATION is not None
    monkeypatch.setattr("parcel_intel.domain.field_check_texts.FIELD_CHECK_TEXT_VALIDATION", None)
    with pytest.raises(UnapprovedFieldCheckTextError):
        indicio_public_marks(review, field)


def test_ni_motivo_ni_nota_ni_revisora_en_la_marca(tmp_path: Path) -> None:
    entry = review_entry(
        ID_A,
        INDICIO_AB,
        "revisora-uno",
        "rechazado",
        sha=fingerprint_of(ID_A),
        note="NOTA-SECRETA-DE-MOTIVO",
    )
    review, field = _states(tmp_path, [entry])
    marks, notes = indicio_public_marks(review, field, OK)
    assert "NOTA-SECRETA" not in repr((marks, notes))
    assert "revisora-uno" not in repr((marks, notes))
