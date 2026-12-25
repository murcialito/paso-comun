"""Lector estricto de la capa PUBLICADA de servidumbre de cauces (historia #1009, ADR 0169).

Lee `<raíz>/servidumbre_cauces/<ine>.geojson` (EPSG:4326, ADR 0072), la proyecta a EPSG:25830 con
la proyección inyectada y agrupa las franjas por `nombre`. Lista blanca de claves (pydantic,
`extra="forbid"`), ids `<ine>-<k>` consecutivos desde 1 (lección de #250), polígonos sin huecos y
procedencia con `redistribucion` publicable. La huella es el sha256 de los bytes del fichero.

Sin fichero: `None`. Fichero que no vale: `WatercourseZonesInvalidError` con un motivo fijo; nunca
lleva rutas ni valores leídos.
"""

import hashlib
import json
import math
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.domain.geometry import PolygonPart, Ring
from parcel_intel.domain.watercourse_crossing import (
    InvalidWatercourseCrossingError,
    WatercourseZone,
    WatercourseZones,
    zone_order_key,
)
from parcel_intel.ports.errors import WatercourseZonesInvalidError
from parcel_intel.ports.metric_projection import MetricProjection

LAYER_DIRECTORY: Final = "servidumbre_cauces"
LAYER_NAME: Final = "servidumbre_cauces"
MAX_NAME_LENGTH: Final = 120

FORMAT_REASON: Final = "la capa publicada de servidumbre no tiene el formato esperado"
OTHER_MUNICIPALITY_REASON: Final = "la capa publicada de servidumbre es de otro municipio"
ID_GAP_REASON: Final = "los ids de la capa publicada de servidumbre no son <ine>-<k> consecutivos"
NOT_REDISTRIBUTABLE_REASON: Final = "la capa publicada de servidumbre no es redistribuible"
HOLES_REASON: Final = "un polígono de la capa publicada de servidumbre trae huecos"
GEOMETRY_REASON: Final = "una geometría de la capa publicada de servidumbre no vale"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_ID_RE = re.compile(r"([0-9]{5})-([1-9][0-9]*)")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Provenance(_Strict):
    fecha_descarga: date
    fuente: str = Field(min_length=1)
    licencia: str = Field(min_length=1)
    redistribucion: Literal["publicable", "solo_uso_interno"]
    url: str = Field(min_length=1)


class _CollectionProperties(_Strict):
    atribucion: str
    aviso: str
    capa: str
    metodo: str
    municipio: str
    nombre_municipio: str
    procedencia: _Provenance


class _FeatureProperties(_Strict):
    nombre: str | None
    anchura_usada: Literal["ancho_max", "ancho_min", "ninguna"]
    ancho_m: float
    ficha: str


class _Polygon(_Strict):
    type: Literal["Polygon"]
    coordinates: list[list[list[float]]]


class _MultiPolygon(_Strict):
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[list[float]]]]


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str
    geometry: Annotated[_Polygon | _MultiPolygon, Field(discriminator="type")]
    properties: _FeatureProperties


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    properties: _CollectionProperties
    features: list[_Feature]


def _ring(positions: Sequence[Sequence[float]], projection: MetricProjection) -> Ring:
    if len(positions) < 4:
        raise WatercourseZonesInvalidError(GEOMETRY_REASON)
    points: list[tuple[float, float]] = []
    for position in positions:
        if len(position) != 2:
            raise WatercourseZonesInvalidError(GEOMETRY_REASON)
        lon, lat = float(position[0]), float(position[1])
        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise WatercourseZonesInvalidError(GEOMETRY_REASON)
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise WatercourseZonesInvalidError(GEOMETRY_REASON)
        points.append((lon, lat))
    if points[0] != points[-1]:
        raise WatercourseZonesInvalidError(GEOMETRY_REASON)
    metric = projection.to_metric(points)
    if len(metric) != len(points) or not all(
        math.isfinite(x) and math.isfinite(y) for x, y in metric
    ):
        raise WatercourseZonesInvalidError(GEOMETRY_REASON)
    return tuple(metric)


def _parts(feature: _Feature, projection: MetricProjection) -> tuple[PolygonPart, ...]:
    geometry = feature.geometry
    polygons = [geometry.coordinates] if isinstance(geometry, _Polygon) else geometry.coordinates
    if not polygons:
        raise WatercourseZonesInvalidError(GEOMETRY_REASON)
    parts: list[PolygonPart] = []
    for polygon in polygons:
        if len(polygon) != 1:
            raise WatercourseZonesInvalidError(HOLES_REASON if polygon else GEOMETRY_REASON)
        try:
            parts.append(PolygonPart(exterior=_ring(polygon[0], projection)))
        except ValueError as error:
            raise WatercourseZonesInvalidError(GEOMETRY_REASON) from error
    return tuple(parts)


class PublishedWatercourseZoneReader:
    """Implementa `WatercourseZoneSource` sobre `<root>/servidumbre_cauces/`."""

    def __init__(self, root: Path, projection: MetricProjection) -> None:
        self._root = root
        self._projection = projection

    def read(self, municipality_code: str) -> WatercourseZones | None:
        if _MUNICIPALITY_RE.fullmatch(municipality_code) is None:
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._root / LAYER_DIRECTORY / f"{municipality_code}.geojson"
        if not path.is_file():
            return None
        try:
            data = path.read_bytes()
            raw = json.loads(data.decode("utf-8"))
        except (OSError, ValueError):
            raise WatercourseZonesInvalidError(FORMAT_REASON) from None
        try:
            layer = _LayerFile.model_validate(raw)
        except ValidationError:
            raise WatercourseZonesInvalidError(FORMAT_REASON) from None
        properties = layer.properties
        if properties.capa != LAYER_NAME:
            raise WatercourseZonesInvalidError(FORMAT_REASON)
        if properties.municipio != municipality_code:
            raise WatercourseZonesInvalidError(OTHER_MUNICIPALITY_REASON)
        provenance = properties.procedencia
        if provenance.redistribucion != "publicable":
            raise WatercourseZonesInvalidError(NOT_REDISTRIBUTABLE_REASON)
        grouped: dict[str | None, list[PolygonPart]] = {}
        for position, feature in enumerate(layer.features, start=1):
            match = _ID_RE.fullmatch(feature.id)
            if match is None or match.group(1) != municipality_code:
                raise WatercourseZonesInvalidError(ID_GAP_REASON)
            if int(match.group(2)) != position:
                raise WatercourseZonesInvalidError(ID_GAP_REASON)
            name = feature.properties.nombre
            if name is not None and (not name.strip() or len(name) > MAX_NAME_LENGTH):
                raise WatercourseZonesInvalidError(FORMAT_REASON)
            if not math.isfinite(feature.properties.ancho_m) or feature.properties.ancho_m < 0:
                raise WatercourseZonesInvalidError(FORMAT_REASON)
            grouped.setdefault(name, []).extend(_parts(feature, self._projection))
        zones = tuple(
            WatercourseZone(name=name, parts=tuple(parts))
            for name, parts in sorted(grouped.items(), key=lambda item: zone_order_key(item[0]))
        )
        try:
            return WatercourseZones(
                municipality_code=municipality_code,
                zones=zones,
                sha256=hashlib.sha256(data).hexdigest(),
                source=provenance.fuente,
                downloaded_on=provenance.fecha_descarga,
                licence=provenance.licencia,
            )
        except InvalidWatercourseCrossingError:
            raise WatercourseZonesInvalidError(FORMAT_REASON) from None
