"""Lector de la capa derivada de servidumbre aproximada de los cauces (historia #251, ADR 0072).

Lee `<directorio>/<ine>.geojson`, el fichero que escribe `servidumbre-cauces-municipios`
(#250), y lo convierte en `DerivedWatercourseEasementLayer`. Sin fichero:
`WatercourseEasementLayerUnavailableError` («no hay capa»). Fichero que no vale:
`WatercourseEasementLayerFormatError` (fallo real, nunca «ausente»).

Lista blanca estricta (defensa en profundidad frente a la titularidad y a las referencias
catastrales): cualquier clave fuera del juego fijo hace fallar el fichero entero. Los
mensajes nombran la ruta, el campo y el tipo de error, nunca el valor leído.
"""

import json
import math
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.watercourse_easement_writer import (
    FEATURE_PROPERTIES,
    SOURCE_KIND,
)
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
from parcel_intel.domain.watercourse_easement import (
    DERIVED_WORK_MARK,
    EASEMENT_METHOD,
    EASEMENT_NOTICE,
    WATERCOURSE_EASEMENT_SRID,
    DerivedWatercourseEasementLayer,
    InvalidWatercourseEasementPieceError,
    WatercourseEasementPiece,
    WidthUsed,
)
from parcel_intel.ports.errors import WatercourseEasementLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
_FEATURE_ID_RE = re.compile(r"(\d{5})-[1-9]\d*")


class WatercourseEasementLayerFormatError(ValueError):
    """El fichero de la capa de servidumbre existe pero no es el que escribe #250."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"Capa de servidumbre de cauces no válida en {path}: {detail}")
        self.path = path
        self.detail = detail


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _FeatureProperties(_Strict):
    nombre: str | None
    anchura_usada: Literal["ancho_max", "ancho_min", "ninguna"]
    ancho_m: float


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
    obra_derivada: str
    metodo: str
    aviso: str


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


def _check_model_matches_writer() -> None:
    """El modelo y la constante del escritor de #250 tienen las mismas claves."""
    if set(_FeatureProperties.model_fields) != set(FEATURE_PROPERTIES):  # pragma: no cover
        raise RuntimeError("el lector de servidumbre no casa con el escritor de #250")


_check_model_matches_writer()


def _width(feature: _Feature) -> WidthUsed:
    props = feature.properties
    if not math.isfinite(props.ancho_m) or props.ancho_m < 0:
        raise ValueError(f"feature {feature.id!r}: ancho_m no es finito y ≥ 0")
    return WidthUsed(width_m=props.ancho_m, basis=props.anchura_usada)


class GeoJsonWatercourseEasementLayerReader:
    """Implementa `MunicipalWatercourseEasementLayerPort` sobre `directory`
    (normalmente `data/derived/servidumbre_cauces`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_layer(self, municipality_code: str) -> DerivedWatercourseEasementLayer:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise WatercourseEasementLayerUnavailableError(
                municipality_code, f"sin capa derivada en caché ({path})"
            )
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise WatercourseEasementLayerFormatError(
                path, f"JSON ilegible ({type(error).__name__})"
            ) from error
        try:
            model = _LayerFile.model_validate(raw)
        except ValidationError as error:
            raise WatercourseEasementLayerFormatError(
                path, summarize_validation_error(error)
            ) from error

        if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
            raise WatercourseEasementLayerFormatError(path, "CRS distinto de EPSG:25830")
        properties = model.properties
        if properties.fuente != SOURCE_KIND:
            raise WatercourseEasementLayerFormatError(
                path, f"la capa no declara la fuente {SOURCE_KIND!r}"
            )
        if properties.municipio != municipality_code:
            raise WatercourseEasementLayerFormatError(
                path, f"la capa no declara el municipio {municipality_code!r}"
            )
        if not properties.nombre_municipio:
            raise WatercourseEasementLayerFormatError(path, "nombre_municipio vacío")
        if properties.obra_derivada != DERIVED_WORK_MARK:
            raise WatercourseEasementLayerFormatError(
                path, "obra_derivada distinta de la de #250; regenerar la capa"
            )
        if properties.metodo != EASEMENT_METHOD:
            raise WatercourseEasementLayerFormatError(
                path, "metodo distinto del de #250; regenerar la capa"
            )
        if properties.aviso != EASEMENT_NOTICE:
            raise WatercourseEasementLayerFormatError(
                path, "aviso distinto del de #250; regenerar la capa"
            )

        collection_provenance = provenance_from_model(properties.procedencia)
        pieces: list[WatercourseEasementPiece] = []
        for position, feature in enumerate(model.features, start=1):
            match = _FEATURE_ID_RE.fullmatch(feature.id)
            if match is None or match.group(1) != municipality_code:
                raise WatercourseEasementLayerFormatError(
                    path, f"feature nº {position}: el id no casa con <ine>-<k>"
                )
            try:
                pieces.append(
                    WatercourseEasementPiece(
                        identifier=feature.id,
                        name=feature.properties.nombre,
                        width=_width(feature),
                        geometry=area_geometry(
                            feature.id, feature.geometry, WATERCOURSE_EASEMENT_SRID
                        ),
                        provenance=collection_provenance,
                    )
                )
            except (ValueError, InvalidWatercourseEasementPieceError) as error:
                raise WatercourseEasementLayerFormatError(path, str(error)) from error
        try:
            return DerivedWatercourseEasementLayer(
                municipality_code=municipality_code,
                municipality_name=properties.nombre_municipio,
                provenance=collection_provenance,
                boundary_provenance=(
                    provenance_from_model(properties.procedencia_limite)
                    if properties.procedencia_limite is not None
                    else None
                ),
                pieces=tuple(pieces),
            )
        except InvalidWatercourseEasementPieceError as error:
            raise WatercourseEasementLayerFormatError(path, str(error)) from error
