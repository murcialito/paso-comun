"""Recintos SIGPAC de la Comunidad de Madrid como capa interna (historia #239, ADR 0069).

Lista blanca: geometría (con huecos) y `USO_SIGPAC`. Ningún otro campo del DBF entra aquí:
ni identificadores SIGPAC (`DN_PK`, `POLIGONO`, `PARCELA`, `RECINTO`) ni nada más. La capa
nace `solo_uso_interno` (licencia `asumido`, REGISTRY.md, historia #216) y nunca se publica.

`EnclosurePart` es un polígono con huecos propio de SIGPAC: `domain.geometry.Geometry` no
modela huecos, y descartarlos haría que #241 contase dos veces las «islas» (otro recinto
dentro del hueco). Solo stdlib.
"""

import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.provenance import Provenance

SIGPAC_SOURCE = "sigpac"
SIGPAC_SRID = 25830
SIGPAC_LICENSE = (
    "CC BY 4.0 (asumido: el Acuerdo de Distribución del FEGA que cita el feed no se ha leído; "
    "REGISTRY.md, historia #216). Fuente de los datos: FONDO ESPAÑOL DE GARANTÍA AGRARIA O.A. "
    "(SIGPAC, CC BY 4.0). Datos transformados: reproyectados y reducidos a geometría y uso."
)
SIGPAC_NOTICE = (
    "uso SIGPAC orientativo (declaración de ayudas PAC): indicio a verificar, nunca prueba "
    "del uso real"
)
KNOWN_SIGPAC_USE_CODES: frozenset[str] = frozenset(
    {
        "TA", "OV", "PR", "IM", "CA", "ED", "VO", "PA", "IV", "VI", "FY",
        "FO", "PS", "AG", "ZU", "FS", "TH", "VF", "OF", "FV", "FL",
    }
)  # fmt: skip
"""Los 21 códigos de la tabla de #216 (REGISTRY.md). La tabla completa del FEGA tiene más:
un código fuera de esta lista NO es error, se conserva y se cuenta (CA7)."""

_INE_RE = re.compile(r"^\d{5}$")


class SigpacDiscardReason(Enum):
    NULL_SHAPE = "geometria_vacia"
    UNREPAIRABLE = "geometria_invalida_no_reparable"
    DELETED_RECORD = "registro_borrado"


@dataclass(frozen=True)
class EnclosurePart:
    """Un polígono: anillo exterior y huecos, cerrados, en EPSG:25830."""

    exterior: Ring
    holes: tuple[Ring, ...] = ()

    def __post_init__(self) -> None:
        for ring in (self.exterior, *self.holes):
            if len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("cada anillo de un recinto debe ir cerrado y con 4 puntos o más")


@dataclass(frozen=True)
class SigpacEnclosure:
    """Recinto SIGPAC reducido a la lista blanca: geometría y uso. Sin identificadores
    SIGPAC (`DN_PK`, `POLIGONO`, `PARCELA`, `RECINTO`) ni ningún otro campo del DBF.
    `record_number` es la posición (1..n) del registro en el Shapefile cacheado: sirve
    para ordenar y para el `id` del GeoJSON, no es un identificador de la fuente."""

    record_number: int
    use_code: str  # USO_SIGPAC tal cual, sin espacios; puede ser "" (CA7)
    parts: tuple[EnclosurePart, ...]  # nunca vacía
    srid: int  # siempre 25830
    repaired: bool = False

    def __post_init__(self) -> None:
        if self.record_number < 1:
            raise ValueError("record_number empieza en 1")
        if not self.parts:
            raise ValueError(f"el recinto {self.record_number} no tiene partes")
        if self.srid != SIGPAC_SRID:
            raise ValueError(
                f"el recinto {self.record_number} está en EPSG:{self.srid}, "
                f"se esperaba EPSG:{SIGPAC_SRID}"
            )
        if self.use_code != self.use_code.strip():
            raise ValueError(f"el uso del recinto {self.record_number} lleva espacios")

    @property
    def known_use(self) -> bool:
        return self.use_code in KNOWN_SIGPAC_USE_CODES

    @property
    def has_holes(self) -> bool:
        return any(part.holes for part in self.parts)


@dataclass(frozen=True)
class SigpacDiscard:
    record_number: int
    reason: SigpacDiscardReason


@dataclass(frozen=True)
class MunicipalSigpacEnclosures:
    """Recintos del fichero SIGPAC de un término (el ZIP ya es por municipio: no se recorta
    con el límite del IGN). `enclosures` vacía = «sin recintos», válido."""

    ine_code: str
    name: str  # del título del feed de servicio
    enclosures: tuple[SigpacEnclosure, ...]  # orden por record_number
    discarded: tuple[SigpacDiscard, ...]  # orden por record_number
    provenance: Provenance  # source=SIGPAC_SOURCE, url=ZIP, redistribution=INTERNAL_ONLY
    source_sha256: str  # sha256 del ZIP cacheado
    data_date: str  # <updated> del feed del municipio, ISO 8601 tal cual
    notice: str = SIGPAC_NOTICE

    def __post_init__(self) -> None:
        if not _INE_RE.match(self.ine_code):
            raise ValueError("el código INE debe tener 5 dígitos")
        numbers = [e.record_number for e in self.enclosures]
        if numbers != sorted(numbers) or len(set(numbers)) != len(numbers):
            raise ValueError("los recintos deben ir ordenados por registro y sin repetir")
        discarded = [d.record_number for d in self.discarded]
        if discarded != sorted(discarded) or len(set(discarded)) != len(discarded):
            raise ValueError("los descartes deben ir ordenados por registro y sin repetir")
        if set(numbers) & set(discarded):
            raise ValueError("un registro no puede ser recinto y descarte a la vez")

    @property
    def repaired_count(self) -> int:
        return sum(1 for e in self.enclosures if e.repaired)

    @property
    def with_holes_count(self) -> int:
        return sum(1 for e in self.enclosures if e.has_holes)

    @property
    def empty_use_count(self) -> int:
        return sum(1 for e in self.enclosures if e.use_code == "")

    @property
    def unknown_use_counts(self) -> MappingProxyType[str, int]:
        """Usos no vacíos fuera de `KNOWN_SIGPAC_USE_CODES`, ordenados por código."""
        counts = Counter(e.use_code for e in self.enclosures if e.use_code and not e.known_use)
        return MappingProxyType(dict(sorted(counts.items())))

    @property
    def discarded_counts(self) -> dict[SigpacDiscardReason, int]:
        counts = Counter(d.reason for d in self.discarded)
        return {reason: counts[reason] for reason in SigpacDiscardReason if counts[reason]}


@dataclass(frozen=True)
class SigpacLayerFailure:
    ine_code: str
    reason: str


@dataclass(frozen=True)
class SigpacLayerBatch:
    layers: tuple[MunicipalSigpacEnclosures, ...]
    failures: tuple[SigpacLayerFailure, ...]
