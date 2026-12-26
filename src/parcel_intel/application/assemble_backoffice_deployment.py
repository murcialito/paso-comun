"""Armar el directorio de despliegue del backoffice (historia #436, ADR 0078 §6 y 0080).

Valida cada paquete y cada índice con `package_document_problems`, casa el índice con sus
paquetes y solo entonces pide al port armar el directorio. Sin red ni LLM."""

from collections.abc import Mapping
from dataclasses import dataclass

from parcel_intel.domain.backoffice_scope import (
    DeployedCollection,
    OutOfBackofficeScopeError,
    backoffice_scope,
    backoffice_scope_document,
    backoffice_scope_problems,
    render_backoffice_scope,
)
from parcel_intel.domain.backoffice_transfers import (
    UNREADABLE,
    BackofficeTransfers,
    InvalidBackofficeTransferError,
    backoffice_transfers_document,
    backoffice_transfers_problem,
    backoffice_transfers_problems,
    carried_candidate_decisions,
    carried_field_checks,
    carried_indicio_decisions,
    index_fingerprints,
)
from parcel_intel.domain.evidence_package import (
    INDEX_FILE_NAME,
    PACKAGE_MAX_BYTES,
    index_package_problems,
    package_document_problems,
)
from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_FILE_NAME,
    INDICIO_CROSSINGS_MAX_BYTES,
    crossings_index_problems,
    indicio_crossings_problems,
)
from parcel_intel.domain.indicio_groups_document import (
    INDICIO_GROUPS_FILE_NAME,
    INDICIO_GROUPS_MAX_BYTES,
    indicio_groups_index_problems,
    indicio_groups_problems,
)
from parcel_intel.domain.indicio_package import (
    INDICIO_PACKAGE_MAX_BYTES,
    index_indicio_package_problems,
    indicio_package_problems,
)
from parcel_intel.domain.indicio_review_texts import (
    IndicioReviewTextsError,
    check_indicio_review_texts,
)
from parcel_intel.domain.review_transfer import ReviewTransfer, TransferCollection
from parcel_intel.domain.scope import review_batch_codes
from parcel_intel.domain.strip_package import (
    STRIP_INDEX_FILE_NAME,
    STRIP_PACKAGE_MAX_BYTES,
    index_strip_package_problems,
    strip_package_problems,
)
from parcel_intel.domain.strip_review_texts import (
    StripReviewTextsError,
    check_strip_review_texts,
)
from parcel_intel.domain.tanda_transfer import (
    TANDA_TRANSFER_FILE_NAME,
    TANDA_TRANSFER_MAX_BYTES,
    tanda_transfer_index_problems,
    tanda_transfer_problems,
)
from parcel_intel.domain.watercourse_crossing_document import (
    WATERCOURSE_CROSSINGS_FILE_NAME,
    WATERCOURSE_CROSSINGS_MAX_BYTES,
    watercourse_crossings_index_problems,
    watercourse_crossings_problems,
)
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalDeployment,
    MunicipalPackageFiles,
)
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.errors import (
    BackofficeDeploymentMissingIndicioPackagesError,
    BackofficeDeploymentMissingPackagesError,
    BackofficeDeploymentMissingStripPackagesError,
    BackofficeDeploymentRejectedError,
    CandidateReviewFileError,
    FieldCheckFileError,
    IndicioReviewFileError,
)
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.indicio_review_source import IndicioReviewSource

PUBLISHED_WITH_MAP = "solo vale en una tanda en revisión, no en un municipio publicado"
BOTH_TRANSFERS = "el municipio ya lleva traslados_backoffice@1; no puede llevar los dos"


@dataclass(frozen=True)
class AssembleResult:
    municipalities: tuple[MunicipalDeployment, ...]
    total_files: int
    indicio_municipalities: tuple[MunicipalDeployment, ...] = ()
    strip_municipalities: tuple[MunicipalDeployment, ...] = ()
    transferred_decisions: int = 0
    transferred_field_checks: int = 0
    transfer_municipalities: int = 0
    """Municipios con algún fichero de traslados (#942)."""
    review_indicio_municipalities: tuple[MunicipalDeployment, ...] = ()
    """Paquetes de indicios de las tandas en revisión armadas (#988, ADR 0168)."""
    ignored_review_codes: tuple[str, ...] = ()
    """INE con paquetes en el directorio de revisión que no son de una tanda en revisión pedida:
    no se copian (#988)."""
    tanda_transfer_municipalities: int = 0
    """Municipios en revisión cuyo `traslados_tanda.json` viaja al despliegue (#1044)."""


