"""Lector de la capa derivada de planeamiento para publicarla (historia #401, ADR 0118).

Lee `<directorio>/<ine>.geojson`, el fichero que escribe `planeamiento-municipios` (#398,
con huecos desde #494), y lo convierte en `DerivedPlanningLayer`. Sin fichero:
`PlanningLayerUnavailableError` («no hay capa»). Fichero que no vale:
`PlanningLayerFormatError` (fallo real, nunca «ausente»): JSON ilegible, capa anterior a
#494 (sin `formato: "planeamiento@2"`), otro CRS, otra fuente u otro municipio, aviso
distinto, una clave fuera de la lista blanca (por feature, de colección o de procedencia),
id repetido, una `categoria` que no casa con sus textos, una procedencia de feature distinta
de la de la colección, o un polígono sin instrumento o sin fecha del instrumento.

Licencia (CA2): la capa solo es redistribuible si la marca es `publicable` Y la licencia
leída es `PLANNING_LICENSE`; si no, su procedencia se construye como de solo uso interno y
la puerta `PublishableLayer` la rechaza. No es un error de formato.

Los mensajes nombran la ruta, la posición de la feature y el campo; nunca el valor leído.
Este lector es distinto del de #415 (`road_layer_files/planning_reader.py`), que no publica.
"""

