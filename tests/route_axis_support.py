"""Doble rápido del esqueleto para `publicar-vias` en los tests (historia #1148).

El Voronoi real (`ShapelyStripSkeleton`) tarda minutos con las vías de los 7 municipios de las
fixtures. Este doble da a cada parte una sola arista: la mediana de su rectángulo envolvente
en el sentido largo. Es SINTÉTICO: no es el eje de la franja; sirve para que la tubería
publique un eje determinista de cada vía no anejo sin depender de GEOS.
"""

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.strip_axis import Segment


class BoundingBoxSkeleton:
    """`StripSkeletonPort` de prueba: la mediana larga del rectángulo envolvente de la parte."""

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        xs = [p[0] for p in part]
        ys = [p[1] for p in part]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x1 - x0 >= y1 - y0:
            y = round((y0 + y1) / 2, 2)
            return (((round(x0, 2), y), (round(x1, 2), y)),)
        x = round((x0 + x1) / 2, 2)
        return (((x, round(y0, 2)), (x, round(y1, 2))),)
