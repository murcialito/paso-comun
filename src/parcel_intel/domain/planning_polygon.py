import unicodedata
from dataclasses import dataclass
from datetime import date
from enum import Enum

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.provenance import Provenance, Redistribution

PLANNING_LICENSE = "CC BY 4.0 Comunidad de Madrid"
"""Licencia leída en REGISTRY.md (historia #388): `AccessConstraints` del workspace
`UsoDelSuelo` de IDEM. Es la única que se trata como redistribuible."""

PLANNING_NOTICE = (
    "capa de contexto: clasificación del suelo según la capa de planeamiento de IDEM; "
    "la fecha es la del instrumento de la capa, no prueba su vigencia actual"
)

_REDISTRIBUTABLE_LICENSES = frozenset({PLANNING_LICENSE})


def redistribution_for_license(license_text: str | None) -> Redistribution:
    """`PUBLIC` solo si la licencia leída permite redistribuir; cualquier otra, o ninguna,
    deja la capa en `INTERNAL_ONLY` (historia #398, CA5)."""
    if license_text in _REDISTRIBUTABLE_LICENSES:
        return Redistribution.PUBLIC
    return Redistribution.INTERNAL_ONLY


class PlanningCategory(Enum):
    """Categoría cerrada de un polígono de planeamiento."""

    URBANO = "urbano"
    URBANIZABLE = "urbanizable"
    NO_URBANIZABLE = "no_urbanizable"
    PARCELACION_CATALOGADA = "parcelacion_catalogada"


class UnknownPlanningClassificationError(ValueError):
    """Un valor de `DS_CLASIF_GEN` que no es ninguna categoría conocida: se falla en
    vez de adivinar (el servicio podría haber cambiado)."""


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


_CATALOGED_PARCELLATIONS = "catalogo de parcelaciones ilegales"


def classify_planning(general: str, detail: str) -> PlanningCategory:
    """Categoría cerrada a partir de `DS_CLASIF_GEN` y `DS_CLASIF_DET`.

    El detalle «No urbanizable incluido en Catálogo de parcelaciones ilegales» es
    `parcelacion_catalogada`; el resto sale de la clasificación general («no urbanizable»
    antes que «urbanizable», que es subcadena suya; «apto para urbanizar» es urbanizable)."""
    if _CATALOGED_PARCELLATIONS in _normalize(detail):
        return PlanningCategory.PARCELACION_CATALOGADA
    general_norm = _normalize(general)
    if "no urbanizable" in general_norm:
        return PlanningCategory.NO_URBANIZABLE
    if "urbanizable" in general_norm or "apto para urbanizar" in general_norm:
        return PlanningCategory.URBANIZABLE
    if general_norm.startswith("suelo urbano"):
        return PlanningCategory.URBANO
    raise UnknownPlanningClassificationError(f"clasificación general desconocida: {general!r}")


@dataclass(frozen=True)
class PlanningPolygon:
    """Polígono de clasificación del suelo de IDEM (`UsoDelSuelo`), por municipio.

    Solo lo que se lee de la lista blanca; el dominio no tiene dónde guardar titularidad."""

    record_id: str  # CDID de IDEM
    category: PlanningCategory
    general_classification: str
    detailed_classification: str
    instrument: str
    approval_date: date | None
    bocm_date: date | None
    parts: tuple[PolygonPart, ...]  # nunca vacía; con sus huecos (historia #494)
    srid: int
    provenance: Provenance

    def __post_init__(self) -> None:
        if not self.parts:
            raise ValueError(f"el polígono {self.record_id} no tiene partes")
