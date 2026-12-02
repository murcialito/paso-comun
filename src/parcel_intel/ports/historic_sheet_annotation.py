"""Ports de las anotaciones de hojas históricas de Catastro (historia #306, ADR 0074).

La lectura del encaje es `FittedSheetSourcePort` (#437); aquí solo lo que #306 añade."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.historic_sheet_annotation import (
    SheetAnnotation,
    SheetEvidenceRecord,
    SheetImageRef,
)
from parcel_intel.domain.renovation_sheet import FittedSheet


class HistoricSheetAnnotationSource(Protocol):
    """Lee `curated/catastro_historico/<ine>/anotaciones.json`. Sin fichero, `()`. Uno que no
    cumple el formato lanza `HistoricSheetAnnotationFileError` (nunca `()`); el mensaje no
    repite el valor rechazado."""

    def annotations(self, municipality_code: str) -> tuple[SheetAnnotation, ...]: ...


class HistoricSheetImagePort(Protocol):
    """Ubica la imagen de trabajo de una hoja encajada (dimensiones y huella de `hoja.json`).
    Lanza `HistoricSheetImageError`."""

    def describe(self, unit_id: str) -> SheetImageRef: ...


class HistoricSheetEvidencePort(Protocol):
    """Escribe, fuera de git (`data/derived/`), el recorte de la hoja con el trazado del
    candidato y el manifiesto. Lanza `HistoricSheetImageError`."""

    def render(
        self, candidate: CutCandidate, sheet: FittedSheet, image: SheetImageRef
    ) -> SheetEvidenceRecord: ...

    def write_manifest(self, municipality_code: str, records: Sequence[SheetEvidenceRecord]) -> str:
        """Devuelve la ruta del manifiesto."""
        ...
