"""Caras cerradas de una red de líneas (historia #850, ADR 0150).

Implementa `EnclosedFacesPort` con shapely: `polygonize(unary_union(líneas))`. Se descartan
las partes sin área; el exterior y los huecos de cada cara se conservan. Orden por (minx,
miny) de la caja. Sin red ni E/S.
"""

from collections.abc import Iterable, Sequence

import shapely
from shapely.geometry import LineString, Polygon

from parcel_intel.domain.geometry import Line, PolygonPart, Ring


def _ring(coords: Iterable[Sequence[float]]) -> Ring:
    return tuple((float(c[0]), float(c[1])) for c in coords)


class ShapelyEnclosedFaces:
    def enclosed_faces(self, lines: Sequence[Line]) -> tuple[PolygonPart, ...]:
        strings = [LineString(line) for line in lines if len(line) >= 2]
        strings = [s for s in strings if s.length > 0.0]
        if not strings:
            return ()
        merged = shapely.unary_union(strings)
        faces = [
            polygon
            for polygon in shapely.polygonize([merged]).geoms
            if isinstance(polygon, Polygon) and polygon.area > 0.0
        ]
        faces.sort(key=lambda p: (p.bounds[0], p.bounds[1]))
        return tuple(
            PolygonPart(
                exterior=_ring(face.exterior.coords),
                holes=tuple(_ring(hole.coords) for hole in face.interiors),
            )
            for face in faces
        )
