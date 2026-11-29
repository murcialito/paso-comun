"""CRS de un `.prj` (historia #299). El nombre sale de la primera cadena de `PROJCS[`/`GEOGCS[`;
el EPSG, de `pyproj` con confianza mínima 70. Un `.prj` que `pyproj` no entiende da `epsg=None`
(y el nombre, si se pudo leer) sin fallar."""

import re

from pyproj import CRS
from pyproj.exceptions import CRSError

from parcel_intel.domain.cadastral_shapefile import LayerCrs

_NAME_RE = re.compile(r'^\s*(?:PROJCS|GEOGCS|PROJCRS|GEOGCRS)\s*\[\s*"([^"]*)"')
_METRE_UNITS = frozenset({"metre", "meter", "m"})


def read_prj(data: bytes) -> LayerCrs:
    text = data.decode("latin-1").strip()
    match = _NAME_RE.match(text)
    name = match.group(1) if match else None
    try:
        crs = CRS.from_wkt(text)
    except CRSError:
        return LayerCrs(name=name, epsg=None, metric=False)
    epsg = crs.to_epsg(min_confidence=70)
    metric = bool(
        crs.is_projected
        and crs.axis_info
        and all(axis.unit_name.lower() in _METRE_UNITS for axis in crs.axis_info)
    )
    return LayerCrs(name=name if name is not None else crs.name, epsg=epsg, metric=metric)
