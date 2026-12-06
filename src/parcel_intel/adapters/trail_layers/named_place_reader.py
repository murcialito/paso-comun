"""Lector de la capa derivada del NGBE (historia #632, hija B de #619).

Lee `<directorio>/<ine>.geojson`, el fichero que escribe `nomenclator-ngbe-municipios`
(#631), y lo convierte en `DerivedNamedPlaceLayer`. Sin fichero:
`NamedPlaceLayerUnavailableError` («no hay capa»). Fichero que no vale:
`NamedPlaceLayerFormatError` (fallo real, nunca «ausente»).

Lista blanca estricta, en la colección y en cada feature: cualquier clave de más hace fallar el
fichero entero (defensa en profundidad frente a la titularidad, las referencias catastrales y
la `etiqueta` del NGBE, que puede ser el nombre de una persona). Los mensajes nombran la ruta,
el campo y el tipo de error, nunca el valor leído.
"""

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.named_place_writer import FEATURE_PROPERTIES
from parcel_intel.adapters.trail_layers.geojson_reader import (
    provenance_from_model,
    summarize_validation_error,
)
from parcel_intel.adapters.trail_layers.models import CrsModel, ProvenanceModel
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NAMED_PLACE_LICENSE,
    NAMED_PLACE_METHOD,
    NAMED_PLACE_NOTICE,
    NAMED_PLACE_SOURCE,
    DerivedNamedPlaceLayer,
    NamedPlacePoint,
    NamedPlaceSubtype,
)
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import NamedPlaceLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


class NamedPlaceLayerFormatError(ValueError):
    """El fichero de la capa del NGBE existe pero no es el que escribe #631."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"Capa del NGBE no válida en {path}: {detail}")
        self.path = path
        self.detail = detail


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PointModel(_Strict):
    type: Literal["Point"]
    coordinates: Annotated[list[float], Field(min_length=2, max_length=2)]


class _FeatureProperties(_Strict):
    subtipo: Literal["fuente", "manantial", "pozo", "puente"]
    codigo_ngbe: str
    fuente_ngbe: str
    fecha_dato: date
    distancia_m: float


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str = Field(min_length=1)
    geometry: _PointModel
    properties: _FeatureProperties


class _Discards(_Strict):
    fuera_del_termino: int
    clase_no_admitida: int
    etiqueta_fuera_de_lista: int
    lejos_de_trazados: int


class _CollectionProperties(_Strict):
    municipio: str
    nombre_municipio: str
    metodo: str
    umbral_m: float
    umbral_validado: bool
    aviso: str
    procedencia: ProvenanceModel
    procedencia_limite: ProvenanceModel
    procedencias_filtro: list[ProvenanceModel]
    devueltas: int
    number_matched: int | None
    descartes: _Discards


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


def _check_model_matches_writer() -> None:
    """El modelo y la constante del escritor de #631 tienen las mismas claves."""
    if set(_FeatureProperties.model_fields) != set(FEATURE_PROPERTIES):  # pragma: no cover
        raise RuntimeError("el lector del NGBE no casa con el escritor de #631")
    if set(_Discards.model_fields) != set(DISCARD_REASONS):  # pragma: no cover
        raise RuntimeError("el lector del NGBE no casa con los descartes de #631")


_check_model_matches_writer()


class GeoJsonNamedPlaceLayerReader:
    """Implementa `MunicipalNamedPlaceLayerPort` sobre `directory`
    (normalmente `data/derived/nomenclator_ngbe`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_layer(self, municipality_code: str) -> DerivedNamedPlaceLayer:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise NamedPlaceLayerUnavailableError(
                municipality_code, f"sin capa derivada en caché ({path})"
            )
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise NamedPlaceLayerFormatError(
                path, f"JSON ilegible ({type(error).__name__})"
            ) from error
        try:
            model = _LayerFile.model_validate(raw)
        except ValidationError as error:
            raise NamedPlaceLayerFormatError(path, summarize_validation_error(error)) from error

        if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
            raise NamedPlaceLayerFormatError(path, "CRS distinto de EPSG:25830")
        properties = model.properties
        if properties.municipio != municipality_code:
            raise NamedPlaceLayerFormatError(
                path, f"la capa no declara el municipio {municipality_code!r}"
            )
        if not properties.nombre_municipio.strip():
            raise NamedPlaceLayerFormatError(path, "nombre_municipio vacío")
        if properties.metodo != NAMED_PLACE_METHOD:
            raise NamedPlaceLayerFormatError(path, "metodo distinto del de #631; regenerar la capa")
        if properties.aviso != NAMED_PLACE_NOTICE:
            raise NamedPlaceLayerFormatError(path, "aviso distinto del de #631; regenerar la capa")
        if properties.umbral_validado is not False:
            raise NamedPlaceLayerFormatError(path, "umbral_validado distinto del de #631")
        if not math.isfinite(properties.umbral_m) or properties.umbral_m <= 0:
            raise NamedPlaceLayerFormatError(path, "umbral_m no es finito y > 0")
        provenance = provenance_from_model(properties.procedencia)
        if provenance.source != NAMED_PLACE_SOURCE:
            raise NamedPlaceLayerFormatError(path, "la procedencia no es la del NGBE")
        if provenance.license != NAMED_PLACE_LICENSE:
            raise NamedPlaceLayerFormatError(path, "licencia del NGBE no confirmada")
        if provenance.redistribution is not Redistribution.PUBLIC:
            raise NamedPlaceLayerFormatError(path, "redistribución del NGBE no confirmada")

        points: list[NamedPlacePoint] = []
        for position, feature in enumerate(model.features, start=1):
            x, y = feature.geometry.coordinates
            subtype: NamedPlaceSubtype = feature.properties.subtipo
            try:
                points.append(
                    NamedPlacePoint(
                        identifier=feature.id,
                        subtype=subtype,
                        class_code=feature.properties.codigo_ngbe,
                        source_tag=feature.properties.fuente_ngbe,
                        record_date=feature.properties.fecha_dato,
                        point=(x, y),
                        distance_m=feature.properties.distancia_m,
                    )
                )
            except ValueError as error:
                # El dominio nombra el id del NGBE, nunca una etiqueta (que no tiene).
                raise NamedPlaceLayerFormatError(path, f"feature nº {position}: {error}") from error
        try:
            return DerivedNamedPlaceLayer(
                municipality_code=municipality_code,
                municipality_name=properties.nombre_municipio,
                provenance=provenance,
                points=tuple(points),
                method=properties.metodo,
                threshold_m=properties.umbral_m,
            )
        except ValueError as error:
            raise NamedPlaceLayerFormatError(path, str(error)) from error
