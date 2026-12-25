"""Cómo una línea atraviesa una banda alrededor de unas zonas (historia #1021, ADR 0170).

Solo stdlib. La geometría (engordar, intersecar) vive en el adapter; el dominio compara números.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LineAreaTraversal:
    band_m: float  # metros de la línea dentro de la unión de las zonas engordada `band_m` (>= 0)
    crosses: bool  # entra y sale de la unión de las zonas, de lado a lado

    def __post_init__(self) -> None:
        if not math.isfinite(self.band_m) or self.band_m < 0.0:
            raise ValueError("metros de banda negativos o no finitos")
