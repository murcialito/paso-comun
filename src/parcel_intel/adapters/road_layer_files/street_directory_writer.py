"""Escritor de la capa INTERNA de caminos del callejero por municipio (historia #624, ADR 0114).

Formato común de capa derivada (ADR 0030): `FeatureCollection` en EPSG:25830, serialización
determinista, sin fecha de generación, escritura atómica. Reglas propias:
- `id` de feature `<ine>-<cdvial>` (no se repite);
- geometría siempre `MultiLineString`, coordenadas a 2 decimales;
- `properties` exactamente `{cdvial, tipo_via, nombre, municipio, criterio}`;
- la colección lleva procedencia (con sha256, fecha del dato y atribución), la del límite del
  IGN, el aviso propio y el literal de la fuente, el método y un resumen de recuentos.
Una capa vacía lleva `features: []` con toda la procedencia. Nunca se publica.
"""

from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import (
    CRS,
    dump_collection,
    provenance_properties,
    round_coords,
    write_atomic,
)
from parcel_intel.domain.road_name import ROAD_NAME_WORDS, ROAD_TYPE_NAMES, normalize_street_type
from parcel_intel.domain.street_directory import (
    STREET_DIRECTORY_ATTRIBUTION,
    STREET_DIRECTORY_SOURCE,
    STREET_DIRECTORY_SOURCE_NOTICE,
    STREET_ROADS_METHOD,
    MunicipalStreetRoadLayer,
    StreetRoad,
)

FEATURE_PROPERTIES = frozenset({"cdvial", "tipo_via", "nombre", "municipio", "criterio"})


class StreetRoadLayerFileError(ValueError):
    """La capa no se puede escribir en el formato común."""


def _feature(road: StreetRoad) -> dict[str, object]:
    source = road.source
    return {
        "type": "Feature",
        "id": f"{source.ine_code}-{source.cdvial}",
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [round_coords(line) for line in road.geometry.lines],
        },
        "properties": {
            "cdvial": source.cdvial,
            "tipo_via": normalize_street_type(source.type_code),
            "nombre": source.name,
            "municipio": source.ine_code,
            "criterio": road.criterion.value,
        },
    }


def street_road_layer_to_geojson_text(layer: MunicipalStreetRoadLayer) -> str:
    features = [_feature(road) for road in layer.roads]
    ids = [feature["id"] for feature in features]
    if len(set(ids)) != len(ids):
        raise StreetRoadLayerFileError("identificadores de feature repetidos")
    provenance = {
        **provenance_properties(layer.provenance),
        "sha256": layer.source_sha256,
        "fecha_dato": layer.data_date,
        "atribucion": STREET_DIRECTORY_ATTRIBUTION,
    }
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "fuente": STREET_DIRECTORY_SOURCE,
            "municipio": layer.municipality.ine_code,
            "nombre_municipio": layer.municipality.name,
            "procedencia": provenance,
            "limite": provenance_properties(layer.municipality.provenance),
            "aviso": layer.notice,
            "aviso_fuente": STREET_DIRECTORY_SOURCE_NOTICE,
            "metodo": {
                "id": STREET_ROADS_METHOD,
                "tipos": list(ROAD_TYPE_NAMES),
                "palabras": sorted(ROAD_NAME_WORDS),
                "validado": False,
            },
            "resumen": {
                "viales_municipio": layer.municipality_road_count,
                "caminos": len(layer.roads),
                "por_criterio": layer.criterion_counts,
                "descartados_fuera_del_termino": layer.discarded_outside,
                "partes_degeneradas": layer.degenerate_parts,
                "longitud_m": round(layer.total_length_m, 2),
            },
        },
        "features": features,
    }
    return dump_collection(collection)


class GeoJsonStreetRoadLayerWriter:
    """Escribe `<directory>/<codigo_ine>.geojson` de forma atómica."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, layer: MunicipalStreetRoadLayer) -> Path:
        return self.write_text(layer, street_road_layer_to_geojson_text(layer))

    def write_text(self, layer: MunicipalStreetRoadLayer, text: str) -> Path:
        """Escribe un texto ya serializado (la CLI serializa todo antes de escribir nada)."""
        return write_atomic(self._directory, f"{layer.municipality.ine_code}.geojson", text)
