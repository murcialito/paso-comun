"""Ports de la republicación tras las decisiones (historia #831, ADR 0146).

Capacidades: leer la entrada de publicación de un municipio, leer y escribir lo publicado en
`site/datos` (todo o nada por municipio) y ensayar los dos comandos de publicación sobre una
copia. Sin rutas del sistema de ficheros en los resultados."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from parcel_intel.domain.republication import (
    PublicationInputManifest,
    PublishedChange,
    RepublicationCounts,
)


class PublicationInputSource(Protocol):
    def manifest(self, municipality_code: str) -> PublicationInputManifest | None:
        """El manifiesto de la entrada; `None` si no hay entrada."""
        ...

    def missing_members(self, municipality_code: str) -> tuple[str, ...]:
        """Miembros obligatorios o del manifiesto que faltan o no casan con su sha256."""
        ...


class PublishedTree(Protocol):
    def read(self, relative_path: str) -> bytes | None: ...

    def write(self, changes: Sequence[PublishedChange]) -> None:
        """Todo o nada por municipio; `after=None` borra."""
        ...


@dataclass(frozen=True)
class RehearsalOutcome:
    files: Mapping[str, bytes | None]  # lo que dejarían los dos comandos (None = borrado)
    no_approved_candidates: bool = False
    failure: str | None = None  # motivo fijo: `reloj` o `publicacion_fallida`
    counts: RepublicationCounts = field(default_factory=RepublicationCounts)
    # Colección revisable interna del ensayo (#871, ADR 0153 §4); None si no la dejó.
    revisable: bytes | None = None


class PublicationRehearsal(Protocol):
    def rehearse(
        self, municipality_code: str, current: Mapping[str, bytes | None]
    ) -> RehearsalOutcome: ...
