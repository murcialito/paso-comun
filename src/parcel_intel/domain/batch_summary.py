"""Resumen interno de una tanda del ámbito: fuentes que la cubren y carga de revisión
(historia #965, ADR 0166). Solo stdlib.

Un canal que no se pudo leer es `no_legible`, nunca `no_cubre`; un fichero ausente es `None`,
nunca 0 (lecciones de #128 y #511). El resumen no lleva ids de indicio ni de parcela, ni
referencias catastrales ni coordenadas: solo recuentos, estados, fechas y URL de servicio."""

import json
import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

SourceCheckState = Literal["cubre", "no_cubre", "no_legible"]

_STATE_ORDER = ("cubre", "no_cubre", "no_legible")


@dataclass(frozen=True)
class SourceCheck:
    source: str  # "idem_vias_pecuarias", "vuelo:<id de FLIGHTS>" o "sentinel2:<campaña>"
    ine_code: str
    state: SourceCheckState
    checked_on: date | None  # fecha de la caché o del manifiesto; None si no hay fichero
    url: str | None  # URL base del servicio, sin parámetros de ventana
    detail: str  # texto corto fijo: «9 vías», «12 de 40 ventanas con imagen»...

    def __post_init__(self) -> None:
        if self.state not in _STATE_ORDER:
            raise ValueError(f"estado de fuente desconocido: {self.state!r}")


@dataclass(frozen=True)
class MunicipalityLoad:
    ine_code: str
    name: str
    discrepancies: int | None  # registros del informe interno; None = sin informe
    indicios: int | None  # lo que entraría en la colección revisable; None = sin informe
    indicio_stretches: int | None  # tramos del informe interno de tramos-indicio; None = sin él
    candidates: int | None  # candidatos del informe interno; None = sin informe


@dataclass(frozen=True)
class BatchSummary:
    batch_id: str
    checks: tuple[SourceCheck, ...]  # orden: INE de la tabla, luego `source`
    loads: tuple[MunicipalityLoad, ...]
    minutes_per_stretch: float | None
    pace_source: str | None  # cita del ritmo; obligatorio si `minutes_per_stretch` no es None
    indicios_per_hour: float | None = None  # ritmo declarado por el fundador (#965)
    failures: tuple[tuple[str, str], ...] = ()  # (INE, fuente) con fichero ilegible

    def __post_init__(self) -> None:
        if self.minutes_per_stretch is not None and not (self.pace_source or "").strip():
            raise ValueError("un ritmo de revisión exige la cita de su fuente")
        if self.minutes_per_stretch is not None and self.minutes_per_stretch <= 0:
            raise ValueError("los minutos por tramo han de ser positivos")
        if self.indicios_per_hour is not None and self.indicios_per_hour <= 0:
            raise ValueError("los indicios por hora han de ser positivos")


def _half_hours(hours: float) -> float:
    return math.floor(hours * 2 + 0.5) / 2


def review_hours(load: MunicipalityLoad, minutes_per_stretch: float) -> float | None:
    """Tramos (o indicios si no hay tramos) por minutos por tramo, en horas y redondeado a la
    media hora; `None` si no hay ni tramos ni indicios."""
    units = load.indicio_stretches if load.indicio_stretches is not None else load.indicios
    if units is None:
        return None
    return _half_hours(units * minutes_per_stretch / 60)


def declared_review_hours(load: MunicipalityLoad, indicios_per_hour: float) -> float | None:
    """Indicios entre el ritmo declarado por el fundador, redondeado a la media hora."""
    if load.indicios is None:
        return None
    return _half_hours(load.indicios / indicios_per_hour)


def _count(value: int | None) -> str:
    return "sin dato" if value is None else str(value)


def _hours(value: float | None) -> str:
    return "sin dato" if value is None else f"{value:g}"


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def summary_to_dict(summary: BatchSummary) -> dict[str, object]:
    return {
        "tanda": summary.batch_id,
        "fuentes": [
            {
                "fuente": c.source,
                "ine": c.ine_code,
                "estado": c.state,
                "fecha": c.checked_on.isoformat() if c.checked_on else None,
                "url": c.url,
                "detalle": c.detail,
            }
            for c in summary.checks
        ],
        "carga": [
            {
                "ine": load.ine_code,
                "municipio": load.name,
                "discrepancias": load.discrepancies,
                "indicios": load.indicios,
                "tramos_de_indicio": load.indicio_stretches,
                "candidatos": load.candidates,
                "horas_con_ritmo_por_tramo": (
                    review_hours(load, summary.minutes_per_stretch)
                    if summary.minutes_per_stretch is not None
                    else None
                ),
                "horas_con_ritmo_declarado": (
                    declared_review_hours(load, summary.indicios_per_hour)
                    if summary.indicios_per_hour is not None
                    else None
                ),
            }
            for load in summary.loads
        ],
        "minutos_por_tramo": summary.minutes_per_stretch,
        "fuente_del_ritmo": summary.pace_source,
        "indicios_por_hora_declarados": summary.indicios_per_hour,
        "fallos": [{"ine": ine, "fuente": source} for ine, source in summary.failures],
    }


def render_summary_json(summary: BatchSummary) -> str:
    return json.dumps(summary_to_dict(summary), ensure_ascii=False, indent=2) + "\n"


def render_summary_markdown(summary: BatchSummary) -> str:
    lines = [f"# Resumen de la tanda {summary.batch_id}", ""]
    lines += ["## Fuentes por municipio", ""]
    lines += [
        "| INE | Fuente | Estado | Fecha | URL | Detalle |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in summary.checks:
        lines.append(
            f"| {c.ine_code} | {c.source} | {c.state} | "
            f"{c.checked_on.isoformat() if c.checked_on else '—'} | {c.url or '—'} | "
            f"{_cell(c.detail)} |"
        )
    lines += ["", "## Carga de revisión", ""]
    with_pace = summary.minutes_per_stretch is not None
    with_declared = summary.indicios_per_hour is not None
    header = ["INE", "Municipio", "Discrepancias", "Indicios", "Tramos de indicio", "Candidatos"]
    if with_pace:
        header.append("Horas (por tramo)")
    if with_declared:
        header.append("Horas (ritmo declarado)")
    lines += ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    for load in summary.loads:
        row = [
            load.ine_code,
            _cell(load.name),
            _count(load.discrepancies),
            _count(load.indicios),
            _count(load.indicio_stretches),
            _count(load.candidates),
        ]
        if summary.minutes_per_stretch is not None:
            row.append(_hours(review_hours(load, summary.minutes_per_stretch)))
        if summary.indicios_per_hour is not None:
            row.append(_hours(declared_review_hours(load, summary.indicios_per_hour)))
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    if summary.minutes_per_stretch is not None:
        lines.append(
            f"Ritmo por tramo: {summary.minutes_per_stretch:g} min ({summary.pace_source})."
        )
    if summary.indicios_per_hour is not None:
        lines.append(
            f"Ritmo declarado por el fundador (no medido): {summary.indicios_per_hour:g} "
            "indicios por hora."
        )
    if summary.failures:
        lines += ["", "## Ficheros ilegibles", ""]
        lines += [f"- {ine}: {source}" for ine, source in summary.failures]
    return "\n".join(lines).rstrip("\n") + "\n"
