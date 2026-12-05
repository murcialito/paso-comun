"""Contrato común de las señales de franja — historia #534, ADR de #534; puerta de
publicación de #538.

Cada señal interna da, por pieza `via` de la capa de vías pecuarias, un resultado
(estrechamiento por Catastro #243, ocupación por SIGPAC #241, parcela en la franja #443).
Este módulo dice, de cada una, qué método acepta, de qué fuente deriva, si su fichero lista
todas las piezas, con qué comando se regenera y (#538) si se puede publicar: por lectura
transformada de Catastro (ADR 0041) o por una confirmación de licencia del fundador
(SIGPAC). Añadir una señal es añadir una entrada aquí y su lector `StripSignalSource`.
Solo stdlib.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal

from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD
from parcel_intel.domain.published_strip_texts import (
    PARCEL_STRIP_EVIDENCE_TEMPLATE,
    SIGPAC_EVIDENCE_TEMPLATE,
    WIDTH_EVIDENCE_TEMPLATE,
)
from parcel_intel.domain.strip_occupation import OCCUPATION_METHOD
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.width_signal import WIDTH_METHOD

StripSignalSourceKind = Literal["catastro", "sigpac"]

TRANSFORMED_READING: Literal["lectura_transformada"] = "lectura_transformada"
"""Puerta de las señales de Catastro: se publica la lectura transformada con cita, fecha y
aviso de no fehaciencia, nunca el dato original (ADR 0041)."""


@dataclass(frozen=True)
class RedistributionConfirmation:
    """El fundador confirma que la licencia de una fuente permite redistribuir lo derivado."""

    confirmed_by_founder: date
    confirmation_url: str  # comentario del fundador que confirma la licencia


SIGPAC_REDISTRIBUTION_CONFIRMATION: RedistributionConfirmation | None = None
"""Hoy `None`: la licencia de SIGPAC está `sin resolver` (REGISTRY.md, #546). Encenderla es
una PR del fundador que fija esta constante, anota `redistribucion: publicable` y la URL en
la sección «SIGPAC de la Comunidad de Madrid» de REGISTRY.md y cambia la marca que escriben
#239/#241 (un test lo comprueba)."""

PublicationGate = RedistributionConfirmation | None | Literal["lectura_transformada"]


@dataclass(frozen=True)
class StripSignalSpec:
    signal: StripSignalName
    method: str  # versión aceptada
    derived_from: StripSignalSourceKind
    lists_all_pieces: bool  # True en #243 y #443; False en #241
    regenerate_hint: str  # «regenera con <comando>»
    publication_gate: PublicationGate = None  # #538
    evidence_template: str | None = None  # texto aprobado con {porcentaje}; None = sin texto
    citation: StripSignalSourceKind = "catastro"  # cita y atribución de la fuente

    @property
    def gate_open(self) -> bool:
        """La puerta de licencia está abierta (lectura transformada o confirmación)."""
        return self.publication_gate is not None

    @property
    def publishable(self) -> bool:
        """Puerta abierta y texto de evidencia aprobado (#446 añadirá el de su señal)."""
        return self.gate_open and self.evidence_template is not None


_SPECS = (
    StripSignalSpec(
        "estrechamiento_via_pecuaria",
        WIDTH_METHOD,
        "catastro",
        True,
        "regenera con estrechamiento-via-pecuaria",
        publication_gate=TRANSFORMED_READING,
        evidence_template=WIDTH_EVIDENCE_TEMPLATE,
        citation="catastro",
    ),
    StripSignalSpec(
        "ocupacion_franja_sigpac",
        OCCUPATION_METHOD,
        "sigpac",
        False,
        "regenera con ocupacion-franja",
        publication_gate=SIGPAC_REDISTRIBUTION_CONFIRMATION,
        evidence_template=SIGPAC_EVIDENCE_TEMPLATE,
        citation="sigpac",
    ),
    StripSignalSpec(
        "parcela_en_franja",
        PARCEL_STRIP_METHOD,
        "catastro",
        True,
        "regenera con parcela-en-franja",
        publication_gate=TRANSFORMED_READING,
        evidence_template=PARCEL_STRIP_EVIDENCE_TEMPLATE,  # #446: sin porcentaje
        citation="catastro",
    ),
)

STRIP_SIGNALS: Mapping[StripSignalName, StripSignalSpec] = MappingProxyType(
    {spec.signal: spec for spec in sorted(_SPECS, key=lambda spec: spec.signal)}
)
"""Orden por nombre. La revisión de franjas (#534) admite las señales de este mapa que
tengan lector; `parcela_en_franja` la conecta #446."""
