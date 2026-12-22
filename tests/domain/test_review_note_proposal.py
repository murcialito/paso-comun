"""Texto de nota propuesto (historia #840, ADR 0158): reglas, prioridad, fronteras, genérico,
determinismo, tope, vocabulario y huella de plantillas."""

import pytest

from parcel_intel.domain.cut_candidate import CutCondition
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, TrailShape
from parcel_intel.domain.review_note_proposal import (
    CONDITION_PHRASES,
    MAX_PROPOSED_NOTE,
    REJECT_LABELS,
    REJECT_RULES,
    SIGNAL_LABELS,
    TEMPLATES,
    InvalidNoteProposalError,
    NoteProposal,
    ProposalSignal,
    note_proposal_text_hash,
    paved_fraction,
    propose_notes,
)

SRID = 25830
X0, Y0 = 440_000.0, 4_430_000.0
FORBIDDEN = ("ilegal", "cerrado", "cerrada", "corte", "usurp", "delito", "propietari", "dueño")
ALL_SIGNALS = (
    ProposalSignal("parcela_no_camino", "dentro_de_cierre", 0.7),
    ProposalSignal("ocupacion_franja_sigpac", "dentro_de_cierre", 0.456),
    ProposalSignal("limite_poligono_catastral", "existencia_previa", 0.3),
)
BOTH: tuple[CutCondition, ...] = ("no_se_distingue", "dentro_de_cierre")


def line(x1: float, x2: float, y: float = 0.0) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(((X0 + x1, Y0 + y), (X0 + x2, Y0 + y)),), srid=SRID)


def notes(
    length: float,
    *,
    paved: tuple[TrailShape, ...] | None = None,
    road: bool | None = None,
    conditions: tuple[CutCondition, ...] = ("dentro_de_cierre",),
    signals: tuple[ProposalSignal, ...] = (),
) -> NoteProposal:
    return propose_notes(
        stretch=line(0, length),
        length_m=length,
        conditions=conditions,
        signals=signals,
        paved=paved,
        road_connection=road,
    )


# --- Rechazo: reglas y prioridad ------------------------------------------------------------


def test_va_por_carretera_names_the_measured_figures() -> None:
    proposal = notes(100, paved=(line(0, 40),))  # puntos medios 0,5..49,5 a <= 10 m: 50 %
    assert proposal.reject_rule == "va_por_carretera"
    assert proposal.rejected == (
        "Va por carretera: el 50 % del tramo (50 m de 100 m) discurre a 10 m o menos de una vía "
        "asfaltada de la red de transporte del IGN."
    )


def test_paved_boundary_49_percent_does_not_apply() -> None:
    assert paved_fraction(line(0, 100), (line(0, 39),)) == pytest.approx(0.49)
    assert notes(100, paved=(line(0, 39),)).reject_rule is None


def test_paved_boundary_distance_10_applies_and_11_does_not() -> None:
    assert notes(100, paved=(line(0, 100, y=10),)).reject_rule == "va_por_carretera"
    assert notes(100, paved=(line(0, 100, y=11),)).reject_rule is None


def test_paved_ignores_polygons_and_empty_layer() -> None:
    square = Geometry(
        rings=(((X0, Y0), (X0 + 100, Y0), (X0 + 100, Y0 + 1), (X0, Y0 + 1), (X0, Y0)),),
        srid=SRID,
    )
    assert notes(100, paved=(square,)).reject_rule is None
    assert notes(100, paved=()).reject_rule is None


def test_paved_has_priority_over_crossing_and_artefact() -> None:
    proposal = notes(30, paved=(line(0, 30),), road=True)
    assert proposal.reject_rule == "va_por_carretera"
    assert proposal.rejected.startswith("Va por carretera:")
    for other in ("Cruce o glorieta", "Artefacto de geometría"):
        assert other not in proposal.rejected


def test_crossing_up_to_60_m_with_road_connection() -> None:
    assert notes(60, road=True).rejected == (
        "Cruce o glorieta: tramo corto (60 m) en contacto con la red de transporte del IGN."
    )
    assert notes(60.5, road=True).reject_rule is None
    assert notes(50, road=False).reject_rule is None
    assert notes(50, road=None).reject_rule is None


def test_crossing_has_priority_over_artefact() -> None:
    assert notes(30, road=True).reject_rule == "cruce_o_glorieta"


def test_artefact_below_40_m() -> None:
    assert notes(39.9).rejected == (
        "Artefacto de geometría: tramo de solo 40 m, cerca de la longitud mínima de un "
        "candidato (25 m)."
    )
    assert notes(39.9).reject_rule == "artefacto_geometria"
    assert notes(40).reject_rule is None


def test_generic_rejection_states_no_unmeasured_fact() -> None:
    proposal = notes(120)
    assert proposal.reject_rule is None
    assert proposal.rejected == (
        "No se mantiene como indicio a verificar tras revisar la evidencia del paquete "
        "(tramo de 120 m)."
    )
    for label in REJECT_LABELS.values():
        assert label not in proposal.rejected


