"""Dominio de la precisión con casos de campo (historia #548, ADR 0142). Fixtures sintéticas."""

import dataclasses

import pytest

from parcel_intel.domain import field_case
from parcel_intel.domain.candidate_evaluation import (
    MATCH_CRITERION_V1,
    SAMPLE_STEP_M,
    CandidateEvaluationInputError,
    EvaluableCandidate,
)
from parcel_intel.domain.field_case import EXCLUSION_REASONS
from parcel_intel.domain.field_precision import (
    EMPTY_FIELD_PRECISION,
    FIELD_PRECISION_OUT_REASONS,
    FieldPrecision,
    InvalidFieldPrecisionError,
    case_overlap_fraction,
    is_flagged,
    measure_field_precision,
    merge_field_precision,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from tests.field_precision_support import (
    INE,
    SHA_OLD,
    caso,
    escenario_ca9,
    fichero,
    linea,
    medido,
    referencia,
)

CEROS = tuple((r, 0) for r in EXCLUSION_REASONS)


def _fp(**changes: int) -> FieldPrecision:
    values: dict[str, object] = {
        "cases": 0,
        "positives": 0,
        "negatives": 0,
        "stale": 0,
        "no_longer_flagged": 0,
        "true_positives": 0,
        "false_positives": 0,
        "excluded": CEROS,
    }
    values.update(changes)
    return FieldPrecision(**values)  # type: ignore[arg-type]


def test_motivos_de_fuera_cerrados() -> None:
    assert FIELD_PRECISION_OUT_REASONS == ("caso_caducado", "ya_no_senalado")


def test_vacio_todo_a_cero_y_sin_cifra() -> None:
    assert EMPTY_FIELD_PRECISION.evaluable == 0
    assert EMPTY_FIELD_PRECISION.precision is None
    assert not EMPTY_FIELD_PRECISION.sufficient


@pytest.mark.parametrize(
    "changes",
    [
        {"cases": -1},
        {"cases": 1},  # sin etiqueta
        {"cases": 1, "positives": 1},  # sin clasificar
        {"cases": 1, "negatives": 1, "true_positives": 1},  # acierto sin positivo
    ],
)
def test_invariantes(changes: dict[str, int]) -> None:
    with pytest.raises(InvalidFieldPrecisionError):
        _fp(**changes)


def test_motivos_incompletos_o_desordenados() -> None:
    with pytest.raises(InvalidFieldPrecisionError):
        _fp(excluded=CEROS[1:])  # type: ignore[arg-type]
    with pytest.raises(InvalidFieldPrecisionError):
        _fp(excluded=tuple(reversed(CEROS)))  # type: ignore[arg-type]


def test_cifra_con_el_minimo_y_sin_ella_por_debajo() -> None:
    nueve = _fp(cases=9, positives=6, negatives=3, true_positives=6, false_positives=3)
    assert nueve.evaluable == 9 and nueve.precision is None
    diez = _fp(cases=10, positives=7, negatives=3, true_positives=7, false_positives=3)
    assert diez.sufficient and diez.precision == pytest.approx(0.7)


def test_el_minimo_se_lee_del_modulo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(field_case, "FIELD_CASE_MIN_EVALUABLE", 2)
    dos = _fp(cases=2, positives=1, negatives=1, true_positives=1, false_positives=1)
    assert dos.precision == pytest.approx(0.5)


def test_merge_suma_recuentos_y_motivos() -> None:
    fuera = tuple((r, 1 if r == "sin_campo" else 0) for r in EXCLUSION_REASONS)
    a = _fp(cases=5, positives=5, true_positives=5, excluded=fuera)  # type: ignore[arg-type]
    b = _fp(cases=5, positives=3, negatives=2, true_positives=2, false_positives=2, stale=1)
    total = merge_field_precision([a, b])
    assert (total.cases, total.true_positives, total.false_positives, total.stale) == (
        10,
        7,
        2,
        1,
    )
    assert total.excluded_count("sin_campo") == 1
    assert merge_field_precision([]) == EMPTY_FIELD_PRECISION


def test_fraccion_ponderada_por_longitud_de_linea() -> None:
    """CA13: una línea larga cubierta y una corta sin cubrir casan; al revés, no."""
    larga = ((460000.0, 4436000.0), (460090.0, 4436000.0))
    corta = ((470000.0, 4436000.0), (470010.0, 4436000.0))
    caso_geo = MultiLineGeometry((larga, corta), 25830)
    sobre_larga = MultiLineGeometry((larga,), 25830)
    sobre_corta = MultiLineGeometry((corta,), 25830)
    assert case_overlap_fraction(caso_geo, sobre_larga, 30.0, SAMPLE_STEP_M) == pytest.approx(0.9)
    assert case_overlap_fraction(caso_geo, sobre_corta, 30.0, SAMPLE_STEP_M) == pytest.approx(0.1)
    c = caso(1, geometria=caso_geo)
    assert is_flagged(c, [EvaluableCandidate("1" * 16, INE, sobre_larga)], MATCH_CRITERION_V1, INE)
    assert not is_flagged(
        c, [EvaluableCandidate("1" * 16, INE, sobre_corta)], MATCH_CRITERION_V1, INE
    )


def test_senalado_solo_por_elementos_del_mismo_municipio_y_a_distancia() -> None:
    c = caso(1)
    assert is_flagged(c, [medido(1)], MATCH_CRITERION_V1, INE)
    assert not is_flagged(c, [medido(1, ine="28999")], MATCH_CRITERION_V1, INE)
    assert not is_flagged(c, [medido(1, desplazamiento_m=40.0)], MATCH_CRITERION_V1, INE)


def test_por_elemento_y_no_por_union() -> None:
    """Dos elementos que cubren cada uno el 40 % no casan aunque juntos cubran el 80 %."""
    c = caso(1)  # 100 m desde x0
    ((a, _),) = linea(1).lines
    y = a[1]
    izq = EvaluableCandidate(
        "1" * 16,
        INE,
        MultiLineGeometry((((a[0] - 30.0, y), (a[0] - 30.0 + 40.0, y + 0.0)),), 25830),
    )
    der = EvaluableCandidate(
        "2" * 16,
        INE,
        MultiLineGeometry((((a[0] + 100.0 + 30.0 - 40.0, y), (a[0] + 130.0, y)),), 25830),
    )
    assert case_overlap_fraction(c.geometry, izq.shape, 30.0, SAMPLE_STEP_M) == pytest.approx(0.4)
    assert not is_flagged(c, [izq, der], MATCH_CRITERION_V1, INE)


def test_srid_distinto_lanza() -> None:
    otro = medido(1)
    raro = dataclasses.replace(otro, shape=MultiLineGeometry(otro.shape.lines, 4326))
    with pytest.raises(CandidateEvaluationInputError):
        measure_field_precision(fichero([caso(1)]), {}, [raro], MATCH_CRITERION_V1)


def test_ca9_en_dominio() -> None:
    file, actual, medidos = escenario_ca9()
    indicios = measure_field_precision(file, actual, medidos, MATCH_CRITERION_V1).collection(
        "indicios"
    )
    assert (indicios.cases, indicios.evaluable, indicios.stale, indicios.no_longer_flagged) == (
        12,
        9,
        1,
        2,
    )
    assert indicios.precision is None
    file, actual, medidos = escenario_ca9(con_positivo_extra=True)
    indicios = measure_field_precision(file, actual, medidos, MATCH_CRITERION_V1).collection(
        "indicios"
    )
    assert (indicios.true_positives, indicios.evaluable) == (7, 10)
    assert indicios.precision == pytest.approx(0.7)


def test_caducado_antes_que_ya_no_senalado_y_colecciones_aparte() -> None:
    casos = [caso(1), caso(2, "negativo", "candidatos")]
    actual = referencia(casos)
    actual[casos[0].key] = SHA_OLD  # caducado y además sin señalar
    result = measure_field_precision(fichero(casos), actual, [medido(2)], MATCH_CRITERION_V1)
    indicios, candidatos = result.collection("indicios"), result.collection("candidatos")
    assert (indicios.stale, indicios.no_longer_flagged) == (1, 0)
    assert (candidatos.false_positives, candidatos.cases) == (1, 1)


def test_motivos_del_fichero_pasan_tal_cual() -> None:
    file = fichero([caso(1)], fuera={"en_disputa": 2, "sin_comprobar": 3})
    result = measure_field_precision(file, referencia(file.cases), [], MATCH_CRITERION_V1)
    indicios = result.collection("indicios")
    assert indicios.excluded_count("en_disputa") == 2
    assert indicios.excluded_count("sin_comprobar") == 3
    assert indicios.no_longer_flagged == 1
