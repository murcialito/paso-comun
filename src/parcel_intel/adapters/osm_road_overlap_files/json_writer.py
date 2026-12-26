"""Escritor del fichero INTERNO `viales_osm_interno@1` (historia #1029, ADR 0171).

`<directorio>/<ine>.json`: UTF-8, claves ordenadas, `indent=1`, `\\n` final; escribir dos veces con
la misma entrada y la misma fecha da los mismos bytes. La lista de claves es cerrada: nada de
geometría, ids de OSM, ids `ti-…`, datos de parcela ni nombres. Los valores se redondean solo
aquí (fracción a 4 decimales, metros a 2). Todo o nada: se serializan y validan todos en memoria,
se escriben a ficheros temporales y solo entonces se renombran. Se niega a escribir bajo `site/`
o `curated/` (ODbL, uso interno).
"""

import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.evidence_packages.json_sink import SITE_DIRECTORY
from parcel_intel.domain.indicio_package import TRAMO_ID_RE
from parcel_intel.domain.osm_road_overlap import (
    MIN_NEAR_FRACTION,
    MIN_NEAR_M,
    OSM_ROAD_OVERLAP_FORMAT,
    OSM_ROAD_OVERLAP_METHOD,
    ROAD_DISTANCE_M,
    THRESHOLDS_NOTE,
    THRESHOLDS_VALIDATED,
    RoadOverlapAssessment,
    StretchRoadOverlap,
)
from parcel_intel.domain.physical_barrier import OSM_ATTRIBUTION, OSM_LICENSE
from parcel_intel.ports.errors import OsmRoadOverlapWriteError

MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CURATED_DIRECTORY = Path("curated")

INVALID = "fichero interno de viales de OSM: datos no válidos; no se ha escrito nada"
FORBIDDEN = (
    "fichero interno de viales de OSM: no se escribe bajo site/ ni curated/ (ODbL, uso "
    "interno); no se ha escrito nada"
)
DISK = "fichero interno de viales de OSM: no se ha podido escribir"


def _invalid() -> OsmRoadOverlapWriteError:
    return OsmRoadOverlapWriteError(INVALID)


def is_forbidden_directory(path: Path) -> bool:
    """¿Es `path` (resuelta) `site/` o `curated/` o algo dentro?"""
    resolved = path.resolve()
    for forbidden in (SITE_DIRECTORY.resolve(), CURATED_DIRECTORY.resolve()):
        if resolved == forbidden or forbidden in resolved.parents:
            return True
    return False


def _number(value: float, decimals: int) -> float:
    if not math.isfinite(value) or value < 0.0:
        raise _invalid()
    return round(value, decimals) + 0.0


def _stretch(stretch: StretchRoadOverlap) -> dict[str, object]:
    if TRAMO_ID_RE.fullmatch(stretch.tramo_id) is None or (
        SHA256_RE.fullmatch(stretch.fingerprint) is None
    ):
        raise _invalid()
    return {
        "tramo_id": stretch.tramo_id,
        "huella": stretch.fingerprint,
        "estado": stretch.status,
        "motivo": stretch.reason,
        "longitud_m": _number(stretch.length_m, 2),
        "metros_cerca": None if stretch.near_m is None else _number(stretch.near_m, 2),
        "fraccion": None if stretch.fraction is None else _number(stretch.fraction, 4),
        "clase": stretch.dominant_class,
    }


def overlap_to_json_text(assessment: RoadOverlapAssessment, computed_on: date) -> str:
    if (
        MUNICIPALITY_RE.fullmatch(assessment.municipality_code) is None
        or SHA256_RE.fullmatch(assessment.collection_fingerprint) is None
    ):
        raise _invalid()
    osm_block: dict[str, object] | None = None
    if assessment.osm is not None:
        downloads = []
        for ref in assessment.osm.downloads:
            if SHA256_RE.fullmatch(ref.sha256) is None:
                raise _invalid()
            downloads.append(
                {
                    "clase": ref.road_class,
                    "sha256": ref.sha256,
                    "url": ref.url,
                    "fecha_descarga": ref.downloaded_on.isoformat(),
                }
            )
        osm_block = {
            "base_osm": assessment.osm.base_osm,
            "licencia": OSM_LICENSE,
            "atribucion": OSM_ATTRIBUTION,
            "solo_uso_interno": True,
            "descargas": downloads,
        }
    stretches = [_stretch(stretch) for stretch in assessment.stretches]
    if len({record["tramo_id"] for record in stretches}) != len(stretches):
        raise _invalid()
    counts = assessment.counts()
    document = {
        "formato": OSM_ROAD_OVERLAP_FORMAT,
        "metodo": OSM_ROAD_OVERLAP_METHOD,
        "municipio": assessment.municipality_code,
        "calculado_en": computed_on.isoformat(),
        "umbrales": {
            "distancia_m": ROAD_DISTANCE_M,
            "fraccion_minima": MIN_NEAR_FRACTION,
            "metros_minimos": MIN_NEAR_M,
            "validados": THRESHOLDS_VALIDATED,
            "nota": THRESHOLDS_NOTE,
        },
        "osm": osm_block,
        "huella_indicios": assessment.collection_fingerprint,
        "recuento": {
            "vial": counts.vial,
            "vial_alta": counts.vial_high,
            "no": counts.no,
            "sin_datos": counts.no_data,
            "por_clase": counts.by_class,
            "por_motivo": counts.by_reason,
        },
        "tramos": stretches,
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonOsmRoadOverlapWriter:
    """Implementa `OsmRoadOverlapStore`: `<directory>/<ine>.json`, todo o nada."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, assessments: Sequence[RoadOverlapAssessment], computed_on: date) -> int:
        if is_forbidden_directory(self._directory):
            raise OsmRoadOverlapWriteError(FORBIDDEN)
        rendered = [
            (item.municipality_code, overlap_to_json_text(item, computed_on).encode("utf-8"))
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
            raise OsmRoadOverlapWriteError(DISK) from None
        finally:
            for tmp_name, _ in staged:
                Path(tmp_name).unlink(missing_ok=True)
        return len(rendered)
