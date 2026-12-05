"""Lectura del catálogo curado de citas de archivo por municipio — historia #623, ADR 0112.

Lee el catálogo de cada municipio pedido a través de `ArchiveCatalogSource` (un fichero
ausente es «sin catálogo», no un fallo), sigue con el lote si uno no valida y comprueba
la coherencia de las fichas compartidas entre los catálogos válidos. Sin reloj, red ni LLM.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.archive_citation import ArchiveCatalog, shared_citation_problems
from parcel_intel.ports.archive_catalog_source import ArchiveCatalogSource
from parcel_intel.ports.errors import ArchiveCatalogFileError


@dataclass(frozen=True)
class ArchiveCatalogOutcome:
    """Resultado de un municipio. `catalog` y `failure` a `None` = «sin catálogo»."""

    municipality_code: str
    catalog: ArchiveCatalog | None
    failure: str | None


@dataclass(frozen=True)
class ArchiveCatalogReport:
    outcomes: tuple[ArchiveCatalogOutcome, ...]
    coherence_problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        """Sin fallos de lectura ni incoherencias entre fichas compartidas."""
        return not self.coherence_problems and all(o.failure is None for o in self.outcomes)


class ReadArchiveCatalogsUseCase:
    def __init__(self, source: ArchiveCatalogSource) -> None:
        self._source = source

    def execute(self, municipality_codes: Sequence[str]) -> ArchiveCatalogReport:
        outcomes: list[ArchiveCatalogOutcome] = []
        for code in municipality_codes:
            try:
                catalog = self._source.catalog(code)
            except ArchiveCatalogFileError as exc:
                outcomes.append(ArchiveCatalogOutcome(code, None, exc.detail))
                continue
            outcomes.append(ArchiveCatalogOutcome(code, catalog, None))
        valid = {o.municipality_code: o.catalog for o in outcomes if o.catalog is not None}
        return ArchiveCatalogReport(
            outcomes=tuple(outcomes), coherence_problems=shared_citation_problems(valid)
        )
