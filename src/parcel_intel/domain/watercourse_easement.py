"""Zona de servidumbre aproximada de las márgenes de un cauce (historia #250).

Aproximación «eje + semianchura + 5 m»: la servidumbre legal se mide desde el límite
de la ribera (art. 6 TRLA), no desde el eje, y no es deslinde. Capa de contexto, no indicio."""

import math
import re
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance

EASEMENT_WIDTH_M = 5.0
"""Anchura de la servidumbre (art. 6.1 a) TRLA)."""

WidthBasis = Literal["ancho_max", "ancho_min", "ninguna"]

EASEMENT_METHOD = "aproximación eje + semianchura + 5 m, no es deslinde"
EASEMENT_NOTICE = (
    "zona de servidumbre aproximada de las márgenes de los cauces; no es deslinde ni "
    "afirma nada sobre ninguna finca"
)
DERIVED_WORK_MARK = "Obra derivada de"
"""Marca exigida por la licencia del IGN (CC BY 4.0); la cadena exacta se fija en #251."""


@dataclass(frozen=True)
class WidthUsed:
    """Anchura del cauce que se usa y de dónde sale."""

    width_m: float
    basis: WidthBasis


def width_used(min_width_m: float | None, max_width_m: float | None) -> WidthUsed:
    """`ancho_max`; si falta, `ancho_min`; si faltan ambas, 0 con base «ninguna»."""
    if max_width_m is not None:
        return WidthUsed(width_m=max_width_m, basis="ancho_max")
    if min_width_m is not None:
        return WidthUsed(width_m=min_width_m, basis="ancho_min")
    return WidthUsed(width_m=0.0, basis="ninguna")


def buffer_distance_m(width: WidthUsed) -> float:
    """Distancia máxima de la franja al eje: semianchura + 5 m."""
    return width.width_m / 2.0 + EASEMENT_WIDTH_M


@dataclass(frozen=True)
class WatercourseEasementStrip:
    """Franja de servidumbre de un cauce, recortada al término de un municipio."""

    name: str | None
    width: WidthUsed
    geometry: Geometry  # EPSG:25830, nunca vacía
    provenance: Provenance


@dataclass(frozen=True)
class MunicipalWatercourseEasementLayer:
    """Franjas de servidumbre de un municipio; `strips` vacía = «sin cauces»."""

    municipality: MunicipalBoundary
    strips: tuple[WatercourseEasementStrip, ...]
    method: str = EASEMENT_METHOD
    notice: str = EASEMENT_NOTICE


WATERCOURSE_EASEMENT_ATTRIBUTION = "Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es"
"""Atribución pública (licencia del IGN, punto 4; tabla del SCNE leída el 2026-11-29,
historia #251, ADR 0071). Literal de `NOTICE`."""

WATERCOURSE_EASEMENT_CARD = (
    "Zona de servidumbre aproximada de la margen de un cauce (art. 6 TRLA), calculada a partir "
    "del eje del cauce de la capa del IGN. Es una aproximación, no un deslinde."
)
"""Texto de la ficha aprobado por el fundador en #196. Se copia tal cual: no se reescribe."""

WATERCOURSE_EASEMENT_LINEAGE = (
    "Franja «eje del cauce + semianchura + 5 m» calculada a partir de la colección watercourse "
    "de IDEE (IGN), ajustada al término municipal con los límites del IGN y reproyectada a "
    "EPSG:4326. " + WATERCOURSE_EASEMENT_ATTRIBUTION
)
"""Linaje del fichero publicado (licencia del IGN, punto 5: la atribución va también en el
linaje)."""

WATERCOURSE_EASEMENT_SRID = 25830

_MUNICIPALITY_CODE_RE = re.compile(r"\d{5}")


class InvalidWatercourseEasementPieceError(ValueError):
    """Una pieza o una capa derivada de servidumbre no cumple sus invariantes (#251).

    Los mensajes nombran el id y el campo, nunca el valor leído."""


@dataclass(frozen=True)
class WatercourseEasementPiece:
    """Franja tal como la guarda el fichero de #250: lo que se publica. Sin titularidad.

    `identifier` es `<ine>-<k>` (k ≥ 1, no estable entre ejecuciones). `geometry` en
    EPSG:25830, solo anillos exteriores."""

    identifier: str
    name: str | None
    width: WidthUsed
    geometry: Geometry
    provenance: Provenance

    def __post_init__(self) -> None:
        if not self.identifier:
            raise InvalidWatercourseEasementPieceError("franja sin identificador")
        if not (math.isfinite(self.width.width_m) and self.width.width_m >= 0):
            raise InvalidWatercourseEasementPieceError(
                f"franja {self.identifier!r}: ancho_m no es finito y ≥ 0"
            )
        if self.width.basis == "ninguna" and self.width.width_m != 0:
            raise InvalidWatercourseEasementPieceError(
                f"franja {self.identifier!r}: anchura_usada 'ninguna' con ancho_m > 0"
            )
        if self.geometry.srid != WATERCOURSE_EASEMENT_SRID:
            raise InvalidWatercourseEasementPieceError(
                f"franja {self.identifier!r}: srid {self.geometry.srid}, "
                f"se esperaba {WATERCOURSE_EASEMENT_SRID}"
            )
        if not self.geometry.rings:
            raise InvalidWatercourseEasementPieceError(f"franja {self.identifier!r} sin geometría")
        for ring in self.geometry.rings:
            if len(ring) < 4:
                raise InvalidWatercourseEasementPieceError(
                    f"franja {self.identifier!r}: anillo con {len(ring)} puntos (mínimo 4)"
                )
            for x, y in ring:
                if not (math.isfinite(x) and math.isfinite(y)):
                    raise InvalidWatercourseEasementPieceError(
                        f"franja {self.identifier!r}: coordenada no finita"
                    )


def _identifier_matches(identifier: str, municipality_code: str) -> bool:
    prefix = f"{municipality_code}-"
    if not identifier.startswith(prefix):
        return False
    suffix = identifier[len(prefix) :]
    return suffix.isascii() and suffix.isdecimal() and suffix[0] != "0"


@dataclass(frozen=True)
class DerivedWatercourseEasementLayer:
    """Capa derivada de un municipio leída del fichero de #250. `pieces` vacía = «sin cauces».

    `provenance` es la de los cauces, o la del límite del IGN si la capa está vacía
    (interna: no se publica)."""

    municipality_code: str
    municipality_name: str
    provenance: Provenance
    boundary_provenance: Provenance | None
    pieces: tuple[WatercourseEasementPiece, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "pieces", tuple(self.pieces))
        if not _MUNICIPALITY_CODE_RE.fullmatch(self.municipality_code):
            raise InvalidWatercourseEasementPieceError("código INE de 5 dígitos esperado")
        if not self.municipality_name:
            raise InvalidWatercourseEasementPieceError(
                "capa de servidumbre sin nombre de municipio"
            )
        identifiers = [piece.identifier for piece in self.pieces]
        if len(set(identifiers)) != len(identifiers):
            raise InvalidWatercourseEasementPieceError("identificadores de franja repetidos")
        for identifier in identifiers:
            if not _identifier_matches(identifier, self.municipality_code):
                raise InvalidWatercourseEasementPieceError(
                    f"franja {identifier!r}: el id no casa con el municipio de la capa"
                )
        if self.pieces and self.provenance.license is None:
            raise InvalidWatercourseEasementPieceError(
                "capa de servidumbre con franjas y sin licencia en su procedencia"
            )
