from typing import Protocol

from parcel_intel.domain.named_place import DerivedNamedPlaceLayer


class MunicipalNamedPlaceLayerPort(Protocol):
    """Capacidad: capa derivada del NGBE de un municipio (historia #632, hija B de #619)."""

    def get_layer(self, municipality_code: str) -> DerivedNamedPlaceLayer:
        """`NamedPlaceLayerUnavailableError` si no hay fichero. Un fichero que existe y no
        vale es un fallo real (error del adapter), nunca «ausente»."""
        ...
