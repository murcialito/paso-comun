from pathlib import Path

import numpy as np

from parcel_intel.adapters.sentinel2.radiometry import radiometric_check

FIXTURE = Path(__file__).parents[2] / "fixtures" / "sentinel2" / "radiometria_real.npz"


def test_recorte_real_de_una_escena_despejada_cumple_la_comprobacion() -> None:
    """S2B_30TVK_20260427_0_L2A, 800 m x 800 m sobre Colmenar de Oreja (REGISTRY.md)."""
    with np.load(FIXTURE) as data:
        check = radiometric_check(data["scl"], data["red"], data["nir"])
    assert check.valid_pixels > 1000
    assert check.red_p1 < 1000  # los DN ya no llevan el +1000
    assert check.share_red_below_1000 > 0.1
    assert check.ndvi_p95 < 1.0
    assert check.ok


def test_dn_con_el_1000_aun_sumado_no_pasa_la_comprobacion() -> None:
    scl = np.full((2, 2), 4, dtype=np.uint8)
    red = np.full((4, 4), 1500, dtype=np.uint16)
    nir = np.full((4, 4), 5000, dtype=np.uint16)
    assert not radiometric_check(scl, red, nir).ok


def test_sin_pixeles_validos_no_pasa() -> None:
    scl = np.full((2, 2), 9, dtype=np.uint8)
    red = np.full((4, 4), 500, dtype=np.uint16)
    assert not radiometric_check(scl, red, red).ok
