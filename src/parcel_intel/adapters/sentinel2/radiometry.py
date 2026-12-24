"""Comprobación del desplazamiento radiométrico de una escena cacheada (CA13, ADR 0165).

Los items de Earth Search con `earthsearch:boa_offset_applied: true` ya traen el desplazamiento
de -1000 aplicado a los DN: la reflectancia es DN/10 000 y el `offset` del item no se aplica
(verificado el 2026-12-24 con tres escenas reales de la tesela 30TVK: p1 del DN de `red` en SCL
4/5 de 425 a 736, nunca >= 1 000). La comprobación exige lo que el fundador aceptó: hay píxeles
despejados con `red` < 1 000 y el NDVI p95 queda por debajo de 1.
"""

from dataclasses import dataclass

import numpy as np

SCL_VALID = (4, 5)
DN_FLOOR = 1000


@dataclass(frozen=True)
class RadiometricCheck:
    valid_pixels: int
    red_p1: float
    share_red_below_1000: float
    ndvi_p95: float

    @property
    def ok(self) -> bool:
        return self.valid_pixels > 0 and self.share_red_below_1000 > 0 and self.ndvi_p95 < 1.0


def radiometric_check(scl: np.ndarray, red: np.ndarray, nir: np.ndarray) -> RadiometricCheck:
    """`scl` a 20 m y `red`/`nir` a 10 m, de la misma ventana (SCL tiene la mitad de filas y
    columnas)."""
    scl10 = np.repeat(np.repeat(scl, 2, axis=0), 2, axis=1)
    valid = np.isin(scl10, SCL_VALID) & (red > 0) & (nir > 0)
    if not valid.any():
        return RadiometricCheck(0, float("nan"), 0.0, float("nan"))
    r = red[valid].astype(np.float64)
    n = nir[valid].astype(np.float64)
    ndvi = (n - r) / (n + r)
    return RadiometricCheck(
        valid_pixels=int(valid.sum()),
        red_p1=float(np.percentile(r, 1)),
        share_red_below_1000=float((r < DN_FLOOR).mean()),
        ndvi_p95=float(np.percentile(ndvi, 95)),
    )
