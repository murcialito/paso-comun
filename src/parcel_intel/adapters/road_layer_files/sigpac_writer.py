"""Escritor de la capa INTERNA de recintos SIGPAC (historia #239, ADR 0069).

Formato común de capa derivada (ADR 0030/0036): `FeatureCollection` en EPSG:25830,
serialización determinista (orden por registro, claves ordenadas, sin fecha de generación).
Nunca va a `site/`: la procedencia lleva `redistribucion: solo_uso_interno`.

- Colección: `fuente`, `municipio`, `nombre_municipio`, `procedencia` (con `sha256` del ZIP y
  `fecha_dato`), `aviso` y `resumen` (el «manifiesto» de CA1).
- Feature: `id` = `<ine>-<registro>`; `Polygon` (una parte) o `MultiPolygon` (varias), con
  huecos; `properties` = **solo** `uso_sigpac` y `reparado`.
"""

from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import (
    CRS,
    dump_collection,
    provenance_properties,
    round_coords,
    write_atomic,
)
from parcel_intel.domain.sigpac_enclosure import (
    EnclosurePart,
    MunicipalSigpacEnclosures,
    SigpacEnclosure,
)

SOURCE_KIND = "sigpac_recinto"


class SigpacLayerFileError(ValueError):
    """La capa SIGPAC no se puede escribir en el formato común."""


def _polygon(part: EnclosurePart) -> list[list[list[float]]]:
    return [round_coords(part.exterior), *(round_coords(hole) for hole in part.holes)]


def _geometry(enclosure: SigpacEnclosure) -> dict[str, object]:
    if not enclosure.parts:
        raise SigpacLayerFileError(f"recinto {enclosure.record_number} sin partes")
    if len(enclosure.parts) == 1:
        return {"type": "Polygon", "coordinates": _polygon(enclosure.parts[0])}
    return {"type": "MultiPolygon", "coordinates": [_polygon(part) for part in enclosure.parts]}


def _summary(layer: MunicipalSigpacEnclosures) -> dict[str, object]:
    return {
        "recintos": len(layer.enclosures),
        "reparados": layer.repaired_count,
        "con_huecos": layer.with_holes_count,
        "uso_vacio": layer.empty_use_count,
        "usos_desconocidos": dict(layer.unknown_use_counts),
        "descartados": {reason.value: count for reason, count in layer.discarded_counts.items()},
        "registros_descartados": [
            {"registro": discard.record_number, "motivo": discard.reason.value}
            for discard in layer.discarded
        ],
    }


def layer_to_geojson_text(layer: MunicipalSigpacEnclosures) -> str:
    ids = [f"{layer.ine_code}-{e.record_number}" for e in layer.enclosures]
    if len(set(ids)) != len(ids):
        raise SigpacLayerFileError("identificadores de recinto repetidos")
    procedencia = provenance_properties(layer.provenance)
    procedencia["sha256"] = layer.source_sha256
    procedencia["fecha_dato"] = layer.data_date
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "fuente": SOURCE_KIND,
            "municipio": layer.ine_code,
            "nombre_municipio": layer.name,
            "procedencia": procedencia,
            "aviso": layer.notice,
            "resumen": _summary(layer),
        },
        "features": [
            {
                "type": "Feature",
                "id": identifier,
                "geometry": _geometry(enclosure),
                "properties": {"uso_sigpac": enclosure.use_code, "reparado": enclosure.repaired},
            }
            for enclosure, identifier in zip(layer.enclosures, ids, strict=True)
        ],
    }
    return dump_collection(collection)


class GeoJsonSigpacLayerWriter:
    """Escribe `<directory>/<codigo_ine>.geojson` de forma atómica (texto completo antes)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, layer: MunicipalSigpacEnclosures) -> Path:
        text = layer_to_geojson_text(layer)
        return write_atomic(self._directory, f"{layer.ine_code}.geojson", text)
