"""Lector del informe interno de la señal `barrera_osm` (historia #644, ADR 0121).

Reconstruye el `MunicipalBarrierReport` que escribió `JsonBarrierSignalWriter` (lo usará la
medición de #645). Sin fichero: `None`. JSON ilegible o forma inválida: `BarrierSignalFileError`.
Lista blanca también en lectura: una clave que no es de la lista falla."""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, cast, get_args

from parcel_intel.adapters.barrier_signal_files.json_writer import (
    FORMAT,
    READING_KEYS,
    REDISTRIBUTION,
    method_text,
)
from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_METHOD,
    BarrierReading,
    BarrierStatus,
    MunicipalBarrierReport,
    NearBarrier,
)
from parcel_intel.domain.physical_barrier import BarrierKind
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import BarrierSignalFileError

_MUNICIPALITY_RE = re.compile(r"\d{5}")


class _InvalidError(Exception):
    pass


def _expect(condition: bool, detail: str) -> None:
    if not condition:
        raise _InvalidError(detail)


def _number(value: object, name: str) -> float:
    _expect(isinstance(value, int | float) and not isinstance(value, bool), f"{name} no es número")
    return float(cast(float, value))


def _provenance(raw: object) -> Provenance:
    _expect(isinstance(raw, dict), "procedencia no es objeto")
    item = cast(dict[str, Any], raw)
    _expect(
        set(item) == {"fuente", "url", "fecha_descarga", "licencia", "redistribucion"},
        "claves de procedencia no válidas",
    )
    return Provenance(
        source=str(item["fuente"]),
        url=str(item["url"]),
        retrieved_at=date.fromisoformat(str(item["fecha_descarga"])),
        license=None if item["licencia"] is None else str(item["licencia"]),
        redistribution=Redistribution(str(item["redistribucion"])),
    )


def _reading(raw: object) -> BarrierReading:
    _expect(isinstance(raw, dict), "candidato no es objeto")
    item = cast(dict[str, Any], raw)
    _expect(tuple(item) == READING_KEYS, "claves de candidato fuera de la lista blanca")
    status = item["estado"]
    _expect(status in get_args(BarrierStatus), "estado desconocido")
    _expect(isinstance(item["barreras"], list), "barreras no es lista")
    barriers: list[NearBarrier] = []
    for entry in item["barreras"]:
        _expect(
            isinstance(entry, dict) and set(entry) == {"tipo", "distancia_m"}, "barrera inválida"
        )
        _expect(entry["tipo"] in get_args(BarrierKind), "tipo de barrera desconocido")
        distance = _number(entry["distancia_m"], "distancia")
        barriers.append(NearBarrier(cast(BarrierKind, entry["tipo"]), distance))
    reason = item["motivo"]
    _expect(reason is None or isinstance(reason, str), "motivo no es texto")
    return BarrierReading(
        candidate_id=str(item["candidate_id"]),
        status=cast(BarrierStatus, status),
        reason=reason,
        confidence=_number(item["confianza"], "confianza"),
        base_confidence=_number(item["confianza_base"], "confianza_base"),
        review_confidence=_number(item["confianza_revision"], "confianza_revision"),
        weight=_number(item["peso"], "peso"),
        barriers=tuple(barriers),
    )


def read_report(path: Path) -> MunicipalBarrierReport:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        _expect(isinstance(document, dict), "no es un objeto JSON")
        _expect(document.get("formato") == FORMAT, "formato no reconocido")
        _expect(document.get("redistribucion") == REDISTRIBUTION, "redistribución no interna")
        _expect(
            document.get("metodo") == method_text(BARRIER_SIGNAL_METHOD), "método no reconocido"
        )
        municipality = document.get("municipio")
        _expect(
            isinstance(municipality, str) and _MUNICIPALITY_RE.fullmatch(municipality) is not None,
            "municipio no válido",
        )
        return MunicipalBarrierReport(
            municipality_code=str(municipality),
            method=BARRIER_SIGNAL_METHOD,
            readings=tuple(_reading(r) for r in document["candidatos"]),
            provenance=tuple(_provenance(p) for p in document["procedencia"]),
        )
    except (OSError, ValueError, KeyError, TypeError, _InvalidError) as error:
        raise BarrierSignalFileError(str(path), str(error) or type(error).__name__) from error


class JsonBarrierSignalReader:
    """Implementa `BarrierSignalSource`: `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalBarrierReport | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.exists():
            return None
        return read_report(path)
