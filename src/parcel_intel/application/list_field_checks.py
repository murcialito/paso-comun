"""Listado de las comprobaciones de campo — historia #655, ADR 0123 (§9).

Por municipio: lee las comprobaciones (`curated/campo/`), y solo si las hay de cada colección,
lo publicado (`PublishedIndicioSource`) o el informe interno de candidatos
(`CutCandidateSource`), y las cruza con `reconcile_field_checks`. No escribe nada, no usa red,
LLM ni reloj. Un municipio que falla no frena el lote. Ningún motivo de fallo lleva valores
leídos.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.field_check import (
    CheckedElement,
    FieldCheckState,
    InvalidFieldCheckError,
    PublicFieldMark,
    public_field_mark,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_texts import UnapprovedFieldCheckTextError
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    reviewable_indicios,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.domain.review_transfer import count_listed_by_reason
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CutCandidateFileError,
    FieldCheckFileError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

ListingOutcome = Literal["listado", "sin_comprobaciones", "fallo"]


@dataclass(frozen=True)
class ListedFieldElement:
    element: CheckedElement
    mark: PublicFieldMark | None  # `None`: sin marca que dar, o textos sin aprobar
    texts_unapproved: bool = False  # había una marca que dar y falta la marca del fundador


@dataclass(frozen=True)
class MunicipalFieldCheckListing:
    municipality_code: str
    outcome: ListingOutcome
    state: FieldCheckState | None = None  # con "listado" y "sin_comprobaciones"
    elements: tuple[ListedFieldElement, ...] = ()  # en el orden de `state.elements`
    error: str | None = None  # solo con "fallo"; motivo fijo, sin valores

    @property
    def listed_by_reason(self) -> tuple[tuple[str, int], ...]:
        """Huérfanas listadas en un `sin_traslado`, por motivo (#935); no hacen fallar."""
        if self.state is None:
            return ()
        return count_listed_by_reason(
            ((o.check.collection, o.check.element_id), reason)
            for o, reason in self.state.listed_orphans()
        )

    @property
    def failed(self) -> bool:
        """Fallo, o comprobaciones caducadas o huérfanas que ningún `sin_traslado` explica."""
        if self.outcome == "fallo":
            return True
        return self.state is not None and not self.state.is_current()


class ListFieldChecksUseCase:
    def __init__(
        self,
        published: PublishedIndicioSource,
        candidates: CutCandidateSource,
        checks: FieldCheckSource,
    ) -> None:
        self._published = published
        self._candidates = candidates
        self._checks = checks

    def execute(self, municipality_codes: Sequence[str]) -> tuple[MunicipalFieldCheckListing, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> MunicipalFieldCheckListing:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalFieldCheckListing(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            return self._list(code)
        except PublishedIndicioFileError as error:
            return MunicipalFieldCheckListing(code, "fallo", error=f"{error}; {REPUBLISH_HINT}")
        except (FieldCheckFileError, CutCandidateFileError) as error:
            # `detail` nombra el fichero y el campo; nunca la ruta ni el valor.
            return MunicipalFieldCheckListing(code, "fallo", error=error.detail)
        except (InvalidIndicioError, InvalidFieldCheckError) as error:
            return MunicipalFieldCheckListing(code, "fallo", error=str(error))

    def _indicios(self, code: str) -> tuple[ReviewableIndicio, ...] | str:
        """Los tramos publicados, o el motivo de fallo si el fichero es de un formato anterior."""
        file = self._published.read(code)
        if file is None or not file.features:
            return ()
        if file.format != PUBLISHED_FORMAT:
            return (
                f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}; {REPUBLISH_HINT}"
            )
        return reviewable_indicios(file)

    def _candidate_list(self, code: str) -> tuple[CutCandidate, ...] | None:
        report = self._candidates.get_report(code)
        return None if report is None else report.candidates

    def _list(self, code: str) -> MunicipalFieldCheckListing:
        found = self._checks.checks(code)
        if not found.checks:
            state = reconcile_field_checks(code, (), None, found)
            return MunicipalFieldCheckListing(code, "sin_comprobaciones", state=state)
        indicios: tuple[ReviewableIndicio, ...] = ()
        if any(c.collection == "indicios" for c in found.checks):
            read = self._indicios(code)
            if isinstance(read, str):
                return MunicipalFieldCheckListing(code, "fallo", error=read)
            indicios = read
        candidates: tuple[CutCandidate, ...] | None = ()
        if any(c.collection == "candidatos" for c in found.checks):
            candidates = self._candidate_list(code)
        state = reconcile_field_checks(code, indicios, candidates, found)
        return MunicipalFieldCheckListing(
            code, "listado", state=state, elements=tuple(_listed(e) for e in state.elements)
        )


def _listed(element: CheckedElement) -> ListedFieldElement:
    try:
        return ListedFieldElement(element, public_field_mark(element))
    except UnapprovedFieldCheckTextError:
        return ListedFieldElement(element, None, texts_unapproved=True)
