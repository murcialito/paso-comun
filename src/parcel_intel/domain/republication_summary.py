"""Resumen `republicacion@2` y cuerpo de la PR de republicación (historia #831, ADR 0146;
`@2` con `retirados_por_revision` desde el ADR 0153, #871).

El resumen lleva por municipio estado, motivo y recuentos: ni ids de tramo ni rutas. El cuerpo
es texto fijo con los recuentos y pasa la misma barrera que el de las decisiones. Solo stdlib."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.decision_pr_body import pr_body_problems
from parcel_intel.domain.republication import (
    REPUBLICATION_REASONS,
    REPUBLICATION_SUMMARY_SCHEMA,
    RepublicationCounts,
)

_STATES: Final = ("republicado", "sin_cambios", "fallo")
_COMMIT_RE: Final = re.compile(r"^[0-9a-f]{40}$")
_CODE_RE: Final = re.compile(r"^\d{5}$")
_COUNT_KEYS: Final = ("revisados", "retirados_por_revision", "informativos", "campo", "tramos")


class InvalidRepublicationSummaryError(ValueError):
    """Resumen o cuerpo no válido; el texto es fijo."""


@dataclass(frozen=True)
class MunicipalRepublicationSummary:
    municipality_code: str
    status: str
    reason: str | None
    files: int
    counts: RepublicationCounts


def summary_document(items: Sequence[MunicipalRepublicationSummary]) -> bytes:
    document = {
        "esquema": REPUBLICATION_SUMMARY_SCHEMA,
        "municipios": [
            {
                "municipio": item.municipality_code,
                "estado": item.status,
                "motivo": item.reason,
                "ficheros": item.files,
                "recuentos": {
                    "revisados": item.counts.reviewed,
                    "retirados_por_revision": item.counts.withdrawn,
                    "informativos": item.counts.informative,
                    "campo": item.counts.field_marks,
                    "tramos": item.counts.stretches,
                },
            }
            for item in sorted(items, key=lambda i: i.municipality_code)
        ],
    }
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def _int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise InvalidRepublicationSummaryError("resumen de republicación no válido")
    return value


def parse_summary(content: bytes) -> tuple[MunicipalRepublicationSummary, ...]:
    fail = InvalidRepublicationSummaryError("resumen de republicación no válido")
    try:
        data = json.loads(content)
    except (ValueError, UnicodeDecodeError):
        raise fail from None
    if (
        not isinstance(data, dict)
        or set(data) != {"esquema", "municipios"}
        or data["esquema"] != REPUBLICATION_SUMMARY_SCHEMA
        or not isinstance(data["municipios"], list)
    ):
        raise fail
    items: list[MunicipalRepublicationSummary] = []
    for raw in data["municipios"]:
        if not isinstance(raw, dict) or set(raw) != {
            "municipio",
            "estado",
            "motivo",
            "ficheros",
            "recuentos",
        }:
            raise fail
        counts = raw["recuentos"]
        reason = raw["motivo"]
        if (
            not isinstance(raw["municipio"], str)
            or not _CODE_RE.fullmatch(raw["municipio"])
            or raw["estado"] not in _STATES
            or not (reason is None or reason in REPUBLICATION_REASONS)
            or not isinstance(counts, dict)
            or set(counts) != set(_COUNT_KEYS)
        ):
            raise fail
        items.append(
            MunicipalRepublicationSummary(
                raw["municipio"],
                raw["estado"],
                reason,
                _int(raw["ficheros"]),
                RepublicationCounts(
                    reviewed=_int(counts["revisados"]),
                    withdrawn=_int(counts["retirados_por_revision"]),
                    informative=_int(counts["informativos"]),
                    field_marks=_int(counts["campo"]),
                    stretches=_int(counts["tramos"]),
                ),
            )
        )
    return tuple(items)


def republication_pr_body(items: Sequence[MunicipalRepublicationSummary], commit: str) -> str:
    """Texto fijo y recuentos; lanza si el commit no vale o el cuerpo no pasa la barrera."""
    if not _COMMIT_RE.fullmatch(commit):
        raise InvalidRepublicationSummaryError("el commit debe tener 40 caracteres hexadecimales")
    lines = [
        "# Republicación tras las decisiones",
        "",
        "Esta PR republica en site/datos los tramos a verificar y los indicios de cada municipio "
        "con las decisiones ya fusionadas. La fusiona solo el fundador. Solo hay recuentos.",
    ]
    for item in sorted(items, key=lambda i: i.municipality_code):
        counts = item.counts
        if item.status == "fallo":
            line = f"{item.municipality_code}: no se republica (motivo {item.reason})"
        elif item.status == "sin_cambios":
            line = f"{item.municipality_code}: sin cambios"
        else:
            line = (
                f"{item.municipality_code}: republicado ({item.files} ficheros; "
                f"revisados {counts.reviewed}, retirados por revisión {counts.withdrawn}, "
                f"informativos {counts.informative}, marcas de campo {counts.field_marks}, "
                f"tramos a verificar {counts.stretches})"
            )
        lines += ["", line.replace("_", " ")]
    lines += ["", f"Commit de main usado: {commit}", ""]
    text = "\n".join(lines)
    if problems := pr_body_problems(text):
        raise InvalidRepublicationSummaryError(
            "el cuerpo no pasa la barrera: " + "; ".join(problems)
        )
    return text