def test_rule_prefix_is_the_quick_reason_label() -> None:
    assert tuple(REJECT_LABELS) == REJECT_RULES
    for rule in REJECT_RULES:
        assert TEMPLATES[rule].startswith(f"{REJECT_LABELS[rule]}:")


# --- Aprobado y dudoso ------------------------------------------------------------------------


def test_approved_summarises_conditions_and_signal_support() -> None:
    proposal = notes(150, conditions=BOTH, signals=ALL_SIGNALS)
    assert proposal.approved == (
        "Se mantiene como indicio a verificar (tramo de 150 m): "
        f"{CONDITION_PHRASES['no_se_distingue']}; {CONDITION_PHRASES['dentro_de_cierre']}. "
        f"{SIGNAL_LABELS['parcela_no_camino']}: 70 % del tramo. "
        f"{SIGNAL_LABELS['ocupacion_franja_sigpac']}: 46 % del tramo. "
        f"Corrobora que el trazado existía: {SIGNAL_LABELS['limite_poligono_catastral']}."
    )


def test_approved_skips_unsupported_unknown_and_repeated_signals() -> None:
    signals = (
        ProposalSignal("parcela_no_camino", "dentro_de_cierre", 0.0),
        ProposalSignal("senal_desconocida", "dentro_de_cierre", 0.9),
        ProposalSignal("ocupacion_franja_sigpac", "dentro_de_cierre", 0.5),
        ProposalSignal("ocupacion_franja_sigpac", "dentro_de_cierre", 0.8),
    )
    approved = notes(100, signals=signals).approved
    assert SIGNAL_LABELS["parcela_no_camino"] not in approved
    assert "desconocida" not in approved
    assert approved.count(SIGNAL_LABELS["ocupacion_franja_sigpac"]) == 1
    assert approved.endswith(": 50 % del tramo.")


def test_doubtful_is_generic() -> None:
    assert notes(80).doubtful == (
        "Dudoso: la evidencia del paquete no basta para decidir (tramo de 80 m)."
    )


def test_rounding_is_python_half_even() -> None:
    assert "(tramo de 42 m)" in notes(42.5).doubtful
    assert "(tramo de 44 m)" in notes(43.5).doubtful


# --- Invariantes ------------------------------------------------------------------------------


def test_same_input_gives_identical_text() -> None:
    first = notes(150, paved=(line(0, 100),), road=True, conditions=BOTH, signals=ALL_SIGNALS)
    second = notes(150, paved=(line(0, 100),), road=True, conditions=BOTH, signals=ALL_SIGNALS)
    assert first == second


def _every_text() -> list[str]:
    cases = [
        notes(100, paved=(line(0, 100),), conditions=BOTH, signals=ALL_SIGNALS),
        notes(30, road=True, conditions=BOTH, signals=ALL_SIGNALS),
        notes(30),
        notes(99_999.5, conditions=BOTH, signals=ALL_SIGNALS),
    ]
    return [t for p in cases for t in (p.approved, p.rejected, p.doubtful)]


def test_every_text_fits_and_avoids_verdict_vocabulary() -> None:
    for text in _every_text():
        assert 0 < len(text) <= MAX_PROPOSED_NOTE
        lowered = text.lower()
        for word in FORBIDDEN:
            assert word not in lowered, word


def test_note_proposal_rejects_bad_texts() -> None:
    ok = "Texto válido."
    with pytest.raises(InvalidNoteProposalError):
        NoteProposal("x" * (MAX_PROPOSED_NOTE + 1), ok, ok, None)
    with pytest.raises(InvalidNoteProposalError):
        NoteProposal(ok, "Ver 28043A00100001.", ok, None)
    with pytest.raises(InvalidNoteProposalError):
        NoteProposal(ok, ok, "https://x/?parcela=1", None)
    with pytest.raises(InvalidNoteProposalError):
        NoteProposal(ok, ok, "Es ilegal", None)
    with pytest.raises(InvalidNoteProposalError):
        NoteProposal(" ", ok, ok, None)


def test_stretch_must_be_metric() -> None:
    with pytest.raises(InvalidNoteProposalError):
        propose_notes(
            stretch=MultiLineGeometry(lines=(((0.0, 0.0), (1.0, 1.0)),), srid=4326),
            length_m=100,
            conditions=("dentro_de_cierre",),
            signals=(),
            paved=None,
            road_connection=None,
        )


def test_template_fingerprint_is_pinned() -> None:
    """Cambiar una plantilla, una frase o un umbral cambia la huella: se ve en la PR."""
    assert note_proposal_text_hash() == (
        "1e2d83f504b13a8352338dd8c247d38b128648db932f02144042f9f83afddf8e"
    )
