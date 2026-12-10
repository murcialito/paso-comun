"""Tipos de la unión de tramos por fuente de contraste (historia #759, ADR 0133).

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
UNION_PROPERTY: Final = "union"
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


@dataclass(frozen=True)
class UnionNotes:
    """Recuento del bloque `union_fuentes_contraste` del `.procedencia.json` (sin ids)."""

    merged: int  # features unidas
    absorbed: int  # tramos de origen que dejan de publicarse
    not_merged: int  # grupos con la misma clave que no se unen (CA14)
