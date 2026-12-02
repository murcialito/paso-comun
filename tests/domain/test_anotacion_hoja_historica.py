"""Dominio de las anotaciones de hojas históricas (historia #306)."""

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.historic_sheet_annotation import (
    DocumentaryExtreme,
    InvalidSheetAnnotationError,
    SheetAnnotation,
    SheetAnnotationState,
    documentary_extreme,
    invert_affine,
    is_extrapolated,
    list_pairs,
    parse_sheet_date,
    reconcile_annotations,
    sheet_source_text,
    stretch_crosses_sheet,
)
from parcel_intel.domain.renovation_sheet import FittedSheet
from tests import historic_sheet_support as s

CAND = s.candidate()


def _annotation(**changes: object) -> SheetAnnotation:
    base = SheetAnnotation(
        candidate_id=CAND.candidate_id,
        unit_id="28043-3R-POL12",
        result="no_consta",
        sheet_date="2005-11",
        access_date=date(2026, 11, 28),
        reviewed_by="revisora-1",
        reviewed_at=datetime(2026, 11, 28, tzinfo=UTC),
        sheet_fingerprint=s.SHEET_FP,
        candidate_fingerprint=s.fingerprint_of(CAND),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _state(
    *annotations: SheetAnnotation,
    sheets: tuple[FittedSheet, ...] = (),
    cand: CutCandidate = CAND,
) -> SheetAnnotationState:
    chosen = sheets or (s.sheet(),)
    refs = [(sh, s.image_ref(sh.unit_id)) for sh in chosen]
    pairs = list_pairs([cand], refs)
    return reconcile_annotations("28043", [cand], list(chosen), pairs, list(annotations))


def test_inversa_de_la_afin() -> None:
    t = s.TRANSFORM
    inv = invert_affine(t.a, t.b, t.c, t.d, t.e, t.f)
    assert inv == (-450000.0, 1.0, 0.0, 4440800.0, 0.0, -1.0)
    with pytest.raises(ValueError):
        invert_affine(0, 0, 0, 0, 0, 0)


def test_cruce_con_la_hoja() -> None:
    sheet, ref = s.sheet(), s.image_ref()
    assert stretch_crosses_sheet(sheet, ref, [s.INSIDE])
    assert not stretch_crosses_sheet(sheet, ref, [s.FAR_AWAY])
    # un tramo que atraviesa la hoja sin tener ningún vértice dentro
    through = ((449900.0, 4440600.0), (451100.0, 4440600.0))
    assert stretch_crosses_sheet(sheet, ref, [through])


def test_extrapolacion_solo_con_envolvente() -> None:
    assert not is_extrapolated(s.sheet(), [s.OUTSIDE_HULL])  # cuadrícula: sin envolvente
    approx = s.sheet("28043-2R-POL12", product="2R", accuracy="aproximada", loo=5.0)
    assert not is_extrapolated(approx, [s.INSIDE])
    assert is_extrapolated(approx, [s.OUTSIDE_HULL])


def test_pares_ordenados_y_sin_hoja() -> None:
    other = s.candidate("b" * 16, s.FAR_AWAY)
    pairs = list_pairs(
        [other, CAND],
        [(s.sheet(), s.image_ref())],
    )
    assert [(p.candidate_id, p.unit_id, p.product) for p in pairs] == [
        (CAND.candidate_id, "28043-3R-POL12", "3R")
    ]


def test_fecha_de_la_hoja() -> None:
    assert parse_sheet_date("2005") == (2005, "2005")
    assert parse_sheet_date("2005-11-03")[0] == 2005
    for bad in ("05", "2005-13", "2005-02-30", "2005/11", ""):
        with pytest.raises(ValueError):
            parse_sheet_date(bad)


def test_anotacion_invalida_no_repite_el_valor() -> None:
    with pytest.raises(InvalidSheetAnnotationError) as error:
        _annotation(result="quizas")
    assert "quizas" not in str(error.value)
    with pytest.raises(InvalidSheetAnnotationError):
        _annotation(unit_id="otra")
    with pytest.raises(InvalidSheetAnnotationError):
        _annotation(reviewed_at=datetime(2026, 11, 28))  # sin zona horaria
    with pytest.raises(InvalidSheetAnnotationError):
        _annotation(sheet_fingerprint="x")
    with pytest.raises(InvalidSheetAnnotationError):
        _annotation(candidate_id="zz")


def test_reconciliar_vigente_y_caducada() -> None:
    assert _state(_annotation()).annotations[0].status == "vigente"
    stale_sheet = _state(_annotation(sheet_fingerprint="2" * 64))
    assert stale_sheet.annotations[0].stale_reasons == ("hoja",)
    assert stale_sheet.stale() == ((CAND.candidate_id, "28043-3R-POL12"),)
    stale_candidate = _state(_annotation(candidate_fingerprint="3" * 64))
    assert stale_candidate.annotations[0].stale_reasons == ("candidato",)
    assert not stale_candidate.is_current()


def test_pendientes() -> None:
    state = _state()
    assert len(state.pending()) == 1
    assert _state(_annotation()).pending() == ()


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_id": "9" * 16},  # candidato inexistente
        {"unit_id": "28043-3R-POL99"},  # hoja sin encaje
        {"sheet_date": "1990"},  # fuera del periodo del producto
    ],
)
def test_reconciliar_rechaza(changes: dict[str, object]) -> None:
    with pytest.raises(InvalidSheetAnnotationError):
        _state(_annotation(**changes))


