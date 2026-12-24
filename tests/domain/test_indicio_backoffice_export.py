"""Exportación e importación de decisiones de indicios (historia #566, CA1, CA4 y CA7)."""

import re
from datetime import UTC, datetime

import pytest

from parcel_intel.domain.backoffice_export import BACKOFFICE_NOTE_TEMPLATE
from parcel_intel.domain.indicio_backoffice_export import (
    INDICIO_EXPORT_SCHEMA,
    INDICIO_NOT_EXPORTED_REASONS,
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    IndicioExportSummary,
    IndicioReviewerFile,
    InvalidIndicioExportError,
    indicio_backoffice_note,
    merge_indicio_reviewer_file,
    to_indicio_review,
)
from parcel_intel.domain.indicio_package import TRAMO_ID_RE
from parcel_intel.domain.indicio_review import IndicioReview
from tests.infra.nodo_revision import node_eval_json

A, B, T = "revisora-a", "revisora-b", "murcialito"
ID1, ID2, INDICIO = "a1b2c3d4e5f60718", "c3d4e5f607182930-2", "aa00bb11cc22dd33"
SHA = "a" * 64
T9 = datetime(2026, 12, 1, 9, tzinfo=UTC)
T10 = datetime(2026, 12, 1, 10, tzinfo=UTC)
T11 = datetime(2026, 12, 1, 11, tzinfo=UTC)
T12 = datetime(2026, 12, 1, 12, tzinfo=UTC)
NO_EXPORTED = tuple((reason, 0) for reason in INDICIO_NOT_EXPORTED_REASONS)


def _decision(
    tramo: str = ID1,
    who: str = A,
    at: datetime = T9,
    value: str = "aprobado",
    mode: str = "doble",
    decision_id: str = "d000000000000001",
) -> ExportedIndicioDecision:
    return ExportedIndicioDecision(
        tramo,
        SHA,
        value,  # type: ignore[arg-type]
        who,
        at,
        decision_id,
        mode,  # type: ignore[arg-type]
    )


def _export(*decisions: ExportedIndicioDecision, regime: str = "doble") -> IndicioBackofficeExport:
    tramos = len({d.tramo_id for d in decisions})
    return IndicioBackofficeExport(
        "28043",
        T12,
        regime,  # type: ignore[arg-type]
        decisions,
        IndicioExportSummary(tramos, tramos, len(decisions), NO_EXPORTED),
    )


def test_el_esquema_y_los_motivos_son_los_de_indicios() -> None:
    assert INDICIO_EXPORT_SCHEMA == "exportacion_indicios@1"
    assert "dudoso" not in INDICIO_NOT_EXPORTED_REASONS
    assert len(INDICIO_NOT_EXPORTED_REASONS) == 5


def test_las_constantes_son_las_del_worker() -> None:
    """CA7 (lección de #463): la regex del tramo y los motivos, evaluados en Node."""
    worker = node_eval_json(
        'import { MOTIVOS_INDICIOS, TRAMO_ID_RE } from "./src/colecciones.js";'
        "process.stdout.write(JSON.stringify({motivos: MOTIVOS_INDICIOS,"
        " fuente: TRAMO_ID_RE.source, banderas: TRAMO_ID_RE.flags}));"
    )
    assert isinstance(worker, dict)
    assert worker["motivos"] == list(INDICIO_NOT_EXPORTED_REASONS)
    assert worker["fuente"] == TRAMO_ID_RE.pattern
    assert worker["banderas"] == "" and TRAMO_ID_RE.flags & re.IGNORECASE == 0


def test_la_nota_fija_es_la_de_candidatos() -> None:
    note = indicio_backoffice_note("d000000000000001")
    assert note == BACKOFFICE_NOTE_TEMPLATE.format(decision_id="d000000000000001")
    with pytest.raises(InvalidIndicioExportError):
        indicio_backoffice_note("nada")


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"tramo": "MAL"}, "tramo_id no cumple"),
        ({"tramo": "a1b2c3d4e5f60718-0"}, "tramo_id no cumple"),
        ({"value": "dudoso"}, "decision no reconocida"),
        ({"who": "con espacio"}, "revisora no es un alias"),
        ({"at": datetime(2026, 12, 1, 9)}, "decidido_en debe ser"),
        ({"decision_id": "xx"}, "decision_id no cumple"),
        ({"mode": "triple"}, "modalidad no reconocida"),
    ],
)
def test_decision_invalida(kwargs: dict[str, object], reason: str) -> None:
    with pytest.raises(InvalidIndicioExportError, match=reason):
        _decision(**kwargs)  # type: ignore[arg-type]


def test_huella_invalida() -> None:
    with pytest.raises(InvalidIndicioExportError, match="tramo_sha256 no son 64 hex"):
        ExportedIndicioDecision(ID1, "zz", "aprobado", A, T9, "d000000000000001", "doble")


def test_resumen_invalido() -> None:
    with pytest.raises(InvalidIndicioExportError, match="motivos esperados"):
        IndicioExportSummary(1, 1, 1, (("dudoso", 0),))
    with pytest.raises(InvalidIndicioExportError, match="tramos_exportados debe ser"):
        IndicioExportSummary(1, -1, 1, NO_EXPORTED)
    with pytest.raises(InvalidIndicioExportError, match="no_exportados.una_sola_decision"):
        IndicioExportSummary(1, 1, 1, tuple((r, -1) for r in INDICIO_NOT_EXPORTED_REASONS))


