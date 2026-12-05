from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.street_directory import StreetDirectorySnapshot


class StreetDirectoryPort(Protocol):
    """Capacidad: viales del callejero oficial de los municipios pedidos (INE de 5 dígitos)
    -- historia #624, ADR 0114."""

    def get_street_roads(self, ine_codes: Sequence[str]) -> StreetDirectorySnapshot:
        """Todos los viales legibles de esos municipios, o una excepción; nunca una lista
        parcial. Un único ZIP para toda la Comunidad: se lee una vez por llamada."""
        ...
