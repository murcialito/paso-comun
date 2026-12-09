"""sha256 de la capa derivada de planeamiento de un municipio (historia #416, ADR 0128).

El mismo cálculo que guarda `planeamiento-trozos` en `capa_planeamiento.sha256` (los bytes de
`<directorio>/<ine>.geojson`, `GeoJsonPlanningLayerReader`): si la capa cambia, el informe de
planeamiento por trozo está caducado (ADR 0096 §1). Sin red.
"""

import hashlib
from pathlib import Path


class FilePlanningLayerDigest:
    """Implementa `PlanningLayerDigest` sobre `<directory>/<ine>.geojson`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def sha256(self, municipality_code: str) -> str | None:
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()


__all__ = ["FilePlanningLayerDigest"]
