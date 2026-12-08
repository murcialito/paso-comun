"""Reproyección entre EPSG:25830 y EPSG:4326 para el GeoJSON publicado (historias #84 y #292).

Salida `[lon, lat]` (RFC 7946, `always_xy=True`), sin Z. El redondeo a 6 decimales
(≈0,1 m) se hace solo al serializar. Es el único sitio que conoce EPSG:4326. La vuelta a
EPSG:25830 (`to_metric`, #292) no redondea.
"""

from collections.abc import Sequence

from pyproj import Transformer

SOURCE_CRS = "EPSG:25830"
TARGET_CRS = "EPSG:4326"
DECIMALS = 6

_TRANSFORMER = Transformer.from_crs(SOURCE_CRS, TARGET_CRS, always_xy=True)
_INVERSE = Transformer.from_crs(TARGET_CRS, SOURCE_CRS, always_xy=True)


def to_metric(points: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    """Puntos EPSG:4326 `(lon, lat)` → EPSG:25830 `(x, y)`, sin redondeo."""
    if not points:
        return ()
    lons, lats = zip(*points, strict=True)
    xs, ys = _INVERSE.transform(lons, lats)
    return tuple((float(x), float(y)) for x, y in zip(xs, ys, strict=True))


def to_lonlat(points: tuple[tuple[float, float], ...]) -> list[list[float]]:
    """Puntos EPSG:25830 → `[[lon, lat], …]` redondeados a `DECIMALS`."""
    if not points:
        return []
    xs, ys = zip(*points, strict=True)
    lons, lats = _TRANSFORMER.transform(xs, ys)
    return [
        [round(float(lon), DECIMALS), round(float(lat), DECIMALS)]
        for lon, lat in zip(lons, lats, strict=True)
    ]


class PyprojMetricProjection:
    """Implementa `MetricProjection` (historia #547) sobre `to_metric`."""

    def to_metric(self, points: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        return to_metric(tuple(points))
