"""Caso de uso: calibrar y medir la señal «parcela en la franja» (historia #444, ADR 0087).

Lee los ficheros internos de #443 por un port, agrega la calibración (histogramas y
recuentos) y evalúa con el arnés de #110 (`MATCH_CRITERION_V1`) el eje de cada pieza con
indicio como línea candidata, con su método propio. No cambia la señal. Sin red ni LLM.
Una pieza `sin_datos` o `no_evaluable` nunca es candidata ni cuenta en la precisión.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from parcel_intel.application.evaluate_candidates import EvaluateCandidatesUseCase
from parcel_intel.domain.candidate_evaluation import (
    EvaluableCandidate,
    EvaluationResult,
    MatchCriterion,
    ValidationCase,
)
from parcel_intel.domain.parcel_strip_calibration import (
    CALIBRATION_METHOD,
    CalibrationPiece,
    MunicipalCalibration,
    calibrate,
    candidate_id_for,
    piece_axis,
)
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError
from parcel_intel.ports.parcel_strip import ParcelStripCalibrationSource


@dataclass(frozen=True)
class MunicipalCalibrationResult:
    municipality_code: str
    status: str  # "calibrado" | "sin_fichero" | "fallo"
    calibration: MunicipalCalibration | None


@dataclass(frozen=True)
class ParcelStripMeasurement:
    municipalities: tuple[MunicipalCalibrationResult, ...]
    total: MunicipalCalibration
    evaluation: EvaluationResult
    method: str = CALIBRATION_METHOD
    measured: tuple[EvaluableCandidate, ...] = ()
    """Ejes de las piezas con indicio: el método medido de la precisión de campo (#548)."""

    @property
    def failed(self) -> bool:
        return any(m.status == "fallo" for m in self.municipalities)


class CalibrateParcelInStripUseCase:
    def __init__(self, source: ParcelStripCalibrationSource) -> None:
        self._source = source

    def execute(
        self,
        municipality_codes: Iterable[str],
        cases: Sequence[ValidationCase],
        criterion: MatchCriterion,
    ) -> ParcelStripMeasurement:
        results: list[MunicipalCalibrationResult] = []
        candidates: list[EvaluableCandidate] = []
        with_candidates: set[str] = set()
        all_pieces: list[CalibrationPiece] = []
        for code in sorted(set(municipality_codes)):
            try:
                file = self._source.read(code)
            except StripSignalUnavailableError:
                results.append(MunicipalCalibrationResult(code, "sin_fichero", None))
                continue
            except StripSignalFileError:
                results.append(MunicipalCalibrationResult(code, "fallo", None))
                continue
            results.append(MunicipalCalibrationResult(code, "calibrado", calibrate(file.pieces)))
            with_candidates.add(code)
            all_pieces.extend(file.pieces)
            candidates.extend(
                EvaluableCandidate(candidate_id_for(code, p.piece_id), code, piece_axis(p))
                for p in file.pieces
                if p.outcome == "indicio"
            )
        evaluation = EvaluateCandidatesUseCase().execute(
            cases, candidates, with_candidates, criterion
        )
        return ParcelStripMeasurement(
            tuple(results), calibrate(all_pieces), evaluation, measured=tuple(candidates)
        )
