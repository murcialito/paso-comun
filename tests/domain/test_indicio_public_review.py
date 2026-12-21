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
from parcel_intel.domain.indicio_public_marks import IndicioPublicMarking
from parcel_intel.domain.indicio_public_review import (
    indicio_public_marks,
    public_review_mark,
    retired_by_review,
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
    marking = indicio_public_marks(review, field, OK)
    marks, notes = marking.marks, marking.notes
    assert [(m.tramo_id, m.review) for m in marks] == [(ID_A, marks[0].review)] and marks[
        0
    ].review is not None
    assert marks[0].review.estado == "revisado"
    assert marks[0].review.texto == texts.REVIEWED_MARK_TEXT
    assert marks[0].field is None
    assert notes is not None
    assert (notes.reviewed, notes.withdrawn, notes.unmarked, notes.field_marks) == (1, 0, 3, 0)
    assert notes.validation == OK


def test_rechazado_con_huella_vigente_se_retira_y_sin_ella_no(tmp_path: Path) -> None:
    fingerprint = fingerprint_of(ID_A)
    entries = [
        review_entry(ID_A, INDICIO_AB, "revisora-uno", "rechazado", sha=fingerprint, note="x"),
        review_entry(ID_B, INDICIO_AB, "revisora-uno", "rechazado", sha=None, note="x"),
        review_entry(ID_D, INDICIO_D, "revisora-uno", "rechazado", sha="a" * 64, note="x"),
    ]
    review, field = _states(tmp_path, entries)
    by_id = {r.tramo_id: public_review_mark(r) for r in review.indicios}
    assert by_id == {ID_A: "retirado", ID_B: None, ID_C: None, ID_D: None}
    assert retired_by_review(review) == frozenset({ID_A})
    marking = indicio_public_marks(review, field)  # sin «revisado» no se exige la marca
    marks, notes = marking.marks, marking.notes
    assert marks == () and marking.retired == (ID_A,)
    assert notes is not None
    assert (notes.withdrawn, notes.reviewed, notes.unmarked, notes.validation) == (1, 0, 3, None)


def test_aprobacion_caducada_y_sin_revision_no_dan_marca(tmp_path: Path) -> None:
    entries = [review_entry(ID_A, INDICIO_AB, "revisora-uno", sha="b" * 64)]
    review, field = _states(tmp_path, entries)
    assert [public_review_mark(r) for r in review.indicios] == [None] * 4
    marking = indicio_public_marks(review, field)
    marks, notes = marking.marks, marking.notes  # sin marca: no la mira
    assert marks == ()
    assert notes is not None
    assert (notes.stale_reviews, notes.unmarked, notes.validation) == (1, 4, None)


def test_sin_revisiones_ni_comprobaciones_no_hay_notas(tmp_path: Path) -> None:
    review, field = _states(tmp_path, [])
    assert indicio_public_marks(review, field) == IndicioPublicMarking((), (), None)


def test_revision_huerfana_cuenta_y_no_marca(tmp_path: Path) -> None:
    entries = [review_entry("e5f6071829304152", INDICIO_AB, "revisora-uno", sha="c" * 64)]
    review, field = _states(tmp_path, entries)
    marking = indicio_public_marks(review, field)
    marks, notes = marking.marks, marking.notes
    assert marks == ()
    assert notes is not None and notes.orphan_reviews == 1


def test_marca_de_campo_con_comprobacion_vigente(tmp_path: Path) -> None:
    checks = [
        check_entry(ID_A, INDICIO_AB, "campista-uno", month="2026-11"),
        check_entry(ID_B, INDICIO_AB, "campista-uno", result="no_comprobable"),
        check_entry(ID_D, INDICIO_D, "campista-uno", sha="d" * 64),
    ]
    review, field = _states(tmp_path, [], checks)
    marking = indicio_public_marks(review, field)
    marks, notes = marking.marks, marking.notes
    assert [m.tramo_id for m in marks] == [ID_A]
    assert marks[0].review is None
    assert marks[0].field is not None
    assert marks[0].field.texto == "Comprobado sobre el terreno, noviembre de 2026"
    assert notes is not None
    assert (notes.field_marks, notes.stale_checks, notes.reviewed) == (1, 1, 0)


def test_retirado_no_lleva_ni_marca_de_campo_ni_informativo(tmp_path: Path) -> None:
    rejected = review_entry(
        ID_A, INDICIO_AB, "revisora-uno", "rechazado", sha=fingerprint_of(ID_A), note="x"
    )
    review, field = _states(tmp_path, [rejected], [check_entry(ID_A, INDICIO_AB, "campista-uno")])
    marking = indicio_public_marks(review, field, OK)
    assert marking.marks == () and marking.retired == (ID_A,)
    assert marking.notes is not None and marking.notes.field_marks == 0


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
    marking = indicio_public_marks(review, field, OK)
    marks, notes = marking.marks, marking.notes
    assert "NOTA-SECRETA" not in repr((marks, notes))
    assert "revisora-uno" not in repr((marks, notes))


# --- Historia #759 (CA13): marca de un tramo unido con un rechazo heredado -----------------


def _united_mark(*reviews: object) -> str | None:
    from parcel_intel.domain.indicio_public_review import public_review_mark
    from parcel_intel.domain.indicio_review import IndicioReviewSet, reconcile_indicios
    from tests.union_support import united_document

    state = reconcile_indicios(INE, reviewables(united_document()), IndicioReviewSet(reviews))  # type: ignore[arg-type]
    (united,) = (i for i in state.indicios if i.tramo_id == ID_D)
    return public_review_mark(united)


def _rejection(tramo: str, indicio: str, sha: str, by: str = "ana") -> object:
    from datetime import datetime

    from parcel_intel.domain.indicio_review import IndicioReview

    return IndicioReview(
        tramo_id=tramo,
        indicio=indicio,
        status="rejected",
        reviewed_by=by,
        reviewed_at=datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        indicio_sha256=sha,
        review_note="Visto.",
    )


def test_759_rechazo_heredado_con_su_huella_de_origen_se_retira() -> None:
    from tests.union_support import ABSORBED_INDICIO, ABSORBED_ORIGIN_SHA, ABSORBED_TRAMO

    assert _united_mark(_rejection(ABSORBED_TRAMO, ABSORBED_INDICIO, ABSORBED_ORIGIN_SHA)) == (
        "retirado"
    )
    assert _united_mark(_rejection(ABSORBED_TRAMO, ABSORBED_INDICIO, "f" * 64)) is None


def test_759_rechazo_del_origen_que_conserva_el_id_con_su_huella_de_origen() -> None:
    from tests.union_support import KEPT_ORIGIN_SHA

    assert _united_mark(_rejection(ID_D, INDICIO_D, KEPT_ORIGIN_SHA)) == "retirado"
    assert _united_mark(_rejection(ID_D, INDICIO_D, "f" * 64)) is None


def test_759_con_conflicto_entre_origenes_no_hay_marca() -> None:
    from datetime import datetime

    from parcel_intel.domain.indicio_review import IndicioReview
    from tests.union_support import (
        ABSORBED_INDICIO,
        ABSORBED_ORIGIN_SHA,
        ABSORBED_TRAMO,
        KEPT_ORIGIN_SHA,
    )

    approval = IndicioReview(
        tramo_id=ABSORBED_TRAMO,
        indicio=ABSORBED_INDICIO,
        status="approved",
        reviewed_by="bea",
        reviewed_at=datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        indicio_sha256=ABSORBED_ORIGIN_SHA,
    )
    assert _united_mark(_rejection(ID_D, INDICIO_D, KEPT_ORIGIN_SHA), approval) is None


# --- Historia #825 (ADR 0145): marca informativa ------------------------------------------

from parcel_intel.domain import indicio_informative_texts as informative  # noqa: E402

INFORMATIVE_OK = TextValidation(
    validated_by_founder=date(2026, 12, 16),
    validation_url="https://example.invalid/sintetico",
    text_hash=informative.compute_indicio_informative_text_hash(),
)


def _with_qualifiers(entry: dict[str, object], *qualifiers: str) -> dict[str, object]:
    return {**entry, "calificativos": list(qualifiers)}


def test_825_revisado_con_calificativos_informativos_da_sus_textos_en_orden(
    tmp_path: Path,
) -> None:
    entry = review_entry(ID_A, INDICIO_AB, "revisora-uno")
    review, field = _states(
        tmp_path,
        [
            _with_qualifiers(
                entry,
                "estrechamiento_requiere_deslinde",
                "desplazado_transitable",
                "desdibujado_sin_ocupacion",
            )
        ],
    )
    marking = indicio_public_marks(review, field, OK, INFORMATIVE_OK)
    marks, notes = marking.marks, marking.notes
    (mark,) = marks
    assert mark.informative is not None
    assert mark.informative.textos == (
        informative.INFORMATIVE_CARD_TEXTS["desplazado_transitable"],
        informative.INFORMATIVE_CARD_TEXTS["desdibujado_sin_ocupacion"],
    )
    assert notes is not None
    assert (notes.informative, notes.informative_validation) == (1, INFORMATIVE_OK)


def test_825_solo_estrechamiento_no_da_marca_informativa(tmp_path: Path) -> None:
    entry = review_entry(ID_A, INDICIO_AB, "revisora-uno")
    review, field = _states(tmp_path, [_with_qualifiers(entry, "estrechamiento_requiere_deslinde")])
    marking = indicio_public_marks(review, field, OK, None)
    marks, notes = marking.marks, marking.notes
    assert marks[0].informative is None
    assert notes is not None
    assert (notes.informative, notes.informative_validation) == (0, None)


def test_825_aprobacion_caducada_no_da_marca_informativa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(informative, "INDICIO_INFORMATIVE_TEXT_VALIDATION", None)
    entry = review_entry(ID_A, INDICIO_AB, "revisora-uno", sha="e" * 64)
    review, field = _states(tmp_path, [_with_qualifiers(entry, "desplazado_transitable")])
    marking = indicio_public_marks(review, field, OK)
    marks, notes = marking.marks, marking.notes  # no se exige la marca: no falla
    assert all(m.informative is None for m in marks)
    assert notes is not None and notes.informative == 0


def test_825_sin_la_marca_de_los_textos_falla_con_mensaje_fijo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(informative, "INDICIO_INFORMATIVE_TEXT_VALIDATION", None)
    entry = review_entry(ID_A, INDICIO_AB, "revisora-uno")
    review, field = _states(tmp_path, [_with_qualifiers(entry, "acceso_dificil_sin_ocupacion")])
    with pytest.raises(informative.UnapprovedIndicioInformativeTextError) as error:
        indicio_public_marks(review, field, OK)
    assert str(error.value) == informative.INDICIO_INFORMATIVE_TEXTS_NOT_APPROVED
