"""Lector de la capa derivada de red asfaltada del IGN (historia #850, ADR 0150).

Lee `<directorio>/<ine>.geojson` (el formato de `geojson_writer.py`, #183) con **todos** sus
tramos, ficticios incluidos, y devuelve un `PavedRoadLayerSnapshot`. El sha256 es el de los
bytes del fichero. Sin fichero: `None`. Fichero que no vale: `PavedRoadLayerInvalidError`
(motivo fijo, sin valores). No cambia el escritor ni el formato de la capa.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.trail_layers.geojson_reader import provenance_from_model
from parcel_intel.adapters.trail_layers.models import (
    LineStringModel,
    MultiLineStringModel,
    ProvenanceModel,
)
from parcel_intel.domain.geometry import Line
from parcel_intel.domain.road_crossing import PavedRoadLayerSnapshot
from parcel_intel.ports.errors import PavedRoadLayerInvalidError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Properties(_Model):
    fictitious: bool = False


class _Feature(_Model):
    type: Literal["Feature"]
    geometry: Annotated[LineStringModel | MultiLineStringModel, Field(discriminator="type")]
    properties: _Properties


class _CollectionProperties(_Model):
    fuente: str
    municipio: str
    procedencia: ProvenanceModel
    atribucion: str | None = None


class _LayerFile(_Model):
    type: Literal["FeatureCollection"]
    properties: _CollectionProperties
    features: list[_Feature]


def _lines(feature: _Feature) -> list[Line]:
    geometry = feature.geometry
    raw = [geometry.coordinates] if isinstance(geometry, LineStringModel) else geometry.coordinates
    return [tuple((p[0], p[1]) for p in line) for line in raw if len(line) >= 2]


class GeoJsonPavedRoadReader:
    """Implementa `PavedRoadLayerSource` sobre `directory` (`data/derived/camino_asfaltado`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def _path(self, municipality_code: str) -> Path:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        return self._directory / f"{municipality_code}.geojson"

    def sha256(self, municipality_code: str) -> str | None:
        path = self._path(municipality_code)
        if not path.is_file():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def read(self, municipality_code: str) -> PavedRoadLayerSnapshot | None:
        path = self._path(municipality_code)
        if not path.is_file():
            return None
        try:
            data = path.read_bytes()
            model = _LayerFile.model_validate(json.loads(data.decode("utf-8")))
        except (OSError, UnicodeDecodeError, ValueError, ValidationError) as error:
            raise PavedRoadLayerInvalidError(municipality_code, "fichero ilegible") from error
        if model.properties.municipio != municipality_code:
            raise PavedRoadLayerInvalidError(municipality_code, "la capa es de otro municipio")
        lines = tuple(line for feature in model.features for line in _lines(feature))
        return PavedRoadLayerSnapshot(
            lines=lines,
            provenance=provenance_from_model(model.properties.procedencia),
            sha256=hashlib.sha256(data).hexdigest(),
            attribution=model.properties.atribucion,
        )
