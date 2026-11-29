"""Geometría métrica de las capas de trazados ya publicadas (historia #292, ADR 0076).

Lee `site/datos/{vias_pecuarias,camino_actual}/<ine>.geojson` con el lector del kit de
campo (#213), que ya comprueba la procedencia, la redistribución, la `FeatureCollection` y
el rango de EPSG:4326, y encima:

- rechaza una clave de titularidad o referencia catastral, también anidada
  (`forbidden_property_keys`), nombrando la clave y nunca su valor;
- deja pasar solo `nombre` y `tipo` (`nombre` siempre `None` en `camino_actual`);
- exige polígonos de un solo anillo en `vias_pecuarias` (un hueco hace fallar: descartarlo
  haría que un punto dentro de él midiera 0, lección de 0011) y líneas en `camino_actual`;
- reproyecta a EPSG:25830 con `to_metric`.

No lee nada fuera de esas dos capas. Sin red.
"""

import math
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.adapters.kit_campo.reader import PublishedLayerFileReader
from parcel_intel.adapters.published_layers.projection import to_metric
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.inventory_connections import (
    METRIC_SRID,
    ConnectionLayerElement,
    ConnectionLayerId,
    ConnectionsError,
)
from parcel_intel.domain.kit_campo import KitGeometry, forbidden_property_keys
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError


def _optional_text(properties: Mapping[str, object], key: str, where: str) -> str | None:
    value = properties.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise PublishedLayerFileError(f"{where}: propiedad «{key}» no es un texto no vacío")
    return value


def _metric(points: tuple[tuple[float, float], ...], where: str) -> tuple[tuple[float, float], ...]:
    metric = to_metric(tuple((p[0], p[1]) for p in points))
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in metric):
        raise PublishedLayerFileError(f"{where}: coordenada no finita al reproyectar")
    return metric


def _shape(
    layer: ConnectionLayerId, geometry: KitGeometry, where: str
) -> Geometry | MultiLineGeometry:
    if layer == "vias_pecuarias":
        if geometry.lines or not geometry.polygons:
            raise PublishedLayerFileError(f"{where}: una vía pecuaria debe ser un polígono")
        rings = []
        for polygon in geometry.polygons:
            if len(polygon) != 1:
                raise PublishedLayerFileError(f"{where}: polígono con huecos no admitido")
            rings.append(_metric(polygon[0], where))
        return Geometry(rings=tuple(rings), srid=METRIC_SRID)
    if geometry.polygons or not geometry.lines:
        raise PublishedLayerFileError(f"{where}: un trazado de la red del IGN debe ser una línea")
    return MultiLineGeometry(
        lines=tuple(_metric(line, where) for line in geometry.lines), srid=METRIC_SRID
    )


class PublishedTrailGeometrySource:
    """Implementa `PublishedTrailLayerSource` sobre `<raíz>/<capa>/<ine>.geojson`."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._reader = PublishedLayerFileReader(root)

    def read(
        self, layer: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        published = self._reader.read(layer, municipality_code)
        if published is None:
            return None
        path = self._root / layer / f"{municipality_code}.geojson"
        elements: list[ConnectionLayerElement] = []
        for index, feature in enumerate(published.features):
            where = f"{path} elemento {index}"
            forbidden = forbidden_property_keys(feature.properties)
            if forbidden:
                raise PublishedLayerFileError(
                    f"{where}: propiedad no admitida «{sorted(set(forbidden))[0]}»"
                )
            name = _optional_text(feature.properties, "nombre", where)
            trail_type = _optional_text(feature.properties, "tipo", where)
            shape = _shape(layer, feature.geometry, where)
            try:
                elements.append(
                    ConnectionLayerElement(
                        layer=layer,
                        identifier=feature.identifier,
                        name=name if layer == "vias_pecuarias" else None,
                        trail_type=trail_type,
                        shape=shape,
                    )
                )
            except ConnectionsError as error:
                raise PublishedLayerFileError(f"{where}: {error.reason}") from error
        return tuple(elements)


__all__ = ["PublishedTrailGeometrySource"]
