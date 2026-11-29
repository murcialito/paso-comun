"""Escritor del fichero interno de ocupación de la franja (historia #241, ADR 0071).

Una `FeatureCollection` en EPSG:25830 con una feature por pieza **con indicio** (Polygon o
MultiPolygon, la franja de la vía) y, en la colección, umbrales, procedencias, resumen e
histograma de todas las piezas evaluadas. Formato común de los ADR 0030/0036: serialización
determinista, sin fecha de generación, escritura atómica. Fichero **interno**: deriva de
SIGPAC (licencia asumida) y nunca se publica. Lista blanca cerrada: sin identificadores ni
geometría de recintos, sin titularidad.
"""

from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import (
    CRS,
    dump_collection,
    provenance_properties,
    round_coords,
    write_atomic,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.strip_occupation import (
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    OCCUPATION_SIGNAL,
    OCCUPATION_TEXT,
    OCCUPATION_THRESHOLD,
    MunicipalOccupationReport,
    PieceOccupationResult,
)

_FRACTION_DECIMALS = 4


class StripOccupationFileError(ValueError):
    """El informe no se puede escribir."""


def _closed(ring: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    return ring if ring[0] == ring[-1] else (*ring, ring[0])


def _geometry(geometry: Geometry) -> dict[str, object]:
    if not geometry.rings:
        raise StripOccupationFileError("pieza sin geometría")
    rings = [round_coords(_closed(ring)) for ring in geometry.rings]
    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": [rings[0]]}
    return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


def _fraction(value: float | None) -> float:
    if value is None:
        raise StripOccupationFileError("indicio sin fracción")
    return round(value, _FRACTION_DECIMALS)


def _feature(piece: PieceOccupationResult) -> dict[str, object]:
    assessment = piece.assessment
    properties: dict[str, object] = {
        "senal": OCCUPATION_SIGNAL,
        "codigo_via": piece.trail_code,
        "nombre": piece.name,
        "fraccion_agricola": _fraction(assessment.agricultural_fraction),
        "usos": [
            {"codigo": share.use_code, "fraccion": _fraction(share.fraction)}
            for share in assessment.agricultural_uses
        ],
        "fraccion_no_agricola": _fraction(assessment.non_agricultural_fraction),
        "fraccion_sin_clasificar": _fraction(assessment.unclassified_fraction),
        "fraccion_sin_recinto": _fraction(assessment.uncovered_fraction),
        "confianza": assessment.confidence,
        "texto": OCCUPATION_TEXT,
    }
    return {
        "type": "Feature",
        "id": piece.piece_id,
        "geometry": _geometry(piece.geometry),
        "properties": properties,
    }


def report_to_geojson_text(report: MunicipalOccupationReport) -> str:
    if report.outcome != "evaluado" or report.sigpac is None:
        raise StripOccupationFileError(
            f"solo se escribe un informe evaluado (este es {report.outcome})"
        )
    sigpac = report.sigpac
    if sigpac.provenance.redistribution is not Redistribution.INTERNAL_ONLY:
        raise StripOccupationFileError("la procedencia SIGPAC debe ser de uso interno")
    procedencia_sigpac = provenance_properties(sigpac.provenance)
    procedencia_sigpac["version"] = sigpac.data_date
    procedencia_sigpac["sha256"] = sigpac.source_sha256
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "municipio": report.municipality_code,
            "metodo": report.method,
            "umbrales": {
                "indicio": OCCUPATION_THRESHOLD,
                "confianza_alta": HIGH_CONFIDENCE_FRACTION,
                "confianza_media": MEDIUM_CONFIDENCE_FRACTION,
                "area_minima_m2": MIN_PIECE_AREA_M2,
            },
            "procedencia_vias": [provenance_properties(p) for p in report.trail_provenance],
            "procedencia_sigpac": procedencia_sigpac,
            "resumen": {
                "piezas": len(report.pieces),
                "indicio": report.count("indicio"),
                "sin_indicio": report.count("sin_indicio"),
                "no_evaluable": report.count("no_evaluable"),
                "alta": report.count_confidence("alta"),
                "media": report.count_confidence("media"),
                "baja": report.count_confidence("baja"),
                "histograma": list(report.histogram),
            },
            "redistribucion": Redistribution.INTERNAL_ONLY.value,
            "aviso": report.notice,
        },
        "features": [
            _feature(piece) for piece in report.pieces if piece.assessment.outcome == "indicio"
        ],
    }
    return dump_collection(collection)


class GeoJsonStripOccupationWriter:
    """Implementa `StripOccupationSink`: `<directory>/<ine>.geojson`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalOccupationReport) -> None:
        text = report_to_geojson_text(report)  # valida antes de tocar el disco
        write_atomic(self._directory, f"{report.municipality_code}.geojson", text)