def test_exportacion_valida_y_sus_incoherencias() -> None:
    good = _export(_decision(who=A, at=T9), _decision(who=B, at=T10))
    assert good.summary.exported_tramos == 1
    with pytest.raises(InvalidIndicioExportError, match="repetida de la misma revisora"):
        _export(_decision(who=A), _decision(who=A, at=T10))
    with pytest.raises(InvalidIndicioExportError, match="posterior a exportado_en"):
        _export(_decision(at=datetime(2026, 12, 2, tzinfo=UTC)))
    with pytest.raises(InvalidIndicioExportError, match="decisiones_exportadas no cuadra"):
        IndicioBackofficeExport(
            "28043", T12, "doble", (_decision(),), IndicioExportSummary(1, 1, 5, NO_EXPORTED)
        )
    with pytest.raises(InvalidIndicioExportError, match="tramos_exportados no cuadra"):
        IndicioBackofficeExport(
            "28043", T12, "doble", (_decision(),), IndicioExportSummary(1, 2, 1, NO_EXPORTED)
        )
    with pytest.raises(InvalidIndicioExportError, match="tramos_con_decisiones no cuadra"):
        IndicioBackofficeExport(
            "28043", T12, "doble", (_decision(),), IndicioExportSummary(0, 1, 1, NO_EXPORTED)
        )
    with pytest.raises(InvalidIndicioExportError, match="municipio no es un código INE"):
        IndicioBackofficeExport(
            "2804", T12, "doble", (), IndicioExportSummary(0, 0, 0, NO_EXPORTED)
        )
    with pytest.raises(InvalidIndicioExportError, match="regimen no reconocido"):
        _export(_decision(), regime="otro")


def test_modalidad_incoherente_nombra_el_tramo() -> None:
    with pytest.raises(InvalidIndicioExportError, match=f"{ID1}: simple con régimen doble"):
        _export(_decision(mode="simple"), regime="doble")
    # Menor que su modalidad: lo completa el caso de uso.
    _export(_decision(tramo=ID2, mode="doble"))
    with pytest.raises(InvalidIndicioExportError, match=f"{ID2}: doble sin exactamente dos"):
        _export(
            _decision(tramo=ID2, who=A, mode="doble"),
            _decision(tramo=ID2, who=B, at=T10, mode="doble"),
            _decision(tramo=ID2, who="revisora-sintetica-c", at=T11, mode="doble"),
        )
    with pytest.raises(InvalidIndicioExportError, match="las decisiones del tramo tienen"):
        _export(_decision(who=A, mode="doble"), _decision(who=B, at=T10, mode="simple"))


@pytest.mark.parametrize(
    ("value", "mode", "note"),
    [
        ("aprobado", "simple", False),
        ("aprobado", "doble", False),
        ("rechazado", "simple", True),
        ("rechazado", "doble", True),
        ("aprobado", "desempate", True),
        ("rechazado", "desempate", True),
    ],
)
def test_to_indicio_review(value: str, mode: str, note: bool) -> None:
    review = to_indicio_review(_decision(value=value, mode=mode), INDICIO)
    assert review.status == ("approved" if value == "aprobado" else "rejected")
    assert (review.tramo_id, review.indicio, review.indicio_sha256) == (ID1, INDICIO, SHA)
    assert review.reviewed_by == A and review.reviewed_at == T9
    assert review.review_note == (indicio_backoffice_note("d000000000000001") if note else None)


def _review(tramo: str, at: datetime, status: str = "approved", who: str = A) -> IndicioReview:
    return IndicioReview(
        tramo,
        INDICIO,
        status,  # type: ignore[arg-type]
        who,
        at,
        SHA if status == "approved" else None,
        None if status == "approved" else "nota fija",
    )


def test_fusion_de_un_fichero_de_revisora() -> None:
    existing = [_review(ID1, T10), _review(ID2, T10)]
    imported = [_review(ID1, T9), _review(ID2, T11, "rejected")]
    merged = merge_indicio_reviewer_file(A, existing, imported)
    assert merged.outcomes == ((ID1, "conservada"), (ID2, "actualizada"))
    assert merged.changed
    assert [r.tramo_id for r in merged.file.reviews] == [ID1, ID2]
    unchanged = merge_indicio_reviewer_file(A, existing, existing)
    assert not unchanged.changed
    assert {o for _, o in unchanged.outcomes} == {"sin_cambios"}
    new = merge_indicio_reviewer_file(A, [], imported)
    assert {o for _, o in new.outcomes} == {"nueva"} and new.changed


def test_mismo_instante_distinta_falla_sin_valores() -> None:
    with pytest.raises(InvalidIndicioExportError) as error:
        merge_indicio_reviewer_file(A, [_review(ID1, T10)], [_review(ID1, T10, "rejected")])
    assert str(error.value) == (
        f"{ID1}: entrada de revisiones/ distinta con el mismo instante que la exportada"
    )


def test_fichero_de_revisora_valida_orden_y_autoria() -> None:
    IndicioReviewerFile(A, (_review(ID1, T9), _review(ID2, T9)))
    with pytest.raises(InvalidIndicioExportError, match="por tramo, sin repetir"):
        IndicioReviewerFile(A, (_review(ID2, T9), _review(ID1, T9)))
    with pytest.raises(InvalidIndicioExportError, match="de otra persona"):
        IndicioReviewerFile(A, (_review(ID1, T9, who=B),))
    with pytest.raises(InvalidIndicioExportError, match="nombre de fichero no válido"):
        IndicioReviewerFile("con espacio", ())
