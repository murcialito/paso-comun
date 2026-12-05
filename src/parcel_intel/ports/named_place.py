from typing import Protocol

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.named_place import NamedPlaceDownload


class NamedPlaceBboxPort(Protocol):
    """Capacidad: todos los lugares con nombre (NGBE) de un bbox, de todas las páginas."""

    def get_named_places_in_bbox(self, bbox: BBox, srid: int) -> NamedPlaceDownload:
        """`bbox` en `srid` (25830). Todo o nada: ante una descarga incompleta o ilegible
        lanza `NamedPlaceDownloadError`."""
        ...
