"""Tipos de la unión de tramos por fuente de contraste (historias #759 y #804, ADR 0133 y 0140).

Un mismo tramo de vía pecuaria que falta en el Catastro y en la red de transporte del IGN salía
como dos indicios (el id de indicio lleva la fuente B, ADR 0044 §3). La publicación los une en
una feature que conserva el id del origen cuya contraparte va primero en `CONTRAST_ORDER` y
publica, por origen, su id de tramo, su id de indicio y su huella `huella_indicio@1` tal como se
habría publicado sin unir (bloque `union`).

Módulo hoja: solo importa `trail.SourceKind`. Solo stdlib.
"""

from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.trail import SourceKind

UNION_METHOD: Final = "union_contraste@1"
UNION_NEAR_METHOD: Final = "union_casi_igual@1"
"""`metodo` del bloque `union` de una feature unida por casi igualdad (#804, ADR 0140)."""
UNION_SIDECAR_METHOD_V2: Final = "union_contraste@2"
"""`metodo` de `union_fuentes_contraste` si en el municipio hubo candidatos casi iguales."""
NEAR_TOLERANCE_M: Final = 10.0  # tolerancia del solape mutuo (m, EPSG:25830)
NEAR_MIN_OVERLAP: Final = 0.8  # solape mutuo mínimo, inclusivo
NEAR_MAX_HAUSDORFF_M: Final = 100.0  # Hausdorff máximo, inclusivo
NEAR_STEP_M: Final = 1.0  # paso del muestreo y de la densificación
UNION_PROPERTY: Final = "union"
UNION_SIDECAR_METHOD_V3: Final = "union_contraste@3"
"""`metodo` de `union_fuentes_contraste` si en el municipio hubo alguna unión casi igual (#930)."""
REST_METHOD: Final = "resto_union@1"
"""`metodo` del bloque `resto_union` de un resto de unión (#930, ADR 0163)."""
REST_ID_METHOD: Final = "tramo_resto@1"
"""Clave del id público de un resto (ADR 0163 §3)."""
REST_PROPERTY: Final = "resto_union"
REST_MIN_LENGTH_M: Final = 50.0
"""Longitud mínima (m de km) de un resto que se publica: la del tramo significativo (ADR 0091)."""
CONTRAST_ORDER: Final[tuple[SourceKind, ...]] = ("catastro_vt", "ign_red_transporte")
"""Orden fijo de las fuentes de contraste: el origen cuya contraparte va primero conserva el id.
Una fuente nueva se añade al final, así el id de un tramo unido no se mueve."""


@dataclass(frozen=True)
class UnionOrigin:
    """Un tramo de origen de una feature unida."""

    tramo_id: str  # TRAMO_ID_RE: el id de tramo que tenía sin unir
    indicio_id: str  # TRAMO_ID_RE: su id público de indicio
    fingerprint: str  # 64 hex: huella_indicio@1 del origen tal como se habría publicado


@dataclass(frozen=True)
class PublishedUnion:
    """Bloque `union` de una feature unida."""

    sources: tuple[str, ...]  # rótulo público de cada contraparte, en CONTRAST_ORDER
    origins: tuple[UnionOrigin, ...]  # en CONTRAST_ORDER; origins[0] conserva el id
    near: bool = False  # unida por casi igualdad (metodo UNION_NEAR_METHOD, ADR 0140)


@dataclass(frozen=True)
class UnionNotes:
    """Recuento del bloque `union_fuentes_contraste` del `.procedencia.json` (sin ids)."""

    merged: int  # features unidas (exactas y casi iguales)
    absorbed: int  # tramos de origen que dejan de publicarse
    not_merged: int  # grupos exactos con la misma clave que no se unen (CA14)
    merged_near: int = 0  # de `merged`, las unidas por casi igualdad (#804)
    near_not_merged: int = 0  # grupos candidatos a casi igualdad que no se unen (#804)
    rests_published: int = 0  # restos publicados como feature propia (#930, ADR 0163)
    rests_not_published: int = 0  # restos candidatos de < 50 m o de un grupo sin eje (#930)

    @property
    def near_candidates(self) -> bool:
        """Hubo candidatos casi iguales: el `.procedencia.json` pasa a `union_contraste@2`."""
        return self.merged_near + self.near_not_merged > 0

    @property
    def rests_counted(self) -> bool:
        """Hubo alguna unión casi igual: el `.procedencia.json` pasa a `union_contraste@3`
        (#930, ADR 0163 §7)."""
        return self.merged_near > 0
