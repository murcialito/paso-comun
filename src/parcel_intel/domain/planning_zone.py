"""Zona de planeamiento tal como se publica (historia #401, ADR 0119).

Es la capa derivada de #398 (con huecos desde #494) leída para publicarse: por polígono,
la categoría cerrada, el texto oficial LITERAL de IDEM, el instrumento y su fecha. El
texto oficial nunca se reescribe: ni tildes, ni mayúsculas, ni espacios. Ningún texto
propio del proyecto califica la clasificación: solo se cita.
"""

import math
import re
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.provenance import Provenance

PUBLISHED_PLANNING_PROPERTIES = (
    "categoria",
    "texto_oficial",
    "instrumento",
    "fecha_instrumento",
    "fecha_consulta",
)
"""Lista blanca de propiedades por feature publicada, en este orden."""

OFFICIAL_TEXT_RULE = (
    "texto literal de IDEM: DS_CLASIF_DET; si está vacío, DS_CLASIF_GEN; sin corregir"
)
"""Regla del `texto_oficial`; va en el `.procedencia.json` publicado."""

_MUNICIPALITY_CODE_RE = re.compile(r"\d{5}")


class InvalidPlanningZoneError(ValueError):
    """Una zona o una capa de planeamiento no cumple sus invariantes (#401).

    Los mensajes nombran el id y el campo, nunca el valor leído."""


def official_text(general: str, detail: str | None) -> str:
    """Literal: `detail` si no es None ni "" (sin strip ni normalización); si no, `general`."""
    if detail is not None and detail != "":
        return detail
    return general


@dataclass(frozen=True)
class PlanningZone:
    """Un polígono de clasificación del suelo listo para publicar. Sin titularidad.

    `parts` en EPSG:25830, con sus huecos, nunca vacía."""

    identifier: str  # CDID de IDEM
    category: PlanningCategory
    official_text: str
    instrument: str  # DS_DOCU literal
    instrument_date: date  # FC_AC
    parts: tuple[PolygonPart, ...]
    provenance: Provenance

    def __post_init__(self) -> None:
        object.__setattr__(self, "parts", tuple(self.parts))
        if not self.identifier:
            raise InvalidPlanningZoneError("zona de planeamiento sin identificador")
        if not self.official_text:
            raise InvalidPlanningZoneError(f"zona {self.identifier!r}: texto_oficial vacío")
        if not self.instrument:
            raise InvalidPlanningZoneError(f"zona {self.identifier!r}: instrumento vacío")
        if not self.parts:
            raise InvalidPlanningZoneError(f"zona {self.identifier!r} sin geometría")
        for part in self.parts:
            for ring in (part.exterior, *part.holes):
                for x, y in ring:
                    if not (math.isfinite(x) and math.isfinite(y)):
                        raise InvalidPlanningZoneError(
                            f"zona {self.identifier!r}: coordenada no finita"
                        )


@dataclass(frozen=True)
class DerivedPlanningLayer:
    """Capa derivada de planeamiento de un municipio. `zones` vacía = «sin planeamiento».

    `provenance` es la de la colección: la de IDEM o, con la capa vacía, la del límite del
    IGN (interna: no se publica)."""

    municipality_code: str
    municipality_name: str
    provenance: Provenance
    boundary_provenance: Provenance | None
    zones: tuple[PlanningZone, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "zones", tuple(self.zones))
        if not _MUNICIPALITY_CODE_RE.fullmatch(self.municipality_code):
            raise InvalidPlanningZoneError("código INE de 5 dígitos esperado")
        if not self.municipality_name:
            raise InvalidPlanningZoneError("capa de planeamiento sin nombre de municipio")
        identifiers = [zone.identifier for zone in self.zones]
        if len(set(identifiers)) != len(identifiers):
            raise InvalidPlanningZoneError("identificadores de zona repetidos")
        if self.zones and self.provenance.license is None:
            raise InvalidPlanningZoneError(
                "capa de planeamiento con zonas y sin licencia en su procedencia"
            )
