"""Anotaciones de «consta / no consta» en las hojas históricas de Catastro — historia #306
(hija de #268), ADR 0074.

Por municipio: candidatos (#128), hojas encajadas (#308/#384/#437, `FittedSheetSourcePort`) y
anotaciones humanas (`curated/catastro_historico/<ine>/anotaciones.json`). Lista los pares
candidato-hoja, prepara el recorte interno de cada uno (opcional), valida las anotaciones,
detecta las caducadas y calcula el extremo documental de cada candidato. No publica nada, no
usa red, LLM ni base de datos; el agente no anota. Un municipio que falla no frena el lote.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.historic_sheet_annotation import (
    DocumentaryExtreme,
    InvalidSheetAnnotationError,
    SheetAnnotationState,
    SheetEvidenceRecord,
    SheetPair,
    documentary_extreme,
    list_pairs,
    reconcile_annotations,
)
from parcel_intel.domain.renovation_sheet import FittedSheet
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CutCandidateFileError,
    FittedSheetFormatError,
    FittedSheetNotFoundError,
    HistoricSheetAnnotationFileError,
    HistoricSheetImageError,
)
from parcel_intel.ports.historic_sheet_annotation import (
    HistoricSheetAnnotationSource,
    HistoricSheetEvidencePort,
    HistoricSheetImagePort,
)
from parcel_intel.ports.renovation_sheet import FittedSheetSourcePort

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

ListingOutcome = Literal["listado", "sin_hojas", "sin_candidatos", "fallo"]


@dataclass(frozen=True)
class MunicipalSheetListing:
    municipality_code: str
    outcome: ListingOutcome
    sheets: tuple[FittedSheet, ...] = ()
    state: SheetAnnotationState | None = None  # solo con "listado"
    candidate_ids: tuple[str, ...] = ()
    without_sheet: tuple[str, ...] = ()  # candidatos que no cruzan ninguna hoja
    extremes: tuple[DocumentaryExtreme, ...] = ()
    evidence: tuple[SheetEvidenceRecord, ...] = ()
    manifest_path: str | None = None
    unchecked_annotations: int = 0  # leídas con "sin_hojas" o "sin_candidatos"
    error: str | None = None  # solo con "fallo"

    @property
    def failed(self) -> bool:
        """Fallo, o listado con anotaciones caducadas."""
        if self.outcome == "fallo":
            return True
        return self.state is not None and not self.state.is_current()

    @property
    def with_sheet(self) -> tuple[str, ...]:
        if self.state is None:
            return ()
        return tuple(sorted({pair.candidate_id for pair in self.state.pairs}))

    @property
    def annotated(self) -> tuple[str, ...]:
        """Candidatos con alguna anotación vigente concluyente o no."""
        if self.state is None:
            return ()
        return tuple(
            sorted(
                {a.annotation.candidate_id for a in self.state.annotations if a.status == "vigente"}
            )
        )

    @property
    def pending_pairs(self) -> tuple[SheetPair, ...]:
        return () if self.state is None else self.state.pending()


class AnnotateHistoricSheetsUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        sheets: FittedSheetSourcePort,
        images: HistoricSheetImagePort,
        annotations: HistoricSheetAnnotationSource,
        evidence: HistoricSheetEvidencePort | None = None,
    ) -> None:
        self._candidates = candidates
        self._sheets = sheets
        self._images = images
        self._annotations = annotations
        self._evidence = evidence

    def execute(
        self, municipality_codes: Sequence[str], *, with_evidence: bool = True
    ) -> tuple[MunicipalSheetListing, ...]:
        return tuple(self._one(code, with_evidence) for code in municipality_codes)

    def _one(self, code: str, with_evidence: bool) -> MunicipalSheetListing:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalSheetListing(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            annotations = self._annotations.annotations(code)
            units = self._sheets.list_units(code)
            if not units:
                return MunicipalSheetListing(
                    code, "sin_hojas", unchecked_annotations=len(annotations)
                )
            report = self._candidates.get_report(code)
            if report is None:
                return MunicipalSheetListing(
                    code, "sin_candidatos", unchecked_annotations=len(annotations)
                )
            fitted = tuple(self._sheets.read(code, unit) for unit in units)
            refs = {sheet.unit_id: self._images.describe(sheet.unit_id) for sheet in fitted}
            pairs = list_pairs(
                report.candidates, [(sheet, refs[sheet.unit_id]) for sheet in fitted]
            )
            state = reconcile_annotations(code, report.candidates, fitted, pairs, annotations)
            records: tuple[SheetEvidenceRecord, ...] = ()
            manifest: str | None = None
            if with_evidence and self._evidence is not None:
                by_candidate = {c.candidate_id: c for c in report.candidates}
                by_sheet = {sheet.unit_id: sheet for sheet in fitted}
                records = tuple(
                    self._evidence.render(
                        by_candidate[p.candidate_id], by_sheet[p.unit_id], refs[p.unit_id]
                    )
                    for p in pairs
                )
                manifest = self._evidence.write_manifest(code, records)
        except (
            HistoricSheetAnnotationFileError,
            HistoricSheetImageError,
            FittedSheetFormatError,
            FittedSheetNotFoundError,
            CutCandidateFileError,
            InvalidSheetAnnotationError,
        ) as error:
            return MunicipalSheetListing(code, "fallo", error=str(error))
        with_sheet = {p.candidate_id for p in pairs}
        candidate_ids = tuple(sorted(c.candidate_id for c in report.candidates))
        return MunicipalSheetListing(
            code,
            "listado",
            sheets=fitted,
            state=state,
            candidate_ids=candidate_ids,
            without_sheet=tuple(i for i in candidate_ids if i not in with_sheet),
            extremes=tuple(
                documentary_extreme(candidate_id, state.annotations)
                for candidate_id in candidate_ids
            ),
            evidence=records,
            manifest_path=manifest,
        )


__all__ = ["AnnotateHistoricSheetsUseCase", "MunicipalSheetListing"]
