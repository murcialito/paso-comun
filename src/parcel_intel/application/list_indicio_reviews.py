"""Listado del estado de revisión de los indicios publicados — historia #565, ADR de #513.

Por municipio: lee lo publicado (`PublishedIndicioSource`, #563) y las revisiones humanas
(`curated/indicios/`) y las cruza con `reconcile_indicios`. No escribe nada, no usa red, LLM ni
reloj. Un municipio que falla no frena el lote. Ningún motivo de fallo lleva valores leídos.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.indicio_package import InvalidIndicioError, reviewable_indicios
from parcel_intel.domain.indicio_review import (
    IndicioReviewSet,
    IndicioReviewState,
    InvalidIndicioReviewError,
    reconcile_indicios,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.domain.review_transfer import count_listed_by_reason
from parcel_intel.ports.errors import IndicioReviewFileError, PublishedIndicioFileError
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

ListingOutcome = Literal["listado", "sin_indicios", "fallo"]


@dataclass(frozen=True)
class MunicipalIndicioReviewListing:
    municipality_code: str
    outcome: ListingOutcome
    state: IndicioReviewState | None = None  # con "listado" y "sin_indicios"
    error: str | None = None  # solo con "fallo"; motivo fijo, sin valores

    @property
    def listed_by_reason(self) -> tuple[tuple[str, int], ...]:
        """Huérfanas listadas en un `sin_traslado`, por motivo (#935); no hacen fallar."""
        if self.state is None:
            return ()
        return count_listed_by_reason(
            (o.review.tramo_id, reason) for o, reason in self.state.listed_orphans()
        )

    @property
    def failed(self) -> bool:
        """Fallo, o aprobaciones caducadas o huérfanas que ningún `sin_traslado` explica."""
        if self.outcome == "fallo":
            return True
        return self.state is not None and not self.state.is_current()


class ListIndicioReviewsUseCase:
    def __init__(self, source: PublishedIndicioSource, reviews: IndicioReviewSource) -> None:
        self._source = source
        self._reviews = reviews

    def execute(
        self, municipality_codes: Sequence[str]
    ) -> tuple[MunicipalIndicioReviewListing, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> MunicipalIndicioReviewListing:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalIndicioReviewListing(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            return self._list(code)
        except PublishedIndicioFileError as error:
            return MunicipalIndicioReviewListing(code, "fallo", error=f"{error}; {REPUBLISH_HINT}")
        except IndicioReviewFileError as error:
            # `detail` nombra el fichero de la revisora y el campo; nunca la ruta ni el valor.
            return MunicipalIndicioReviewListing(code, "fallo", error=error.detail)
        except (InvalidIndicioError, InvalidIndicioReviewError) as error:
            return MunicipalIndicioReviewListing(code, "fallo", error=str(error))

    def _list(self, code: str) -> MunicipalIndicioReviewListing:
        file = self._source.read(code)
        if file is not None and file.features and file.format != PUBLISHED_FORMAT:
            return MunicipalIndicioReviewListing(
                code,
                "fallo",
                error=f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}; "
                f"{REPUBLISH_HINT}",
            )
        reviews: IndicioReviewSet = self._reviews.reviews(code)
        if file is None or not file.features:
            state = reconcile_indicios(code, (), reviews)
            return MunicipalIndicioReviewListing(code, "sin_indicios", state=state)
        state = reconcile_indicios(code, reviewable_indicios(file), reviews)
        return MunicipalIndicioReviewListing(code, "listado", state=state)
