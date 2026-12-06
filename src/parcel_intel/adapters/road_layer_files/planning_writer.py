"""Escritor del fichero de la capa de planeamiento por municipio (historia #398).

Mismo formato común de capa derivada que el de montes (ADR 0030, 0067). Serialización
determinista. Reglas propias:
- `id` de feature: el `CDID` de IDEM (único por municipio; si un polígono da varias piezas
  no se duplica: una pieza por polígono).
- Propiedades por feature: lista blanca (`categoria`, `clasificacion_general`,
  `clasificacion_detalle`, `instrumento`, `fecha_aprobacion`, `fecha_bocm`, `procedencia`).
  Nada de titularidad.
- `procedencia` de la colección: la de IDEM de sus piezas; una capa vacía usa la del límite
  del IGN. La marca `redistribucion` de la procedencia dice si la capa es publicable.
"""

from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import (
    CRS,
    dump_collection,
    provenance_properties,
    round_coords,
    write_atomic,
)
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.municipal_planning import ClippedPlanningPolygon, MunicipalPlanningLayer

SOURCE_KIND = "planeamiento"


class PlanningLayerFileError(ValueError):
    """La capa no se puede escribir en el formato común."""


PLANNING_LAYER_FORMAT = "planeamiento@2"
"""Marca de la colección (historia #494, ADR 0116): la capa conserva los huecos. Un derivado
sin ella es anterior y sus consumidores lo rechazan."""

FEATURE_PROPERTIES = (
    "categoria",
    "clasificacion_general",
    "clasificacion_detalle",
    "instrumento",
    "fecha_aprobacion",
    "fecha_bocm",
    "procedencia",
)
"""Lista blanca de propiedades por feature, en el orden en que se escriben."""


def _part(part: PolygonPart) -> list[object]:
    return [round_coords(ring) for ring in (part.exterior, *part.holes)]


def _geometry(parts: tuple[PolygonPart, ...]) -> dict[str, object]:
    if not parts:
        raise PlanningLayerFileError("pieza sin geometría")
    if len(parts) == 1:
        return {"type": "Polygon", "coordinates": _part(parts[0])}
    return {"type": "MultiPolygon", "coordinates": [_part(part) for part in parts]}


def _feature(piece: ClippedPlanningPolygon) -> dict[str, object]:
    source = piece.source
    properties: dict[str, object] = {
        "categoria": source.category.value,
        "clasificacion_general": source.general_classification,
        "clasificacion_detalle": source.detailed_classification or None,
        "instrumento": source.instrument or None,
        "fecha_aprobacion": source.approval_date.isoformat() if source.approval_date else None,
        "fecha_bocm": source.bocm_date.isoformat() if source.bocm_date else None,
        "procedencia": provenance_properties(piece.provenance),
    }
    return {
        "type": "Feature",
        "id": source.record_id,
        "geometry": _geometry(piece.parts),
        "properties": {name: properties[name] for name in FEATURE_PROPERTIES},
    }


def layer_to_geojson_text(layer: MunicipalPlanningLayer) -> str:
    ids = [piece.source.record_id for piece in layer.polygons]
    if len(set(ids)) != len(ids):
        raise PlanningLayerFileError("identificadores de feature repetidos")
    layer_provenance = (
        layer.polygons[0].provenance if layer.polygons else layer.municipality.provenance
    )
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "formato": PLANNING_LAYER_FORMAT,
            "fuente": SOURCE_KIND,
            "municipio": layer.municipality.ine_code,
            "nombre_municipio": layer.municipality.name,
            "procedencia": provenance_properties(layer_provenance),
            "procedencia_limite": provenance_properties(layer.municipality.provenance),
            "aviso": layer.notice,
        },
        "features": [_feature(piece) for piece in layer.polygons],
    }
    return dump_collection(collection)


class GeoJsonPlanningLayerWriter:
    """Escribe `<directory>/<codigo_ine>.geojson` de forma atómica."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, layer: MunicipalPlanningLayer) -> Path:
        return write_atomic(
            self._directory, f"{layer.municipality.ine_code}.geojson", layer_to_geojson_text(layer)
        )
