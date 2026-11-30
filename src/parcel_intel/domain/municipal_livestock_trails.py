from collections import Counter
from dataclasses import dataclass

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_CHARACTER, LivestockTrail
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance


@dataclass(frozen=True)
class ClippedLivestockTrail:
    """Parte de un tramo de IDEM que cae dentro de un término municipal.

    `source` es el tramo tal como lo publica IDEM, sin tocar: sus
    `area_m2`/`length_m` son los de IDEM para el tramo completo, NO los de
    esta pieza. Los de la pieza son `area_m2` y `share_of_source`.
    """

    source: LivestockTrail
    geometry: Geometry  # recortada, EPSG:25830, nunca vacía
    area_m2: float  # polygon_area(geometry)
    share_of_source: float  # area_m2 / polygon_area(source.geometry), en [0, 1]

    @property
    def provenance(self) -> Provenance:
        return self.source.provenance


@dataclass(frozen=True)
class MunicipalLivestockTrailLayer:
    """Vías pecuarias de IDEM recortadas al término de un municipio.

    `trails` vacía si no cae ninguna; orden `(trail_code, name, -area_m2)`.
    `notice` reutiliza `LIVESTOCK_TRAIL_CHARACTER` (un solo literal en el repo).
    """

    municipality: MunicipalBoundary
    trails: tuple[ClippedLivestockTrail, ...]
    notice: str = LIVESTOCK_TRAIL_CHARACTER


class DuplicateLivestockTrailPieceIdError(ValueError):
    """Dos piezas de un municipio darían el mismo `id` de feature."""


def livestock_trail_piece_ids(pieces: tuple[ClippedLivestockTrail, ...]) -> list[str]:
    """`id` de feature de cada pieza de una capa municipal (historia #83; extraída en #404
    para que el escritor de la capa y la unión de vías usen la misma función).

    `trail_code` (CD_VP) si ese código aparece una sola vez en el municipio; si genera
    varias piezas, `<trail_code>-<k>` con k = 1, 2... en el orden de la capa. Un id repetido
    (un sufijo que choca con otro código) lanza `DuplicateLivestockTrailPieceIdError`."""
    counts = Counter(piece.source.trail_code for piece in pieces)
    seen: Counter[str] = Counter()
    ids: list[str] = []
    for piece in pieces:
        code = piece.source.trail_code
        seen[code] += 1
        ids.append(code if counts[code] == 1 else f"{code}-{seen[code]}")
    if len(set(ids)) != len(ids):
        raise DuplicateLivestockTrailPieceIdError("identificadores de feature repetidos")
    return ids
