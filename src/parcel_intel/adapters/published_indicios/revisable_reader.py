"""Lector de los indicios revisables: lo publicado más la colección revisable interna
(historia #870, ADR 0152).

Implementa `PublishedIndicioSource` sin cambiarlo. Lee `site/datos/discrepancias/<ine>.geojson`
con `PublishedIndicioFileReader`, el recuento `retirados_por_revision` de su procedencia y, si
existe, `<revisables>/<ine>.geojson`; el dominio los une (`merge_revisable`). Solo stdlib; los
motivos de fallo son fijos."""

import json
from pathlib import Path

from parcel_intel.adapters.published_indicios.reader import (
    LAYER_DIRECTORY,
    PublishedIndicioFileReader,
    parse_published_indicio_document,
)
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_revisable import RevisableMismatchError, merge_revisable
from parcel_intel.ports.errors import PublishedIndicioFileError

PROVENANCE_SUFFIX = ".procedencia.json"
_UNREADABLE_SIDECAR = "la procedencia publicada no es un JSON legible"
_INVALID_COUNT = "el recuento de retirados por revisión no es un entero no negativo"
_UNREADABLE_REVISABLE = "la colección revisable no es un JSON legible"


class RevisableIndicioFileReader:
    """Lee lo publicado en `published_root` y las revisables en `revisables_dir`."""

    def __init__(self, published_root: Path, revisables_dir: Path) -> None:
        self._published = PublishedIndicioFileReader(published_root)
        self._root = published_root
        self._revisables = revisables_dir

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        published = self._published.read(municipality_code)
        if published is None:
            return None
        retired = self._retired_count(municipality_code)
        revisable = self._revisable(municipality_code)
        try:
            return merge_revisable(published, revisable, retired)
        except RevisableMismatchError as error:
            raise PublishedIndicioFileError(str(error)) from error

    def _retired_count(self, municipality_code: str) -> int:
        path = self._root / LAYER_DIRECTORY / f"{municipality_code}.geojson{PROVENANCE_SUFFIX}"
        if not path.is_file():
            return 0
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PublishedIndicioFileError(_UNREADABLE_SIDECAR) from error
        block = document.get("revision_indicios") if isinstance(document, dict) else None
        counts = block.get("recuento") if isinstance(block, dict) else None
        if not isinstance(counts, dict) or "retirados_por_revision" not in counts:
            return 0
        value = counts["retirados_por_revision"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PublishedIndicioFileError(_INVALID_COUNT)
        return value

    def _revisable(self, municipality_code: str) -> PublishedIndicioFile | None:
        path = self._revisables / f"{municipality_code}.geojson"
        if not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PublishedIndicioFileError(_UNREADABLE_REVISABLE) from error
        return parse_published_indicio_document(document, municipality_code)
