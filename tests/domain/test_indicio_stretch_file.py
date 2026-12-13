"""Coherencia del fichero de tramos con el informe interno (historia #459, ADR 0097)."""

from dataclasses import replace

import pytest

from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.strip_axis import AXIS_METHOD, StripAxis
from parcel_intel.domain.trail import SourceKind

WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)  # lo contiene todo

X, Y = 460000.0, 4436000.0
AXIS = StripAxis("vp-2804399", ((X, Y), (X + 1000, Y)), 1000.0, 1, 0, (), 2000.0)


def _file() -> st.IndicioStretchFile:
    with_axis = st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        (((X + 10, Y + 2), (X + 90, Y + 2)), ((X + 500, Y), (X + 700, Y))),
        AXIS,
        20.0,
        "28043",
        ("28043",),
        WORLD,
    )
    without = st.without_axis(
        "b" * 16,
        "AUSENTE_EN_FUENTE",
        "catastro_vt",
        (((X, Y), (X, Y + 1)),),
        None,
        "sin_eje_via_no_pecuaria",
        None,
    )
    return st.IndicioStretchFile(
        municipality_code="28043",
        discrepancy_criterion_id="discrepancia_trazados@3",
        method=st.STRETCH_METHOD,
        axis_method=AXIS_METHOD,
        thresholds=tuple(sorted(st.stretch_thresholds().items())),
        indicios=(with_axis, without),
    )


Expected = list[tuple[str, DiscrepancyKind, SourceKind, int]]
EXPECTED: Expected = [
    ("a" * 16, "SOLAPE", "ign_red_transporte", 2),
    ("b" * 16, "AUSENTE_EN_FUENTE", "catastro_vt", 1),
]


def _check(file: st.IndicioStretchFile, expected: Expected = EXPECTED) -> None:
    st.check_stretch_file(file, "28043", "discrepancia_trazados@3", expected)


def _reason(file: st.IndicioStretchFile, expected: Expected = EXPECTED) -> str:
    with pytest.raises(st.StretchFileMismatchError) as error:
        _check(file, expected)
    return error.value.reason


def test_fichero_coherente_pasa() -> None:
    file = _file()
    assert len(file.indicios[0].stretches) == 2
    _check(file)


def test_otro_metodo_o_umbrales() -> None:
    assert _reason(replace(_file(), method="tramos_indicio@1")) == st.STRETCH_FILE_METHOD
    assert _reason(replace(_file(), axis_method="otro@1")) == st.STRETCH_FILE_METHOD
    thresholds = dict(st.stretch_thresholds(), hueco_fusion_m=30.0)
    assert (
        _reason(replace(_file(), thresholds=tuple(sorted(thresholds.items()))))
        == st.STRETCH_FILE_METHOD
    )


def test_no_corresponde_al_informe() -> None:
    assert _reason(replace(_file(), municipality_code="28013")) == st.STRETCH_FILE_MISMATCH
    assert _reason(replace(_file(), discrepancy_criterion_id="x@2")) == st.STRETCH_FILE_MISMATCH
    assert _reason(_file(), list(reversed(EXPECTED))) == st.STRETCH_FILE_MISMATCH
    assert _reason(_file(), EXPECTED[:1]) == st.STRETCH_FILE_MISMATCH
    other_kind: Expected = [("a" * 16, "DESPLAZAMIENTO", "ign_red_transporte", 2), EXPECTED[1]]
    assert _reason(_file(), other_kind) == st.STRETCH_FILE_MISMATCH
    other_counterpart: Expected = [("a" * 16, "SOLAPE", "catastro_vt", 2), EXPECTED[1]]
    assert _reason(_file(), other_counterpart) == st.STRETCH_FILE_MISMATCH
    other_pieces: Expected = [("a" * 16, "SOLAPE", "ign_red_transporte", 3), EXPECTED[1]]
    assert _reason(_file(), other_pieces) == st.STRETCH_FILE_MISMATCH


def _with_first(indicio: st.IndicioStretches) -> st.IndicioStretchFile:
    file = _file()
    return replace(file, indicios=(indicio, file.indicios[1]))


def test_tramos_no_validos() -> None:
    first = _file().indicios[0]
    a, b = first.stretches
    cases = [
        replace(first, stretches=(replace(a, km_end=a.km_start), b)),  # km no creciente
        replace(first, stretches=(b, a)),  # tramos desordenados
        replace(first, stretches=(a, replace(b, stretch_id=a.stretch_id))),  # id repetido
        replace(first, stretches=(replace(a, stretch_id="ti-xyz"), b)),  # fuera de forma
        replace(first, stretches=(replace(a, line=((X, Y),)), b)),  # línea de un punto
        replace(first, stretches=(replace(a, municipality_code="28013"), b)),
        replace(first, no_axis_reason="sin_eje_anejo"),  # motivo y tramos a la vez
        replace(
            first,
            pieces=(replace(first.pieces[0], stretch_id="ti-" + "f" * 16),) + first.pieces[1:],
        ),  # trozo que apunta a un tramo inexistente
        replace(first, route_id=None),
    ]
    for case in cases:
        assert _reason(_with_first(case)) == st.STRETCH_FILE_INVALID


def test_motivos_sin_ids() -> None:
    for reason in (
        st.STRETCH_FILE_MISSING,
        st.STRETCH_FILE_INVALID,
        st.STRETCH_FILE_MISMATCH,
        st.STRETCH_FILE_METHOD,
    ):
        assert "tramos-indicio" in reason and "ti-" not in reason
