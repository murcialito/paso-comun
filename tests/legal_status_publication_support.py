"""Dobles del estado jurídico publicado de los indicios (historia #399), para los tests de
aplicación de `publicar-discrepancias` (#316 y #399).

`FakePieces` sirve las piezas de la capa derivada de vías pecuarias; `FakeStatusCatalog` y
`FakeWidthCatalog` el dato curado. Todo sintético; ningún test lee `curated/` real.
"""

from collections.abc import Iterable, Mapping

from parcel_intel.application.associate_legal_statuses import AssociateLegalStatusesUseCase
from parcel_intel.application.build_indicio_legal_statuses import (
    BuildIndicioLegalStatusesUseCase,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.legal_status import LegalStatusCatalog
from parcel_intel.domain.legal_width import LegalWidthCatalog
from parcel_intel.domain.published_legal_status import LivestockTrailPiece

OUT_OF_SCOPE = "99999"


class FakePieces:
    """`LivestockTrailPiecesPort`: devuelve `pieces` o lanza `error`; cuenta las lecturas."""

    def __init__(
        self, pieces: Iterable[LivestockTrailPiece] = (), error: Exception | None = None
    ) -> None:
        self._pieces = tuple(pieces)
        self._error = error
        self.calls: list[str] = []

    def get_pieces(self, municipality_code: str) -> tuple[LivestockTrailPiece, ...]:
        self.calls.append(municipality_code)
        if self._error is not None:
            raise self._error
        return self._pieces


class FakeStatusCatalog:
    """`LegalStatusCatalogPort` en memoria: un catálogo, None o una excepción por municipio."""

    def __init__(
        self, catalogs: Mapping[str, LegalStatusCatalog | Exception] | None = None
    ) -> None:
        self._catalogs = dict(catalogs or {})
        self.calls: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalStatusCatalog | None:
        self.calls.append(municipality_code)
        value = self._catalogs.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return value

    def location(self, municipality_code: str) -> str:
        return f"curated/vias_pecuarias/{municipality_code}/estado_juridico.json"


class FakeWidthCatalog:
    """`LegalWidthCatalogPort` en memoria."""

    def __init__(self, catalogs: Mapping[str, LegalWidthCatalog] | None = None) -> None:
        self._catalogs = dict(catalogs or {})

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        return self._catalogs.get(municipality_code)


def pieces_for(
    *reports: MunicipalDiscrepancyReport, municipality: str = OUT_OF_SCOPE
) -> tuple[LivestockTrailPiece, ...]:
    """Una pieza `Vereda` por cada `trail_id` de vías pecuarias de los informes, de un tramo
    de `municipality` (por defecto, fuera del ámbito: «Sin datos de estado jurídico»)."""
    ids: set[str] = set()
    for report in reports:
        for record in report.records:
            discrepancy = record.discrepancy
            if discrepancy.subject.source.kind == "via_pecuaria_oficial":
                ids.add(discrepancy.subject.trail_id)
            if discrepancy.counterpart_source.kind == "via_pecuaria_oficial":
                ids.update(t.trail_id for t in discrepancy.counterpart_trails)
    return tuple(
        LivestockTrailPiece(piece_id, "2804301", "Vereda sintética", "Vereda", municipality)
        for piece_id in sorted(ids)
    )


def legal_statuses_use_case(
    pieces: FakePieces,
    statuses: FakeStatusCatalog | None = None,
    widths: FakeWidthCatalog | None = None,
) -> BuildIndicioLegalStatusesUseCase:
    return BuildIndicioLegalStatusesUseCase(
        pieces,
        AssociateLegalStatusesUseCase(
            statuses or FakeStatusCatalog(), widths or FakeWidthCatalog()
        ),
    )
