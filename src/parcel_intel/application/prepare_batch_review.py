"""Preparar en local los paquetes de indicios de una tanda en revisión (historia #988, ADR 0168).

Encadena, por municipio y sin tocar `site/` ni `curated/`, los casos de uso que ya existen:
capas (`publicar-capas`), discrepancias con sus revisables, cruces y retirados
(`publicar-discrepancias`) y paquetes de indicios (`paquete-indicios`). Con el colaborador de cauces
(#1011, ADR 0169) publica además la capa `servidumbre_cauces` y, si algún tramo es cruce de cauce,
escribe el fichero interno de #1009. Todas las salidas las
decide el composition root bajo un único directorio. Un fallo en una fase para un municipio lo
deja sin las siguientes y se cuenta con un motivo fijo (sin valores). Sin red ni LLM."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from parcel_intel.application.assess_watercourse_crossings import (
    RecordWatercourseCrossingsUseCase,
)
from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase
from parcel_intel.application.publish_discrepancies import PublishDiscrepanciesUseCase
from parcel_intel.application.publish_layers import PublishLayersUseCase


@dataclass(frozen=True)
class BatchReviewResult:
    batch_id: str
    municipalities: tuple[str, ...]
    indicios: Mapping[str, int]
    """Paquetes de indicios escritos por INE (0 si el municipio no tiene indicios)."""
    failures: tuple[tuple[str, str], ...]
    """`(ine, motivo fijo)`."""
    watercourse: Mapping[str, int] = field(default_factory=dict)
    """Tramos con cruce de cauce por INE (solo los municipios con `cauces.json`)."""
    warnings: tuple[tuple[str, str], ...] = ()
    """`(ine, motivo fijo)` de lo accesorio que no se pudo hacer (capa de cauces); no es fallo."""
    groups: Mapping[str, int] = field(default_factory=dict)
    """Grupos de tramos contenidos por INE (solo los municipios con `grupos.json`, #1024)."""
    ambiguous_groups: Mapping[str, int] = field(default_factory=dict)
    """Tramos ambiguos por INE (solo los municipios con `grupos.json`)."""


class PrepareBatchReviewUseCase:
    def __init__(
        self,
        layers: PublishLayersUseCase,
        discrepancies: PublishDiscrepanciesUseCase,
        packages: BuildIndicioPackagesUseCase,
        watercourse: RecordWatercourseCrossingsUseCase | None = None,
    ) -> None:
        self._layers = layers
        self._discrepancies = discrepancies
        self._packages = packages
        self._watercourse = watercourse

    def execute(self, batch_id: str, codes: Sequence[str]) -> BatchReviewResult:
        """Capas -> discrepancias -> paquetes, en ese orden y municipio a municipio."""
        indicios: dict[str, int] = {}
        failures: list[tuple[str, str]] = []
        watercourse: dict[str, int] = {}
        warnings: list[tuple[str, str]] = []
        groups: dict[str, int] = {}
        ambiguous: dict[str, int] = {}
        for code in codes:
            reason = self._prepare(code, indicios, watercourse, warnings, groups, ambiguous)
            if reason is not None:
                failures.append((code, reason))
        return BatchReviewResult(
            batch_id,
            tuple(codes),
            indicios,
            tuple(failures),
            watercourse,
            tuple(warnings),
            groups,
            ambiguous,
        )

    def _publish_easement(self, code: str, warnings: list[tuple[str, str]]) -> None:
        """Publica `servidumbre_cauces` bajo la salida (ADR 0168 §4, ADR 0169 §2). Es accesorio:
        un fallo da un aviso fijo y el municipio sigue sin cruces de cauce."""
        try:
            result = self._layers.execute((code,), ("servidumbre_cauces",))
        except Exception as error:
            warnings.append((code, f"capa de cauces: {type(error).__name__}"))
            return
        if result.failures:
            warnings.append((code, "capa de cauces: no se ha podido publicar"))

    def _record_watercourse(self, code: str, warnings: list[tuple[str, str]]) -> None:
        """Escribe el fichero interno `cruce_cauce@1` (#1009) del municipio con cruces."""
        if self._watercourse is None:
            return
        try:
            outcomes = self._watercourse.execute((code,))
        except Exception as error:
            warnings.append((code, f"fichero interno de cauces: {type(error).__name__}"))
            return
        if any(outcome.outcome == "fallo" for outcome in outcomes):
            warnings.append((code, "fichero interno de cauces: no se ha podido escribir"))

    def _prepare(
        self,
        code: str,
        indicios: dict[str, int],
        watercourse: dict[str, int],
        warnings: list[tuple[str, str]],
        groups: dict[str, int],
        ambiguous: dict[str, int],
    ) -> str | None:
        try:
            layers = self._layers.execute((code,))
        except Exception as error:  # fallo de lectura o escritura: motivo fijo, sin valores
            return f"capas: {type(error).__name__}"
        if layers.failures:
            first = layers.failures[0]
            return f"capas: {first.layer_id}: {first.reason}"
        if self._watercourse is not None:
            self._publish_easement(code, warnings)
        try:
            discrepancies = self._discrepancies.execute((code,))
        except Exception as error:
            return f"discrepancias: {type(error).__name__}"
        if discrepancies.failures:
            return "discrepancias: no se han podido preparar"
        if not discrepancies.published:
            indicios[code] = 0
            return None
        try:
            results = self._packages.execute((code,))
        except Exception as error:
            return f"paquetes: {type(error).__name__}"
        for result in results:
            if result.outcome == "fallo":
                return "paquetes: no se han podido escribir"
            indicios[code] = result.packages
            if result.watercourse_crossings:
                watercourse[code] = result.watercourse_crossings
                self._record_watercourse(code, warnings)
            if result.watercourse_warning is not None:
                warnings.append((code, result.watercourse_warning))
            if result.groups:
                groups[code] = result.groups
                ambiguous[code] = result.ambiguous_groups
            if result.groups_warning is not None:
                warnings.append((code, result.groups_warning))
        return None