import json
import math
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.road_layer_files.planning_writer import (
    FEATURE_PROPERTIES,
    PLANNING_LAYER_FORMAT,
    SOURCE_KIND,
)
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
from parcel_intel.domain.geometry import PolygonPart, Ring
from parcel_intel.domain.planning_polygon import (
    PLANNING_NOTICE,
    PlanningCategory,
    UnknownPlanningClassificationError,
    classify_planning,
    redistribution_for_license,
)
from parcel_intel.domain.planning_zone import (
    DerivedPlanningLayer,
    InvalidPlanningZoneError,
    PlanningZone,
    official_text,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import PlanningLayerUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
_METRIC_SRID = 25830
# Rango plausible de EPSG:25830 en la península (lección de #122), como `area_geometry`.
_EASTING_RANGE = (100_000.0, 900_000.0)
_NORTHING_RANGE = (3_500_000.0, 4_900_000.0)


class PlanningLayerFormatError(ValueError):
    """El fichero de la capa de planeamiento existe pero no es el que escribe #398/#494."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"Capa de planeamiento no válida en {path}: {detail}")
        self.path = path
        self.detail = detail


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _StrictProvenance(ProvenanceModel):
    model_config = ConfigDict(extra="forbid")


class _FeatureProperties(_Strict):
    categoria: Literal["urbano", "urbanizable", "no_urbanizable", "parcelacion_catalogada"]
    clasificacion_general: str = Field(min_length=1)
    clasificacion_detalle: str | None
    instrumento: str | None
    fecha_aprobacion: date | None
    fecha_bocm: date | None
    procedencia: _StrictProvenance


class _Feature(_Strict):
    type: Literal["Feature"]
    id: str = Field(min_length=1)
    geometry: Annotated[PolygonModel | MultiPolygonModel, Field(discriminator="type")]
    properties: _FeatureProperties


class _CollectionProperties(_Strict):
    formato: str
    fuente: str
    municipio: str
    nombre_municipio: str
    procedencia: _StrictProvenance
    procedencia_limite: _StrictProvenance | None = None
    aviso: str


class _LayerFile(_Strict):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: _CollectionProperties
    features: list[_Feature]


def _check_model_matches_writer() -> None:
    """El modelo y la constante del escritor de #398 tienen las mismas claves."""
    if set(_FeatureProperties.model_fields) != set(FEATURE_PROPERTIES):  # pragma: no cover
        raise RuntimeError("el lector de planeamiento no casa con el escritor de #398")


_check_model_matches_writer()


def _ring(where: str, positions: list[list[float]]) -> Ring:
    """Descarta la Z; exige anillo cerrado de 4 posiciones o más, X e Y finitas y en el
    rango de EPSG:25830."""
    if len(positions) < 4:
        raise ValueError(f"{where}: anillo con menos de 4 posiciones")
    points: list[tuple[float, float]] = []
    for position in positions:
        if len(position) < 2:
            raise ValueError(f"{where}: posición con menos de 2 coordenadas")
        x, y = float(position[0]), float(position[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"{where}: coordenada no finita")
        if not (
            _EASTING_RANGE[0] <= x <= _EASTING_RANGE[1]
            and _NORTHING_RANGE[0] <= y <= _NORTHING_RANGE[1]
        ):
            raise ValueError(
                f"{where}: coordenada fuera del rango de EPSG:25830 (¿grados en lugar de metros?)"
            )
        points.append((x, y))
    if points[0] != points[-1]:
        raise ValueError(f"{where}: anillo sin cerrar")
    return tuple(points)


def polygon_parts(
    where: str, geometry: PolygonModel | MultiPolygonModel
) -> tuple[PolygonPart, ...]:
    """Una `PolygonPart` por polígono, con sus huecos, en el orden del fichero."""
    polygons = (
        [geometry.coordinates] if isinstance(geometry, PolygonModel) else geometry.coordinates
    )
    if not polygons:
        raise ValueError(f"{where}: geometría sin polígonos")
    parts: list[PolygonPart] = []
    for polygon in polygons:
        if not polygon:
            raise ValueError(f"{where}: polígono sin anillos")
        rings = [_ring(where, ring) for ring in polygon]
        parts.append(PolygonPart(exterior=rings[0], holes=tuple(rings[1:])))
    return tuple(parts)


def _effective(provenance: Provenance) -> Provenance:
    """Doble comprobación de licencia (CA2): marca `publicable` y licencia redistribuible."""
    if (
        provenance.redistribution is Redistribution.PUBLIC
        and redistribution_for_license(provenance.license) is Redistribution.PUBLIC
    ):
        return provenance
    return replace(provenance, redistribution=Redistribution.INTERNAL_ONLY)


class GeoJsonPlanningZoneReader:
    """Implementa `MunicipalPlanningLayerPort` sobre `directory` (normalmente
    `data/derived/planeamiento`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_layer(self, municipality_code: str) -> DerivedPlanningLayer:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise PlanningLayerUnavailableError(
                municipality_code, f"sin capa derivada en caché ({path})"
            )

        def invalid(detail: str) -> PlanningLayerFormatError:
            return PlanningLayerFormatError(path, detail)

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise invalid(f"JSON ilegible ({type(error).__name__})") from error
        meta = raw.get("properties") if isinstance(raw, dict) else None
        if not isinstance(meta, dict) or meta.get("formato") != PLANNING_LAYER_FORMAT:
            raise invalid(f"capa anterior a #494 (sin formato {PLANNING_LAYER_FORMAT})")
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
            raise invalid(f"la capa no declara el municipio {municipality_code!r}")
        if not properties.nombre_municipio:
            raise invalid("nombre_municipio vacío")
        if properties.aviso != PLANNING_NOTICE:
            raise invalid("aviso distinto del de #398")

        read_provenance = provenance_from_model(properties.procedencia)
        collection_provenance = _effective(read_provenance)
        seen: set[str] = set()
        zones: list[PlanningZone] = []
        for index, feature in enumerate(model.features):
            where = f"features[{index}]"
            if feature.id in seen:
                raise invalid(f"{where}: id repetido")
            seen.add(feature.id)
            props = feature.properties
            if provenance_from_model(props.procedencia) != read_provenance:
                raise invalid(f"{where}.properties.procedencia: distinta de la de la colección")
            try:
                expected = classify_planning(
                    props.clasificacion_general, props.clasificacion_detalle or ""
                )
            except UnknownPlanningClassificationError as error:
                raise invalid(
                    f"{where}.properties.clasificacion_general: fuera de la tabla"
                ) from error
            category = PlanningCategory(props.categoria)
            if expected is not category:
                raise invalid(
                    f"{where}.properties.categoria: no corresponde a sus textos de clasificación"
                )
            if not props.instrumento:
                raise invalid(
                    f"{where}.properties.instrumento: no se publica una clasificación sin su "
                    "instrumento"
                )
            if props.fecha_aprobacion is None:
                raise invalid(
                    f"{where}.properties.fecha_aprobacion: no se publica una clasificación sin "
                    "su instrumento"
                )
            try:
                zones.append(
                    PlanningZone(
                        identifier=feature.id,
                        category=category,
                        official_text=official_text(
                            props.clasificacion_general, props.clasificacion_detalle
                        ),
                        instrument=props.instrumento,
                        instrument_date=props.fecha_aprobacion,
                        parts=polygon_parts(f"{where}.geometry", feature.geometry),
                        provenance=collection_provenance,
                    )
                )
            except (ValueError, InvalidPlanningZoneError) as error:
                raise invalid(str(error)) from error
        try:
            return DerivedPlanningLayer(
                municipality_code=municipality_code,
                municipality_name=properties.nombre_municipio,
                provenance=collection_provenance,
                boundary_provenance=(
                    provenance_from_model(properties.procedencia_limite)
                    if properties.procedencia_limite is not None
                    else None
                ),
                zones=tuple(zones),
            )
        except InvalidPlanningZoneError as error:
            raise invalid(str(error)) from error