@dataclass(frozen=True)
class BackofficeTransferSources:
    """Los tres lectores de `curated/` con traslados (#942, ADR 0164): sin ports nuevos."""

    indicios: IndicioReviewSource
    candidates: CandidateReviewSource
    field_checks: FieldCheckSource


def candidate_package_problems(code: str, files: MunicipalPackageFiles) -> list[str]:
    """Problemas de los paquetes de candidatos de un municipio, cada uno con el prefijo
    `<code>/`. Es la barrera que comparten `armar-backoffice` y `datos-privados
    subir-paquetes` (historia #652): los mensajes no cambian al reutilizarla."""
    if files.index is None:
        return [f"{code}/{INDEX_FILE_NAME}: falta o no es un JSON legible"]
    found = [f"{INDEX_FILE_NAME}: {p}" for p in package_document_problems(files.index, "indice")]
    for name, document in sorted(files.documents.items()):
        if document is not None:
            found += [f"{name}: {p}" for p in package_document_problems(document, "paquete")]
    found += index_package_problems(files.index, files.documents)
    found += [
        f"{name}: pesa {size} bytes, por encima del tope de {PACKAGE_MAX_BYTES}"
        for name, size in sorted(files.sizes.items())
        if size > PACKAGE_MAX_BYTES
    ]
    return [f"{code}/{item}" for item in found]


def strip_package_set_problems(files: MunicipalPackageFiles) -> list[str]:
    """Barrera, tope y casación índice ↔ paquetes de franjas (#774, ADR 0135 §3 y §5)."""
    if files.index is None:
        return [f"{STRIP_INDEX_FILE_NAME}: falta o no es un JSON legible"]
    found = [f"{STRIP_INDEX_FILE_NAME}: {p}" for p in strip_package_problems(files.index, "indice")]
    for name, document in sorted(files.documents.items()):
        if document is not None:
            found += [f"{name}: {p}" for p in strip_package_problems(document, "paquete")]
    found += index_strip_package_problems(files.index, files.documents)
    found += [
        f"{name}: pesa {size} bytes, por encima del tope de {STRIP_PACKAGE_MAX_BYTES}"
        for name, size in sorted(files.sizes.items())
        if size > STRIP_PACKAGE_MAX_BYTES
    ]
    return found


