"""Port de los índices de paquetes de despliegues anteriores de una tanda — historia #1081,
ADR 0179 §4."""

from collections.abc import Mapping
from typing import Protocol


class TandaPreviousIndexSource(Protocol):
    """Capacidad: leer, de los despliegues anteriores de un municipio de una tanda en revisión,
    el `indicio` de cada (tramo_id, huella) que tuvo. Ni el mapa `traslados_tanda@1` ni R2 lo
    guardan, y las raíces de una copia de tanda lo necesitan en `curated/`."""

    def indicios(self, municipality_code: str) -> Mapping[tuple[str, str], str]:
        """De (tramo_id, tramo_sha256) a `indicio`. Sin directorio del municipio, `{}`. Lanza
        `TandaPreviousIndexError` (detalle fijo) si un índice no es legible o no pasa la
        barrera."""
        ...
