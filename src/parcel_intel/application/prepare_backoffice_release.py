"""Preparar el despliegue del backoffice sin desplegar (historia #651, ADR de #649).

Compone, sin cambiarlos, `BuildIndicioPackagesUseCase` y `AssembleBackofficeDeploymentUseCase`,
calcula la huella del directorio armado y la compara con la del estado anterior. Sin red, sin
LLM y sin reloj. El resultado lleva una fase cerrada y recuentos: los motivos detallados no
salen de aquí, porque el nombre de un paquete es un `candidate_id`."""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
)
from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase
from parcel_intel.domain.backoffice_release import (
    PreparationSummary,
    ReleaseStateError,
    deployment_fingerprint,
    parse_release_state,
)
from parcel_intel.domain.backoffice_scope import (
    OUT_OF_SCOPE_MESSAGE,
    DeployedCollection,
    OutOfBackofficeScopeError,
    backoffice_scope,
)
from parcel_intel.domain.scope import review_batch_codes
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalDeployment,
)
from parcel_intel.ports.backoffice_release_state import ReleaseStateReader
from parcel_intel.ports.errors import (
    BackofficeDeploymentMissingIndicioPackagesError,
    BackofficeDeploymentMissingPackagesError,
    BackofficeDeploymentMissingStripPackagesError,
    BackofficeDeploymentRejectedError,
)

Phase = Literal["ok", "generacion", "armado", "estado"]

_PROBLEM_PREFIX_RE = re.compile(r"^(indicios |franjas |traslados )?([0-9]{5})/")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
SCOPE = "ámbito"
"""Tipo del problema de un municipio fuera de las tandas incluidas (#987, ADR 0168)."""
GENERAL = "despliegue"
"""Tipo de los problemas que no son de un municipio (origen del Worker, límites, textos)."""


@dataclass(frozen=True)
class ArmingFailure:
    """Recuento de problemas de armado de un tipo (`candidatos`, `indicios`, `franjas` o
    `despliegue`) y municipio (`""` si no es de uno)."""

    kind: str
    municipality_code: str
    problems: int


@dataclass(frozen=True)
class PreparationResult:
    phase: Phase
    failed_municipality: str = ""  # solo con phase == "generacion"
    arming_failures: tuple[ArmingFailure, ...] = ()
    state_field: str = ""
    state_reason: str = ""
    summary: PreparationSummary | None = None
    candidates: tuple[MunicipalDeployment, ...] = ()
    indicios: tuple[MunicipalDeployment, ...] = ()
    strips: tuple[MunicipalDeployment, ...] = ()
    without_indicios: tuple[str, ...] = ()
    crossings: int = 0
    crossings_warnings: int = 0
    watercourse_crossings: int = 0
    """Tramos con cruce de cauce de los `cauces.json` escritos (#1011)."""
    watercourse_municipalities: int = 0
    watercourse_warnings: int = 0
    watercourse_without_layer: int = 0
    groups: int = 0
    """Grupos de tramos de los `grupos.json` escritos (#1024)."""
    groups_municipalities: int = 0
    ambiguous_groups: int = 0
    groups_warnings: int = 0
    transferred_decisions: int = 0
    transferred_field_checks: int = 0
    transfer_municipalities: int = 0
    tanda_transfer_municipalities: int = 0
    review_indicios: tuple[MunicipalDeployment, ...] = ()


def _arming_failures(problems: tuple[str, ...]) -> tuple[ArmingFailure, ...]:
    counts: Counter[tuple[str, str]] = Counter()
    for problem in problems:
        if problem.startswith(OUT_OF_SCOPE_MESSAGE):
            counts[(SCOPE, "")] += 1
            continue
        found = _PROBLEM_PREFIX_RE.match(problem)
        if found is None:
            counts[(GENERAL, "")] += 1
        else:
            kind = found.group(1).strip() if found.group(1) else "candidatos"
            counts[(kind, found.group(2))] += 1
    return tuple(ArmingFailure(kind, code, count) for (kind, code), count in sorted(counts.items()))


