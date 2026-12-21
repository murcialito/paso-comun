"""Caso de uso: republicar los tramos a verificar y los indicios de un municipio desde su
entrada de publicación, solo si lo único que cambia es lo que sale de las decisiones
(historia #831, hija B de #823; ADR 0146).

Por municipio y en secuencia (comparten el índice): entrada -> miembros -> huella de lo
publicado -> ensayo -> guarda -> escritura. Un fallo no frena a los demás. Los motivos son
fijos y nunca llevan valores.

Desde #871 (ADR 0153 §4) la guarda recibe la colección revisable del ensayo y los tramos con
rechazo vigente según `curated/indicios` sobre ella (`reviews`), y admite que desaparezca solo
un tramo así. La entrada vale si casa `huella_publicado@2` o, mientras queden, `@1`."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.indicio_package import indicio_fingerprint
from parcel_intel.domain.indicio_public_review import retired_by_review
from parcel_intel.domain.indicio_review import InvalidIndicioReviewError, reconcile_indicios
from parcel_intel.domain.republication import (
    ACCEPTED_PUBLISHED_FINGERPRINT_METHODS,
    INDEX_PROVENANCE_PATH,
    IndicioWithdrawalCheck,
    PublicationInputError,
    PublishedChange,
    RepublicationCounts,
    RepublicationReason,
    check_republication,
    collection_indicios,
    indicio_sidecar_path,
    published_fingerprint,
    published_paths,
    withdrawn_count,
)
from parcel_intel.ports.errors import IndicioReviewFileError
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.republication import (
    PublicationInputSource,
    PublicationRehearsal,
    PublishedTree,
)

Status = Literal["republicado", "sin_cambios", "fallo"]


@dataclass(frozen=True)
class MunicipalRepublication:
    municipality_code: str
    status: Status
    reason: RepublicationReason | None = None
    files_written: int = 0
    counts: RepublicationCounts = RepublicationCounts()


@dataclass(frozen=True)
class RepublicationResult:
    municipalities: tuple[MunicipalRepublication, ...]

    @property
    def failed(self) -> bool:
        return any(item.status == "fallo" for item in self.municipalities)


class RepublishDecisionsUseCase:
    def __init__(
        self,
        inputs: PublicationInputSource,
        published: PublishedTree,
        rehearsal: PublicationRehearsal,
        reviews: IndicioReviewSource | None = None,
    ) -> None:
        """`reviews` None: la guarda de antes de #871, sin retiradas (solo tests antiguos)."""
        self._inputs = inputs
        self._published = published
        self._rehearsal = rehearsal
        self._reviews = reviews

    def execute(self, codes: Sequence[str]) -> RepublicationResult:
        return RepublicationResult(tuple(self._one(code) for code in codes))

    def _fail(self, code: str, reason: RepublicationReason) -> MunicipalRepublication:
        return MunicipalRepublication(code, "fallo", reason)

    def _one(self, code: str) -> MunicipalRepublication:
        try:
            manifest = self._inputs.manifest(code)
        except (PublicationInputError, OSError):
            return self._fail(code, "entrada_incompleta")
        if manifest is None:
            return self._fail(code, "entrada_ausente")
        try:
            missing = self._inputs.missing_members(code)
        except OSError:
            return self._fail(code, "entrada_incompleta")
        if missing or manifest.municipality_code != code:
            return self._fail(code, "entrada_incompleta")
        paths = (*published_paths(code), INDEX_PROVENANCE_PATH)
        try:
            current = {path: self._published.read(path) for path in paths}
            fingerprints = {
                published_fingerprint(code, current, method)
                for method in ACCEPTED_PUBLISHED_FINGERPRINT_METHODS
            }
        except PublicationInputError:
            return self._fail(code, "entrada_desactualizada")
        except OSError:
            return self._fail(code, "publicacion_fallida")
        if manifest.published_fingerprint not in fingerprints:
            return self._fail(code, "entrada_desactualizada")
        outcome = self._rehearsal.rehearse(code, current)
        if outcome.failure is not None:
            return self._fail(
                code, "reloj" if outcome.failure == "reloj" else "publicacion_fallida"
            )
        changes = tuple(
            PublishedChange(path, current[path], outcome.files[path])
            for path in paths
            if path in outcome.files and outcome.files[path] != current[path]
        )
        indicios: IndicioWithdrawalCheck | None = None
        if self._reviews is not None:
            sidecar = indicio_sidecar_path(code)
            revisable = collection_indicios(code, outcome.revisable)
            if revisable is None:
                return self._fail(code, "publicacion_fallida")
            try:
                state = reconcile_indicios(code, revisable, self._reviews.reviews(code))
            except (IndicioReviewFileError, InvalidIndicioReviewError, OSError):
                return self._fail(code, "publicacion_fallida")
            indicios = IndicioWithdrawalCheck(
                revisable=tuple((item.tramo_id, indicio_fingerprint(item)) for item in revisable),
                retired=retired_by_review(state),
                withdrawn_before=withdrawn_count(current.get(sidecar)),
                withdrawn_after=withdrawn_count(outcome.files.get(sidecar)),
            )
        verdict = check_republication(code, changes, outcome.no_approved_candidates, indicios)
        if not verdict.allowed:
            return self._fail(code, verdict.reason or "fuera_de_lista_blanca")
        if not changes:
            return MunicipalRepublication(code, "sin_cambios", counts=outcome.counts)
        try:
            self._published.write(changes)
        except OSError:
            return self._fail(code, "publicacion_fallida")
        return MunicipalRepublication(
            code, "republicado", files_written=len(changes), counts=outcome.counts
        )
