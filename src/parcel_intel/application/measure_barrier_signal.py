"""Caso de uso: medir la señal `barrera_osm` (historia #645, ADR 0121 §11).

Llama dos veces al arnés de #110 (`evaluate_candidates`, mismo criterio de casamiento que
`medir-candidatos`): con todos los candidatos y con los `con_barrera`. No toca los candidatos
ni `medicion.json`. Un municipio sin fichero de la señal cuenta como `sin_datos` (nunca
«con barrera»); un fichero cuyo conjunto de candidatos no es el de los candidatos falla."""

from collections import Counter
from collections.abc import Sequence

from parcel_intel.domain.barrier_measurement import BARRIER_STATUSES, BarrierMeasurement
from parcel_intel.domain.candidate_evaluation import (
    EvaluableCandidate,
    MatchCriterion,
    ValidationCase,
    evaluate_candidates,
)
from parcel_intel.ports.barrier_signal_source import BarrierSignalSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource


class BarrierSignalMismatchError(Exception):
    """El fichero de la señal de un municipio no corresponde a su fichero de candidatos."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"municipio {municipality_code}: la señal no corresponde a sus candidatos; "
            "regenera con barreras-osm-candidatos"
        )
        self.municipality_code = municipality_code


class MeasureBarrierSignalUseCase:
    def __init__(self, candidates: CutCandidateSource, signals: BarrierSignalSource) -> None:
        self._candidates = candidates
        self._signals = signals

    def execute(
        self,
        cases: Sequence[ValidationCase],
        municipality_codes: Sequence[str],
        criterion: MatchCriterion,
    ) -> BarrierMeasurement:
        everyone: list[EvaluableCandidate] = []
        with_barrier: list[EvaluableCandidate] = []
        with_candidates: set[str] = set()
        methods: set[str] = set()
        counts: Counter[str] = Counter()
        without_file: list[str] = []
        for code in sorted(set(municipality_codes)):
            report = self._candidates.get_report(code)
            if report is None:
                continue
            with_candidates.add(code)
            methods.add(f"{report.method.identifier}@{report.method.version}")
            signal = self._signals.get_report(code)
            status_by_id: dict[str, str] = {}
            if signal is None:
                without_file.append(code)
            else:
                status_by_id = {r.candidate_id: r.status for r in signal.readings}
                if len(status_by_id) != len(signal.readings) or set(status_by_id) != {
                    c.candidate_id for c in report.candidates
                }:
                    raise BarrierSignalMismatchError(code)
            for candidate in report.candidates:
                item = EvaluableCandidate(
                    candidate.candidate_id, candidate.municipality_code, candidate.stretch
                )
                status = status_by_id.get(candidate.candidate_id, "sin_datos")
                counts[status] += 1
                everyone.append(item)
                if status == "con_barrera":
                    with_barrier.append(item)
        return BarrierMeasurement(
            everyone=evaluate_candidates(cases, everyone, with_candidates, criterion),
            with_barrier=evaluate_candidates(cases, with_barrier, with_candidates, criterion),
            status_counts=tuple((status, counts[status]) for status in BARRIER_STATUSES),
            municipalities_without_file=tuple(without_file),
            candidate_methods=tuple(sorted(methods)),
        )
