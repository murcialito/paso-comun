"""Lector del informe interno de la señal de NDVI de Sentinel-2 (historia #954, ADR 0165).

Reconstruye el `MunicipalNdviReport` que escribió `JsonSentinelNdviSignalWriter` (lo usará la
medición de #955). Sin fichero: `None`. JSON ilegible o forma inválida: `SentinelNdviFileError`.
Lista blanca también en lectura: una clave que no es de la lista falla. Los valores vuelven
redondeados a 4 decimales, como se escribieron.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, cast, get_args

from parcel_intel.adapters.sentinel_ndvi_files.json_writer import (
    FORMAT,
    PROVENANCE_KEYS,
    REDISTRIBUTION,
    SCENE_KEYS,
    STRETCH_KEYS,
    TOP_KEYS,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sentinel_ndvi_signal import (
    SENTINEL_NDVI_METHOD,
    Campaign,
    MunicipalNdviReport,
    NoDataReason,
    SceneReading,
    SignalStatus,
    StretchNdviReading,
)
from parcel_intel.ports.sentinel_ndvi import SentinelNdviFileError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


class _InvalidError(Exception):
    pass


def _expect(condition: bool, detail: str) -> None:
    if not condition:
        raise _InvalidError(detail)


def _number(value: object, name: str) -> float:
    _expect(isinstance(value, int | float) and not isinstance(value, bool), f"{name} no es número")
    return float(cast(float, value))


def _optional(value: object, name: str) -> float | None:
    return None if value is None else _number(value, name)


def _count(value: object, name: str) -> int:
    _expect(isinstance(value, int) and not isinstance(value, bool) and value >= 0, name)
    return int(cast(int, value))


def _provenance(raw: object) -> Provenance:
    _expect(isinstance(raw, dict), "procedencia no es objeto")
    item = cast(dict[str, Any], raw)
    _expect(tuple(item) == PROVENANCE_KEYS, "claves de procedencia no válidas")
    return Provenance(
        source=str(item["fuente"]),
        url=str(item["url"]),
        retrieved_at=date.fromisoformat(str(item["fecha_descarga"])),
        license=None if item["licencia"] is None else str(item["licencia"]),
        redistribution=Redistribution(str(item["redistribucion"])),
    )


def _scene(raw: object) -> SceneReading:
    _expect(isinstance(raw, dict), "escena no es objeto")
    item = cast(dict[str, Any], raw)
    _expect(tuple(item) == SCENE_KEYS, "claves de escena fuera de la lista blanca")
    return SceneReading(
        scene_id=str(item["scene_id"]),
        scene_date=date.fromisoformat(str(item["fecha"])),
        strip_median=_number(item["mediana_franja"], "mediana_franja"),
        neighbour_median=_number(item["mediana_colindantes"], "mediana_colindantes"),
        strip_valid=_count(item["validos_franja"], "validos_franja"),
        neighbour_valid=_count(item["validos_colindantes"], "validos_colindantes"),
    )


def _stretch(raw: object) -> StretchNdviReading:
    _expect(isinstance(raw, dict), "tramo no es objeto")
    item = cast(dict[str, Any], raw)
    _expect(tuple(item) == STRETCH_KEYS, "claves de tramo fuera de la lista blanca")
    _expect(item["estado"] in get_args(SignalStatus), "estado desconocido")
    reason = item["motivo"]
    _expect(reason is None or reason in get_args(NoDataReason), "motivo desconocido")
    _expect(isinstance(item["indicios"], list), "indicios no es lista")
    _expect(isinstance(item["serie"], list), "serie no es lista")
    return StretchNdviReading(
        stretch_id=str(item["tramo"]),
        indicio_ids=tuple(str(i) for i in item["indicios"]),
        route_id=str(item["via"]),
        status=cast(SignalStatus, item["estado"]),
        reason=cast(NoDataReason | None, reason),
        mean_width_m=_optional(item["anchura_media_m"], "anchura_media_m"),
        strip_pixels=_count(item["pixeles_franja"], "pixeles_franja"),
        neighbour_pixels=_count(item["pixeles_colindantes"], "pixeles_colindantes"),
        neighbour_parcels=_count(item["parcelas_colindantes"], "parcelas_colindantes"),
        series=tuple(_scene(s) for s in item["serie"]),
        amplitude=_optional(item["amplitud"], "amplitud"),
        median_abs_difference=_optional(item["mediana_abs_diferencia"], "mediana_abs_diferencia"),
        correlation=_optional(item["correlacion"], "correlacion"),
    )


def read_report(path: Path) -> MunicipalNdviReport:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        _expect(isinstance(document, dict), "no es un objeto JSON")
        _expect(tuple(document) == TOP_KEYS, "claves fuera de la lista blanca")
        _expect(document["formato"] == FORMAT, "formato no reconocido")
        _expect(document["redistribucion"] == REDISTRIBUTION, "redistribución no interna")
        _expect(document["metodo"] == SENTINEL_NDVI_METHOD, "método no reconocido")
        municipality = document["municipio"]
        _expect(
            isinstance(municipality, str) and _MUNICIPALITY_RE.fullmatch(municipality) is not None,
            "municipio no válido",
        )
        return MunicipalNdviReport(
            municipality_code=str(municipality),
            campaign=Campaign(_count(document["campana"], "campana")),
            method=SENTINEL_NDVI_METHOD,
            readings=tuple(_stretch(t) for t in document["tramos"]),
            scenes_searched=_count(document["escenas_buscadas"], "escenas_buscadas"),
            scenes_failed=_count(document["escenas_fallidas"], "escenas_fallidas"),
            provenance=tuple(_provenance(p) for p in document["procedencia"]),
        )
    except (OSError, ValueError, KeyError, TypeError, _InvalidError) as error:
        raise SentinelNdviFileError(str(path), str(error) or type(error).__name__) from error


class JsonSentinelNdviSignalReader:
    """Implementa `SentinelNdviSignalSource`: `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalNdviReport | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.exists():
            return None
        return read_report(path)
