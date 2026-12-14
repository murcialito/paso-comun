"""Ports del BOCM histórico 1983–2008 (historia #807, ADR 0141)."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from parcel_intel.domain.bocm_historic import (
    BulletinPartId,
    BulletinTextRecord,
    CacheProblem,
    PageCandidate,
)


class BulletinSiteError(Exception):
    """El BOCM no respondió bien tras los reintentos (motivo sin datos del boletín)."""


class PdfNotFoundError(BulletinSiteError):
    """El PDF pedido da 404."""


class UnreadablePdfError(Exception):
    """El PDF no se puede leer; el motivo es el nombre de la clase de error del lector."""


class HistoricBulletinCacheError(Exception):
    """La caché del BOCM histórico no admite la escritura (p. ej. el fichero ya existe)."""


class HistoricFindingsFileError(Exception):
    """El fichero de hallazgos no existe o no es JSON."""


class HistoricBulletinSite(Protocol):
    """Red del BOCM, con el limitador único dentro del adapter."""

    def index_page(self, year: int, page: int) -> str:
        """HTML del índice del año; cacheado."""
        ...

    def bulletin_page(self, issue: str) -> str:
        """HTML de la página del boletín; cacheado."""
        ...

    def pdf(self, url: str) -> bytes:
        """PDF del boletín; `PdfNotFoundError` si 404."""
        ...


class BulletinPdfReader(Protocol):
    def pages(self, data: bytes) -> tuple[str, ...]:
        """Texto por página; `UnreadablePdfError` si no se puede leer."""
        ...

    @property
    def name(self) -> str:
        """Nombre y versión del extractor, p. ej. «pypdf 7.3.1»."""
        ...


class HistoricBulletinCache(Protocol):
    def issues_done(self) -> frozenset[str]: ...

    def failure_log(self) -> tuple[tuple[str, str], ...]:
        """(parte, motivo) de `recorrido/fallos*.txt`, por nombre de fichero y línea."""
        ...

    def has_part(self, part_id: BulletinPartId) -> bool:
        """La parte tiene `.procedencia.json`."""
        ...

    def record(self, part_id: BulletinPartId) -> BulletinTextRecord | None: ...

    def save_part(self, record: BulletinTextRecord, pdf: bytes, pages: tuple[str, ...]) -> None:
        """PDF, texto y procedencia (la última); nunca sobrescribe."""
        ...

    def mark_done(self, issue: str) -> None: ...

    def record_failure(self, part_id: BulletinPartId, url: str, reason: str) -> None: ...

    def text_records(self, year: int) -> tuple[BulletinTextRecord, ...]:
        """Procedencias válidas del año, ordenadas por parte."""
        ...

    def pages(self, part_id: BulletinPartId) -> tuple[str, ...]: ...

    def problems(self, year: int) -> tuple[CacheProblem, ...]: ...


class HistoricFindingsSource(Protocol):
    def load(self) -> object: ...


class PageCandidateSink(Protocol):
    def write(self, candidates: Sequence[PageCandidate]) -> Path: ...
