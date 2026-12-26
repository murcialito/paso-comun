"""Lector del fichero INTERNO `viales_osm_interno@1` (historia #1029, ADR 0171).

Lo usa el armado del backoffice (H3). Valida con lista blanca de claves: un fichero con una clave
de más (una geometría, un id de OSM) o con un valor fuera de rango no vale. Los mensajes de error
son fijos, sin rutas ni valores.
"""

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any, get_args

from parcel_intel.domain.indicio_package import TRAMO_ID_RE
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoadClass
from parcel_intel.domain.osm_road_overlap import (
    NO_DATA_REASONS,
    OSM_ROAD_OVERLAP_FORMAT,
    OSM_ROAD_OVERLAP_METHOD,
    RoadOverlapNoDataReason,
    RoadOverlapStatus,
    StoredRoadOverlaps,
    StoredStretchOverlap,
)
from parcel_intel.ports.errors import OsmRoadOverlapFileError

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_TOP_KEYS = frozenset(
    {
        "formato", "metodo", "municipio", "calculado_en", "umbrales", "osm", "huella_indicios",
        "recuento", "tramos",
    }
)  # fmt: skip
_STRETCH_KEYS = frozenset(
    {"tramo_id", "huella", "estado", "motivo", "longitud_m", "metros_cerca", "fraccion", "clase"}
)
INVALID = "fichero interno de viales de OSM: no vale"


def _invalid() -> OsmRoadOverlapFileError:
    return OsmRoadOverlapFileError(INVALID)


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _invalid()
    if value < 0:
        raise _invalid()
    return float(value)


def _stretch(raw: Any) -> StoredStretchOverlap:
    if not isinstance(raw, dict) or set(raw) != _STRETCH_KEYS:
        raise _invalid()
    tramo_id, fingerprint = raw["tramo_id"], raw["huella"]
    status, reason, road_class = raw["estado"], raw["motivo"], raw["clase"]
    if not isinstance(tramo_id, str) or TRAMO_ID_RE.fullmatch(tramo_id) is None:
        raise _invalid()
    if not isinstance(fingerprint, str) or _SHA256_RE.fullmatch(fingerprint) is None:
        raise _invalid()
    if status not in get_args(RoadOverlapStatus):
        raise _invalid()
    if (status == "sin_datos") != (reason in NO_DATA_REASONS):
        raise _invalid()
    if (status == "vial") != (road_class in OSM_ROAD_CLASSES):
        raise _invalid()
    if status != "sin_datos" and reason is not None:
        raise _invalid()
    if status != "vial" and road_class is not None:
        raise _invalid()
    near = raw["metros_cerca"]
    fraction = raw["fraccion"]
    if (status == "sin_datos") != (near is None) or (near is None) != (fraction is None):
        raise _invalid()
    length = _number(raw["longitud_m"])
    near_m = None if near is None else _number(near)
    fraction_v = None if fraction is None else _number(fraction)
    if near_m is not None and near_m > length + 0.01:
        raise _invalid()
    if fraction_v is not None and fraction_v > 1.0:
        raise _invalid()
    typed_reason: RoadOverlapNoDataReason | None = reason
    typed_class: OsmRoadClass | None = road_class
    return StoredStretchOverlap(
        tramo_id, fingerprint, status, typed_reason, length, near_m, fraction_v, typed_class
    )


class JsonOsmRoadOverlapReader:
    """Implementa `OsmRoadOverlapSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> StoredRoadOverlaps | None:
        if re.fullmatch(r"[0-9]{5}", municipality_code) is None:
            raise _invalid()
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return self._parse(raw, municipality_code)
        except (OSError, ValueError, TypeError, KeyError):
            raise _invalid() from None

    def _parse(self, raw: Any, code: str) -> StoredRoadOverlaps:
        if not isinstance(raw, dict) or set(raw) != _TOP_KEYS:
            raise _invalid()
        if (
            raw["formato"] != OSM_ROAD_OVERLAP_FORMAT
            or raw["metodo"] != OSM_ROAD_OVERLAP_METHOD
            or raw["municipio"] != code
        ):
            raise _invalid()
        fingerprint = raw["huella_indicios"]
        if not isinstance(fingerprint, str) or _SHA256_RE.fullmatch(fingerprint) is None:
            raise _invalid()
        osm = raw["osm"]
        base: str | None = None
        if osm is not None:
            if not isinstance(osm, dict) or not isinstance(osm.get("base_osm"), str):
                raise _invalid()
            base = osm["base_osm"]
        tramos = raw["tramos"]
        if not isinstance(tramos, list):
            raise _invalid()
        stretches = tuple(_stretch(item) for item in tramos)
        if len({s.tramo_id for s in stretches}) != len(stretches):
            raise _invalid()
        return StoredRoadOverlaps(
            municipality_code=code,
            computed_on=date.fromisoformat(raw["calculado_en"]),
            collection_fingerprint=fingerprint,
            base_osm=base,
            stretches=stretches,
        )
