"""Ids de vía publicados en `site/datos/vias.json` (historia #1111)."""

import json
from pathlib import Path

from parcel_intel.ports.relatos import RelatoFileError

VIAS_METHOD = "via_por_cd_vp@1"


class PublishedTrailIdsFile:
    """Implementa `PublishedTrailIds`: solo lee `vias[].id`."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def trail_ids(self) -> frozenset[str]:
        where = str(self._path)
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            method = payload["metodo"]
            ids = [via["id"] for via in payload["vias"]]
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError):
            raise RelatoFileError(where, "no se puede leer como vias.json") from None
        if method != VIAS_METHOD:
            raise RelatoFileError(where, f"campo metodo: no es {VIAS_METHOD}")
        if not all(isinstance(item, str) for item in ids):
            raise RelatoFileError(where, "campo id: forma no válida")
        return frozenset(ids)
