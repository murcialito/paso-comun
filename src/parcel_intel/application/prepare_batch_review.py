"""Preparar en local los paquetes de indicios de una tanda en revisión (historia #988, ADR 0168).

Encadena, por municipio y sin tocar `site/` ni `curated/`, los casos de uso que ya existen:
capas (`publicar-capas`), discrepancias con sus revisables, cruces y retirados
(`publicar-discrepancias`) y paquetes de indicios (`paquete-indicios`). Todas las salidas las
decide el composition root bajo un único directorio. Un fallo en una fase para un municipio lo
deja sin las siguientes y se cuenta con un motivo fijo (sin valores). Sin red ni LLM."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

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


class PrepareBatchReviewUseCase:
    def __init__(
        self,
        layers: PublishLayersUseCase,
        discrepancies: PublishDiscrepanciesUseCase,
        packages: BuildIndicioPackagesUseCase,
    ) -> None:
        self._layers = layers
        self._discrepancies = discrepancies
        self._packages = packages

    def execute(self, batch_id: str, codes: Sequence[str]) -> BatchReviewResult:
        """Capas -> discrepancias -> paquetes, en ese orden y municipio a municipio."""
        indicios: dict[str, int] = {}
        failures: list[tuple[str, str]] = []
        for code in codes:
            reason = self._prepare(code, indicios)
            if reason is not None:
                failures.append((code, reason))
        return BatchReviewResult(batch_id, tuple(codes), indicios, tuple(failures))

    def _prepare(self, code: str, indicios: dict[str, int]) -> str | None:
        try:
            layers = self._layers.execute((code,))
        except Exception as error:  # fallo de lectura o escritura: motivo fijo, sin valores
            return f"capas: {type(error).__name__}"
        if layers.failures:
            first = layers.failures[0]
            return f"capas: {first.layer_id}: {first.reason}"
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
        return None
