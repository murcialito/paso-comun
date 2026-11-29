"""Lector de la capa derivada de montes de utilidad pública (historia #224, ADR 0067).

Lee `<directorio>/<ine>.geojson`, el fichero que escribe `montes-utilidad-publica-municipios`
(#220), y lo convierte en `DerivedPublicUtilityForestLayer`. Sin fichero:
`PublicUtilityForestLayerUnavailableError` («no hay capa»). Fichero que no vale:
`PublicUtilityForestLayerFormatError` (fallo real, nunca «ausente»).

Lista blanca estricta (defensa en profundidad frente a la titularidad): cualquier clave
fuera del juego fijo hace fallar el fichero entero. Los mensajes nombran la ruta, el campo
y el tipo de error, nunca el valor leído.
"""

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.public_utility_forest_writer import SOURCE_KIND
from parcel_intel.adapters.trail_layers.geojson_reader import (
    provenance_from_model,
    summarize_validation_error,
)
from parcel_intel.adapters.trail_layers.models import (
    CrsModel,
    MultiPolygonModel,
    PolygonModel,
    ProvenanceModel,
)
from parcel_intel.domain.geometry import Geometry, Ring
from parcel_intel.domain.public_utility_forest import (
    PUBLIC_UTILITY_FOREST_SRID,
    DerivedPublicUtilityForestLayer,
    InvalidPublicUtilityForestPieceError,
    PublicUtilityForestPiece,
)
from parcel_intel.ports.errors import PublicUtilityForestLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
# Rango plausible de EPSG:25830 en la península (lección de #122: un fichero que dice
# 25830 y trae grados).
_EASTING_RANGE = (100_000.0, 900_000.0)
_NORTHING_RANGE = (3_500_000.0, 4_900_000.0)


class PublicUtilityForestLayerFormatError(ValueError):
    """El fichero de la capa de montes existe pero no es el que escribe #220."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"Capa de montes de utilidad pública no válida en {path}: {detail}")
        self.path = path
        self.detail = detail


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _FeatureProperties(_Strict):
    codigo_monte: str = Field(min_length=1)
    nombre: str = Field(min_length=1)
    area_m2: float = Field(ge=0)  # se valida y se descarta: no se publica
    fecha_dato: date | None = None
    procedencia: ProvenanceModel


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str = Field(min_length=1)
    geometry: Annotated[PolygonModel | MultiPolygonModel, Field(discriminator="type")]
    properties: _FeatureProperties


class _CollectionProperties(_Strict):
    fuente: str
    municipio: str
    nombre_municipio: str
    procedencia: ProvenanceModel
    procedencia_limite: ProvenanceModel | None = None
    aviso: str | None = None


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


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


def _geometry(feature: _Feature) -> Geometry:
    """Un anillo exterior por polígono, en el orden del fichero. #220 no escribe huecos:
    si aparecen, el fichero no es suyo."""
    geometry = feature.geometry
    polygons = (
        [geometry.coordinates] if isinstance(geometry, PolygonModel) else geometry.coordinates
    )
    if not polygons:
        raise ValueError(f"feature {feature.id!r}: geometría sin polígonos")
    rings: list[Ring] = []
    for polygon in polygons:
        if len(polygon) != 1:
            raise ValueError(
                f"feature {feature.id!r}: polígono con {len(polygon)} anillos "
                "(se espera solo el exterior, sin huecos)"
            )
        rings.append(_ring(feature.id, polygon[0]))
    return Geometry(rings=tuple(rings), srid=PUBLIC_UTILITY_FOREST_SRID)


class GeoJsonPublicUtilityForestLayerReader:
    """Implementa `MunicipalPublicUtilityForestLayerPort` sobre `directory`
    (normalmente `data/derived/montes_utilidad_publica`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_layer(self, municipality_code: str) -> DerivedPublicUtilityForestLayer:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise PublicUtilityForestLayerUnavailableError(
                municipality_code, f"sin capa derivada en caché ({path})"
            )
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise PublicUtilityForestLayerFormatError(
                path, f"JSON ilegible ({type(error).__name__})"
            ) from error
        try:
            model = _LayerFile.model_validate(raw)
        except ValidationError as error:
            raise PublicUtilityForestLayerFormatError(
                path, summarize_validation_error(error)
            ) from error

        if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
            raise PublicUtilityForestLayerFormatError(path, "CRS distinto de EPSG:25830")
        properties = model.properties
        if properties.fuente != SOURCE_KIND:
            raise PublicUtilityForestLayerFormatError(
                path, f"la capa no declara la fuente {SOURCE_KIND!r}"
            )
        if properties.municipio != municipality_code:
            raise PublicUtilityForestLayerFormatError(
                path, f"la capa no declara el municipio {municipality_code!r}"
            )
        if not properties.nombre_municipio:
            raise PublicUtilityForestLayerFormatError(path, "nombre_municipio vacío")

        pieces: list[PublicUtilityForestPiece] = []
        for feature in model.features:
            try:
                pieces.append(
                    PublicUtilityForestPiece(
                        identifier=feature.id,
                        forest_code=feature.properties.codigo_monte,
                        name=feature.properties.nombre,
                        geometry=_geometry(feature),
                        provenance=provenance_from_model(feature.properties.procedencia),
                        data_date=feature.properties.fecha_dato,
                    )
                )
            except (ValueError, InvalidPublicUtilityForestPieceError) as error:
                raise PublicUtilityForestLayerFormatError(path, str(error)) from error
        try:
            return DerivedPublicUtilityForestLayer(
                municipality_code=municipality_code,
                municipality_name=properties.nombre_municipio,
                provenance=provenance_from_model(properties.procedencia),
                boundary_provenance=(
                    provenance_from_model(properties.procedencia_limite)
                    if properties.procedencia_limite is not None
                    else None
                ),
                pieces=tuple(pieces),
            )
        except InvalidPublicUtilityForestPieceError as error:
            raise PublicUtilityForestLayerFormatError(path, str(error)) from error
