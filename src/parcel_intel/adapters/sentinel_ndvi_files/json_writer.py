"""Escritor del informe INTERNO de la señal de NDVI de Sentinel-2 (historia #954, ADR 0165).

`<directorio>/<ine>.json`, UTF-8, orden de claves fijo, sin fecha de generación y con `\n` final:
escribir dos veces da los mismos bytes. Escritura atómica. Lista blanca: por tramo solo las
claves de `STRETCH_KEYS` y por escena las de `SCENE_KEYS`; nunca geometría, referencias
catastrales ni nombres. Se escribe sin redondear en el dominio y se redondea aquí a 4 decimales.
"""

import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sentinel_ndvi_signal import (
    CORRIDOR_M,
    EXCLUSION_M,
    MAX_MEDIAN_ABS_DIFF,
    MIN_CORRELATION,
    MIN_MEAN_WIDTH_M,
    MIN_NEIGHBOUR_AMPLITUDE,
    MIN_PURE_PIXELS,
    MIN_SCENES,
    MIN_VALID_FRACTION,
    NEIGHBOUR_BAND_M,
    TOUCH_M,
    MunicipalNdviReport,
    SceneReading,
    StretchNdviReading,
)

FORMAT = "sentinel_ndvi@1"
REDISTRIBUTION = "solo_uso_interno"
DECIMALS = 4
WIDTH_DECIMALS = 2

TOP_KEYS = (
    "formato",
    "metodo",
    "municipio",
    "campana",
    "umbrales",
    "redistribucion",
    "procedencia",
    "escenas_buscadas",
    "escenas_fallidas",
    "tramos",
)
STRETCH_KEYS = (
    "tramo",
    "indicios",
    "via",
    "estado",
    "motivo",
    "anchura_media_m",
    "pixeles_franja",
    "pixeles_colindantes",
    "parcelas_colindantes",
    "amplitud",
    "mediana_abs_diferencia",
    "correlacion",
    "serie",
)
SCENE_KEYS = (
    "scene_id",
    "fecha",
    "mediana_franja",
    "mediana_colindantes",
    "validos_franja",
    "validos_colindantes",
    "diferencia",
)
PROVENANCE_KEYS = ("fuente", "url", "fecha_descarga", "licencia", "redistribucion")


def _round(value: float | None, decimals: int = DECIMALS) -> float | None:
    return None if value is None else round(value, decimals) + 0.0


def _provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _scene(reading: SceneReading) -> dict[str, object]:
    return {
        "scene_id": reading.scene_id,
        "fecha": reading.scene_date.isoformat(),
        "mediana_franja": _round(reading.strip_median),
        "mediana_colindantes": _round(reading.neighbour_median),
        "validos_franja": reading.strip_valid,
        "validos_colindantes": reading.neighbour_valid,
        "diferencia": _round(reading.difference),
    }


def _stretch(reading: StretchNdviReading) -> dict[str, object]:
    return {
        "tramo": reading.stretch_id,
        "indicios": list(reading.indicio_ids),
        "via": reading.route_id,
        "estado": reading.status,
        "motivo": reading.reason,
        "anchura_media_m": _round(reading.mean_width_m, WIDTH_DECIMALS),
        "pixeles_franja": reading.strip_pixels,
        "pixeles_colindantes": reading.neighbour_pixels,
        "parcelas_colindantes": reading.neighbour_parcels,
        "amplitud": _round(reading.amplitude),
        "mediana_abs_diferencia": _round(reading.median_abs_difference),
        "correlacion": _round(reading.correlation),
        "serie": [_scene(r) for r in reading.series],
    }


def thresholds() -> dict[str, object]:
    return {
        "anchura_media_min_m": MIN_MEAN_WIDTH_M,
        "pixeles_puros_min": MIN_PURE_PIXELS,
        "fraccion_valida_min": MIN_VALID_FRACTION,
        "escenas_min": MIN_SCENES,
        "amplitud_colindantes_min": MIN_NEIGHBOUR_AMPLITUDE,
        "mediana_abs_diferencia_max": MAX_MEDIAN_ABS_DIFF,
        "correlacion_min": MIN_CORRELATION,
        "pasillo_m": CORRIDOR_M,
        "toca_m": TOUCH_M,
        "exclusion_m": EXCLUSION_M,
        "banda_colindantes_m": NEIGHBOUR_BAND_M,
        "umbral_validado": False,
    }


def report_to_json_text(report: MunicipalNdviReport) -> str:
    document = {
        "formato": FORMAT,
        "metodo": report.method,
        "municipio": report.municipality_code,
        "campana": report.campaign.year,
        "umbrales": thresholds(),
        "redistribucion": REDISTRIBUTION,
        "procedencia": [_provenance(p) for p in report.provenance],
        "escenas_buscadas": report.scenes_searched,
        "escenas_fallidas": report.scenes_failed,
        "tramos": [_stretch(r) for r in report.readings],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class JsonSentinelNdviSignalWriter:
    """Implementa `SentinelNdviSignalSink`: `<directory>/<ine>.json`, atómico."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, report: MunicipalNdviReport) -> None:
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
