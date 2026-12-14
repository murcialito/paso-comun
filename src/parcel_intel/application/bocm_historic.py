"""Casos de uso del BOCM histórico 1983–2008 (historia #807, ADR 0141).

- `CrawlHistoricBulletinsUseCase`: descarga lo que falta, reanuda sin repetir.
- `SurveyHistoricBulletinCacheUseCase`: cobertura y problemas de la caché, sin red.
- `ScreenHistoricBulletinsUseCase`: criba local de páginas, sin texto en la salida.
- `ValidateHistoricFindingsUseCase`: hallazgos curados (formato y cruce con la caché).
"""

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from parcel_intel.domain.bocm_historic import (
    HISTORIC_LICENSE,
    BulletinFailure,
    BulletinPartId,
    BulletinTextRecord,
    CacheProblem,
    HistoricFinding,
    InvalidHistoricFindingError,
    InvalidReviewedFindingError,
    PageCandidate,
    ReviewedFinding,
    YearCoverage,
    bulletin_page_url,
    current_failures,
    finding_cache_problem,
    guessed_pdf_urls,
    issues_in_index_page,
    not_located_lines,
    parse_bulletin_slug,
    parse_findings,
    parse_reviewed,
    part_ids,
    pdf_links_in_bulletin_page,
    screen_page,
)
from parcel_intel.ports.bocm_historic import (
    BulletinPdfReader,
    BulletinSiteError,
    HistoricBulletinCache,
    HistoricBulletinCacheError,
    HistoricBulletinSite,
    HistoricFindingsSource,
    PageCandidateSink,
    PdfNotFoundError,
    UnreadablePdfError,
)


@dataclass(frozen=True)
class CrawlReport:
    issues_pending: int
    parts_requested: int
    parts_read: int
    parts_failed: int
    issues_done_now: int


class CrawlHistoricBulletinsUseCase:
    def __init__(
        self,
        site: HistoricBulletinSite,
        reader: BulletinPdfReader,
        cache: HistoricBulletinCache,
        today: Callable[[], date],
    ) -> None:
        self._site = site
        self._reader = reader
        self._cache = cache
        self._today = today

    def execute(self, from_year: int, to_year: int, retry_only: bool = False) -> CrawlReport:
        day = self._today()
        done = self._cache.issues_done()
        with_failure = {
            f.issue for f in current_failures(self._cache.failure_log(), done, self._cache.has_part)
        }
        pending = 0
        requested = read = failed = done_now = 0
        for year in range(from_year, to_year + 1):
            for issue in self._issues_of_year(year):
                if issue in done or (retry_only and issue not in with_failure):
                    continue
                pending += 1
                outcome = self._crawl_issue(issue, day)
                requested += outcome[0]
                read += outcome[1]
                failed += outcome[2]
                if outcome[3]:
                    self._cache.mark_done(issue)
                    done_now += 1
        return CrawlReport(pending, requested, read, failed, done_now)

    def _issues_of_year(self, year: int) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        page = 0
        while True:
            new = [
                slug
                for slug in issues_in_index_page(self._site.index_page(year, page))
                if slug not in seen
            ]
            if not new:
                break
            seen.update(dict.fromkeys(new))
            page += 1
        return tuple(slug for slug in seen if parse_bulletin_slug(slug).year == year)

    def _crawl_issue(self, issue: str, day: date) -> tuple[int, int, int, bool]:
        """(partes pedidas, leídas, fallidas, boletín completo)."""
        try:
            html = self._site.bulletin_page(issue)
        except BulletinSiteError as exc:
            reason = f"otro: pagina del boletin: {_reason(exc)}"
            self._cache.record_failure(issue, bulletin_page_url(issue), reason)
            return 0, 0, 1, False
        links = pdf_links_in_bulletin_page(html)
        if links:
            parts: list[tuple[BulletinPartId, tuple[str, ...]]] = [
                (part, (url,)) for part, url in zip(part_ids(issue, len(links)), links, strict=True)
            ]
        else:
            parts = [(issue, guessed_pdf_urls(parse_bulletin_slug(issue)))]
        requested = read = failed = 0
        complete = True
        for part_id, urls in parts:
            if self._cache.has_part(part_id):
                continue
            requested += 1
            if self._crawl_part(part_id, urls, day):
                read += 1
            else:
                failed += 1
                complete = False
        return requested, read, failed, complete

    def _crawl_part(self, part_id: BulletinPartId, urls: tuple[str, ...], day: date) -> bool:
        for url in urls:
            try:
                data = self._site.pdf(url)
            except PdfNotFoundError:
                continue
            except BulletinSiteError as exc:
                self._cache.record_failure(part_id, url, f"otro: {_reason(exc)}")
                return False
            try:
                pages = self._reader.pages(data)
            except UnreadablePdfError as exc:
                self._cache.record_failure(part_id, url, f"pdf_ilegible: {_reason(exc)}")
                return False
            record = BulletinTextRecord(
                slug=parse_bulletin_slug(part_id),
                pdf_url=url,
                retrieved_on=day,
                sha256_pdf=hashlib.sha256(data).hexdigest(),
                pages=len(pages),
                license=HISTORIC_LICENSE,
                extractor=self._reader.name,
            )
            try:
                self._cache.save_part(record, data, pages)
            except HistoricBulletinCacheError as exc:
                self._cache.record_failure(part_id, url, f"otro: cache: {_reason(exc)}")
                return False
            return True
        last = urls[-1] if urls else "-"
        what = "404 en todos los nombres" if len(urls) > 1 else "404"
        self._cache.record_failure(part_id, last, f"no_encontrado: {what}")
        return False


