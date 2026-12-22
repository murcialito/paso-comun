"""Puertos de la solicitud del inventario de caminos (historia #249)."""

from typing import Protocol

from parcel_intel.domain.inventory_request_template import LegalReview


class LegalReviewSource(Protocol):
    def load(self) -> LegalReview | None:
        """`None` si no existe el fichero de revisión."""
        ...


class RequestPageSink(Protocol):
    def publish(self) -> str:
        """Escribe la página y devuelve su ruta."""
        ...

    def withdraw(self) -> None:
        """Quita la página si existe."""
        ...
