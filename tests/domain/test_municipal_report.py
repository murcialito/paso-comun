"""Modelo del informe por (destinatario, municipio), resumen e índice (historia #570)."""

import dataclasses

import pytest

from parcel_intel.domain.municipal_report import (
    DEFAULT_FIELD_CHECK,
    HistoricMapEvidence,
    InvalidMunicipalReportError,
    Report,
    ReportStretch,
    StretchEvidence,
    build_indexes,
    build_report,
    summarize,
    with_field_check,
)
from parcel_intel.domain.network_priority import CLOSING_SENTENCE

A = "a" * 16
B = "b" * 16
C = "c" * 16
NO_EVIDENCE = StretchEvidence("sin_datos", ())


def _stretch(cid: str = A, **changes: object) -> ReportStretch:
    values: dict[str, object] = {
        "candidate_id": cid,
        "conditions": ("dentro_de_cierre",),
        "confidence": 0.5,
        "competence_area": "vias_pecuarias",
        "review_mode": "simple",
        "priority_score": 2,
        "priority_reason": None,
        "evidence": NO_EVIDENCE,
    }
    values.update(changes)
    return ReportStretch(**values)  # type: ignore[arg-type]


def _report(*stretches: ReportStretch, code: str = "28043", rid: str = "ent") -> Report:
    return build_report(rid, "Entidad sintética", code, [], stretches or (_stretch(),))


def test_comprobacion_de_campo_por_defecto_sin_comprobar() -> None:
    assert _stretch().field_check == DEFAULT_FIELD_CHECK == "sin_comprobar"
    with pytest.raises(InvalidMunicipalReportError):
        _stretch(field_check="quizas")


def test_orden_de_revision_y_resumen() -> None:
    low = _stretch(A, priority_score=0, confidence=0.9)
    high = _stretch(B, priority_score=3, confidence=0.1, conditions=("no_se_distingue",))
    none = _stretch(
        C, priority_score=None, priority_reason="sin fichero de prioridad", confidence=0.99
    )
    report = _report(none, low, high)
    assert [s.candidate_id for s in report.stretches] == [B, A, C]
    assert report.summary.stretch_count == 3
    assert dict(report.summary.type_counts) == {"no_se_distingue": 1, "dentro_de_cierre": 2}
    assert report.summary.without_priority == 1
    assert report.summary.priority_note == CLOSING_SENTENCE


def test_resumen_cuenta_evidencia() -> None:
    evidence = StretchEvidence(
        "deslindada", (HistoricMapEvidence("mtn50_historico", "aparece", None),)
    )
    report = _report(_stretch(A, evidence=evidence), _stretch(B))
    assert dict(report.summary.legal_state_counts)["deslindada"] == 1
    assert dict(report.summary.legal_state_counts)["sin_datos"] == 1
    assert report.summary.with_historic_map == 1


def test_el_resumen_debe_casar_y_los_tramos_estar_ordenados() -> None:
    report = _report(_stretch(A), _stretch(B, priority_score=0))
    with pytest.raises(InvalidMunicipalReportError, match="resumen"):
        dataclasses.replace(report, summary=summarize([_stretch(A)]))
    with pytest.raises(InvalidMunicipalReportError, match="orden"):
        dataclasses.replace(report, stretches=tuple(reversed(report.stretches)))


def test_prioridad_puntuacion_o_motivo() -> None:
    with pytest.raises(InvalidMunicipalReportError):
        _stretch(priority_score=None, priority_reason=None)
    with pytest.raises(InvalidMunicipalReportError):
        _stretch(priority_score=1, priority_reason="x")


def test_evidencia_valida_estados_y_mapas() -> None:
    with pytest.raises(InvalidMunicipalReportError):
        StretchEvidence("inventado", ())  # type: ignore[arg-type]
    with pytest.raises(InvalidMunicipalReportError):
        HistoricMapEvidence("catastro_vt", "aparece", None)


def test_informe_sin_tramos_o_con_texto_vetado() -> None:
    with pytest.raises(InvalidMunicipalReportError):
        build_report("ent", "Entidad", "28043", [], [])
    with pytest.raises(InvalidMunicipalReportError, match="correo"):
        build_report("ent", "a@b.es", "28043", [], [_stretch()])


def test_comprobacion_de_campo_se_aplica_por_tramo() -> None:
    base = _report(_stretch(A), _stretch(B, priority_score=0))
    report = with_field_check(base, {B: "comprobado"})
    assert [s.field_check for s in report.stretches] == ["sin_comprobar", "comprobado"]
    assert report.summary.field_checked == 1
    with pytest.raises(InvalidMunicipalReportError):
        with_field_check(report, {C: "comprobado"})


def test_indice_reune_por_destinatario_y_no_repite_clave() -> None:
    r1 = _report(code="28043")
    r2 = _report(_stretch(B), _stretch(C, priority_score=0), code="28001")
    other = _report(code="28043", rid="ayto")
    indexes = build_indexes([r1, r2, other])
    assert [i.recipient_id for i in indexes] == ["ayto", "ent"]
    entity_index = indexes[1]
    assert [(e.municipality_code, e.stretch_count) for e in entity_index.entries] == [
        ("28001", 2),
        ("28043", 1),
    ]
    assert entity_index.total_stretches == 3
    with pytest.raises(InvalidMunicipalReportError):
        build_indexes([r1, r1])
