from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.sigpac_enclosure import SigpacEnclosure
from parcel_intel.domain.strip_occupation import MunicipalOccupationReport, StripCover


class EnclosureCoverPort(Protocol):
    """Capacidad: área de una franja cubierta por cada uso de unos recintos, sin contar dos
    veces lo solapado (historia #241, ADR 0071). Es un port porque el dominio no usa
    librerías de geometría y no se reimplementan a mano intersecciones con huecos
    (lecciones 0001-0002, ADR 0032)."""

    def cover(self, strip: Geometry, enclosures: Sequence[SigpacEnclosure]) -> StripCover:
        """`strip` en EPSG:25830 (cada anillo, un polígono sin huecos, como en la capa de
        #36); `enclosures` en el orden en que se asigna lo solapado (quien llama las pasa
        por `record_number`). `strip.rings == ()` -> `StripCover(0.0, ())`. Un srid distinto
        de 25830 en `strip` o en un recinto -> `ValueError`. Solo cuentan partes de
        dimensión 2."""
        ...


class StripOccupationSink(Protocol):
    """Capacidad: guardar el informe interno de ocupación de un municipio (#241)."""

    def write(self, report: MunicipalOccupationReport) -> None: ...
