"""Concordancia entre revisoras (historia #242): función pura de dominio."""


from parcel_intel.domain.review_agreement import (
    NO_PAIRS,
    NO_VARIATION,
    ReviewPair,
    cohen_kappa,
)


def test_kappa_calculado_a_mano() -> None:
    # 3 A/A, 1 R/R, 1 A/R, 1 R/A: po = 4/6; pa = pb = 4/6; pe = 5/9; k = 0.25
    assert cohen_kappa(6, 4, 4, 4) == (0.25, None)


def test_kappa_sin_pares() -> None:
    assert cohen_kappa(0, 0, 0, 0) == (None, NO_PAIRS)


def test_kappa_sin_variacion() -> None:
    assert cohen_kappa(3, 3, 3, 3) == (None, NO_VARIATION)
    assert cohen_kappa(3, 3, 0, 0) == (None, NO_VARIATION)


def test_kappa_negativo() -> None:
    # Siempre en desacuerdo: po = 0, pe = 0.5, k = -1
    assert cohen_kappa(2, 0, 1, 1) == (-1.0, None)


def test_kappa_acuerdo_perfecto_con_variacion() -> None:
    assert cohen_kappa(4, 4, 2, 2) == (1.0, None)


def test_par_coincide() -> None:
    assert ReviewPair("a", "b", True, True).agrees
    assert not ReviewPair("a", "b", True, False).agrees
