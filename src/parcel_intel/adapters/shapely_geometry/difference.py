import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Geometry


def _surface(geometry: Geometry) -> BaseGeometry:
    shape: BaseGeometry = MultiPolygon([Polygon(r) for r in geometry.rings if len(r) >= 3])
    if not shape.is_valid:
        shape = shapely.make_valid(shape)
    return shape


class ShapelyPolygonDifference:
    """Implementa `PolygonDifferencePort` con `shapely` (historia #299): área de la diferencia
    simétrica de los anillos exteriores de cada lado, reparados con `make_valid` si hace falta."""

    def symmetric_difference_area(self, a: Geometry, b: Geometry) -> float:
        if a.srid != b.srid:
            raise ValueError(f"srid distinto: a={a.srid}, b={b.srid}")
        return float(_surface(a).symmetric_difference(_surface(b)).area)
