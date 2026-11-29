import math
import re
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance

PUBLIC_UTILITY_FOREST_LICENSE = "CC BY 4.0 Comunidad de Madrid"
"""Licencia leída en REGISTRY.md (AccessConstraints del workspace `Zonas` de IDEM;
el proveedor no publica un documento aparte). Misma que las vías pecuarias."""

PUBLIC_UTILITY_FOREST_NOTICE = "cartografía informativa del catálogo de montes de utilidad pública"


@dataclass(frozen=True)
class PublicUtilityForest:
    """Monte de utilidad pública del catálogo de la Comunidad de Madrid (IDEM).

    Solo lo imprescindible para situarlo: código del catálogo (`CD_UP`), nombre,
    municipio y geometría. No existe ningún campo de titularidad: el dominio no
    tiene dónde guardarlo (ningún dato de titularidad entra en el sistema)."""

    forest_code: str
    name: str
    municipality_name: str
    geometry: Geometry
    provenance: Provenance


PUBLIC_UTILITY_FOREST_SRID = 25830
_MUNICIPALITY_CODE_RE = re.compile(r"\d{5}")


class InvalidPublicUtilityForestPieceError(ValueError):
    """Una pieza o una capa derivada de montes no cumple sus invariantes (historia #224)."""


def _check_ring(identifier: str, ring: tuple[tuple[float, float], ...]) -> None:
    if len(ring) < 4:
        raise InvalidPublicUtilityForestPieceError(
            f"pieza {identifier!r}: anillo con {len(ring)} puntos (mínimo 4)"
        )
    for x, y in ring:
        if not (math.isfinite(x) and math.isfinite(y)):
            raise InvalidPublicUtilityForestPieceError(
                f"pieza {identifier!r}: coordenada no finita"
            )


def _identifier_matches(identifier: str, forest_code: str) -> bool:
    """`identifier` es `forest_code` o `forest_code-k` con `k` entero ≥ 1."""
    if identifier == forest_code:
        return True
    prefix = f"{forest_code}-"
    if not identifier.startswith(prefix):
        return False
    suffix = identifier[len(prefix) :]
    return suffix.isascii() and suffix.isdecimal() and int(suffix) >= 1


@dataclass(frozen=True)
class PublicUtilityForestPiece:
    """Pieza de monte tal como la guarda la capa derivada de #220: lo que se publica
    (historia #224, ADR 0067). Sin titularidad ni área: el dominio no tiene dónde
    guardarlas.

    `identifier` es el id de la feature: el `CD_UP` (`forest_code`) o `CD_UP-k` si el
    monte da varias piezas en el municipio. `geometry` en EPSG:25830, solo anillos
    exteriores (una parte por anillo, sin huecos)."""

    identifier: str
    forest_code: str
    name: str
    geometry: Geometry
    provenance: Provenance
    data_date: date | None  # IDEM no la publica: hoy siempre None

    def __post_init__(self) -> None:
        if not self.identifier or not self.forest_code or not self.name:
            raise InvalidPublicUtilityForestPieceError(
                "pieza de monte sin identificador, código o nombre"
            )
        if not _identifier_matches(self.identifier, self.forest_code):
            raise InvalidPublicUtilityForestPieceError(
                f"pieza {self.identifier!r}: el id no casa con su código de monte"
            )
        if self.geometry.srid != PUBLIC_UTILITY_FOREST_SRID:
            raise InvalidPublicUtilityForestPieceError(
                f"pieza {self.identifier!r}: srid {self.geometry.srid}, "
                f"se esperaba {PUBLIC_UTILITY_FOREST_SRID}"
            )
        if not self.geometry.rings:
            raise InvalidPublicUtilityForestPieceError(f"pieza {self.identifier!r} sin geometría")
        for ring in self.geometry.rings:
            _check_ring(self.identifier, ring)


@dataclass(frozen=True)
class DerivedPublicUtilityForestLayer:
    """Capa derivada de montes de un municipio, leída del fichero de #220 (historia #224).

    `pieces` vacía = «sin montes». `provenance` es la de la colección (la de IDEM, o la
    del límite del IGN si la capa está vacía, que es interna)."""

    municipality_code: str
    municipality_name: str
    provenance: Provenance
    boundary_provenance: Provenance | None
    pieces: tuple[PublicUtilityForestPiece, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "pieces", tuple(self.pieces))
        if not _MUNICIPALITY_CODE_RE.fullmatch(self.municipality_code):
            raise InvalidPublicUtilityForestPieceError("código INE de 5 dígitos esperado")
        if not self.municipality_name:
            raise InvalidPublicUtilityForestPieceError("capa de montes sin nombre de municipio")
        identifiers = [piece.identifier for piece in self.pieces]
        if len(set(identifiers)) != len(identifiers):
            raise InvalidPublicUtilityForestPieceError("identificadores de pieza repetidos")
