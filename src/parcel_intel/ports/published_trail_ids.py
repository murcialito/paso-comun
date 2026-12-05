"""Puerto de los ids de tramo ya publicados en `site/datos` (historia #428, ADR 0099)."""

from typing import Protocol


class PublishedTrailsError(Exception):
    """La capa publicada existe pero no se puede leer; sin repetir su contenido."""


class PublishedTrailIds(Protocol):
    def ids(self, layer: str, municipality: str) -> frozenset[str] | None:
        """Ids de tramo de `site/datos/<capa>/<ine>.geojson`; `None` = capa no publicada."""
        ...
