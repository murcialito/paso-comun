"""Lector de la capa INTERNA de caminos del callejero por municipio (historia #625, ADR 0117).

Inverso estricto de `street_directory_writer.py` (#624): lee `<directorio>/<ine>.geojson` y
devuelve un `StreetRoadLayerSnapshot` para la cita de los indicios. Sin fichero:
`StreetRoadLayerUnavailableError`. Fichero que no vale: `StreetRoadLayerInvalidError` (JSON
ilegible, otro CRS, otra fuente, otro método, licencia o atribución distintas, una clave fuera
de la lista blanca, un id que no es `<ine>-<cdvial>`, un vial repetido o desordenado, una
geometría sin partes). De otro municipio: `other_municipality=True`.

`tipo_via` se lee solo para validar la clave y se descarta. La capa es `solo_uso_interno`: no
se publica; de ella solo sale la cita fija. Los mensajes nombran el campo y la posición de la
feature, nunca el valor leído ni el id. Sin red.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.trail_layers.geojson_reader import summarize_validation_error
from parcel_intel.adapters.trail_layers.models import CrsModel
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    CDVIAL_RE,
    STREET_DIRECTORY_ATTRIBUTION,
    STREET_DIRECTORY_LICENSE,
    STREET_DIRECTORY_SOURCE,
    STREET_ROADS_METHOD,
)
from parcel_intel.domain.street_directory_citation import (
    CitableStreetRoad,
    StreetRoadLayerSnapshot,
)
from parcel_intel.ports.errors import StreetRoadLayerInvalidError, StreetRoadLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SRID = 25830


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Loose(BaseModel):
    """Bloques que el escritor llena y la cita no usa: se exige que estén, no su forma."""

    model_config = ConfigDict(extra="allow")


class _Provenance(_Strict):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str = Field(min_length=1)
    redistribucion: Literal["publicable", "solo_uso_interno"]
    sha256: str
    fecha_dato: str = Field(min_length=4)
    atribucion: str


class _Method(_Strict):
    id: str
    tipos: list[str]
    palabras: list[str]
    validado: bool


class _CollectionProperties(_Strict):
    fuente: str
    municipio: str
    nombre_municipio: str
    procedencia: _Provenance
    limite: _Loose
    aviso: str
    aviso_fuente: str
    metodo: _Method
    resumen: _Loose


class _Geometry(_Strict):
    type: Literal["MultiLineString"]
    coordinates: list[list[tuple[float, float]]]


class _FeatureProperties(_Strict):
    cdvial: str
    tipo_via: str  # se valida y se descarta
    nombre: str = Field(min_length=1)
    municipio: str
    criterio: Literal["tipo", "nombre", "tipo_y_nombre"]


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str
    geometry: _Geometry
    properties: _FeatureProperties


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


READ_FEATURE_PROPERTIES = frozenset(_FeatureProperties.model_fields)
"""Lista blanca del lector; un test la compara con la del escritor (`FEATURE_PROPERTIES`)."""


class GeoJsonStreetRoadLayerReader:
    """Implementa `StreetRoadLayerSource` sobre `directory` (normalmente
    `data/derived/callejero_caminos`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> StreetRoadLayerSnapshot:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise StreetRoadLayerUnavailableError(municipality_code, "sin fichero")

        def invalid(reason: str) -> StreetRoadLayerInvalidError:
            return StreetRoadLayerInvalidError(municipality_code, reason)

        try:
            raw = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise invalid(f"JSON ilegible ({type(error).__name__})") from error
        try:
            model = _LayerFile.model_validate(raw)
        except ValidationError as error:
            raise invalid(summarize_validation_error(error)) from error

        if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
            raise invalid("crs")
        properties = model.properties
        if properties.fuente != STREET_DIRECTORY_SOURCE:
            raise invalid("properties.fuente")
        if properties.municipio != municipality_code:
            raise StreetRoadLayerInvalidError(
                municipality_code, "properties.municipio", other_municipality=True
            )
        if properties.metodo.id != STREET_ROADS_METHOD:
            raise invalid("properties.metodo.id")
        provenance = properties.procedencia
        if provenance.licencia != STREET_DIRECTORY_LICENSE:
            raise invalid("properties.procedencia.licencia")
        if provenance.atribucion != STREET_DIRECTORY_ATTRIBUTION:
            raise invalid("properties.procedencia.atribucion")
        if _SHA256_RE.fullmatch(provenance.sha256) is None:
            raise invalid("properties.procedencia.sha256")

        roads: list[CitableStreetRoad] = []
        for index, feature in enumerate(model.features):
            where = f"features[{index}]"
            props = feature.properties
            if CDVIAL_RE.fullmatch(props.cdvial) is None:
                raise invalid(f"{where}.properties.cdvial")
            if props.municipio != municipality_code:
                raise StreetRoadLayerInvalidError(
                    municipality_code, f"{where}.properties.municipio", other_municipality=True
                )
            if feature.id != f"{municipality_code}-{props.cdvial}":
                raise invalid(f"{where}.id")
            parts = tuple(tuple(point for point in part) for part in feature.geometry.coordinates)
            if not parts or any(len(part) < 2 for part in parts):
                raise invalid(f"{where}.geometry")
            if roads and props.cdvial <= roads[-1].cdvial:
                raise invalid(f"{where}.properties.cdvial: repetido o desordenado")
            roads.append(
                CitableStreetRoad(
                    cdvial=props.cdvial,
                    name=props.nombre,
                    criterion=RoadCriterion(props.criterio),
                    geometry=MultiLineGeometry(lines=parts, srid=_SRID),
                )
            )
        return StreetRoadLayerSnapshot(
            municipality_code=municipality_code,
            roads=tuple(roads),
            provenance=Provenance(
                source=provenance.fuente,
                url=provenance.url,
                retrieved_at=provenance.fecha_descarga,
                license=provenance.licencia,
                redistribution=Redistribution(provenance.redistribucion),
            ),
            source_sha256=provenance.sha256,
            data_date=provenance.fecha_dato,
        )
