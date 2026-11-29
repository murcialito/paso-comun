from typing import Protocol

from parcel_intel.domain.disappearance import YearObservation


class YearObservationSource(Protocol):
    """Capacidad: leer las observaciones por vuelo de los candidatos de un municipio (#252).

    Sin fichero devuelve `()`. Un fichero que no cumple el formato lanza
    `YearObservationFileError` (nunca `()`), y el mensaje no repite el valor rechazado."""

    def observations(self, municipality_code: str) -> tuple[YearObservation, ...]: ...
