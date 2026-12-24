"""Comandos del BOCM histórico 1983–2008 (historia #807, ADR 0141). Internos: nada se publica.

- `bocm-historico`: el único que abre red; descarga lo que falta y reanuda sin repetir.
- `bocm-historico-estado`: cobertura y problemas de la caché, sin red.
- `bocm-historico-criba`: páginas candidatas a `data/derived/`, sin texto, sin red.
- `bocm-historico-validar`: hallazgos curados y su revisión (`--solo-formato` sin caché, es lo
  de CI).
"""

import argparse
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import requests

from parcel_intel.adapters.bocm_historico.cache_files import (
    DEFAULT_CACHE_ROOT,
    BocmHistoricCacheFiles,
)
from parcel_intel.adapters.bocm_historico.candidates_files import (
    DEFAULT_CANDIDATES_PATH,
    JsonlPageCandidateFile,
)
from parcel_intel.adapters.bocm_historico.findings_files import (
    DEFAULT_FINDINGS_PATH,
    DEFAULT_REVIEWED_PATH,
    JsonHistoricFindingsFile,
    JsonHistoricReviewedFile,
)
from parcel_intel.adapters.bocm_historico.pdf_reader import PypdfBulletinReader
from parcel_intel.adapters.bocm_historico.site import BocmHistoricSite, HttpGet
from parcel_intel.application.bocm_historic import (
    CacheSurvey,
    CrawlHistoricBulletinsUseCase,
    ScreenHistoricBulletinsUseCase,
    SurveyHistoricBulletinCacheUseCase,
    ValidateHistoricFindingsUseCase,
)
from parcel_intel.domain.bocm_historic import FAILURE_KINDS
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES, SCOPE_MUNICIPALITY_CODES
from parcel_intel.ports.bocm_historic import HistoricFindingsFileError

FIRST_YEAR = 1983
LAST_YEAR = 2008
_PROTECTED_OUTPUTS = ("curated", "site")


def _network() -> tuple[HttpGet, Callable[[], float], Callable[[float], None]]:
    """Red, reloj y pausa reales; los tests lo sustituyen."""
    return requests.get, time.monotonic, time.sleep


def _today() -> date:
    return date.today()


def _bocm_historico(args: argparse.Namespace) -> int:
    if args.desde > args.hasta:
        print("--desde no puede ser posterior a --hasta", file=sys.stderr)
        return 1
    http_get, monotonic, sleep = _network()
    cache = BocmHistoricCacheFiles(args.raiz)
    site = BocmHistoricSite(http_get, args.raiz, monotonic, sleep, _today)
    report = CrawlHistoricBulletinsUseCase(site, PypdfBulletinReader(), cache, _today).execute(
        args.desde, args.hasta, retry_only=args.reintentar
    )
    print(
        f"bocm-historico {args.desde}–{args.hasta}: {report.issues_pending} boletines "
        f"pendientes, {report.parts_requested} partes pedidas, {report.parts_read} leídas, "
        f"{report.parts_failed} con fallo, {report.issues_done_now} boletines completados"
    )
    survey = SurveyHistoricBulletinCacheUseCase(cache).execute(
        args.desde, args.hasta, check_files=False
    )
    current = survey.current_failures
    if current:
        print(
            f"{len(current)} partes con fallo vigente en el rango (ver recorrido/fallos.txt; "
            "--reintentar las vuelve a pedir)",
            file=sys.stderr,
        )
        return 1
    return 0


def _print_survey(survey: CacheSurvey, detail: bool) -> None:
    for year in survey.coverage:
        by_kind = ", ".join(
            f"{kind} {sum(1 for f in year.failures if f.kind == kind)}" for kind in FAILURE_KINDS
        )
        print(
            f"{year.year}: {year.issues_done} boletines hechos, {year.text_parts} textos, "
            f"{year.pages} páginas; fallos vigentes: {by_kind}"
        )
        if detail:
            for failure in year.failures:
                print(f"  {failure.part_id}: {failure.kind}")
    total = survey.coverage
    print(
        f"total: {sum(y.issues_done for y in total)} boletines hechos, "
        f"{sum(y.text_parts for y in total)} textos, {sum(y.pages for y in total)} páginas, "
        f"{len(survey.current_failures)} fallos vigentes"
    )


def _bocm_historico_estado(args: argparse.Namespace) -> int:
    cache = BocmHistoricCacheFiles(args.raiz)
    survey = SurveyHistoricBulletinCacheUseCase(cache).execute(args.desde, args.hasta)
    _print_survey(survey, args.detalle)
    for problem in survey.problems:
        print(f"problema: {problem.path}: {problem.reason}", file=sys.stderr)
    if survey.problems:
        print(f"{len(survey.problems)} problemas en la caché", file=sys.stderr)
        return 1
    return 0


