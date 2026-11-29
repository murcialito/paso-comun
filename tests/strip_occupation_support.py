"""Dobles y fábricas sintéticas de la señal de ocupación de la franja (historia #241).

Todo es sintético: ninguna geometría ni uso es real. La franja de referencia es la de
`tests/width_signal_support.piece()`: 1000 x 10 m (10 000 m²) desde el origen.
"""

from datetime import date

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sigpac_enclosure import (
    SIGPAC_LICENSE,
    SIGPAC_SOURCE,
    EnclosurePart,
    MunicipalSigpacEnclosures,
    SigpacEnclosure,
)
from parcel_intel.domain.strip_occupation import MunicipalOccupationReport
from parcel_intel.ports.errors import SigpacSourceUnavailableError

SIGPAC_PROVENANCE = Provenance(
    SIGPAC_SOURCE,
    "https://idem.comunidad.madrid/sintetico.zip",
    date(2026, 11, 29),
    SIGPAC_LICENSE,
    Redistribution.INTERNAL_ONLY,
)
SHA256 = "a" * 64


def square(x0: float, y0: float, x1: float, y1: float, clockwise: bool = True) -> Ring:
    ring = ((x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0))
    return ring if clockwise else tuple(reversed(ring))


def part(exterior: Ring, *holes: Ring) -> EnclosurePart:
    return EnclosurePart(exterior, holes)


def enclosure(number: int, use: str, *parts: EnclosurePart | Ring) -> SigpacEnclosure:
    """Recinto con las partes dadas; un anillo suelto es una parte sin huecos."""
    built = tuple(p if isinstance(p, EnclosurePart) else EnclosurePart(p) for p in parts)
    return SigpacEnclosure(number, use, built, 25830)


def sigpac_of(*enclosures: SigpacEnclosure, ine: str = "28043") -> MunicipalSigpacEnclosures:
    return MunicipalSigpacEnclosures(
        ine_code=ine,
        name="Sintético",
        enclosures=tuple(enclosures),
        discarded=(),
        provenance=SIGPAC_PROVENANCE,
        source_sha256=SHA256,
        data_date="2025-12-15T15:00:00Z",
    )


class FakeSigpac:
    """`SigpacEnclosurePort`: devuelve la capa dada, o falta en la caché si es `None`."""

    def __init__(self, layer: MunicipalSigpacEnclosures | None) -> None:
        self._layer = layer
        self.requests: list[str] = []

    def get_municipal_enclosures(self, ine_code: str) -> MunicipalSigpacEnclosures:
        self.requests.append(ine_code)
        if self._layer is None:
            raise SigpacSourceUnavailableError(ine_code, "ZIP", "https://example.invalid/x.zip")
        return self._layer


class OccupationSink:
    def __init__(self) -> None:
        self.written: list[MunicipalOccupationReport] = []

    def write(self, report: MunicipalOccupationReport) -> None:
        self.written.append(report)