def test_reconciliar_rechaza_hoja_que_no_cruza() -> None:
    far = s.candidate(line=s.FAR_AWAY)
    with pytest.raises(InvalidSheetAnnotationError, match="no cruza"):
        _state(_annotation(candidate_id=far.candidate_id), cand=far)


def test_par_repetido() -> None:
    with pytest.raises(InvalidSheetAnnotationError, match="repetido"):
        _state(_annotation(), _annotation())


def test_encaje_aproximado_exige_separacion() -> None:
    approx = s.sheet("28043-2R-POL12", product="2R", accuracy="aproximada", loo=5.0)
    base = {"unit_id": "28043-2R-POL12", "sheet_date": "2000"}
    with pytest.raises(InvalidSheetAnnotationError, match="aproximado"):
        _state(_annotation(result="consta", **base), sheets=(approx,))
    ok = _state(_annotation(result="consta", separation_confirmed=True, **base), sheets=(approx,))
    assert ok.annotations[0].status == "vigente"
    inconclusive = _state(_annotation(result="no_concluyente", **base), sheets=(approx,))
    assert inconclusive.annotations[0].annotation.result == "no_concluyente"


def _extreme(*annotations: SheetAnnotation) -> DocumentaryExtreme:
    sheets = (s.sheet("28043-2R-POL12", product="2R"), s.sheet())
    state = _state(*annotations, sheets=sheets)
    return documentary_extreme(CAND.candidate_id, state.annotations)


def _consta_2r() -> SheetAnnotation:
    return _annotation(unit_id="28043-2R-POL12", result="consta", sheet_date="2001")


def test_extremo_intervalo() -> None:
    extreme = _extreme(_consta_2r(), _annotation())
    assert extreme.kind == "intervalo"
    assert extreme.text == "consta en 2001 (2R); no consta en 2005 (3R)"
    assert extreme.interval == (2001, 2005)
    assert "polígono 12" in (extreme.last_consta.source if extreme.last_consta else "")


def test_extremo_parcial_y_sin_anotaciones() -> None:
    assert _extreme(_consta_2r()).text == "consta en 2001 (2R)"
    assert _extreme(_annotation()).text == "no consta en 2005 (3R)"
    assert _extreme().kind == "sin_anotaciones"
    inconclusive = _annotation(result="no_concluyente")
    assert _extreme(inconclusive).kind == "sin_anotaciones"


def test_extremo_contradictorio_y_sin_caducadas() -> None:
    reappears = _annotation(unit_id="28043-2R-POL12", result="no_consta", sheet_date="1995")
    consta_late = _annotation(result="consta", sheet_date="2006")
    extreme = _extreme(reappears, consta_late)
    assert extreme.kind == "contradictorio"
    stale = _annotation(sheet_fingerprint="2" * 64)
    assert _extreme(stale).kind == "sin_anotaciones"


def test_el_texto_no_da_causa_ni_fecha_de_corte() -> None:
    text = _extreme(_consta_2r(), _annotation()).text.lower()
    for word in ("corte", "cerr", "ilegal", "propiet"):
        assert word not in text


def test_procedencia_de_la_anotacion() -> None:
    text = sheet_source_text("3R", 12, "A", date(2026, 11, 28))
    assert text == (
        "Dirección General del Catastro, cartografía histórica, Sede Electrónica, "
        "3R, polígono 12, hoja A, acceso 2026-11-28"
    )
