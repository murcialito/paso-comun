"""Escritor del fichero estático de discrepancias de un municipio (historia #32,
ADR 0030).

Una `FeatureCollection` en EPSG:25830 con una feature por discrepancia. Dos
variantes: interna (completa, nunca se publica) y publicable (redactada).
Serialización determinista: claves ordenadas, redondeo solo al escribir y sin
fecha de generación. No lleva ningún campo de titularidad ni texto libre: el
tipo va como código y las medidas como números (el texto público es #16).
"""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.discrepancy_report import (
    CriterionAppearedRow,
    CriterionChange,
    DiscrepancyRecord,
    LayerSummary,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, TrailShape
from parcel_intel.domain.provenance import Provenance

NOTICE = "Indicios automáticos a verificar; no son un dictamen."
_CRS = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}}
_DECIMALS = 2  # coordenadas y metros (0,01 m)
_CONFIDENCE_DECIMALS = 3


class UnredactedReportError(Exception):
    """El escritor publicable recibió un informe sin redactar: segunda barrera
    tras `redact_for_publication` (nunca se escribe geometría no redistribuible)."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"El informe de {municipality_code} no está redactado para publicación; "
            "no se escribe ningún fichero."
        )
        self.municipality_code = municipality_code


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _coords(points: tuple[tuple[float, float], ...]) -> list[list[float]]:
    return [[round(x, _DECIMALS), round(y, _DECIMALS)] for x, y in points]


def _geometry(shape: TrailShape) -> dict[str, object] | None:
    """GeoJSON de una forma; `None` si no tiene partes (nada que dibujar)."""
    if isinstance(shape, Geometry):
        if not shape.rings:
            return None
        if len(shape.rings) == 1:
            return {"type": "Polygon", "coordinates": [_coords(shape.rings[0])]}
        return {
            "type": "MultiPolygon",
            "coordinates": [[_coords(ring)] for ring in shape.rings],
        }
    assert isinstance(shape, MultiLineGeometry)
    if not shape.lines:
        return None
    if len(shape.lines) == 1:
        return {"type": "LineString", "coordinates": _coords(shape.lines[0])}
    return {"type": "MultiLineString", "coordinates": [_coords(line) for line in shape.lines]}


def _trail(evidence: TrailEvidence, side: str) -> dict[str, object]:
    geometry = _geometry(evidence.geometry) if evidence.geometry is not None else None
    item: dict[str, object] = {
        "id": evidence.trail_id,
        "lado": side,
        "fuente": evidence.source,
        "procedencia": _provenance(evidence.provenance),
        "fecha_dato": evidence.data_date.isoformat() if evidence.data_date else None,
        "geometria": geometry,
    }
    if evidence.geometry is None:
        item["geometria_omitida"] = "licencia"
    return item


def _measure(measurement: Measurement) -> float:
    """Metros a 2 decimales; fracciones a 3 (como la confianza)."""
    decimals = _CONFIDENCE_DECIMALS if measurement.unit == "fraccion" else _DECIMALS
    return round(measurement.value, decimals)


def _cover_trail(evidence: TrailEvidence) -> dict[str, object]:
    item = _trail(evidence, "")
    del item["lado"]
    return item


def _feature(record: DiscrepancyRecord) -> dict[str, object]:
    discrepancy = record.discrepancy
    measurements = discrepancy.evidence
    counterpart = discrepancy.counterpart_source
    zone = None if record.zone_redacted else _geometry(discrepancy.zone)
    feature: dict[str, object] = {
        "type": "Feature",
        "id": record.record_id,
        "geometry": zone,
        "properties": {
            "tipo": discrepancy.kind,
            "fuente_a": discrepancy.subject.source.kind,
            "fuente_b": counterpart.kind,
            # Procedencia y fecha común de la capa B (#94): en un AUSENTE_EN_FUENTE no
            # hay trazado B del que deducirlas, y la ficha pública cita su año.
            "procedencia_b": _provenance(counterpart.provenance),
            "fecha_dato_b": counterpart.data_date.isoformat() if counterpart.data_date else None,
            "medidas": {m.name: _measure(m) for m in measurements},
            "confianza": round(discrepancy.confidence, _CONFIDENCE_DECIMALS),
            "evidencia": [
                {"medida": m.name, "unidad": m.unit, "valor": _measure(m)} for m in measurements
            ],
            "criterio": f"{discrepancy.criterion.identifier}@{discrepancy.criterion.version}",
            "zona_omitida_por_licencia": record.zone_redacted,
            # Id público del mismo indicio con el criterio anterior (ADR 0102 §5).
            "predecesor": record.predecessor_public_id,
            # Ids públicos con los criterios antecesores (@1; ADR 0126 §5).
            "predecesores_anteriores": list(record.earlier_public_ids),
            "trazados": [
                _trail(evidence, "A" if index == 0 else "B")
                for index, evidence in enumerate(record.trails)
            ],
        },
    }
    if record.cover_trails:
        # Tramos del IGN que cubren como tercero (#845, ADR 0151); no van en `trazados`, que
        # tras el primero son todos del lado B.
        properties = feature["properties"]
        assert isinstance(properties, dict)
        properties["trazados_cobertura"] = [_cover_trail(e) for e in record.cover_trails]
    return feature


def _layer(summary: LayerSummary) -> dict[str, object]:
    data: dict[str, object] = {
        "fuente": summary.source,
        "estado": summary.status.value,
        "procedencia": _provenance(summary.provenance) if summary.provenance else None,
        "trazados": summary.trail_count,
        "ids_sin_geometria": list(summary.empty_geometry_ids),
        "motivo_ausencia": summary.missing_reason,
    }
    if summary.source == "via_pecuaria_oficial" and summary.status.value == "disponible":
        # Astillas del límite excluidas como sujeto (#792, ADR 0083): ids de pieza ya públicos
        data["ids_astilla_limite"] = sorted(summary.sliver_subject_ids)
        data["sin_anchura_via"] = summary.without_source_width
    return data


_METRES_DECIMALS = 3  # metros del bloque `cambio_criterio`


def _appeared(row: CriterionAppearedRow) -> dict[str, object]:
    return {
        "fuente_a": row.source_a,
        "fuente_b": row.source_b,
        "tipo": row.kind,
        "indicios": row.count,
        "metros": round(row.metres, _METRES_DECIMALS),
    }


def _criterion_change(change: CriterionChange | None) -> dict[str, object] | None:
    """Bloque agregado `cambio_criterio` (ADR 0102 §5): sin ids; `items` nunca se escribe."""
    if change is None:
        return None
    block: dict[str, object] = {
        "criterio_anterior": change.previous_criterion,
        "filas": [
            {
                "fuente_a": row.source_a,
                "fuente_b": row.source_b,
                "tipo_anterior": row.previous_kind,
                "anteriores": row.previous_count,
                "sin_cambios": row.unchanged,
                "cambian_tipo": row.kind_changed,
                "cambian_zona": row.zone_changed,
                "cambian_confianza": row.confidence_changed,
                "cambian_otros": row.other_changed,
                "desaparecen": row.disappeared,
                "metros_desaparecen": round(row.disappeared_m, _METRES_DECIMALS),
                "metros_perdidos": round(row.lost_m, _METRES_DECIMALS),
            }
            for row in change.rows
        ],
        "aparecen": [_appeared(row) for row in change.appeared],
        "camino_sin_asfaltar_en_franja": [_appeared(row) for row in change.unpaved_inside],
    }
    if change.road_covered or change.road_covered_previous_ids:
        # Cobertura de la red asfaltada del IGN (#845, ADR 0151): ids públicos base, sin
        # record_id ni trail_id.
        block["cubierto_por_red_ign"] = [_appeared(row) for row in change.road_covered]
        block["ids_anteriores_cubiertos_por_red_ign"] = list(change.road_covered_previous_ids)
    return block


def report_to_geojson_text(report: MunicipalDiscrepancyReport) -> str:
    collection = {
        "type": "FeatureCollection",
        "crs": _CRS,
        "properties": {
            "municipio": report.municipality_code,
            "nombre_municipio": report.municipality_name,
            "criterio": report.criterion_id,
            "publicable": report.redacted,
            "aviso": NOTICE,
            "capas": [_layer(summary) for summary in report.layers],
            "cambio_criterio": _criterion_change(report.criterion_change),
        },
        "features": [_feature(record) for record in report.records],
    }
    return (
        json.dumps(collection, ensure_ascii=False, sort_keys=True, indent=1, separators=(",", ": "))
        + "\n"
    )


class GeoJsonDiscrepancyWriter:
    """Implementa `DiscrepancyReportSink`: `<directory>/<ine>.geojson`, atómico."""

    def __init__(self, directory: Path, publishable: bool) -> None:
        self._directory = directory
        self._publishable = publishable

    def write(self, report: MunicipalDiscrepancyReport) -> None:
        if self._publishable and not report.redacted:
            raise UnredactedReportError(report.municipality_code)
        data = report_to_geojson_text(report).encode("utf-8")
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._directory / f"{report.municipality_code}.geojson"
        fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(data)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
