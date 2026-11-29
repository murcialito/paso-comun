from typing import Protocol

from parcel_intel.domain.public_utility_forest import DerivedPublicUtilityForestLayer


class MunicipalPublicUtilityForestLayerPort(Protocol):
    """Capacidad: capa derivada de montes de utilidad pública de un municipio (historia
    #224, ADR 0067)."""

    def get_layer(self, municipality_code: str) -> DerivedPublicUtilityForestLayer:
        """`PublicUtilityForestLayerUnavailableError` si no hay fichero. Un fichero que
        existe y no vale es un fallo real (error del adapter), nunca «ausente»."""
        ...
