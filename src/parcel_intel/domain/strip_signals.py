"""Contrato común de las señales de franja — historia #534, ADR de #534.

Cada señal interna da, por pieza `via` de la capa de vías pecuarias, un resultado
(estrechamiento por Catastro #243, ocupación por SIGPAC #241, parcela en la franja #443).
Este módulo dice, de cada una, qué método acepta, de qué fuente deriva, si su fichero lista
todas las piezas y con qué comando se regenera. Añadir una señal es añadir una entrada aquí
y su lector `StripSignalSource`. Solo stdlib.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD
from parcel_intel.domain.strip_occupation import OCCUPATION_METHOD
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.width_signal import WIDTH_METHOD

StripSignalSourceKind = Literal["catastro", "sigpac"]


@dataclass(frozen=True)
class StripSignalSpec:
    signal: StripSignalName
    method: str  # versión aceptada
    derived_from: StripSignalSourceKind
    lists_all_pieces: bool  # True en #243 y #443; False en #241
    regenerate_hint: str  # «regenera con <comando>»


_SPECS = (
    StripSignalSpec(
        "estrechamiento_via_pecuaria",
        WIDTH_METHOD,
        "catastro",
        True,
        "regenera con estrechamiento-via-pecuaria",
    ),
    StripSignalSpec(
        "ocupacion_franja_sigpac",
        OCCUPATION_METHOD,
        "sigpac",
        False,
        "regenera con ocupacion-franja",
    ),
    StripSignalSpec(
        "parcela_en_franja",
        PARCEL_STRIP_METHOD,
        "catastro",
        True,
        "regenera con parcela-en-franja",
    ),
)

STRIP_SIGNALS: Mapping[StripSignalName, StripSignalSpec] = MappingProxyType(
    {spec.signal: spec for spec in sorted(_SPECS, key=lambda spec: spec.signal)}
)
"""Orden por nombre. La revisión de franjas (#534) admite las señales de este mapa que
tengan lector; `parcela_en_franja` la conecta #446."""
