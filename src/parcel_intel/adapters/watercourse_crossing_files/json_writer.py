"""Escritor del fichero INTERNO `cruce_cauce@2` (historias #1009 y #1021, ADR 0169 §3 y ADR 0170).

`<directorio>/<ine>.json`: UTF-8, claves ordenadas, `indent=1`, `\\n` final; escribir dos veces con
la misma entrada y la misma fecha da los mismos bytes. La lista de claves es cerrada: nada de
geometría, ids `ti-…`, ids de franja, referencias catastrales ni más nombre que el del cauce. Los
valores se redondean solo aquí (fracción a 4 decimales, metros a 2). Todo o nada: se serializan y
validan todos en memoria, se escriben a ficheros temporales y solo entonces se renombran. Se
niega a escribir bajo `site/`.
"""

import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.evidence_packages.json_sink import is_under_site
from parcel_intel.domain.indicio_package import TRAMO_ID_RE
from parcel_intel.domain.watercourse_crossing import (
    MIN_INSIDE_FRACTION,
    MIN_INSIDE_M,
    THRESHOLDS_NOTE,
    THRESHOLDS_VALIDATED,
    TRANSVERSAL_BAND_M,
    TRANSVERSAL_MAX_LENGTH_M,
    TRANSVERSAL_MIN_BAND_FRACTION,
    TRANSVERSAL_MIN_LENGTH_M,
    WATERCOURSE_CROSSING_FORMAT,
    WATERCOURSE_CROSSING_METHOD,
    StretchWatercourseCrossing,
    WatercourseCrossingAssessment,
)
from parcel_intel.ports.errors import WatercourseCrossingWriteError

MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_NAME_LENGTH = 120
LAYER_STATE = "publicada"

INVALID = "fichero interno de cruces de cauce: datos no válidos; no se ha escrito nada"
UNDER_SITE = "fichero interno de cruces de cauce: no se escribe bajo site/; no se ha escrito nada"
DISK = "fichero interno de cruces de cauce: no se ha podido escribir"


def _invalid() -> WatercourseCrossingWriteError:
    return WatercourseCrossingWriteError(INVALID)


def _number(value: float, decimals: int) -> float:
    if not math.isfinite(value) or value < 0.0:
        raise _invalid()
    return round(value, decimals) + 0.0


def _stretch(stretch: StretchWatercourseCrossing) -> dict[str, object]:
    if TRAMO_ID_RE.fullmatch(stretch.tramo_id) is None:
        raise _invalid()
    record: dict[str, object] = {
        "tramo_id": stretch.tramo_id,
        "estado": stretch.status,
        "motivo": stretch.reason,
        "longitud_m": _number(stretch.length_m, 2),
        "metros_dentro": None if stretch.inside_m is None else _number(stretch.inside_m, 2),
        "fraccion": None if stretch.fraction is None else _number(stretch.fraction, 4),
        "tipo": stretch.kind,
        "metros_banda": None if stretch.band_m is None else _number(stretch.band_m, 2),
    }
    if stretch.status == "cruce_cauce":
        name = stretch.watercourse
        if name is not None and (not name.strip() or len(name) > MAX_NAME_LENGTH):
            raise _invalid()
        record["cauce"] = name
    return record


def crossing_to_json_text(assessment: WatercourseCrossingAssessment, computed_on: date) -> str:
    if (
        MUNICIPALITY_RE.fullmatch(assessment.municipality_code) is None
        or SHA256_RE.fullmatch(assessment.indicios_fingerprint) is None
    ):
        raise _invalid()
    layer = assessment.layer
    layer_block: dict[str, object] | None = None
    if layer is not None:
        if SHA256_RE.fullmatch(layer.sha256) is None:
            raise _invalid()
        layer_block = {
            "estado": LAYER_STATE,
            "sha256": layer.sha256,
            "fuente": layer.source,
            "fecha_descarga": layer.downloaded_on.isoformat(),
            "licencia": layer.licence,
        }
    stretches = [_stretch(stretch) for stretch in assessment.stretches]
    if len({record["tramo_id"] for record in stretches}) != len(stretches):
        raise _invalid()
    document = {
        "formato": WATERCOURSE_CROSSING_FORMAT,
        "metodo": WATERCOURSE_CROSSING_METHOD,
        "municipio": assessment.municipality_code,
        "calculado_en": computed_on.isoformat(),
        "umbrales": {
            "fraccion_minima": MIN_INSIDE_FRACTION,
            "metros_minimos": MIN_INSIDE_M,
            "banda_m": TRANSVERSAL_BAND_M,
            "fraccion_banda_minima": TRANSVERSAL_MIN_BAND_FRACTION,
            "longitud_minima_m": TRANSVERSAL_MIN_LENGTH_M,
            "longitud_maxima_m": TRANSVERSAL_MAX_LENGTH_M,
            "validados": THRESHOLDS_VALIDATED,
            "nota": THRESHOLDS_NOTE,
        },
        "capa": layer_block,
        "huella_indicios": assessment.indicios_fingerprint,
        "recuento": assessment.counts(),
        "tramos": stretches,
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonWatercourseCrossingWriter:
    """Implementa `WatercourseCrossingStore`: `<directory>/<ine>.json`, todo o nada."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, assessments: Sequence[WatercourseCrossingAssessment], computed_on: date) -> int:
        if is_under_site(self._directory):
            raise WatercourseCrossingWriteError(UNDER_SITE)
        rendered = [
            (item.municipality_code, crossing_to_json_text(item, computed_on).encode("utf-8"))
            for item in assessments
        ]
        if len({code for code, _ in rendered}) != len(rendered):
            raise _invalid()
        if not rendered:
            return 0
        staged: list[tuple[str, Path]] = []
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            for code, data in rendered:
                fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
                staged.append((tmp_name, self._directory / f"{code}.json"))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(data)
            for tmp_name, path in staged:
                os.replace(tmp_name, path)
        except OSError:
            raise WatercourseCrossingWriteError(DISK) from None
        finally:
            for tmp_name, _ in staged:
                Path(tmp_name).unlink(missing_ok=True)
        return len(rendered)
