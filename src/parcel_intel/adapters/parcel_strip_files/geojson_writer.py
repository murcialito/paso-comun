"""Escritor del fichero interno «parcela en la franja» (historia #443, ADR 0087).

Una `FeatureCollection` en EPSG:25830 con una feature por pieza, con cualquier resultado
(Polygon o MultiPolygon: la pieza de la IDEM, nunca una geometría de Catastro) y, en la
colección, método, fuente de la franja, umbrales, procedencias, resumen e histogramas. Formato
común de los ADR 0030/0036: serialización determinista, sin fecha de generación, escritura
atómica. Fichero **interno**: deriva de Catastro (licencia INSPIRE) y nunca se publica. Lista
blanca cerrada: sin referencias, números ni polígonos de parcela, sin titularidad.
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
from parcel_intel.domain.parcel_strip import (
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    PARCEL_STRIP_SIGNAL,
    PARCEL_STRIP_TEXT,
    PARCEL_STRIP_THRESHOLD,
    PARCEL_STRIP_TOLERANCE_M,
    MunicipalParcelStripReport,
    PieceParcelStripResult,
)
from parcel_intel.domain.provenance import Redistribution

_FRACTION_DECIMALS = 4
_AREA_DECIMALS = 2


class ParcelStripFileError(ValueError):
    """El informe no se puede escribir."""


def _closed(ring: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    return ring if ring[0] == ring[-1] else (*ring, ring[0])


def _geometry(geometry: Geometry) -> dict[str, object]:
    if not geometry.rings:
        raise ParcelStripFileError("pieza sin geometría")
    rings = [round_coords(_closed(ring)) for ring in geometry.rings]
    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": [rings[0]]}
    return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


def _fraction(value: float | None) -> float | None:
    return None if value is None else round(value, _FRACTION_DECIMALS)


def _area(value: float | None) -> float | None:
    return None if value is None else round(value, _AREA_DECIMALS)


def _feature(piece: PieceParcelStripResult) -> dict[str, object]:
    a = piece.assessment
    properties: dict[str, object] = {
        "senal": PARCEL_STRIP_SIGNAL,
        "codigo_via": piece.trail_code,
        "nombre": piece.name,
        "resultado": a.outcome,
        "area_m2": _area(a.piece_area_m2),
        "fraccion_camino": _fraction(a.road_fraction),
        "fraccion_no_camino": _fraction(a.non_road_fraction),
        "fraccion_parcela_otra": _fraction(a.other_fraction),
        "fraccion_sin_parcela": _fraction(a.unparcelled_fraction),
        "fraccion_nucleo_no_camino": _fraction(a.core_fraction),
        "mayor_mancha_nucleo_m2": _area(a.largest_core_patch_m2),
        "parcelas_no_camino": a.non_road_parcel_count,
        "confianza": a.confidence,
        "motivo": a.reason if a.outcome in ("no_evaluable", "sin_datos") else None,
        "texto": PARCEL_STRIP_TEXT if a.outcome == "indicio" else None,
    }
    return {
        "type": "Feature",
        "id": piece.piece_id,
        "geometry": _geometry(piece.geometry),
        "properties": properties,
    }


def report_to_geojson_text(report: MunicipalParcelStripReport) -> str:
    if report.outcome != "evaluado":
        raise ParcelStripFileError(
            f"solo se escribe un informe evaluado (este es {report.outcome})"
        )
    for provenance in report.cadastral_provenance:
        if provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise ParcelStripFileError("la procedencia de Catastro debe ser de uso interno")
    collection: dict[str, object] = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "municipio": report.municipality_code,
            "metodo": report.method,
            "franja": report.strip_source,
            "umbrales": {
                "indicio": PARCEL_STRIP_THRESHOLD,
                "confianza_media": MEDIUM_CONFIDENCE_FRACTION,
                "confianza_alta": HIGH_CONFIDENCE_FRACTION,
                "tolerancia_m": PARCEL_STRIP_TOLERANCE_M,
                "area_minima_m2": MIN_PIECE_AREA_M2,
            },
            "procedencia_vias": [provenance_properties(p) for p in report.trail_provenance],
            "procedencia_catastro": [provenance_properties(p) for p in report.cadastral_provenance],
            "resumen": {
                "piezas": len(report.pieces),
                "indicio": report.count("indicio"),
                "sin_indicio": report.count("sin_indicio"),
                "no_evaluable": report.count("no_evaluable"),
                "sin_datos": report.count("sin_datos"),
                "alta": report.count_confidence("alta"),
                "media": report.count_confidence("media"),
                "baja": report.count_confidence("baja"),
                "histograma_nucleo": list(report.core_histogram),
                "histograma_no_camino": list(report.non_road_histogram),
            },
            "redistribucion": Redistribution.INTERNAL_ONLY.value,
            "aviso": report.notice,
        },
        "features": [_feature(piece) for piece in report.pieces],
    }
    return dump_collection(collection)


class GeoJsonParcelStripWriter:
    """Implementa `ParcelStripSink`: `<directory>/<ine>.geojson`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalParcelStripReport) -> None:
        text = report_to_geojson_text(report)  # valida antes de tocar el disco
        write_atomic(self._directory, f"{report.municipality_code}.geojson", text)
