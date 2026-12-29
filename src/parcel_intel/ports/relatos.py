"""Puertos de `publicar-relatos` (historia #1111, ADR 0180)."""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Protocol

from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import PublishedRelatosFile, Relato


class RelatoFileError(Exception):
    """Un fichero no se puede usar. `location` y `detail` no repiten ningún valor."""

    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}")
        self.location = location
        self.detail = detail


class CuratedRelatoSource(Protocol):
    def load(self) -> tuple[Sequence[Relato], Mapping[str, TextValidation]]: ...

    def location(self) -> str: ...


class PublishedTrailIds(Protocol):
    def trail_ids(self) -> frozenset[str]:
        """Ids `vp-…` de `site/datos/vias.json`."""
        ...


class RelatoSink(Protocol):
    def publish(
        self,
        relatos: Sequence[Relato],
        marks: Mapping[str, TextValidation],
        data_date: date,
    ) -> PublishedRelatosFile: ...
