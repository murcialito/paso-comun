"""Casos de uso del BOCM histórico con dobles en memoria (historia #807)."""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.application.bocm_historic import (
    CrawlHistoricBulletinsUseCase,
    ScreenHistoricBulletinsUseCase,
    ValidateHistoricFindingsUseCase,
)
from parcel_intel.domain.bocm_historic import (
    BulletinPartId,
    BulletinTextRecord,
    CacheProblem,
    PageCandidate,
)
from parcel_intel.ports.bocm_historic import (
    BulletinSiteError,
    HistoricBulletinCacheError,
    PdfNotFoundError,
    UnreadablePdfError,
)

ROOT = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1901/01/05"
ISSUE = "bocm-19010105-3"


class FakeSite:
    def __init__(self, pages: dict[str, str], pdfs: dict[str, bytes | Exception]) -> None:
        self.pages = pages
        self.pdfs = pdfs
        self.requested: list[str] = []

    def index_page(self, year: int, page: int) -> str:
        return f'<a href="/boletin/{ISSUE}">x</a>' if page == 0 else ""

    def bulletin_page(self, issue: str) -> str:
        self.requested.append(issue)
        if issue not in self.pages:
            raise BulletinSiteError("HTTP 500 tras 3 intentos")
        return self.pages[issue]

    def pdf(self, url: str) -> bytes:
        self.requested.append(url)
        result = self.pdfs.get(url, PdfNotFoundError("404"))
        if isinstance(result, Exception):
            raise result
        return result


class FakeReader:
    name = "lector 1"

    def pages(self, data: bytes) -> tuple[str, ...]:
        if data == b"roto":
            raise UnreadablePdfError("PdfReadError")
        return (data.decode(),)


class MemoryCache:
    def __init__(self, fail_save: bool = False) -> None:
        self.saved: dict[BulletinPartId, tuple[BulletinTextRecord, tuple[str, ...]]] = {}
        self.done: list[str] = []
        self.failures: list[tuple[str, str]] = []
        self.fail_save = fail_save

    def issues_done(self) -> frozenset[str]:
        return frozenset(self.done)

    def failure_log(self) -> tuple[tuple[str, str], ...]:
        return tuple(self.failures)

    def has_part(self, part_id: BulletinPartId) -> bool:
        return part_id in self.saved

    def record(self, part_id: BulletinPartId) -> BulletinTextRecord | None:
        return self.saved[part_id][0] if part_id in self.saved else None

    def save_part(self, record: BulletinTextRecord, pdf: bytes, pages: tuple[str, ...]) -> None:
        if self.fail_save:
            raise HistoricBulletinCacheError("ya existe")
        self.saved[record.slug.part_id] = (record, pages)

    def mark_done(self, issue: str) -> None:
        self.done.append(issue)

    def record_failure(self, part_id: BulletinPartId, url: str, reason: str) -> None:
        self.failures.append((part_id, reason))

    def text_records(self, year: int) -> tuple[BulletinTextRecord, ...]:
        return tuple(record for record, _ in self.saved.values())

    def pages(self, part_id: BulletinPartId) -> tuple[str, ...]:
        return self.saved[part_id][1]

    def problems(self, year: int) -> tuple[CacheProblem, ...]:
        return ()


def _crawl(site: FakeSite, cache: MemoryCache, retry: bool = False) -> None:
    CrawlHistoricBulletinsUseCase(site, FakeReader(), cache, lambda: date(2026, 12, 14)).execute(
        1901, 1901, retry_only=retry
    )


def test_nombres_adivinados_hasta_el_primero_que_existe() -> None:
    site = FakeSite({ISSUE: "<html></html>"}, {f"{ROOT}/300.pdf": b"texto"})
    cache = MemoryCache()
    _crawl(site, cache)
    assert site.requested == [
        ISSUE,
        f"{ROOT}/00300.pdf",
        f"{ROOT}/00300.PDF",
        f"{ROOT}/300.pdf",
    ]
    record, pages = cache.saved[ISSUE]
    assert record.pdf_url == f"{ROOT}/300.pdf" and record.extractor == "lector 1"
    assert pages == ("texto",)
    assert cache.done == [ISSUE]


def test_fallo_de_pagina_ilegible_y_de_caché_quedan_registrados() -> None:
    cache = MemoryCache()
    _crawl(FakeSite({}, {}), cache)
    assert cache.failures[0][1].startswith("otro: pagina del boletin")
    links = f'<a href="{ROOT}/00300.pdf">a</a>'
    cache = MemoryCache()
    _crawl(FakeSite({ISSUE: links}, {f"{ROOT}/00300.pdf": b"roto"}), cache)
    assert cache.failures == [(ISSUE, "pdf_ilegible: PdfReadError")]
    cache = MemoryCache(fail_save=True)
    _crawl(FakeSite({ISSUE: links}, {f"{ROOT}/00300.pdf": b"ok"}), cache)
    assert cache.failures[0][1].startswith("otro: cache")
    assert cache.done == []


def test_reintentar_solo_boletines_con_fallo_vigente() -> None:
    site = FakeSite({ISSUE: "<html></html>"}, {})
    cache = MemoryCache()
    _crawl(site, cache, retry=True)
    assert site.requested == []
    cache.failures.append((ISSUE, "404"))
    _crawl(site, cache, retry=True)
    assert site.requested[0] == ISSUE


class ListSink:
    def __init__(self) -> None:
        self.written: list[PageCandidate] = []

    def write(self, candidates: Sequence[PageCandidate]) -> Path:
        self.written = list(candidates)
        return Path("x")


def test_criba_ordena_por_parte_y_pagina() -> None:
    cache = MemoryCache()
    site = FakeSite(
        {ISSUE: f'<a href="{ROOT}/00300.pdf">a</a><a href="{ROOT}/00300b.pdf">b</a>'},
        {f"{ROOT}/00300.pdf": b"cordel de Valdelaguna", f"{ROOT}/00300b.pdf": b"vereda deslinde"},
    )
    _crawl(site, cache)
    sink = ListSink()
    _, count = ScreenHistoricBulletinsUseCase(cache, sink).execute(1901, 1901, ["28157"])
    assert count == 2
    assert [(c.part_id, c.municipalities) for c in sink.written] == [
        (ISSUE, ("28157",)),
        (f"{ISSUE}-p1", ()),
    ]


class Source:
    def __init__(self, raw: object) -> None:
        self.raw = raw

    def load(self) -> object:
        return self.raw


def test_validar_formato_devuelve_el_error_sin_valor() -> None:
    result = ValidateHistoricFindingsUseCase(Source({"formato": "SECRETO"}), None).execute()
    assert result.errors and "SECRETO" not in result.errors[0]
    assert result.not_located == ()