class PrepareBackofficeReleaseUseCase:
    def __init__(
        self,
        indicio_packages: BuildIndicioPackagesUseCase,
        assembler: AssembleBackofficeDeploymentUseCase,
        directory: BackofficeDeploymentDirectory,
        state: ReleaseStateReader | None = None,
    ) -> None:
        self._indicio_packages = indicio_packages
        self._assembler = assembler
        self._directory = directory
        self._state = state

    def execute(
        self,
        candidate_codes: tuple[str, ...] | None,
        indicio_codes: tuple[str, ...],
        review_batches: tuple[str, ...] = (),
        report_review: bool = False,
    ) -> PreparationResult:
        """`candidate_codes` es `None` para todos los municipios con paquetes de candidatos.
        `review_batches` (#988, ADR 0168): tandas en `revision` cuyos paquetes de indicios (ya
        generados en local) se arman junto a los demás; sin ellas, nada cambia. Con
        `report_review` el resumen lleva `municipios_revision` aunque no haya tandas en revisión."""
        review_codes = tuple(
            dict.fromkeys(code for batch in review_batches for code in review_batch_codes(batch))
        )
        outside = self._outside_scope(candidate_codes, indicio_codes, review_batches, review_codes)
        if outside:
            return PreparationResult("armado", arming_failures=(ArmingFailure(SCOPE, "", 1),))
        indicios: list[str] = []
        without: list[str] = []
        crossings = warnings = 0
        watercourse = watercourse_towns = watercourse_warnings = without_layer = 0
        groups = groups_towns = ambiguous_groups = groups_warnings = 0
        for result in self._indicio_packages.execute(indicio_codes):
            if result.outcome == "fallo":
                return PreparationResult("generacion", failed_municipality=result.municipality_code)
            (indicios if result.outcome == "escrito" else without).append(result.municipality_code)
            crossings += result.crossings
            warnings += result.crossings_warning is not None
            watercourse += result.watercourse_crossings
            watercourse_towns += result.watercourse_crossings > 0
            watercourse_warnings += result.watercourse_warning is not None
            without_layer += result.watercourse_without_layer
            groups += result.groups
            groups_towns += result.groups > 0
            ambiguous_groups += result.ambiguous_groups
            groups_warnings += result.groups_warning is not None
        candidates = (
            self._directory.package_municipalities() if candidate_codes is None else candidate_codes
        )
        # Historia #776: las franjas no dependen de lo publicado; todos los municipios con índice.
        strips = self._directory.strip_package_municipalities()
        if not candidates and not indicios and not strips and not review_codes:
            return PreparationResult(
                "armado",
                arming_failures=(ArmingFailure(GENERAL, "", 1),),
                without_indicios=tuple(without),
            )
        try:
            armed = self._assembler.execute(candidates, tuple(indicios), strips, review_batches)
        except BackofficeDeploymentMissingPackagesError as error:
            return self._missing("candidatos", error.municipality_code, without)
        except BackofficeDeploymentMissingIndicioPackagesError as error:
            return self._missing("indicios", error.municipality_code, without)
        except BackofficeDeploymentMissingStripPackagesError as error:
            return self._missing("franjas", error.municipality_code, without)
        except BackofficeDeploymentRejectedError as error:
            return PreparationResult(
                "armado",
                arming_failures=_arming_failures(tuple(error.problems)),
                without_indicios=tuple(without),
            )
        fingerprint = deployment_fingerprint(self._directory.assembled_file_digests())
        try:
            previous = self._read_previous()
        except ReleaseStateError as error:
            return PreparationResult("estado", state_field=error.field, state_reason=error.reason)
        summary = PreparationSummary(
            huella_despliegue=fingerprint,
            sin_cambios=previous == fingerprint,
            municipios=tuple(item.municipality_code for item in armed.municipalities),
            municipios_indicios=tuple(
                item.municipality_code for item in armed.indicio_municipalities
            ),
            ficheros=armed.total_files,
            bytes=sum(item.size_bytes for item in armed.municipalities)
            + sum(item.size_bytes for item in armed.indicio_municipalities)
            + sum(item.size_bytes for item in armed.strip_municipalities)
            + sum(item.size_bytes for item in armed.review_indicio_municipalities),
            municipios_revision=(
                tuple(
                    sorted(item.municipality_code for item in armed.review_indicio_municipalities)
                )
                if review_batches or report_review
                else None
            ),
            ignorados_revision=len(armed.ignored_review_codes),
        )
        return PreparationResult(
            "ok",
            summary=summary,
            candidates=armed.municipalities,
            indicios=armed.indicio_municipalities,
            strips=armed.strip_municipalities,
            without_indicios=tuple(without),
            crossings=crossings,
            crossings_warnings=warnings,
            watercourse_crossings=watercourse,
            watercourse_municipalities=watercourse_towns,
            watercourse_warnings=watercourse_warnings,
            watercourse_without_layer=without_layer,
            groups=groups,
            groups_municipalities=groups_towns,
            ambiguous_groups=ambiguous_groups,
            groups_warnings=groups_warnings,
            transferred_decisions=armed.transferred_decisions,
            transferred_field_checks=armed.transferred_field_checks,
            transfer_municipalities=armed.transfer_municipalities,
            tanda_transfer_municipalities=armed.tanda_transfer_municipalities,
            review_indicios=armed.review_indicio_municipalities,
        )

    @staticmethod
    def _outside_scope(
        candidate_codes: tuple[str, ...] | None,
        indicio_codes: tuple[str, ...],
        review_batches: tuple[str, ...] = (),
        review_codes: tuple[str, ...] = (),
    ) -> tuple[str, ...]:
        """Los códigos pedidos que no están en ninguna tanda incluida (#987): se rechazan antes de
        generar nada. Los candidatos `None` (todos los que hay) los valida el armado."""
        requested: dict[str, frozenset[DeployedCollection]] = {
            code: frozenset({"indicios"}) for code in indicio_codes
        }
        for code in candidate_codes or ():
            requested[code] = requested.get(code, frozenset()) | {"candidatos"}
        for code in review_codes:
            requested[code] = requested.get(code, frozenset()) | {"indicios"}
        try:
            backoffice_scope(review_batches, requested)
        except OutOfBackofficeScopeError as error:
            return error.codes
        return ()

    @staticmethod
    def _missing(kind: str, code: str, without: list[str]) -> PreparationResult:
        shown = code if _MUNICIPALITY_RE.fullmatch(code) else ""
        return PreparationResult(
            "armado",
            arming_failures=(ArmingFailure(kind, shown, 1),),
            without_indicios=tuple(without),
        )

    def _read_previous(self) -> str | None:
        if self._state is None:
            return None
        document = self._state.read()
        if document is None:
            return None
        return parse_release_state(document).huella_despliegue
