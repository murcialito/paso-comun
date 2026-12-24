"""Dominio de la exportación del backoffice y de su fusión con `revisiones/` (historia #418)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.backoffice_export import (
    BACKOFFICE_NOTE_TEMPLATE,
    NOT_EXPORTED_REASONS,
    BackofficeExport,
    ExportedDecision,
    ExportSummary,
    InvalidBackofficeExportError,
    ReviewerFile,
    backoffice_note,
    merge_reviewer_file,
    to_candidate_review,
)
from parcel_intel.domain.candidate_review import CandidateReview, note_problem
from tests.infra.nodo_revision import node_eval_json

ROOT = Path(__file__).resolve().parents[2]
CID_1 = "0123456789abcdef"
CID_2 = "1123456789abcdef"
SHA = "a" * 64
T9 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
T10 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
T11 = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
EXPORTED = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _decision(
    reviewer: str = "ana-r",
    decision: str = "aprobado",
    at: datetime = T9,
    mode: str = "doble",
    cid: str = CID_1,
    decision_id: str = "d000000000000001",
) -> ExportedDecision:
    return ExportedDecision(
        candidate_id=cid,
        candidate_sha256=SHA,
        decision=decision,  # type: ignore[arg-type]
        reviewer=reviewer,
        decided_at=at,
        decision_id=decision_id,
        mode=mode,  # type: ignore[arg-type]
    )


def _summary(
    decisions: tuple[ExportedDecision, ...], extra: int = 0, **reasons: int
) -> ExportSummary:
    candidates = len({d.candidate_id for d in decisions})
    not_exported = tuple((r, reasons.get(r, 0)) for r in NOT_EXPORTED_REASONS)
    return ExportSummary(
        candidates_with_decisions=candidates + sum(reasons.values()) + extra,
        exported_candidates=candidates,
        exported_decisions=len(decisions),
        not_exported=not_exported,
    )


def _export(*decisions: ExportedDecision, regime: str = "doble") -> BackofficeExport:
    return BackofficeExport(
        municipality_code="28043",
        exported_at=EXPORTED,
        regime=regime,  # type: ignore[arg-type]
        decisions=decisions,
        summary=_summary(decisions),
    )


def test_exportacion_valida_de_las_tres_modalidades() -> None:
    _export(_decision("ana-r"), _decision("luis-r", at=T10))
    _export(
        _decision("ana-r", "aprobado", mode="desempate"),
        _decision("luis-r", "rechazado", T10, mode="desempate"),
        _decision("murcialito", "aprobado", T11, mode="desempate"),
    )
    _export(_decision(mode="simple"), regime="transicion")
    _export(regime="doble")  # ninguna decisión


@pytest.mark.parametrize(
    ("decisions", "regime", "reason"),
    [
        ((_decision(mode="simple"),), "doble", "simple con régimen doble"),
        (
            (_decision(mode="simple"), _decision("luis-r", at=T10, mode="simple")),
            "transicion",
            "simple con más de una decisión",
        ),
        (
            (_decision(), _decision("luis-r", at=T10), _decision("marta-r", at=T11)),
            "doble",
            "doble sin exactamente dos decisiones",
        ),
        (
            (_decision(), _decision("luis-r", "rechazado", T10)),
            "doble",
            "doble con decisiones distintas",
        ),
        (
            (
                _decision(mode="desempate"),
                _decision("luis-r", at=T10, mode="desempate"),
                _decision("murcialito", at=T11, mode="desempate"),
            ),
            "doble",
            "desempate sin disputa previa",
        ),
        (
            (
                _decision(mode="desempate"),
                _decision("luis-r", "rechazado", T10, mode="desempate"),
                _decision("marta-r", at=T11, mode="desempate"),
            ),
            "doble",
            "fuera de la lista de desempate",
        ),
        (
            (
                _decision("ana-r", mode="desempate"),
                _decision("luis-r", "rechazado", T10, mode="desempate"),
                _decision("marta-r", at=T11, mode="desempate"),
                _decision("nuria-r", at=T11, mode="desempate"),
            ),
            "doble",
            "desempate sin exactamente tres decisiones",
        ),
        (
            # El desempate en el mismo segundo que la segunda: «murcialito» va antes que
            # «nuria-r» por la clave, así que la tercera es «nuria-r» (lección de #237).
            (
                _decision("ana-r", mode="desempate"),
                _decision("nuria-r", "rechazado", T10, mode="desempate"),
                _decision("murcialito", "rechazado", T10, mode="desempate"),
            ),
            "doble",
            "fuera de la lista de desempate",
        ),
        (
            (
                _decision("ana-r", mode="desempate"),
                _decision("luis-r", "rechazado", T10, mode="desempate"),
                _decision("murcialito", "aprobado", T10, mode="desempate"),
            ),
            "doble",
            "posterior a las dos en disputa",
        ),
        (
            (_decision(), _decision("luis-r", at=T10, mode="desempate")),
            "doble",
            "modalidades distintas",
        ),
    ],
)
def test_coherencia_de_la_modalidad(
    decisions: tuple[ExportedDecision, ...], regime: str, reason: str
) -> None:
    with pytest.raises(InvalidBackofficeExportError, match=reason):
        _export(*decisions, regime=regime)


def test_grupo_menor_que_su_modalidad_lo_completa_el_caso_de_uso() -> None:
    """#944 (ADR 0164): el fichero por sí solo acepta un grupo menor que su modalidad; las copias
    trasladadas de `curated/` lo completan en la importación."""
    _export(_decision())  # doble con una
    _export(
        _decision(mode="desempate"),
        _decision("luis-r", "rechazado", T10, mode="desempate"),
    )  # desempate con dos


def test_decision_repetida_sin_distinguir_mayusculas() -> None:
    with pytest.raises(InvalidBackofficeExportError, match="decisión repetida"):
        _export(_decision("ana-r"), _decision("Ana-R", at=T10))


def test_decision_posterior_a_la_exportacion() -> None:
    late = _decision(at=EXPORTED + timedelta(seconds=1), mode="simple")
    with pytest.raises(InvalidBackofficeExportError, match="posterior a exportado_en"):
        _export(late, regime="transicion")


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("exported_decisions", 3, "decisiones_exportadas no cuadra"),
        ("exported_candidates", 2, "candidatos_exportados no cuadra"),
        ("candidates_with_decisions", 0, "candidatos_con_decisiones no cuadra"),
    ],
)
def test_resumen_que_no_cuadra(field: str, value: int, reason: str) -> None:
    decisions = (_decision(), _decision("luis-r", at=T10))
    changes: dict[str, Any] = {field: value}
    summary = dataclasses.replace(_summary(decisions), **changes)
    with pytest.raises(InvalidBackofficeExportError, match=reason):
        BackofficeExport("28043", EXPORTED, "doble", decisions, summary)


def test_resumen_admite_candidatos_sin_motivo() -> None:
    """`resolverExportacion` puede devolver `{motivo: null}`: `>=`, no `==` (fe de erratas)."""
    decisions = (_decision(), _decision("luis-r", at=T10))
    BackofficeExport("28043", EXPORTED, "doble", decisions, _summary(decisions, extra=2))


@pytest.mark.parametrize("value", [-1, True])
def test_resumen_con_enteros_no_validos(value: int) -> None:
    with pytest.raises(InvalidBackofficeExportError, match="entero >= 0"):
        ExportSummary(value, 0, 0, tuple((r, 0) for r in NOT_EXPORTED_REASONS))


def test_resumen_con_otros_motivos() -> None:
    with pytest.raises(InvalidBackofficeExportError, match="motivos esperados"):
        ExportSummary(0, 0, 0, tuple((r, 0) for r in reversed(NOT_EXPORTED_REASONS)))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"candidate_id": "XYZ"}, "candidate_id"),
        ({"candidate_sha256": "A" * 64}, "candidate_sha256"),
        ({"decision": "dudoso"}, "decision no reconocida"),
        ({"reviewer": "ana@x"}, "revisora"),
        ({"decided_at": datetime(2026, 12, 1, 9)}, "instante UTC"),
        ({"decided_at": datetime(2026, 12, 1, 9, tzinfo=timezone(timedelta(hours=1)))}, "UTC"),
        ({"decided_at": datetime(2026, 12, 1, 9, 0, 0, 5, tzinfo=UTC)}, "UTC"),
        ({"decision_id": "D000000000000001"}, "decision_id"),
        ({"mode": "triple"}, "modalidad"),
    ],
)
def test_decision_no_valida(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(InvalidBackofficeExportError, match=reason):
        dataclasses.replace(_decision(), **change)


def test_exportacion_con_municipio_o_regimen_no_validos() -> None:
    summary = _summary(())
    with pytest.raises(InvalidBackofficeExportError, match="municipio"):
        BackofficeExport("2804", EXPORTED, "doble", (), summary)
    with pytest.raises(InvalidBackofficeExportError, match="regimen"):
        BackofficeExport("28043", EXPORTED, "triple", (), summary)  # type: ignore[arg-type]
    with pytest.raises(InvalidBackofficeExportError, match="exportado_en"):
        BackofficeExport("28043", datetime(2026, 12, 1), "doble", (), summary)


def test_la_nota_fija_es_la_del_adr_0078_y_vale_como_review_note() -> None:
    adr = next((ROOT / "docs" / "adr").glob("0078-*.md")).read_text(encoding="utf-8")
    assert BACKOFFICE_NOTE_TEMPLATE.format(decision_id="<decision_id>") in adr
    note = backoffice_note("d000000000000001")
    assert note == "Motivo en el registro privado del backoffice (decisión d000000000000001)."
    assert note_problem(note) is None
    with pytest.raises(InvalidBackofficeExportError):
        backoffice_note("nada")


def test_los_motivos_son_los_del_worker() -> None:
    motivos = node_eval_json(
        'import { MOTIVOS } from "./src/decisiones.js";'
        "process.stdout.write(JSON.stringify(MOTIVOS));"
    )
    assert motivos == list(NOT_EXPORTED_REASONS)


@pytest.mark.parametrize(
    ("decision", "mode", "note"),
    [
        ("aprobado", "simple", False),
        ("aprobado", "doble", False),
        ("rechazado", "simple", True),
        ("rechazado", "doble", True),
        ("aprobado", "desempate", True),
        ("rechazado", "desempate", True),
    ],
)
def test_to_candidate_review(decision: str, mode: str, note: bool) -> None:
    review = to_candidate_review(_decision(decision=decision, mode=mode))
    assert review.origin == "por_revisora"
    assert review.status == ("approved" if decision == "aprobado" else "rejected")
    assert review.reviewed_by == "ana-r"
    assert review.reviewed_at == T9
    assert review.candidate_sha256 == SHA
    assert review.review_note == (backoffice_note("d000000000000001") if note else None)


def _review(
    cid: str = CID_1,
    at: datetime = T9,
    status: str = "approved",
    sha: str | None = SHA,
    note: str | None = None,
    reviewer: str = "ana-r",
) -> CandidateReview:
    return CandidateReview(
        cid,
        status,  # type: ignore[arg-type]
        reviewed_by=reviewer,
        reviewed_at=at,
        candidate_sha256=sha,
        review_note=note,
        origin="por_revisora",
    )


def test_merge_las_cuatro_salidas_y_otras_entradas_tal_cual() -> None:
    other = _review("2123456789abcdef", note="A mano.")
    existing = [
        other,
        _review(CID_1, T9),  # igual → sin_cambios
        _review(CID_2, T9),  # anterior → actualizada
        _review("3123456789abcdef", T11),  # posterior → conservada
    ]
    imported = [
        _review("4123456789abcdef", T10),  # nueva
        _review("3123456789abcdef", T10, "rejected", None, "No."),
        _review(CID_2, T10),
        _review(CID_1, T9),
    ]
    merged = merge_reviewer_file("ana-r", existing, imported)
    assert merged.outcomes == (
        (CID_1, "sin_cambios"),
        (CID_2, "actualizada"),
        ("3123456789abcdef", "conservada"),
        ("4123456789abcdef", "nueva"),
    )
    assert merged.changed
    by_id = {r.candidate_id: r for r in merged.file.reviews}
    assert by_id["2123456789abcdef"] is other
    assert by_id[CID_2].reviewed_at == T10
    assert by_id["3123456789abcdef"].reviewed_at == T11
    assert [r.candidate_id for r in merged.file.reviews] == sorted(by_id)


def test_merge_mismo_instante_en_otra_zona_es_sin_cambios() -> None:
    plus_one = T10.astimezone(timezone(timedelta(hours=1)))
    current = _review(CID_1, plus_one)
    merged = merge_reviewer_file("ana-r", [current], [_review(CID_1, T10)])
    assert merged.outcomes == ((CID_1, "sin_cambios"),)
    assert not merged.changed
    assert merged.file.reviews == (current,)


def test_merge_mismo_instante_y_distinta_falla() -> None:
    with pytest.raises(InvalidBackofficeExportError, match=f"{CID_1}: .*mismo instante"):
        merge_reviewer_file(
            "ana-r", [_review(CID_1, T10)], [_review(CID_1, T10, "rejected", None, "No.")]
        )


@pytest.mark.parametrize("field", ["status", "sha", "note"])
def test_merge_distinta_en_cada_campo_y_anterior_se_actualiza(field: str) -> None:
    options: dict[str, dict[str, Any]] = {
        "status": {"status": "rejected", "sha": None, "note": "No."},
        "sha": {"sha": "b" * 64},
        "note": {"note": "Otra."},
    }
    changes = options[field]
    imported = _review(CID_1, T10, **changes)
    merged = merge_reviewer_file("ana-r", [_review(CID_1, T9)], [imported])
    assert merged.outcomes == ((CID_1, "actualizada"),)


def test_reviewer_file_valida_su_contenido() -> None:
    with pytest.raises(InvalidBackofficeExportError, match="otra persona"):
        ReviewerFile("ana-r", (_review(reviewer="luis-r"),))
    with pytest.raises(InvalidBackofficeExportError, match="por candidate_id"):
        ReviewerFile("ana-r", (_review(CID_2), _review(CID_1)))
    with pytest.raises(InvalidBackofficeExportError, match="nombre"):
        ReviewerFile("ana_r", ())


# --- Historia #839 (ADR 0156) ----------------------------------------------------------------


def _decision_839(decision: str = "rechazado", qualifiers: tuple[str, ...] = ()) -> object:
    from datetime import UTC, datetime

    from parcel_intel.domain.backoffice_export import ExportedDecision

    return ExportedDecision(
        candidate_id="0123456789abcdef",
        candidate_sha256="a" * 64,
        decision=decision,  # type: ignore[arg-type]
        reviewer="ana-r",
        decided_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
        decision_id="d000000000000001",
        mode="simple",
        qualifiers=qualifiers,  # type: ignore[arg-type]
    )


def test_calificativos_de_una_decision_exportada_839() -> None:
    from dataclasses import replace

    import pytest as _pytest

    from parcel_intel.domain.backoffice_export import (
        InvalidBackofficeExportError,
        merge_reviewer_file,
        to_candidate_review,
    )

    decision = _decision_839(qualifiers=("desplazado_transitable",))
    review = to_candidate_review(decision)  # type: ignore[arg-type]
    assert review.qualifiers == ("desplazado_transitable",)
    with _pytest.raises(InvalidBackofficeExportError, match="solo con una revisión rechazado"):
        _decision_839("aprobado", ("desplazado_transitable",))
    # Reconvertir es una decisión posterior: sale `actualizada`; mismo instante distinto: error.
    plain = to_candidate_review(_decision_839())  # type: ignore[arg-type]
    later = replace(review, reviewed_at=review.reviewed_at.replace(hour=10))  # type: ignore[union-attr]
    merged = merge_reviewer_file("ana-r", (plain,), (later,))
    assert merged.outcomes == (("0123456789abcdef", "actualizada"),)
    with _pytest.raises(InvalidBackofficeExportError):
        merge_reviewer_file("ana-r", (plain,), (review,))
