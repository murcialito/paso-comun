"""Geometría de las capas derivadas de superficies (historias #224 y #251).

Común a los lectores de montes y de servidumbre de cauces: solo anillos exteriores, sin Z,
con coordenadas finitas y en el rango de EPSG:25830. Los mensajes nombran la feature y el
problema, nunca el valor leído.
"""

import math

from parcel_intel.adapters.trail_layers.models import MultiPolygonModel, PolygonModel
from parcel_intel.domain.geometry import Geometry, Ring

# Rango plausible de EPSG:25830 en la península (lección de #122: un fichero que dice
# 25830 y trae grados).
_EASTING_RANGE = (100_000.0, 900_000.0)
_NORTHING_RANGE = (3_500_000.0, 4_900_000.0)


def _ring(feature_id: str, positions: list[list[float]]) -> Ring:
    """Descarta la Z; exige X e Y finitas y en el rango de EPSG:25830."""
    if len(positions) < 4:
        raise ValueError(f"feature {feature_id!r}: anillo con menos de 4 posiciones")
    points: list[tuple[float, float]] = []
    for position in positions:
        if len(position) < 2:
            raise ValueError(f"feature {feature_id!r}: posición con menos de 2 coordenadas")
        x, y = float(position[0]), float(position[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"feature {feature_id!r}: coordenada no finita")
        if not (
            _EASTING_RANGE[0] <= x <= _EASTING_RANGE[1]
            and _NORTHING_RANGE[0] <= y <= _NORTHING_RANGE[1]
        ):
            raise ValueError(
                f"feature {feature_id!r}: coordenada fuera del rango de EPSG:25830 "
                "(¿grados en lugar de metros?)"
            )
        points.append((x, y))
    return tuple(points)


def area_geometry(
    feature_id: str, geometry: PolygonModel | MultiPolygonModel, srid: int
) -> Geometry:
    """Un anillo exterior por polígono, en el orden del fichero. Los productores no
    escriben huecos: si aparecen, el fichero no es suyo."""
    polygons = (
        [geometry.coordinates] if isinstance(geometry, PolygonModel) else geometry.coordinates
    )
    if not polygons:
        raise ValueError(f"feature {feature_id!r}: geometría sin polígonos")
    rings: list[Ring] = []
    for polygon in polygons:
        if len(polygon) != 1:
            raise ValueError(
                f"feature {feature_id!r}: polígono con {len(polygon)} anillos "
                "(se espera solo el exterior, sin huecos)"
            )
        rings.append(_ring(feature_id, polygon[0]))
    return Geometry(rings=tuple(rings), srid=srid)
