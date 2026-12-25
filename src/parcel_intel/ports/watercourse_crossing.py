"""Ports de la señal de cruce de cauce (historia #1009, ADR 0169)."""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from parcel_intel.domain.watercourse_crossing import WatercourseCrossingAssessment, WatercourseZones


class WatercourseZoneSource(Protocol):
    """Capacidad: leer la capa PUBLICADA de servidumbre de cauces de un municipio, ya en
    EPSG:25830 y agrupada por cauce."""

    def read(self, municipality_code: str) -> WatercourseZones | None:
        """`None` si no hay fichero. Uno que no vale lanza `WatercourseZonesInvalidError`
        (motivo fijo, sin rutas)."""
        ...


class WatercourseCrossingStore(Protocol):
    """Capacidad: guardar el fichero INTERNO `cruce_cauce@1` de cada municipio."""

    def write(self, assessments: Sequence[WatercourseCrossingAssessment], computed_on: date) -> int:
        """Todo o nada: valida y serializa todos antes de escribir el primero; devuelve los
        ficheros escritos. Un fallo lanza `WatercourseCrossingWriteError` (texto fijo)."""
        ...
