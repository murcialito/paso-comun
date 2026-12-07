"""Medición de la señal `barrera_osm` (historia #645, ADR 0121 §11).

Compara la precisión (cota inferior, ADR 0038) de todos los candidatos evaluables con la de los
que tienen una barrera cerca. La señal no crea ni quita candidatos, así que lo que se mide es si
el subconjunto `con_barrera` acierta más que el total. Solo agregados: nada de ids."""

from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.barrier_signal import BarrierStatus
from parcel_intel.domain.candidate_evaluation import EvaluationResult

BARRIER_STATUSES: tuple[BarrierStatus, ...] = ("con_barrera", "sin_barrera", "sin_datos")


@dataclass(frozen=True)
class BarrierMeasurement:
    everyone: EvaluationResult  # todos los candidatos
    with_barrier: EvaluationResult  # solo los `con_barrera`
    status_counts: tuple[tuple[BarrierStatus, int], ...]  # por BARRIER_STATUSES
    municipalities_without_file: tuple[str, ...]  # códigos INE; sus candidatos son sin_datos
    candidate_methods: tuple[str, ...]


@dataclass(frozen=True)
class BarrierMeasurementReport:
    """La medición más el contexto del conjunto de validación (igual que `medir-candidatos`)."""

    measurement: BarrierMeasurement
    label: str | None
    sha256: str
    frozen: bool
    run_date: date
    total_cases: int
    notice: str | None  # aviso de conjunto no congelado
    geometry_counts: tuple[int, int] | None


def precision_improves(measurement: BarrierMeasurement) -> bool:
    """`mejora`: hay al menos un candidato `con_barrera` evaluable y su precisión es estrictamente
    mayor que la de todos."""
    subset = measurement.with_barrier
    total = measurement.everyone
    if subset.evaluable_candidates < 1:
        return False
    if subset.precision is None or total.precision is None:
        return False
    return subset.precision > total.precision
