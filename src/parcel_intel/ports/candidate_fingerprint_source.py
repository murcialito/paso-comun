from typing import Protocol

from parcel_intel.domain.candidate_review import CandidateFingerprints


class CandidateFingerprintSource(Protocol):
    """Capacidad: las huellas de los candidatos a corte de un municipio (#708, ADR 0127).

    `None` es «sin fichero o sin índice». Un origen ilegible o que no cumple el formato
    lanza `CandidateFingerprintFileError`: no equivale a «sin huellas»."""

    def fingerprints(self, municipality_code: str) -> CandidateFingerprints | None: ...
