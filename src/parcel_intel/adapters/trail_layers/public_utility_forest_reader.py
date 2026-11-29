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
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.public_utility_forest_writer import SOURCE_KIND
from parcel_intel.adapters.trail_layers.area_geometry import area_geometry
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
from parcel_intel.domain.public_utility_forest import (
    PUBLIC_UTILITY_FOREST_SRID,
    DerivedPublicUtilityForestLayer,
    InvalidPublicUtilityForestPieceError,
    PublicUtilityForestPiece,
)
from parcel_intel.ports.errors import PublicUtilityForestLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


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
                        geometry=area_geometry(
                            feature.id, feature.geometry, PUBLIC_UTILITY_FOREST_SRID
                        ),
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