def _reason(exc: BaseException) -> str:
    text = str(exc).replace("\t", " ").replace("\n", " ").strip()
    return text or type(exc).__name__


@dataclass(frozen=True)
class CacheSurvey:
    coverage: tuple[YearCoverage, ...]
    problems: tuple[CacheProblem, ...]

    @property
    def current_failures(self) -> tuple[BulletinFailure, ...]:
        return tuple(f for year in self.coverage for f in year.failures)


class SurveyHistoricBulletinCacheUseCase:
    def __init__(self, cache: HistoricBulletinCache) -> None:
        self._cache = cache

    def execute(self, from_year: int, to_year: int, check_files: bool = True) -> CacheSurvey:
        """Cobertura por año; con `check_files`, también los problemas de cada fichero
        (lee todo el texto para contar páginas)."""
        done = self._cache.issues_done()
        failures = current_failures(self._cache.failure_log(), done, self._cache.has_part)
        coverage: list[YearCoverage] = []
        problems: list[CacheProblem] = []
        for year in range(from_year, to_year + 1):
            records = self._cache.text_records(year)
            coverage.append(
                YearCoverage(
                    year=year,
                    issues_done=sum(1 for issue in done if _year_of(issue) == year),
                    text_parts=len(records),
                    pages=sum(record.pages for record in records),
                    failures=tuple(f for f in failures if _year_of(f.issue) == year),
                )
            )
            if check_files:
                problems.extend(self._cache.problems(year))
        return CacheSurvey(tuple(coverage), tuple(problems))


def _year_of(issue: str) -> int | None:
    try:
        return parse_bulletin_slug(issue).year
    except ValueError:
        return None


class ScreenHistoricBulletinsUseCase:
    def __init__(self, cache: HistoricBulletinCache, sink: PageCandidateSink) -> None:
        self._cache = cache
        self._sink = sink

    def execute(
        self, from_year: int, to_year: int, municipalities: Iterable[str]
    ) -> tuple[Path, int]:
        wanted = frozenset(municipalities)
        candidates: list[PageCandidate] = []
        for year in range(from_year, to_year + 1):
            for record in self._cache.text_records(year):
                pages = self._cache.pages(record.slug.part_id)
                for number, text in enumerate(pages, start=1):
                    candidate = screen_page(record, number, text, wanted)
                    if candidate is not None:
                        candidates.append(candidate)
        candidates.sort(key=lambda c: (c.part_id, c.page))
        return self._sink.write(candidates), len(candidates)


@dataclass(frozen=True)
class FindingsValidation:
    findings: tuple[HistoricFinding, ...]
    errors: tuple[str, ...]
    not_located: tuple[str, ...]  # vacío con --solo-formato (no hay cobertura)
    reviewed: tuple[ReviewedFinding, ...] = ()


class ValidateHistoricFindingsUseCase:
    def __init__(
        self,
        source: HistoricFindingsSource,
        cache: HistoricBulletinCache | None,
        years: tuple[int, int] = (1983, 2008),
        reviewed_source: HistoricFindingsSource | None = None,
    ) -> None:
        self._source = source
        self._cache = cache
        self._years = years
        self._reviewed_source = reviewed_source

    def execute(self) -> FindingsValidation:
        try:
            findings = parse_findings(self._source.load())
        except InvalidHistoricFindingError as exc:
            return FindingsValidation((), (str(exc),), ())
        reviewed: tuple[ReviewedFinding, ...] = ()
        if self._reviewed_source is not None:
            try:
                reviewed = parse_reviewed(self._reviewed_source.load(), findings)
            except InvalidReviewedFindingError as exc:
                return FindingsValidation(findings, (str(exc),), ())
        if self._cache is None:
            return FindingsValidation(findings, (), (), reviewed)
        errors = [
            problem
            for position, finding in enumerate(findings)
            if (
                problem := finding_cache_problem(
                    position, finding, self._cache.record(finding.part_id)
                )
            )
            is not None
        ]
        by_id = {f.finding_id: f for f in findings}
        for position, item in enumerate(reviewed):
            finding = by_id[item.finding_id]
            problem = finding_cache_problem(position, finding, self._cache.record(finding.part_id))
            if problem is not None:
                errors.append(problem.replace("hallazgos[", "revisados[", 1))
        survey = SurveyHistoricBulletinCacheUseCase(self._cache).execute(
            *self._years, check_files=False
        )
        return FindingsValidation(
            findings, tuple(errors), not_located_lines(findings, survey.coverage), reviewed
        )
