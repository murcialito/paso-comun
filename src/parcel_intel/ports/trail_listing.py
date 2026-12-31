"""Puertos de `publicar-pagina-vias` (historia #1132, ADR 0182)."""

from collections.abc import Mapping
from typing import Protocol

from parcel_intel.domain.trail_listing import TrailListingInput


class TrailListingFileError(Exception):
    """Un fichero no se puede usar. `location` y `detail` no repiten ningún valor."""

    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}")
        self.location = location
        self.detail = detail


class TrailListingSource(Protocol):
    def load(self) -> TrailListingInput:
        """Lee `vias.json`, `indice.json` y `relatos.json`; lanza `TrailListingFileError`."""
        ...


class TrailListingPageSink(Protocol):
    def replace_all(self, pages: Mapping[str, str]) -> None:
        """Sustituye todas las páginas de una vez: o quedan todas las nuevas o las de antes."""
        ...
