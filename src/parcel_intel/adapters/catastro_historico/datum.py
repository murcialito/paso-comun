"""ED50 → ETRS89 con una transformación fija (historia #307, ADR 0074).

EPSG:1632 («ED50 to ETRS89 (7)», Helmert de 7 parámetros, España peninsular salvo el
noroeste, ±1,5 m) escrita como tubería PROJ literal. No se deja que pyproj elija la
operación: elegiría según las mallas que encuentre y el resultado dependería del entorno.
"""

from collections.abc import Sequence

from pyproj import Transformer

from parcel_intel.domain.renovation_sheet import DatumOperation, DeclaredCrs

ED50_TO_ETRS89_1632 = (
    "+proj=pipeline +step +inv +proj=utm +zone=30 +ellps=intl "
    "+step +proj=push +v_3 "
    "+step +proj=cart +ellps=intl "
    "+step +proj=helmert +x=-131 +y=-100.3 +z=-163.4 +rx=-1.244 +ry=-0.02 +rz=-1.144 "
    "+s=9.39 +convention=position_vector "
    "+step +inv +proj=cart +ellps=GRS80 "
    "+step +proj=pop +v_3 "
    "+step +proj=utm +zone=30 +ellps=GRS80"
)
ED50_OPERATION = DatumOperation(name="ED50 to ETRS89 (7) (EPSG:1632)", accuracy_m=1.5)
IDENTITY_OPERATION = DatumOperation(name="identidad (EPSG:25830)", accuracy_m=0.0)


class PyprojDatumTransform:
    def __init__(self) -> None:
        self._ed50 = Transformer.from_pipeline(ED50_TO_ETRS89_1632)

    def to_etrs89(
        self, points: Sequence[tuple[float, float]], crs: DeclaredCrs
    ) -> tuple[tuple[float, float], ...]:
        if crs == "EPSG:25830":
            return tuple((float(x), float(y)) for x, y in points)
        if crs == "EPSG:23030":
            out: list[tuple[float, float]] = []
            for x, y in points:
                tx, ty = self._ed50.transform(x, y)
                out.append((float(tx), float(ty)))
            return tuple(out)
        raise ValueError("sistema de referencia no admitido")

    def operation(self, crs: DeclaredCrs) -> DatumOperation:
        if crs == "EPSG:25830":
            return IDENTITY_OPERATION
        if crs == "EPSG:23030":
            return ED50_OPERATION
        raise ValueError("sistema de referencia no admitido")
