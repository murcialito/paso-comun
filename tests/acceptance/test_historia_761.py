"""Historia #761: el límite municipal no tapa los tramos con indicio.

El halo del límite, bajo los trazados, asomaba entre los puntos de los indicios.
"""

from __future__ import annotations

import re
from pathlib import Path

ESTILOS = (Path(__file__).parents[2] / "site" / "estilos-capas.js").read_text(encoding="utf-8")


def test_halo_del_limite_discreto_en_ambos_temas() -> None:
    halos = re.findall(r"halo: \{ color: \"#\w+\", weight: (\d+), opacity: ([\d.]+) \}", ESTILOS)
    assert len(halos) == 2
    for peso, opacidad in halos:
        assert int(peso) <= 4 and float(opacidad) <= 0.5
