"""Ids de tramo publicados en `site/datos/<capa>/<ine>.geojson` (historia #428, ADR 0099)."""

import json
import re
from pathlib import Path
from typing import Any

from parcel_intel.domain.notice_moderation import LAYERS
from parcel_intel.ports.published_trail_ids import PublishedTrailsError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


class SitePublishedTrailIds:
    def __init__(self, root: Path = Path("site/datos")) -> None:
        self._root = root

    def ids(self, layer: str, municipality: str) -> frozenset[str] | None:
        if layer not in LAYERS or not _MUNICIPALITY_RE.fullmatch(municipality):
            raise PublishedTrailsError("capa o municipio no válidos")
        path = self._root / layer / f"{municipality}.geojson"
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError:
            raise PublishedTrailsError("no se puede leer la capa publicada") from None
        try:
            collection: Any = json.loads(raw)
            features = collection["features"]
            found = {f["id"] for f in features if isinstance(f, dict) and "id" in f}
        except (ValueError, KeyError, TypeError):
            raise PublishedTrailsError("la capa publicada no es válida") from None
        return frozenset(i for i in found if isinstance(i, str))
