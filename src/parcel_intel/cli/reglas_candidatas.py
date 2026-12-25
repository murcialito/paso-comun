"""`candidatas-reglas` — reglas candidatas aprendidas de las decisiones de revisión de indicios
(historia #1048, ADR de #1041). Interno y local: no se publica, no usa red, LLM ni reloj y no
escribe nada fuera de `data/derived/`. Se niega con `CI` o `GITHUB_ACTIONS` definidas, antes de
leer nada. Composition root: el único sitio donde se instancian los adapters.
"""

import argparse
import os
import sys
from fractions import Fraction
from pathlib import Path

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.adapters.rule_candidates.report_writer import (
    DEFAULT_REPORT_PATH,
    RuleCandidateReportFile,
)
from parcel_intel.application.list_indicio_reviews import ListIndicioReviewsUseCase
from parcel_intel.application.mine_rule_candidates import (
    MineRuleCandidatesUseCase,
    MiningBatch,
    MiningSummary,
)
from parcel_intel.domain.rule_mining import (
    DEFAULT_MAXIMUM,
    DEFAULT_MIN_PRECISION,
    DEFAULT_MIN_SUPPORT,
    MiningThresholds,
    RuleMiningError,
)
from parcel_intel.domain.scope import batch_codes, published_codes
from parcel_intel.ports.errors import IndicioReviewFileError, RuleCandidateReportWriteError

ENTRY_NAME = "actual"
REFUSAL = "candidatas-reglas solo lo lanza el fundador desde su terminal; se niega con CI definida"
PROTECTED_OUTPUT = "--salida no puede estar bajo site/ ni curated/: el informe es interno"


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("debe ser un entero mayor o igual que 1") from error
    if number < 1:
        raise argparse.ArgumentTypeError("debe ser un entero mayor o igual que 1")
    return number


def _precision(value: str) -> Fraction:
    try:
        number = Fraction(value)
    except (ValueError, ZeroDivisionError) as error:
        raise argparse.ArgumentTypeError(
            "debe ser un número mayor que 0 y menor o igual que 1"
        ) from error
    if not 0 < number <= 1:
        raise argparse.ArgumentTypeError("debe ser un número mayor que 0 y menor o igual que 1")
    return number


def _under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return False
    return True


def output_is_protected(salida: Path, publicado: Path, curated: Path) -> bool:
    """La salida, ya resuelta (`..` y enlaces simbólicos incluidos), cae bajo `site/` o
    `curated/` de la raíz del repositorio (la carpeta de trabajo) o bajo lo que se lee."""
    resolved = salida.resolve()
    root = Path.cwd()
    protected = (root / "site", root / "curated", publicado, curated)
    return any(_under(resolved, folder) for folder in protected)


def _scope_codes(args: argparse.Namespace) -> list[str]:
    codes: list[str] = list(published_codes()) if args.ambito else []
    for tanda in getattr(args, "tanda", []):
        codes.extend(batch_codes(tanda))
    codes.extend(args.municipio)
    return list(dict.fromkeys(codes))


def _print_summary(summary: MiningSummary, salida: Path) -> None:
    for name, accounting in summary.accounting:
        classes = " ".join(f"{key}={value}" for key, value in accounting.classes().items())
        print(f"decisiones {name}: leidas={accounting.read} {classes}")
    for objective in summary.objectives:
        reason = f" ({objective.empty_reason})" if objective.empty_reason else ""
        print(
            f"objetivo {objective.target}: casos={objective.cases} resto={objective.rest} "
            f"candidatas={objective.proposed}{reason}"
        )
    for evaluation in summary.rules:
        reason = f" ({evaluation.reason})" if evaluation.reason else ""
        print(f"regla {evaluation.rule.method} {evaluation.entry}: {evaluation.result}{reason}")
    print(f"informe: {salida}")


def _candidatas_reglas(args: argparse.Namespace) -> int:
    from parcel_intel.cli.main import PRIVATE_DATA_ENV_GUARD  # perezoso: main nos importa

    if any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(REFUSAL, file=sys.stderr)
        return 1
    if output_is_protected(args.salida, args.publicado, args.curated):
        print(PROTECTED_OUTPUT, file=sys.stderr)
        return 1
    codes = _scope_codes(args)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    batch = MiningBatch(
        name=ENTRY_NAME,
        municipalities=tuple(codes),
        listing=ListIndicioReviewsUseCase(
            RevisableIndicioFileReader(args.publicado, args.revisables),
            CuratedIndicioReviewFiles(args.curated, args.revisoras),
        ),
        reviews=CuratedIndicioReviewFiles(args.curated, args.revisoras),
    )
    use_case = MineRuleCandidatesUseCase([batch], RuleCandidateReportFile(args.salida))
    try:
        thresholds = MiningThresholds(args.soporte_minimo, args.precision_minima, args.maximo)
        summary = use_case.execute(thresholds)
    except (RuleMiningError, RuleCandidateReportWriteError, IndicioReviewFileError) as error:
        print(f"candidatas-reglas: {getattr(error, 'detail', error)}", file=sys.stderr)
        return 1
    _print_summary(summary, args.salida)
    return 0


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "candidatas-reglas",
        help="Condiciones candidatas (hasta dos señales) que separan los rechazos de las "
        "aprobaciones de indicios, con sus recuentos (historia #1048, ADR de #1041). Interno, "
        "local y sin LLM; solo lee; escribe un informe en data/derived/. Se niega con CI",
    )
    parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla el comando",
    )
    parser.add_argument(
        "--ambito", action="store_true", help="Los municipios de las tandas publicadas"
    )
    parser.add_argument("--curated", type=Path, default=Path("curated/indicios"))
    parser.add_argument("--revisoras", type=Path, default=Path("curated/candidatos/revisoras.json"))
    parser.add_argument("--publicado", type=Path, default=Path("site/datos"))
    parser.add_argument(
        "--revisables", type=Path, default=Path("data/derived/discrepancias/revisables")
    )
    parser.add_argument(
        "--salida",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Informe interno; no admite site/ ni curated/",
    )
    parser.add_argument(
        "--soporte-minimo",
        type=_positive_int,
        default=DEFAULT_MIN_SUPPORT,
        help="Casos del objetivo que una condición debe cubrir (entero >= 1; defecto 5)",
    )
    parser.add_argument(
        "--precision-minima",
        type=_precision,
        default=DEFAULT_MIN_PRECISION,
        help="Precisión mínima de una condición, 0 < p <= 1 (defecto 0.75)",
    )
    parser.add_argument(
        "--maximo",
        type=_positive_int,
        default=DEFAULT_MAXIMUM,
        help="Tope de candidatas por objetivo (defecto 20)",
    )
    parser.set_defaults(func=_candidatas_reglas)
