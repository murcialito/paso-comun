from typing import Protocol

from parcel_intel.domain.watercourse_easement import DerivedWatercourseEasementLayer


class MunicipalWatercourseEasementLayerPort(Protocol):
    """Capacidad: capa derivada de la zona de servidumbre aproximada de los cauces de un
    municipio (historia #251, ADR 0072)."""

    def get_layer(self, municipality_code: str) -> DerivedWatercourseEasementLayer:
        """`WatercourseEasementLayerUnavailableError` si no hay fichero. Un fichero que
        existe y no vale es un fallo real (error del adapter), nunca «ausente»."""
        ...
