"""Calibración y medición de la señal «parcela en la franja» (historia #444, ADR 0087).

Lo que se lee del fichero interno de #443 para calibrar: por pieza, el resultado, la confianza
y las fracciones, más la pieza de la IDEM (nunca geometría de Catastro). Solo agregados salen
de aquí: ni referencias catastrales, ni números de parcela, ni titularidad. Solo stdlib.
"""

import hashlib
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD, decile_histogram

CalibrationOutcome = Literal["indicio", "sin_indicio", "no_evaluable", "sin_datos"]
CalibrationConfidence = Literal["alta", "media", "baja"]
_OUTCOMES: tuple[CalibrationOutcome, ...] = ("indicio", "sin_indicio", "no_evaluable", "sin_datos")
_CONFIDENCES: tuple[CalibrationConfidence, ...] = ("alta", "media", "baja")

CALIBRATION_METHOD = PARCEL_STRIP_METHOD
"""Método propio de los candidatos de esta medición; no se mezcla con el de `medir-candidatos`."""


def _fraction_ok(value: float | None) -> bool:
    return value is None or (math.isfinite(value) and 0.0 <= value <= 1.0)


@dataclass(frozen=True)
class CalibrationPiece:
    piece_id: str
    outcome: CalibrationOutcome
    confidence: CalibrationConfidence | None
    road_fraction: float | None
    non_road_fraction: float | None
    other_fraction: float | None
    unparcelled_fraction: float | None
    core_fraction: float | None
    geometry: Geometry

    def __post_init__(self) -> None:
        if self.outcome not in _OUTCOMES:
            raise ValueError("resultado de pieza no reconocido")
        if self.confidence is not None and (
            self.outcome != "indicio" or self.confidence not in _CONFIDENCES
        ):
            raise ValueError("confianza solo con indicio y de las tres bandas")
        fractions = (
            self.road_fraction,
            self.non_road_fraction,
            self.other_fraction,
            self.unparcelled_fraction,
            self.core_fraction,
        )
        if not all(_fraction_ok(f) for f in fractions):
            raise ValueError("fracción fuera de [0, 1]")


@dataclass(frozen=True)
class CalibrationFile:
    municipality_code: str
    method: str
    indicio_threshold: float
    pieces: tuple[CalibrationPiece, ...]


@dataclass(frozen=True)
class MunicipalCalibration:
    """Agregado de un municipio (o del conjunto): recuentos e histogramas por décimas."""

    pieces: int
    indicio: int
    sin_indicio: int
    no_evaluable: int
    sin_datos: int
    confidence: tuple[tuple[str, int], ...]
    core_histogram: tuple[int, ...]
    non_road_histogram: tuple[int, ...]
    road_histogram: tuple[int, ...]
    other_histogram: tuple[int, ...]
    unparcelled_histogram: tuple[int, ...]


def calibrate(pieces: Iterable[CalibrationPiece]) -> MunicipalCalibration:
    items = tuple(pieces)

    def count(outcome: str) -> int:
        return sum(1 for p in items if p.outcome == outcome)

    return MunicipalCalibration(
        pieces=len(items),
        indicio=count("indicio"),
        sin_indicio=count("sin_indicio"),
        no_evaluable=count("no_evaluable"),
        sin_datos=count("sin_datos"),
        confidence=tuple((c, sum(1 for p in items if p.confidence == c)) for c in _CONFIDENCES),
        core_histogram=decile_histogram(p.core_fraction for p in items),
        non_road_histogram=decile_histogram(p.non_road_fraction for p in items),
        road_histogram=decile_histogram(p.road_fraction for p in items),
        other_histogram=decile_histogram(p.other_fraction for p in items),
        unparcelled_histogram=decile_histogram(p.unparcelled_fraction for p in items),
    )


def merge_histograms(histograms: Sequence[Sequence[int]]) -> tuple[int, ...]:
    return tuple(sum(h[k] for h in histograms) for k in range(10))


def candidate_id_for(municipality_code: str, piece_id: str) -> str:
    """Id opaco del candidato (16 hex: no tiene forma de referencia catastral)."""
    digest = hashlib.sha256(f"{CALIBRATION_METHOD}|{municipality_code}|{piece_id}".encode())
    return digest.hexdigest()[:16]


def piece_axis(piece: CalibrationPiece) -> MultiLineGeometry:
    """Eje de una pieza con indicio: el pseudo-eje de su franja (`image_axis`)."""
    return image_axis(piece.geometry)
