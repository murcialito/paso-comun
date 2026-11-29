from typing import Protocol

from parcel_intel.domain.sigpac_enclosure import MunicipalSigpacEnclosures


class SigpacEnclosurePort(Protocol):
    """Capacidad: recintos SIGPAC de un término municipal (código INE de 5 dígitos).

    Es el único contrato que consume la señal de ocupación (#241), con el mismo adapter y la
    caché cruda en modo sin red (historia #239, ADR 0069)."""

    def get_municipal_enclosures(self, ine_code: str) -> MunicipalSigpacEnclosures:
        """Nunca devuelve una lista parcial: o todos los recintos legibles del fichero
        (con los descartes contados) o una excepción. Sin recintos = enclosures vacía."""
        ...
