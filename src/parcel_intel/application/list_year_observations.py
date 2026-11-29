"""Listado de las observaciones por vuelo de los candidatos a corte — historia #252, ADR 0063.

Por municipio: candidatos (#128), revisión humana (#168), manifiesto de imágenes de
comparación (#122) y observaciones (`curated/candidatos/<ine>/observaciones.json`). Para
cada candidato, su serie de vuelos con la huella actual (la que se copia en
`imagen_sha256`), lo observado y el resultado. No escribe nada, no usa red, LLM ni base de
datos. Un municipio que falla no frena el lote.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.candidate_review import (
    CandidateReviewState,
    InvalidCandidateReviewError,
    reconcile,
)
from parcel_intel.domain.disappearance import (
    InvalidYearObservationError,
    MunicipalObservationState,
    reconcile_observations,
)
from parcel_intel.domain.published_comparison import (
    ComparisonManifestNotUsableError,
    check_comparison_manifest,
)
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    YearObservationFileError,
)
from parcel_intel.ports.year_observation_source import YearObservationSource

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
NO_MANIFEST = "sin manifiesto de imágenes de comparación; ejecuta imagenes-comparacion"

ListingOutcome = Literal["listado", "sin_candidatos", "fallo"]


@dataclass(frozen=True)
class MunicipalObservationListing:
    municipality_code: str
    outcome: ListingOutcome
    review: CandidateReviewState | None = None  # solo con "listado"
    state: MunicipalObservationState | None = None  # solo con "listado"
    unchecked_observations: int = 0  # observaciones leídas con "sin_candidatos"
    error: str | None = None  # solo con "fallo"

    @property
    def failed(self) -> bool:
        """Fallo, o listado con observaciones caducadas o huérfanas."""
        if self.outcome == "fallo":
            return True
        return self.state is not None and not self.state.is_current()


class ListYearObservationsUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        observations: YearObservationSource,
        comparisons: ComparisonManifestSource,
    ) -> None:
        self._candidates = candidates
        self._reviews = reviews
        self._observations = observations
        self._comparisons = comparisons

    def execute(self, municipality_codes: Sequence[str]) -> tuple[MunicipalObservationListing, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> MunicipalObservationListing:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalObservationListing(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            observations = self._observations.observations(code)
            report = self._candidates.get_report(code)
            if report is None:
                return MunicipalObservationListing(
                    code, "sin_candidatos", unchecked_observations=len(observations)
                )
            review = reconcile(report, self._reviews.reviews(code))
            manifest = self._comparisons.get_manifest(code)
            if manifest is None:
                return MunicipalObservationListing(code, "fallo", error=NO_MANIFEST)
            check_comparison_manifest(manifest, code)
            state = reconcile_observations(report, manifest, observations)
        except ComparisonManifestNotUsableError as error:
            return MunicipalObservationListing(code, "fallo", error=error.reason)
        except (
            YearObservationFileError,
            CandidateReviewFileError,
            CutCandidateFileError,
            ComparisonManifestFileError,
            InvalidCandidateReviewError,
            InvalidYearObservationError,
        ) as error:
            return MunicipalObservationListing(code, "fallo", error=str(error))
        return MunicipalObservationListing(code, "listado", review=review, state=state)
