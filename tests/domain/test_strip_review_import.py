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
    to_strip_review,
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
