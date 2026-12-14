"""Dominio de la importación de franjas (historia #775)."""

from datetime import UTC, datetime

import pytest

from parcel_intel.domain.strip_review_import import (
    STRIP_NOT_EXPORTED_REASONS,
    ExportedStripDecision,
    InvalidStripExportError,
    StripBackofficeExport,
    StripExportSummary,
    merge_strip_reviewer_file,
    merge_withdrawn_strip_reviewer_file,
    to_strip_review,
    to_withdrawn_strip_review,
)

ID = "estrechamiento_via_pecuaria/2804301"
SHA = "a" * 64


def _decision(
    decision: str = "aprobado", hour: int = 10, mode: str = "simple", who: str = "revisora-a"
) -> ExportedStripDecision:
    return ExportedStripDecision(
        franja_id=ID,
        franja_sha256=SHA,
        decision=decision,  # type: ignore[arg-type]
        reviewer=who,
        decided_at=datetime(2026, 12, 3, hour, tzinfo=UTC),
        decision_id="0123456789abcdef",
        mode=mode,  # type: ignore[arg-type]
    )


def test_el_rechazo_lleva_la_nota_fija_y_la_aprobacion_simple_no() -> None:
    assert to_strip_review(_decision()).review_note is None
    note = to_strip_review(_decision("rechazado")).review_note
    assert note is not None and "0123456789abcdef" in note


def test_franja_id_no_valido_se_rechaza_sin_repetir_el_valor() -> None:
    with pytest.raises(InvalidStripExportError) as error:
        ExportedStripDecision(
            "otra/XYZ",
            SHA,
            "aprobado",
            "revisora-a",
            datetime(2026, 1, 1, tzinfo=UTC),
            "0" * 16,
            "simple",
        )
    assert "XYZ" not in str(error.value)


def test_resumen_que_no_cuadra_se_rechaza() -> None:
    summary = StripExportSummary(1, 1, 5, tuple((r, 0) for r in STRIP_NOT_EXPORTED_REASONS))
    with pytest.raises(InvalidStripExportError, match="decisiones_exportadas"):
        StripBackofficeExport(
            "28043", datetime(2026, 12, 5, tzinfo=UTC), "transicion", (_decision(),), summary
        )


def test_fusion_por_instante() -> None:
    existing = [to_strip_review(_decision(hour=10))]
    same = merge_strip_reviewer_file("revisora-a", existing, [to_strip_review(_decision(hour=10))])
    assert [o for _, o in same.outcomes] == ["sin_cambios"] and not same.changed
    newer = merge_strip_reviewer_file("revisora-a", existing, [to_strip_review(_decision(hour=11))])
    assert [o for _, o in newer.outcomes] == ["actualizada"] and newer.changed
    other = to_strip_review(_decision("rechazado", hour=9))
    older = merge_strip_reviewer_file("revisora-a", existing, [other])
    assert [o for _, o in older.outcomes] == ["conservada"] and not older.changed


WITHDRAWN_ID = "retirado/2804302-2/3"


def _withdrawn(
    decision: str = "aprobado", hour: int = 10, mode: str = "simple"
) -> ExportedStripDecision:
    return ExportedStripDecision(
        franja_id=WITHDRAWN_ID,
        franja_sha256=SHA,
        decision=decision,  # type: ignore[arg-type]
        reviewer="revisora-a",
        decided_at=datetime(2026, 12, 3, hour, tzinfo=UTC),
        decision_id="0123456789abcdef",
        mode=mode,  # type: ignore[arg-type]
    )


def test_un_trozo_retirado_se_distingue_de_una_franja_y_da_pieza_y_ordinal() -> None:
    item = _withdrawn()
    assert item.is_withdrawn and not _decision().is_withdrawn
    assert (item.piece_id, item.ordinal) == ("2804302-2", 3)
    with pytest.raises(InvalidStripExportError):
        _decision().ordinal  # noqa: B018


@pytest.mark.parametrize(
    "bad",
    ["retirado/2804302-2/0", "retirado/2804302-2/10000", "retirado/2804302-2", "otro/2804302-2/1"],
)
def test_un_id_de_trozo_mal_formado_se_rechaza(bad: str) -> None:
    with pytest.raises(InvalidStripExportError):
        ExportedStripDecision(
            bad,
            SHA,
            "aprobado",
            "revisora-a",
            datetime(2026, 12, 3, tzinfo=UTC),
            "0" * 16,
            "simple",
        )


def test_el_trozo_rechazado_y_el_desempate_llevan_la_nota_fija_y_la_aprobacion_simple_no() -> None:
    assert to_withdrawn_strip_review(_withdrawn()).review_note is None
    assert to_withdrawn_strip_review(_withdrawn("rechazado")).review_note is not None
    assert to_withdrawn_strip_review(_withdrawn(mode="desempate")).review_note is not None
    review = to_withdrawn_strip_review(_withdrawn())
    assert (review.piece_id, review.ordinal, review.strip_sha256) == ("2804302-2", 3, SHA)


def test_fusion_de_trozos_por_instante_y_orden_numerico() -> None:
    first = to_withdrawn_strip_review(_withdrawn(hour=10))
    later = to_withdrawn_strip_review(_withdrawn("rechazado", hour=11))
    merged = merge_withdrawn_strip_reviewer_file("revisora-a", [first], [later])
    assert merged.changed and merged.file.reviews == (later,)
    assert merge_withdrawn_strip_reviewer_file("revisora-a", [later], [first]).outcomes == (
        (WITHDRAWN_ID, "conservada"),
    )
    assert not merge_withdrawn_strip_reviewer_file("revisora-a", [first], [first]).changed
    ten = to_withdrawn_strip_review(
        ExportedStripDecision(
            "retirado/2804302-2/10", SHA, "aprobado", "revisora-a",
            datetime(2026, 12, 3, tzinfo=UTC), "1" * 16, "simple",
        )
    )  # fmt: skip
    ordered = merge_withdrawn_strip_reviewer_file("revisora-a", [ten], [first]).file.reviews
    assert [r.ordinal for r in ordered] == [3, 10]
