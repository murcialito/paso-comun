"""Escritor de la capa derivada del NGBE (historia #631, hija A de #619).

Formato común de capa derivada (ADR 0030/0032): EPSG:25830, coordenadas a 0,01 m, claves
ordenadas y sin fecha de generación (reproducible byte a byte). Propiedades por feature: lista
blanca. NUNCA la etiqueta del NGBE (puede ser el nombre de una persona): el dominio de lo que
se guarda ya no la tiene. Un municipio sin puntos escribe una colección vacía explícita con la
procedencia del NGBE (ADR 0072 §5).
"""

from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import (
    CRS,
    dump_collection,
    provenance_properties,
    write_atomic,
)
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NAMED_PLACE_NOTICE,
    MunicipalNamedPlaceLayer,
    NamedPlacePoint,
)

FEATURE_PROPERTIES = frozenset(
    {"subtipo", "codigo_ngbe", "fuente_ngbe", "fecha_dato", "distancia_m"}
)


class NamedPlaceFileError(ValueError):
    """La capa no se puede escribir en el formato común."""


def _feature(point: NamedPlacePoint) -> dict[str, object]:
    x, y = point.point
    return {
        "type": "Feature",
        "id": point.identifier,
        "geometry": {"type": "Point", "coordinates": [round(x, 2), round(y, 2)]},
        "properties": {
            "subtipo": point.subtype,
            "codigo_ngbe": point.class_code,
            "fuente_ngbe": point.source_tag,
            "fecha_dato": point.record_date.isoformat(),
            "distancia_m": round(point.distance_m, 1),
        },
    }


def layer_to_geojson_text(layer: MunicipalNamedPlaceLayer) -> str:
    if not (layer.provenance.license or "").strip():
        raise NamedPlaceFileError("el NGBE no trae licencia en su procedencia")
    ine = layer.municipality.ine_code
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "municipio": ine,
            "nombre_municipio": layer.municipality.name,
            "metodo": layer.method,
            "umbral_m": layer.threshold_m,
            "umbral_validado": False,
            "aviso": NAMED_PLACE_NOTICE,
            "procedencia": provenance_properties(layer.provenance),
            "procedencia_limite": provenance_properties(layer.municipality.provenance),
            "procedencias_filtro": [provenance_properties(p) for p in layer.trail_provenances],
            "devueltas": layer.returned,
            "number_matched": layer.number_matched,
            "descartes": {reason: layer.discards[reason] for reason in DISCARD_REASONS},
        },
        "features": [_feature(point) for point in layer.points],
    }
    return dump_collection(collection)


class GeoJsonNamedPlaceLayerWriter:
    """Escribe `<directory>/<codigo_ine>.geojson` de forma atómica."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, layer: MunicipalNamedPlaceLayer) -> Path:
        return write_atomic(
            self._directory, f"{layer.municipality.ine_code}.geojson", layer_to_geojson_text(layer)
        )
