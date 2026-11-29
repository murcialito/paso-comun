"""Tests de `ShapelyEnclosureCover` (historia #241, ADR 0071). Geometrías sintéticas."""

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyEnclosureCover
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.sigpac_enclosure import SigpacEnclosure
from parcel_intel.domain.strip_occupation import StripCover
from tests.strip_occupation_support import enclosure, part, square

STRIP = Geometry((square(0, 0, 100, 10),), 25830)  # 1000 m²


def _areas(cover: StripCover) -> dict[str, float]:
    return {u.use_code: u.area_m2 for u in cover.by_use}


def _cover(*enclosures: SigpacEnclosure, strip: Geometry = STRIP) -> StripCover:
    return ShapelyEnclosureCover().cover(strip, enclosures)


def test_franja_sin_anillos_da_area_cero() -> None:
    assert _cover(strip=Geometry((), 25830)) == StripCover(0.0, ())


def test_franja_con_srid_distinto_lanza_value_error() -> None:
    # Un recinto con otro srid ni se construye (`SigpacEnclosure.__post_init__`).
    with pytest.raises(ValueError):
        _cover(enclosure(1, "TA", square(0, 0, 50, 10)), strip=Geometry(STRIP.rings, 4326))


def test_un_recinto_cubre_media_franja() -> None:
    cover = _cover(enclosure(1, "TA", square(-10, -10, 50, 20)))
    assert cover.strip_area_m2 == pytest.approx(1000.0)
    assert _areas(cover) == pytest.approx({"TA": 500.0})


def test_solape_se_asigna_al_primero_y_no_cuenta_dos_veces() -> None:
    cover = _cover(
        enclosure(1, "PR", square(0, 0, 60, 10)),
        enclosure(2, "TA", square(40, 0, 100, 10)),
        enclosure(3, "TA", square(0, 0, 100, 10)),  # duplicado total: no suma nada
    )
    assert _areas(cover) == pytest.approx({"PR": 600.0, "TA": 400.0})
    assert sum(_areas(cover).values()) == pytest.approx(1000.0)


def test_hueco_e_isla_cuentan_cada_uno_con_su_uso() -> None:
    outer = part(square(0, -10, 100, 20), square(40, -5, 60, 15, clockwise=False))
    cover = _cover(
        enclosure(1, "TA", outer),
        enclosure(2, "PR", square(40, -5, 60, 15)),
    )
    assert _areas(cover) == pytest.approx({"PR": 200.0, "TA": 800.0})


def test_hueco_sin_isla_queda_sin_recinto() -> None:
    outer = part(square(0, -10, 100, 20), square(40, -5, 60, 15, clockwise=False))
    assert _areas(_cover(enclosure(1, "OV", outer))) == pytest.approx({"OV": 800.0})


def test_recinto_multiparte_suma_sus_partes() -> None:
    cover = _cover(enclosure(1, "VI", square(0, 0, 20, 10), square(80, 0, 100, 10)))
    assert _areas(cover) == pytest.approx({"VI": 400.0})


def test_franja_de_dos_anillos_y_recinto_entre_ellos() -> None:
    strip = Geometry((square(0, 0, 100, 10), square(200, 0, 300, 10)), 25830)
    cover = _cover(enclosure(1, "TA", square(50, -5, 250, 15)), strip=strip)
    assert cover.strip_area_m2 == pytest.approx(2000.0)
    assert _areas(cover) == pytest.approx({"TA": 1000.0})


def test_contacto_solo_por_borde_no_aporta_area() -> None:
    assert _cover(enclosure(1, "TA", square(100, 0, 200, 10))).by_use == ()


def test_uso_vacio_se_conserva_tal_cual_y_ordenado() -> None:
    cover = _cover(
        enclosure(1, "TA", square(0, 0, 30, 10)),
        enclosure(2, "", square(30, 0, 60, 10)),
        enclosure(3, "FF", square(60, 0, 90, 10)),
    )
    assert [u.use_code for u in cover.by_use] == ["", "FF", "TA"]


def test_recinto_invalido_se_repara() -> None:
    bow_tie = ((0.0, 0.0), (100.0, 10.0), (100.0, 0.0), (0.0, 10.0), (0.0, 0.0))
    cover = _cover(enclosure(1, "TA", bow_tie))
    assert 0 < _areas(cover)["TA"] <= 1000.0 + 1e-6
