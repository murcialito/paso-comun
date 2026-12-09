"""Lector de la capa derivada de planeamiento por municipio (historia #415, ADR 0096).

Inverso estricto de `planning_writer.py` (#398): lee `<directorio>/<ine>.geojson` y devuelve
un `PlanningLayerSnapshot`. Sin fichero: `PlanningLayerUnavailableError` («no hay capa»).
Fichero que no vale: `PlanningLayerInvalidError` (fallo real, nunca «ausente»): JSON
ilegible, otro CRS, otra fuente u otro municipio, id repetido, un anillo (exterior o hueco)
fuera del rango de EPSG:25830, sin cerrar o de menos de 4 posiciones, una clave fuera de la
lista blanca o una `categoria` que no corresponde a sus textos de
clasificación. Los huecos se conservan (#697).

El instrumento y las fechas se leen solo para validar las claves y se descartan (CA4). Los
mensajes nombran el campo y la posición de la feature, nunca el valor leído ni el id.
"""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.planning_writer import SOURCE_KIND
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
from parcel_intel.adapters.trail_layers.planning_reader import polygon_parts
from parcel_intel.domain.planning_polygon import (
    PlanningCategory,
    UnknownPlanningClassificationError,
    classify_planning,
)
from parcel_intel.domain.planning_stretch import PlanningLayerPolygon, PlanningLayerSnapshot
from parcel_intel.ports.errors import PlanningLayerInvalidError, PlanningLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _FeatureProperties(_Strict):
    categoria: Literal["urbano", "urbanizable", "no_urbanizable", "parcelacion_catalogada"]
    clasificacion_general: str = Field(min_length=1)
    clasificacion_detalle: str | None
    instrumento: str | None  # se valida y se descarta
    fecha_aprobacion: date | None  # se valida y se descarta
    fecha_bocm: date | None  # se valida y se descarta
    procedencia: ProvenanceModel


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str = Field(min_length=1)
    geometry: Annotated[PolygonModel | MultiPolygonModel, Field(discriminator="type")]
    properties: _FeatureProperties


class _CollectionProperties(_Strict):
    formato: Literal["planeamiento@2"]  # PLANNING_LAYER_FORMAT; sin ella, capa anterior a #494
    fuente: str
    municipio: str
    nombre_municipio: str
    procedencia: ProvenanceModel
    procedencia_limite: ProvenanceModel
    aviso: str


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


class GeoJsonPlanningLayerReader:
    """Implementa `PlanningLayerSource` sobre `directory` (normalmente
    `data/derived/planeamiento`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> PlanningLayerSnapshot:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise PlanningLayerUnavailableError(municipality_code, f"sin fichero ({path})")

        def invalid(reason: str) -> PlanningLayerInvalidError:
            return PlanningLayerInvalidError(municipality_code, reason)

        try:
            data = path.read_bytes()
            raw = json.loads(data.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise invalid(f"JSON ilegible ({type(error).__name__})") from error
        meta = raw.get("properties") if isinstance(raw, dict) else None
        if isinstance(meta, dict) and meta.get("formato") != "planeamiento@2":
            raise invalid(
                "capa anterior a #494 (sin formato planeamiento@2); "
                "regenera con planeamiento-municipios --sin-red"
            )
        try:
            model = _LayerFile.model_validate(raw)
        except ValidationError as error:
            raise invalid(summarize_validation_error(error)) from error

        if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
            raise invalid("CRS distinto de EPSG:25830")
        properties = model.properties
        if properties.fuente != SOURCE_KIND:
            raise invalid(f"la capa no declara la fuente {SOURCE_KIND!r}")
        if properties.municipio != municipality_code:
            raise invalid("la capa es de otro municipio")

        seen: set[str] = set()
        polygons: list[PlanningLayerPolygon] = []
        for index, feature in enumerate(model.features):
            where = f"features[{index}]"
            if feature.id in seen:
                raise invalid(f"{where}: id repetido")
            seen.add(feature.id)
            props = feature.properties
            detail = props.clasificacion_detalle or ""
            try:
                expected = classify_planning(props.clasificacion_general, detail)
            except UnknownPlanningClassificationError as error:
                raise invalid(f"{where}: clasificación general fuera de la tabla") from error
            category = PlanningCategory(props.categoria)
            if expected is not category:
                raise invalid(f"{where}: categoria no corresponde a sus textos de clasificación")
            try:
                parts = polygon_parts(where, feature.geometry)
            except ValueError as error:
                raise invalid(str(error)) from error
            polygons.append(
                PlanningLayerPolygon(
                    record_id=feature.id,
                    category=category,
                    general_classification=props.clasificacion_general,
                    detailed_classification=detail,
                    parts=parts,
                )
            )
        return PlanningLayerSnapshot(
            municipality_code=municipality_code,
            polygons=tuple(polygons),
            provenance=provenance_from_model(properties.procedencia),
            sha256=hashlib.sha256(data).hexdigest(),
        )
