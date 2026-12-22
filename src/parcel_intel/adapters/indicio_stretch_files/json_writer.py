"""Escritor del informe INTERNO de tramos de indicio de un municipio (historia #458, ADR 0091).

`<directorio>/<ine>.json`, UTF-8, claves ordenadas, sin fecha de generación y con `\\n` final:
escribir dos veces da los mismos bytes. Escritura atómica (temporal en el mismo directorio +
`os.replace`). Uso interno: cuelga del informe interno de discrepancias y lleva `record_id`;
**nunca se publica**. Antes de escribir comprueba la lista blanca de claves y que ningún
texto tenga forma de referencia catastral; si falla, no escribe nada.

Ejes secundarios (#904, ADR 0160 §5): cada entrada de `ejes` lleva `ejes_secundarios`, cada
tramo su `eje` (0 = principal) y los intervalos de km son ternas `[eje, inicio, fin]`.
"""

import json
import os
import tempfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from parcel_intel.domain.indicio_stretches import (
    STRETCH_DISCARD_BELOW_M,
    STRETCH_MAX_JUMP_M,
    STRETCH_MAX_OFFSET_FACTOR,
    STRETCH_MAX_OFFSET_MIN_M,
    STRETCH_MERGE_GAP_M,
    STRETCH_MIN_LENGTH_M,
    STRETCH_STEP_M,
    IndicioStretch,
    IndicioStretches,
    MunicipalIndicioStretchReport,
    PieceMapping,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_axis import (
    AXIS_DENSIFY_STEP_M,
    AXIS_METHOD,
    AXIS_PART_MAX_GAP_M,
    AXIS_SIMPLIFY_M,
    AXIS_SPUR_FACTOR,
    AXIS_SPUR_MIN_M,
    AxisFailure,
    SecondaryAxis,
    StripAxis,
)

USE = Redistribution.INTERNAL_ONLY.value
WARNING = (
    "Uso interno. Indicios a verificar, no dictámenes. Deriva del informe interno de "
    "discrepancias; no se publica."
)
THRESHOLDS_NOTE = "valores iniciales no validados"
_DECIMALS = 2

ALLOWED_KEYS = frozenset(
    {
        # raíz
        "municipio",
        "metodo",
        "metodo_eje",
        "uso",
        "aviso",
        "umbrales",
        "informe_discrepancias",
        "procedencia_vias",
        "ejes",
        "resumen",
        "indicios",
        # umbrales
        "paso_densificado_m",
        "factor_espolon",
        "espolon_minimo_m",
        "simplificacion_m",
        "hueco_max_partes_m",
        "paso_trozo_m",
        "factor_distancia_eje",
        "distancia_eje_minima_m",
        "salto_max_m",
        "hueco_fusion_m",
        "longitud_minima_m",
        "longitud_descarte_m",
        "nota",
        # informe y procedencia
        "criterio",
        "indicios_evaluados",
        "fuente",
        "url",
        "fecha_descarga",
        "licencia",
        # ejes
        "via",
        "eje",
        "longitud_eje_m",
        "longitud_idem_m",
        "partes",
        "partes_descartadas",
        "huecos_m",
        "detalle",
        "ejes_secundarios",
        "n",
        "sale_de",
        "km_empalme_m",
        # resumen
        "con_eje",
        "sin_eje",
        "tramos",
        "muy_cortos",
        "trozos",
        "trozos_sin_tramo",
        "tramos_descartados",
        "vias_con_ejes_secundarios",
        "tramos_en_ejes_secundarios",
        # indicios, tramos y trozos
        "indicio",
        "tipo",
        "fuente_contraparte",
        "motivo",
        "id",
        "km_inicio",
        "km_fin",
        "longitud_m",
        "muy_corto",
        "parte_en_municipio",
        "municipios_via",
        "geometria",
        "trozo",
        "tramo",
        "otros_tramos",
        "intervalos_km",
        "tramos_descartados_km",
    }
)
"""Claves fijas. Las de `sin_eje` y `trozos_sin_tramo` son motivos cerrados y se comprueban
aparte."""

_REASON_MAPS = ("sin_eje", "trozos_sin_tramo")


class IndicioStretchFileError(Exception):
    """El documento no pasa la última barrera; no se escribe. Nunca repite el valor."""


def _metres(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
    }


def _secondary(axis: SecondaryAxis) -> dict[str, object]:
    return {
        "n": axis.number,
        "tipo": axis.kind,
        "sale_de": axis.parent,
        "km_empalme_m": None if axis.junction_km_m is None else _metres(axis.junction_km_m),
        "longitud_eje_m": _metres(axis.length_m),
    }


def _axis(axis: StripAxis | AxisFailure) -> dict[str, object]:
    if isinstance(axis, AxisFailure):
        return {
            "via": axis.route_id,
            "eje": "no",
            "longitud_eje_m": None,
            "longitud_idem_m": None,
            "partes": None,
            "partes_descartadas": None,
            "huecos_m": [],
            "detalle": axis.detail,
            "ejes_secundarios": [],
        }
    return {
        "via": axis.route_id,
        "eje": "si",
        "longitud_eje_m": _metres(axis.length_m),
        "longitud_idem_m": _metres(axis.idem_length_m),
        "partes": axis.parts_used,
        "partes_descartadas": axis.parts_discarded,
        "huecos_m": [_metres(g) for g in axis.gaps_m],
        "detalle": None,
        "ejes_secundarios": [_secondary(s) for s in axis.secondary],
    }


def _stretch(stretch: IndicioStretch) -> dict[str, object]:
    return {
        "id": stretch.stretch_id,
        "km_inicio": stretch.km_start,
        "km_fin": stretch.km_end,
        "longitud_m": stretch.length_m,
        "muy_corto": stretch.too_short,
        "parte_en_municipio": round(stretch.share_in_municipality, 3) + 0.0,
        "municipio": stretch.municipality_code,
        "municipios_via": list(stretch.route_municipalities),
        "geometria": [[_metres(x), _metres(y)] for x, y in stretch.line],
        "eje": stretch.axis,
    }


def _piece(piece: PieceMapping) -> dict[str, object]:
    return {
        "trozo": piece.piece_index,
        "longitud_m": piece.length_m,
        "tramo": piece.stretch_id,
        "otros_tramos": list(piece.other_stretch_ids),
        "motivo": piece.reason,
        "intervalos_km": [[i.axis, i.start, i.end] for i in piece.km_intervals],
    }


def _indicio(indicio: IndicioStretches) -> dict[str, object]:
    return {
        "indicio": indicio.record_id,
        "tipo": indicio.kind,
        "fuente_contraparte": indicio.counterpart_source,
        "via": indicio.route_id,
        "motivo": indicio.no_axis_reason,
        "detalle": indicio.no_axis_detail,
        "tramos": [_stretch(s) for s in indicio.stretches],
        "trozos": [_piece(p) for p in indicio.pieces],
        "tramos_descartados_km": [[i.axis, i.start, i.end] for i in indicio.discarded_km],
    }


def summary(report: MunicipalIndicioStretchReport) -> dict[str, object]:
    without = Counter(i.no_axis_reason for i in report.indicios if i.no_axis_reason is not None)
    unmapped = Counter(p.reason for i in report.indicios for p in i.pieces if p.reason is not None)
    stretches = [s for i in report.indicios for s in i.stretches]
    return {
        "indicios": len(report.indicios),
        "con_eje": sum(1 for i in report.indicios if i.no_axis_reason is None),
        "sin_eje": dict(sorted(without.items())),
        "tramos": len(stretches),
        "muy_cortos": sum(1 for s in stretches if s.too_short),
        "trozos": sum(len(i.pieces) for i in report.indicios),
        "trozos_sin_tramo": dict(sorted(unmapped.items())),
        "tramos_descartados": sum(len(i.discarded_km) for i in report.indicios),
        "vias_con_ejes_secundarios": sum(
            1 for a in report.axes if isinstance(a, StripAxis) and a.secondary
        ),
        "ejes_secundarios": sum(len(a.secondary) for a in report.axes if isinstance(a, StripAxis)),
        "tramos_en_ejes_secundarios": sum(1 for s in stretches if s.axis != 0),
    }


def report_to_document(report: MunicipalIndicioStretchReport) -> dict[str, object]:
    return {
        "municipio": report.municipality_code,
        "metodo": report.method,
        "metodo_eje": AXIS_METHOD,
        "uso": USE,
        "aviso": WARNING,
        "umbrales": {
            "paso_densificado_m": AXIS_DENSIFY_STEP_M,
            "factor_espolon": AXIS_SPUR_FACTOR,
            "espolon_minimo_m": AXIS_SPUR_MIN_M,
            "simplificacion_m": AXIS_SIMPLIFY_M,
            "hueco_max_partes_m": AXIS_PART_MAX_GAP_M,
            "paso_trozo_m": STRETCH_STEP_M,
            "factor_distancia_eje": STRETCH_MAX_OFFSET_FACTOR,
            "distancia_eje_minima_m": STRETCH_MAX_OFFSET_MIN_M,
            "salto_max_m": STRETCH_MAX_JUMP_M,
            "hueco_fusion_m": STRETCH_MERGE_GAP_M,
            "longitud_minima_m": STRETCH_MIN_LENGTH_M,
            "longitud_descarte_m": STRETCH_DISCARD_BELOW_M,
            "nota": THRESHOLDS_NOTE,
        },
        "informe_discrepancias": {
            "criterio": report.discrepancy_criterion_id,
            "indicios_evaluados": len(report.indicios),
        },
        "procedencia_vias": [_provenance(p) for p in report.livestock_provenance],
        "ejes": [_axis(a) for a in report.axes],
        "resumen": summary(report),
        "indicios": [_indicio(i) for i in report.indicios],
    }


def _walk(value: object, parent: str | None) -> Iterator[tuple[str | None, object]]:
    """(clave, valor) de todo el documento; las claves de los mapas de motivos se omiten."""
    if isinstance(value, dict):
        for key, child in value.items():
            if parent not in _REASON_MAPS:
                yield key, child
            yield from _walk(child, key)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child, parent)


def check_document(document: dict[str, object]) -> None:
    """Última barrera: lista blanca de claves y ningún texto con forma de referencia
    catastral. Los mensajes nombran la clave, nunca el valor."""
    for key, value in _walk(document, None):
        if key is not None and key not in ALLOWED_KEYS:
            raise IndicioStretchFileError("clave fuera de la lista blanca")
        if isinstance(value, str) and CADASTRAL_REFERENCE_RE.search(value):
            raise IndicioStretchFileError(f"valor con forma de referencia catastral en {key}")


def report_to_json_text(report: MunicipalIndicioStretchReport) -> str:
    document = report_to_document(report)
    check_document(document)
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonIndicioStretchWriter:
    """Implementa `IndicioStretchSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalIndicioStretchReport) -> None:
        data = report_to_json_text(report).encode("utf-8")
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._directory / f"{report.municipality_code}.json"
        fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(data)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