def _under_protected(path: Path) -> bool:
    try:
        parts = path.resolve().relative_to(Path.cwd().resolve()).parts
    except ValueError:
        return False
    return bool(parts) and parts[0] in _PROTECTED_OUTPUTS


def _bocm_historico_criba(args: argparse.Namespace) -> int:
    if _under_protected(args.salida):
        print("--salida no puede estar bajo curated/ ni site/: es interna", file=sys.stderr)
        return 1
    unknown = [code for code in args.municipio if code not in SCOPE_MUNICIPALITY_CODES]
    if unknown:
        print("--municipio: código INE fuera del ámbito", file=sys.stderr)
        return 1
    municipalities = args.municipio or list(HITO_MUNICIPALITY_CODES)
    use_case = ScreenHistoricBulletinsUseCase(
        BocmHistoricCacheFiles(args.raiz), JsonlPageCandidateFile(args.salida)
    )
    path, count = use_case.execute(args.desde, args.hasta, municipalities)
    print(f"bocm-historico-criba: {count} páginas candidatas en {path}")
    return 0


def _bocm_historico_validar(args: argparse.Namespace) -> int:
    cache = None if args.solo_formato else BocmHistoricCacheFiles(args.raiz)
    use_case = ValidateHistoricFindingsUseCase(
        JsonHistoricFindingsFile(args.fichero),
        cache,
        (args.desde, args.hasta),
        JsonHistoricReviewedFile(args.revisados),
    )
    try:
        result = use_case.execute()
    except HistoricFindingsFileError as exc:
        print(f"bocm-historico-validar: {exc}", file=sys.stderr)
        return 1
    for error in result.errors:
        print(f"error: {error}", file=sys.stderr)
    if result.errors:
        return 1
    print(
        f"bocm-historico-validar: {len(result.findings)} hallazgos válidos, "
        f"{len(result.reviewed)} revisados"
    )
    for line in result.not_located:
        print(line)
    return 0


def _add_range(parser: argparse.ArgumentParser, required: bool) -> None:
    if required:
        parser.add_argument("--desde", type=int, required=True, help="Primer año")
        parser.add_argument("--hasta", type=int, required=True, help="Último año")
    else:
        parser.add_argument("--desde", type=int, default=FIRST_YEAR, help="Primer año")
        parser.add_argument("--hasta", type=int, default=LAST_YEAR, help="Último año")


def _add_root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--raiz",
        type=Path,
        default=DEFAULT_CACHE_ROOT,
        help="Caché del BOCM histórico (texto, PDF, recorrido, índice y páginas)",
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    crawl = subparsers.add_parser(
        "bocm-historico",
        help="Descargar del BOCM los boletines completos de 1983–2008 que faltan en la caché "
        "(historia #807, ADR 0141). Interno; una petición cada 10 s como mínimo, nunca dos a la "
        "vez. Sale con 1 si queda algún fallo vigente en el rango",
    )
    _add_root(crawl)
    _add_range(crawl, required=True)
    crawl.add_argument(
        "--reintentar",
        action="store_true",
        help="Solo los boletines con algún fallo vigente; no repite las partes ya leídas",
    )
    crawl.set_defaults(func=_bocm_historico)

    status = subparsers.add_parser(
        "bocm-historico-estado",
        help="Cobertura de la caché del BOCM histórico por año (boletines, textos, páginas, "
        "fallos vigentes por clase) y problemas de procedencia. Sin red; 1 si hay problemas",
    )
    _add_root(status)
    _add_range(status, required=False)
    status.add_argument("--detalle", action="store_true", help="Lista las partes con fallo")
    status.set_defaults(func=_bocm_historico_estado)

    screen = subparsers.add_parser(
        "bocm-historico-criba",
        help="Páginas del texto cacheado con término de vía pecuaria y (municipio o acto), sin "
        "copiar texto. Sin red; determinista",
    )
    _add_root(screen)
    _add_range(screen, required=False)
    screen.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE del ámbito (repetible); por defecto, los 7",
    )
    screen.add_argument("--salida", type=Path, default=DEFAULT_CANDIDATES_PATH)
    screen.set_defaults(func=_bocm_historico_criba)

    validate = subparsers.add_parser(
        "bocm-historico-validar",
        help="Validar curated/bocm_historico/hallazgos.json (bocm_hallazgos@1) y cruzarlo con "
        "la caché; dice qué actos de fondo no se localizaron. Sin red",
    )
    validate.add_argument("--fichero", type=Path, default=DEFAULT_FINDINGS_PATH)
    validate.add_argument(
        "--revisados",
        type=Path,
        default=DEFAULT_REVIEWED_PATH,
        help="curated/bocm_historico/revisados.json (id y huella de cada hallazgo revisado)",
    )
    _add_root(validate)
    _add_range(validate, required=False)
    validate.add_argument(
        "--solo-formato",
        action="store_true",
        help="Valida el formato sin caché (es lo que corre en CI)",
    )
    validate.set_defaults(func=_bocm_historico_validar)