class AssembleBackofficeDeploymentUseCase:
    def __init__(
        self,
        directory: BackofficeDeploymentDirectory,
        transfer_sources: BackofficeTransferSources | None = None,
    ) -> None:
        self._directory = directory
        self._transfer_sources = transfer_sources

    def execute(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
        review_batches: tuple[str, ...] = (),
    ) -> AssembleResult:
        problems = list(self._directory.source_problems())
        transfer_inputs: list[tuple[TransferCollection, str, MunicipalPackageFiles]] = []
        tanda_codes: list[str] = []
        if problems:
            raise BackofficeDeploymentRejectedError(tuple(problems))
        review_codes = tuple(
            dict.fromkeys(code for batch in review_batches for code in review_batch_codes(batch))
        )
        scope_document = self._scope_document(
            municipality_codes, indicio_codes, strip_codes, review_batches, review_codes
        )
        if indicio_codes or review_codes:
            # Historia #567 (ADR 0107 §8): sin la marca vigente de los textos nuevos no se
            # arma nada de indicios (ni nada más: todo o nada).
            try:
                check_indicio_review_texts()
            except IndicioReviewTextsError as error:
                raise BackofficeDeploymentRejectedError((error.reason,)) from error
        if strip_codes:
            # Historia #774 (ADR 0135 §7): sin la marca vigente de los textos de franjas no se
            # arma nada (ni nada más: todo o nada).
            try:
                check_strip_review_texts()
            except StripReviewTextsError as error:
                raise BackofficeDeploymentRejectedError((error.reason,)) from error
        for code in municipality_codes:
            files = self._directory.read_packages(code)
            if files is None:
                raise BackofficeDeploymentMissingPackagesError(code)
            problems += candidate_package_problems(code, files)
            transfer_inputs.append(("candidatos", code, files))
        for code in indicio_codes:
            indicio_files = self._directory.read_indicio_packages(code)
            if indicio_files is None:
                raise BackofficeDeploymentMissingIndicioPackagesError(code)
            problems += [
                f"indicios {code}/{item}"
                for item in self._indicio_problems(indicio_files, published=True)
            ]
            transfer_inputs.append(("indicios", code, indicio_files))
        for code in review_codes:
            review_files = self._directory.read_review_indicio_packages(code)
            if review_files is None:
                raise BackofficeDeploymentMissingIndicioPackagesError(code)
            problems += [f"indicios {code}/{item}" for item in self._indicio_problems(review_files)]
            if review_files.tanda_transfers_state != "ausente":
                tanda_codes.append(code)
        for code in strip_codes:
            strip_files = self._directory.read_strip_packages(code)
            if strip_files is None:
                raise BackofficeDeploymentMissingStripPackagesError(code)
            problems += [f"franjas {code}/{item}" for item in self._strip_problems(strip_files)]
        transfers: dict[tuple[str, str], Mapping[str, object]] = {}
        decisions = checks = 0
        if self._transfer_sources is not None and not problems:
            for collection, code, files in transfer_inputs:
                built, found = self._transfers(collection, code, files)
                problems += found
                if built is not None:
                    transfers[(collection, code)] = backoffice_transfers_document(built)
                    decisions += len(built.decisions)
                    checks += len(built.field_checks)
        problems += [
            f"indicios {code}/{TANDA_TRANSFER_FILE_NAME}: {BOTH_TRANSFERS}"
            for code in tanda_codes
            if any(key[1] == code for key in transfers)
        ]
        if problems:
            raise BackofficeDeploymentRejectedError(tuple(problems))
        deployed = self._directory.assemble(
            municipality_codes,
            indicio_codes,
            strip_codes,
            transfers,
            scope_document=scope_document,
            review_indicio_codes=review_codes,
        )
        candidates = tuple(item for item in deployed if item.kind == "candidatos")
        indicios = tuple(
            item
            for item in deployed
            if item.kind == "indicios" and item.municipality_code not in review_codes
        )
        reviews = tuple(
            item
            for item in deployed
            if item.kind == "indicios" and item.municipality_code in review_codes
        )
        ignored = tuple(
            code
            for code in self._directory.review_indicio_package_municipalities()
            if code not in review_codes
        )
        strips = tuple(item for item in deployed if item.kind == "franjas")
        return AssembleResult(
            candidates,
            sum(item.files for item in deployed),
            indicios,
            strips,
            decisions,
            checks,
            len({code for _, code in transfers}),
            reviews,
            ignored,
            len(tanda_codes),
        )

    @staticmethod
    def _scope_document(
        candidate_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...],
        strip_codes: tuple[str, ...],
        review_batches: tuple[str, ...] = (),
        review_codes: tuple[str, ...] = (),
    ) -> dict[str, object]:
        """El `ambito@1` del despliegue (#987, ADR 0168). Todo o nada: un municipio fuera de las
        tandas incluidas, o un documento que no pasa la lista blanca, rechaza el armado. Las
        tandas en `revision` de `review_batches` entran con sus paquetes de indicios (#988)."""
        collections: dict[str, set[DeployedCollection]] = {}
        for collection, codes in (
            ("candidatos", candidate_codes),
            ("indicios", indicio_codes),
            ("franjas", strip_codes),
            ("indicios", review_codes),
        ):
            for code in codes:
                collections.setdefault(code, set()).add(collection)  # type: ignore[arg-type]
        try:
            scope = backoffice_scope(
                review_batches, {c: frozenset(v) for c, v in collections.items()}
            )
        except OutOfBackofficeScopeError as error:
            raise BackofficeDeploymentRejectedError(
                (f"{error}: {', '.join(error.codes)}",)
            ) from error
        document = backoffice_scope_document(scope)
        found = backoffice_scope_problems(document, len(render_backoffice_scope(document)))
        if found:
            raise BackofficeDeploymentRejectedError(tuple(f"ámbito: {item}" for item in found))
        return document

    def _transfers(
        self, collection: TransferCollection, code: str, files: MunicipalPackageFiles
    ) -> tuple[BackofficeTransfers | None, list[str]]:
        """Copias que `curated/` lleva a los elementos del índice (ADR 0164 §1) y los problemas
        de CA3 y CA4, con prefijo `traslados <ine>/` y mensajes fijos."""
        sources = self._transfer_sources
        assert sources is not None and files.index is not None
        prefix = f"traslados {code}/{collection}: "
        present = index_fingerprints(files.index, collection)
        try:
            built = self._carried(sources, collection, code, present)
        except (IndicioReviewFileError, CandidateReviewFileError, FieldCheckFileError):
            return None, [prefix + UNREADABLE]
        except InvalidBackofficeTransferError as error:
            return None, [prefix + str(error)]
        if isinstance(built, str):
            return None, [prefix + built]
        if built is None or built.is_empty():
            return None, []
        found = [
            prefix + item
            for item in backoffice_transfers_problems(backoffice_transfers_document(built))
        ]
        return (None, found) if found else (built, [])

    @staticmethod
    def _carried(
        sources: BackofficeTransferSources,
        collection: TransferCollection,
        code: str,
        present: Mapping[str, tuple[str, str | None]],
    ) -> BackofficeTransfers | str | None:
        """Las copias, un motivo fijo si los traslados no valen ante el índice, o `None`."""
        checks = sources.field_checks.checks(code)
        transfers: tuple[ReviewTransfer, ...]
        if collection == "indicios":
            indicio_set = sources.indicios.reviews(code)
            transfers = indicio_set.transfers
            no_transfers = indicio_set.no_transfers
            origins = {r.tramo_id for r in indicio_set.reviews}
        else:
            candidate_set = sources.candidates.reviews(code)
            transfers = candidate_set.transfers
            no_transfers = candidate_set.no_transfers
            origins = {r.candidate_id for r in candidate_set.reviews if r.status != "proposed"}
        scoped = tuple(t for t in transfers or checks.transfers if t.collection == collection)
        if not scoped:
            return None
        origins |= {c.element_id for c in checks.checks if c.collection == collection}
        listed = {
            n.origin_id for n in (*no_transfers, *checks.no_transfers) if n.collection == collection
        }
        motive = backoffice_transfers_problem(
            scoped, {key: value[1] for key, value in present.items()}, origins, listed
        )
        if motive is not None:
            return motive
        ids = set(present)
        if collection == "indicios":
            decisions = carried_indicio_decisions(indicio_set, ids)
        else:
            decisions = carried_candidate_decisions(candidate_set, ids)
        return BackofficeTransfers(
            collection, code, decisions, carried_field_checks(checks, collection, ids)
        )

    @staticmethod
    def _strip_problems(files: MunicipalPackageFiles) -> list[str]:
        return strip_package_set_problems(files)

    @staticmethod
    def _indicio_problems(files: MunicipalPackageFiles, published: bool = False) -> list[str]:
        if files.index is None:
            return [f"{INDEX_FILE_NAME}: falta o no es un JSON legible"]
        found = [f"{INDEX_FILE_NAME}: {p}" for p in indicio_package_problems(files.index, "indice")]
        for name, document in sorted(files.documents.items()):
            if document is not None:
                found += [f"{name}: {p}" for p in indicio_package_problems(document, "paquete")]
        found += index_indicio_package_problems(files.index, files.documents)
        found += [
            f"{name}: pesa {size} bytes, por encima del tope de {INDICIO_PACKAGE_MAX_BYTES}"
            for name, size in sorted(files.sizes.items())
            if size > INDICIO_PACKAGE_MAX_BYTES
        ]
        found += AssembleBackofficeDeploymentUseCase._crossings_problems(files)
        found += AssembleBackofficeDeploymentUseCase._watercourse_problems(files)
        found += AssembleBackofficeDeploymentUseCase._groups_problems(files)
        found += AssembleBackofficeDeploymentUseCase._tanda_problems(files, published)
        return found

    @staticmethod
    def _groups_problems(files: MunicipalPackageFiles) -> list[str]:
        """Barrera, tope y casación con el índice de `grupos.json` (#1024, ADR 0172)."""
        name = INDICIO_GROUPS_FILE_NAME
        if files.groups_state == "ausente":
            return []
        if files.groups is None:
            return [f"{name}: no es un JSON legible"]
        found = [f"{name}: {p}" for p in indicio_groups_problems(files.groups)]
        if files.groups_size > INDICIO_GROUPS_MAX_BYTES:
            found.append(
                f"{name}: pesa {files.groups_size} bytes, por encima del tope de "
                f"{INDICIO_GROUPS_MAX_BYTES}"
            )
        if files.index is not None:
            found += indicio_groups_index_problems(files.groups, files.index)
        return found

    @staticmethod
    def _tanda_problems(files: MunicipalPackageFiles, published: bool) -> list[str]:
        """Barrera, tope y casación con el índice de `traslados_tanda.json` (#1044, ADR 0175).
        Mensajes fijos, sin valores. Solo vale en una tanda en `revision`."""
        name = TANDA_TRANSFER_FILE_NAME
        if files.tanda_transfers_state == "ausente":
            return []
        if published:
            return [f"{name}: {PUBLISHED_WITH_MAP}"]
        if files.tanda_transfers is None:
            return [f"{name}: no es un JSON legible"]
        found = [f"{name}: {p}" for p in tanda_transfer_problems(files.tanda_transfers)]
        if files.tanda_transfers_size > TANDA_TRANSFER_MAX_BYTES:
            found.append(f"{name}: pesa más del tope de {TANDA_TRANSFER_MAX_BYTES} bytes")
        if files.index is not None and not found:
            found += [
                f"{name}: {p}"
                for p in tanda_transfer_index_problems(files.tanda_transfers, files.index)
            ]
        return found

    @staticmethod
    def _watercourse_problems(files: MunicipalPackageFiles) -> list[str]:
        """Barrera, tope y casación con el índice de `cauces.json` (#1011, ADR 0169 §4)."""
        name = WATERCOURSE_CROSSINGS_FILE_NAME
        if files.watercourse_crossings_state == "ausente":
            return []
        if files.watercourse_crossings is None:
            return [f"{name}: no es un JSON legible"]
        found = [
            f"{name}: {p}" for p in watercourse_crossings_problems(files.watercourse_crossings)
        ]
        if files.watercourse_crossings_size > WATERCOURSE_CROSSINGS_MAX_BYTES:
            found.append(
                f"{name}: pesa {files.watercourse_crossings_size} bytes, por encima del tope de "
                f"{WATERCOURSE_CROSSINGS_MAX_BYTES}"
            )
        if files.index is not None:
            found += watercourse_crossings_index_problems(files.watercourse_crossings, files.index)
        return found

    @staticmethod
    def _crossings_problems(files: MunicipalPackageFiles) -> list[str]:
        """Barrera, tope y casación con el índice de `cruces.json` (#746, ADR 0131)."""
        name = INDICIO_CROSSINGS_FILE_NAME
        if files.crossings_state == "ausente":
            return []
        if files.crossings is None:
            return [f"{name}: no es un JSON legible"]
        found = [f"{name}: {p}" for p in indicio_crossings_problems(files.crossings)]
        if files.crossings_size > INDICIO_CROSSINGS_MAX_BYTES:
            found.append(
                f"{name}: pesa {files.crossings_size} bytes, por encima del tope de "
                f"{INDICIO_CROSSINGS_MAX_BYTES}"
            )
        if files.index is not None:
            found += crossings_index_problems(files.crossings, files.index)
        return found


def indicio_package_set_problems(code: str, files: MunicipalPackageFiles) -> list[str]:
    """Problemas de los paquetes de indicios de un municipio, con la misma barrera que
    `armar-backoffice` (prefijo `indicios <code>/`); la comparte `datos-privados
    subir-paquetes-revision` (#989)."""
    return [
        f"indicios {code}/{item}"
        for item in AssembleBackofficeDeploymentUseCase._indicio_problems(files)
    ]
