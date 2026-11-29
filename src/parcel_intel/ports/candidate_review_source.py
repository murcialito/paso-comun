from typing import Protocol

from parcel_intel.domain.candidate_review import CandidateReviewSet


class CandidateReviewSource(Protocol):
    """Capacidad: leer las revisiones humanas de los candidatos de un municipio (#168,
    #237) y la política de revisoras activas.

    Sin ficheros devuelve `CandidateReviewSet()` (transición, todo propuesto). Un
    fichero que no cumple el formato lanza `CandidateReviewFileError` (nunca un
    conjunto vacío), y el mensaje no repite el valor rechazado."""

    def reviews(self, municipality_code: str) -> CandidateReviewSet: ...
