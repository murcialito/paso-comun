"""BOCM histórico 1983–2008: boletines completos como fuente interna (historia #807, ADR 0141).

Todo lo de aquí es lógica pura: slugs y partes de boletín, enlaces de las páginas del BOCM,
cobertura de la caché, criba de páginas por listas cerradas y validación de los hallazgos
curados (solo metadatos, sin texto del BOCM ni particulares). El texto y los PDF son de uso
interno (`Redistribution.INTERNAL_ONLY`): nada de este módulo los copia fuera de la caché.
"""

import hashlib
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal, get_args

from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES
from parcel_intel.domain.legal_status import BOCM_LICENSE
from parcel_intel.domain.legal_status import HISTORIC_SOURCE as BOCM_HISTORIC_SOURCE
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.public_card import banned_words_in

BOCM_SITE = "https://www.bocm.es"
PDF_DIRECTORY = f"{BOCM_SITE}/boletin/CM_Boletin_BOCM/"
HISTORIC_SOURCE = BOCM_HISTORIC_SOURCE
HISTORIC_LICENSE = BOCM_LICENSE
INTERNAL_REDISTRIBUTION = "interna"
PAGE_SEPARATOR = "\n\f\n"

BulletinPartId = str
"""`bocm-AAAAMMDD-[supl-K-]N`, con sufijo `-pJ` (J>=1) en las partes que no son la primera."""

_SLUG_RE = re.compile(
    r"bocm-(?P<y>\d{4})(?P<m>\d{2})(?P<d>\d{2})-(?:supl-(?P<supl>\d+)-)?(?P<num>[1-9]\d*)"
    r"(?:-p(?P<part>[1-9]\d*))?"
)
_ISSUE_HREF_RE = re.compile(r'href="/boletin/(bocm-\d{8}-(?:supl-\d+-)?[1-9]\d*)"')
_PDF_HREF_RE = re.compile(
    r'href="((?:https://www\.bocm\.es)?/boletin/CM_Boletin_BOCM/[^"]+\.pdf)"', re.IGNORECASE
)
_EXCLUDED_PDF_RE = re.compile(r"sumario|/i\.pdf$", re.IGNORECASE)


@dataclass(frozen=True)
class BulletinSlug:
    """Boletín (o parte de un boletín) del BOCM identificado por su slug."""

    issue: str  # slug del boletín sin parte
    published_on: date
    number: int
    supplement: int  # 0 si no es suplemento (o «supl-0», que el BOCM también usa)
    part: int  # 0 = primera; J del sufijo -pJ

    @property
    def part_id(self) -> BulletinPartId:
        return self.issue if self.part == 0 else f"{self.issue}-p{self.part}"

    @property
    def year(self) -> int:
        return self.published_on.year


def parse_bulletin_slug(text: str) -> BulletinSlug:
    """Slug de boletín o de parte. `ValueError` sin repetir el valor."""
    match = _SLUG_RE.fullmatch(text)
    if match is None:
        raise ValueError("no es un slug de boletín del BOCM (bocm-AAAAMMDD-[supl-K-]N[-pJ])")
    try:
        published_on = date(int(match["y"]), int(match["m"]), int(match["d"]))
    except ValueError:
        raise ValueError("el slug de boletín no trae una fecha válida") from None
    supplement = int(match["supl"]) if match["supl"] else 0
    number = int(match["num"])
    # El slug del boletín se conserva tal cual (el BOCM usa también «supl-0»).
    issue = text[: match.start("part") - 2] if match["part"] else text
    return BulletinSlug(
        issue=issue,
        published_on=published_on,
        number=number,
        supplement=supplement,
        part=int(match["part"]) if match["part"] else 0,
    )


def issue_of(part_id: BulletinPartId) -> str:
    return parse_bulletin_slug(part_id).issue


def index_page_url(year: int, page: int) -> str:
    return (
        f"{BOCM_SITE}/search-number-year?field_bocm_number="
        f"&field_date_y_hidden%5Byear%5D={year}&page={page}"
    )


def bulletin_page_url(issue: str) -> str:
    return f"{BOCM_SITE}/boletin/{issue}"


def issues_in_index_page(html: str) -> tuple[str, ...]:
    """Slugs de `/boletin/bocm-…` del índice, en orden y sin repetir."""
    return tuple(dict.fromkeys(_ISSUE_HREF_RE.findall(html)))


def pdf_links_in_bulletin_page(html: str) -> tuple[str, ...]:
    """Enlaces a PDF del boletín completo, en orden y sin repetir, sin sumario ni `/i.pdf`.

    La parte J del boletín es el enlace J (la primera, el 0)."""
    links = (
        link if link.startswith("https://") else f"{BOCM_SITE}{link}"
        for link in _PDF_HREF_RE.findall(html)
    )
    return tuple(link for link in dict.fromkeys(links) if _EXCLUDED_PDF_RE.search(link) is None)


def guessed_pdf_urls(slug: BulletinSlug) -> tuple[str, ...]:
    """Nombres adivinados del PDF, solo si la página del boletín no trae enlaces.

    Número con y sin ceros (3 cifras), suplemento a 2 cifras; `.pdf` y `.PDF`."""
    day = slug.published_on
    folder = f"{PDF_DIRECTORY}{day.year:04d}/{day.month:02d}/{day.day:02d}/"
    stems = dict.fromkeys(
        (f"{slug.number:03d}{slug.supplement:02d}", f"{slug.number}{slug.supplement:02d}")
    )
    return tuple(f"{folder}{stem}{ext}" for stem in stems for ext in (".pdf", ".PDF"))


def part_ids(issue: str, n_links: int) -> tuple[BulletinPartId, ...]:
    """`issue`, `issue-p1`, … para un boletín con `n_links` partes."""
    return tuple(issue if j == 0 else f"{issue}-p{j}" for j in range(n_links))


@dataclass(frozen=True)
class BulletinTextRecord:
    """Lo que dice el `.procedencia.json` de una parte."""

    slug: BulletinSlug
    pdf_url: str
    retrieved_on: date
    sha256_pdf: str
    pages: int
    license: str
    extractor: str | None  # "pypdf <versión>"; None en lo heredado


FailureKind = Literal["no_encontrado", "pdf_ilegible", "otro"]
FAILURE_KINDS: tuple[FailureKind, ...] = get_args(FailureKind)

_NOT_FOUND_MARKS = ("no_encontrado", "404", "not found", "sin enlaces")
_UNREADABLE_MARKS = ("pdf_ilegible", "pdfread", "limitreached", "pdfstream", "pypdf")


def classify_failure(reason: str) -> FailureKind:
    lowered = reason.casefold()
    if any(mark in lowered for mark in _NOT_FOUND_MARKS):
        return "no_encontrado"
    if any(mark in lowered for mark in _UNREADABLE_MARKS):
        return "pdf_ilegible"
    return "otro"


@dataclass(frozen=True)
class BulletinFailure:
    issue: str
    part_id: BulletinPartId
    kind: FailureKind


@dataclass(frozen=True)
class YearCoverage:
    year: int
    issues_done: int
    text_parts: int
    pages: int
    failures: tuple[BulletinFailure, ...]  # vigentes


@dataclass(frozen=True)
class CacheProblem:
    """Un fichero de la caché que no cumple: ruta relativa y motivo, nunca valores."""

    path: str
    reason: str


def current_failures(
    failure_log: Iterable[tuple[str, str]],
    issues_done: frozenset[str],
    part_exists: Callable[[BulletinPartId], bool],
) -> tuple[BulletinFailure, ...]:
    """Fallos vigentes: partes del registro cuyo boletín no está hecho y que no tienen
    procedencia; el último motivo por parte. Las líneas sin slug válido se ignoran."""
    last: dict[BulletinPartId, str] = {}
    for part_id, reason in failure_log:
        try:
            slug = parse_bulletin_slug(part_id)
        except ValueError:
            continue
        if slug.issue in issues_done:
            continue
        last.pop(slug.part_id, None)  # el último motivo manda y fija el orden
        last[slug.part_id] = reason
    failures: list[BulletinFailure] = []
    for part_id, reason in last.items():
        if part_exists(part_id):
            continue
        failures.append(BulletinFailure(issue_of(part_id), part_id, classify_failure(reason)))
    return tuple(sorted(failures, key=lambda f: f.part_id))


# --- Criba (CA7) ---------------------------------------------------------------------------


def normalize_page(text: str) -> str:
    """NFKD sin marcas, minúsculas, une guiones de fin de línea (y U+00AD); salto a espacio."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    joined = re.sub(r"[­\-]\s*\n\s*", "", plain)
    return joined.replace("\n", " ")


TRAIL_TERMS: tuple[tuple[str, str], ...] = (
    ("via_pecuaria", r"\bvias? pecuarias?\b"),
    ("canada", r"\bcanadas?\b"),
    ("cordel", r"\bcordel(?:es)?\b"),
    ("vereda", r"\bveredas?\b"),
    ("colada", r"\bcoladas?\b"),
    ("descansadero", r"\bdescansaderos?\b"),
    ("abrevadero", r"\babrevaderos?\b"),
)
"""Términos de vía pecuaria (etiqueta, patrón sobre el texto normalizado)."""

ACT_TERMS: tuple[tuple[str, str], ...] = (
    ("trazado", r"trazado"),
    ("desafectacion", r"desafecta"),
    ("ocupacion", r"ocupacion"),
    ("deslinde", r"deslinde"),
    ("clasificacion", r"clasificacion"),
    ("permuta", r"permuta"),
    ("variacion", r"variacion"),
    ("desvio", r"desvio"),
    ("amojonamiento", r"amojonamiento"),
)
"""Términos de acto (etiqueta, patrón): las listas cerradas del recorrido de 2026-12."""


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


MUNICIPALITY_PATTERNS: Mapping[str, str] = MappingProxyType(
    {entry.ine_code: _plain(entry.name) for entry in CADASTRE_MUNICIPALITIES}
)
"""INE -> nombre normalizado del municipio del ámbito."""

_TRAIL_RES = tuple((label, re.compile(p)) for label, p in TRAIL_TERMS)
_ACT_RES = tuple((label, re.compile(p)) for label, p in ACT_TERMS)
_MUNICIPALITY_RES = MappingProxyType(
    {ine: re.compile(rf"\b{re.escape(name)}\b") for ine, name in MUNICIPALITY_PATTERNS.items()}
)


@dataclass(frozen=True)
class PageCandidate:
    """Página candidata: referencias y etiquetas, nunca texto."""

    part_id: BulletinPartId
    page: int  # desde 1
    pdf_url: str
    municipalities: tuple[str, ...]  # INE
    trail_terms: tuple[str, ...]
    act_terms: tuple[str, ...]


def screen_page(
    record: BulletinTextRecord, page: int, text: str, municipalities: frozenset[str]
) -> PageCandidate | None:
    """Candidata si hay término de vía pecuaria y (municipio de `municipalities` o acto)."""
    normalized = normalize_page(text)
    trails = tuple(label for label, rx in _TRAIL_RES if rx.search(normalized))
    if not trails:
        return None
    found = tuple(
        ine
        for ine in sorted(municipalities)
        if ine in _MUNICIPALITY_RES and _MUNICIPALITY_RES[ine].search(normalized)
    )
    acts = tuple(label for label, rx in _ACT_RES if rx.search(normalized))
    if not found and not acts:
        return None
    return PageCandidate(record.slug.part_id, page, record.pdf_url, found, trails, acts)


# --- Hallazgos curados (CA8, CA9) -----------------------------------------------------------

FINDINGS_FORMAT = "bocm_hallazgos@1"

HistoricActKind = Literal[
    "ocupacion_temporal",
    "amojonamiento",
    "deslinde",
    "clasificacion",
    "modificacion_trazado",
    "desafectacion",
    "permuta",
    "afeccion",
    "mencion_planeamiento",
    "informe_sin_vias_clasificadas",
    "referencia_clasificacion",
]
HISTORIC_ACTS: tuple[HistoricActKind, ...] = get_args(HistoricActKind)
SUBSTANTIVE_ACTS: tuple[HistoricActKind, ...] = (
    "clasificacion",
    "deslinde",
    "modificacion_trazado",
    "desafectacion",
    "permuta",
)
FindingBody = Literal[
    "comunidad_madrid", "ayuntamiento", "administracion_estado", "otro_organismo_publico"
]
FINDING_BODIES: tuple[FindingBody, ...] = get_args(FindingBody)

_TOP_KEYS = frozenset({"formato", "fuente", "licencia", "hallazgos"})
_FINDING_KEYS = frozenset({"id", "boletin", "pagina", "url", "ine", "acto", "via", "organismo"})
_FINDING_ID_RE = re.compile(r"bh-\d{3,}")
_TRAIL_NAME_MAX = 80
_TRAIL_NAME_RE = re.compile(r"[\w ºª.\-']+")
_PERSON_MARK_RE = re.compile(r"(?<!\w)(?:D\.|Dª|Dña\.?|Don|Doña)(?!\w)", re.IGNORECASE)
_URL_MAX = 300


@dataclass(frozen=True)
class HistoricFinding:
    finding_id: str
    part_id: BulletinPartId
    page: int
    pdf_url: str
    ine: str
    act: HistoricActKind
    trail_name: str | None
    body: FindingBody


class InvalidHistoricFindingError(ValueError):
    """Hallazgo no válido: el mensaje da posición y campo, nunca el valor."""


def _fail(where: str, why: str) -> InvalidHistoricFindingError:
    return InvalidHistoricFindingError(f"{where}: {why}")


def trail_name_problem(name: str) -> str | None:
    if len(name) > _TRAIL_NAME_MAX:
        return f"texto largo (más de {_TRAIL_NAME_MAX} caracteres)"
    if not name.strip() or _TRAIL_NAME_RE.fullmatch(name) is None or "_" in name:
        return "solo admite letras, dígitos, espacios y º ª . - '"
    if _PERSON_MARK_RE.search(name) is not None:
        return "contiene una marca de persona"
    if banned_words_in(name):
        return "contiene una palabra vetada"
    return archive_text_problem(name)


def _parse_finding(position: int, raw: object) -> HistoricFinding:
    where = f"hallazgos[{position}]"
    if not isinstance(raw, dict):
        raise _fail(where, "no es un objeto")
    keys = set(raw)
    if keys != _FINDING_KEYS:
        missing = sorted(_FINDING_KEYS - keys)
        extra = sorted(str(k) for k in keys - _FINDING_KEYS)
        detail = []
        if missing:
            detail.append("faltan " + ", ".join(missing))
        if extra:
            detail.append(f"{len(extra)} claves de más")
        raise _fail(where, "claves no exactas (" + "; ".join(detail) + ")")
    for key in sorted(_FINDING_KEYS):
        value = raw[key]
        if isinstance(value, str):
            problem = archive_text_problem(value)
            if problem is not None:
                raise _fail(f"{where}.{key}", problem)
    finding_id = raw["id"]
    if not isinstance(finding_id, str) or _FINDING_ID_RE.fullmatch(finding_id) is None:
        raise _fail(f"{where}.id", "se espera bh-NNN")
    part = raw["boletin"]
    if not isinstance(part, str):
        raise _fail(f"{where}.boletin", "se espera un slug de parte")
    try:
        part_id = parse_bulletin_slug(part).part_id
    except ValueError as exc:
        raise _fail(f"{where}.boletin", str(exc)) from None
    page = raw["pagina"]
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise _fail(f"{where}.pagina", "se espera un entero >= 1")
    url = raw["url"]
    if (
        not isinstance(url, str)
        or len(url) > _URL_MAX
        or not url.startswith(PDF_DIRECTORY)
        or not url.lower().endswith(".pdf")
    ):
        raise _fail(f"{where}.url", f"se espera un PDF bajo {PDF_DIRECTORY}")
    ine = raw["ine"]
    if ine not in HITO_MUNICIPALITY_CODES:
        raise _fail(f"{where}.ine", "municipio fuera del ámbito")
    act = raw["acto"]
    if act not in HISTORIC_ACTS:
        raise _fail(f"{where}.acto", "acto fuera de la lista cerrada")
    trail = raw["via"]
    if trail is None:
        if act != "informe_sin_vias_clasificadas":
            raise _fail(f"{where}.via", "nula solo en informe_sin_vias_clasificadas")
    elif not isinstance(trail, str):
        raise _fail(f"{where}.via", "se espera texto o null")
    else:
        problem = trail_name_problem(trail)
        if problem is not None:
            raise _fail(f"{where}.via", problem)
    body = raw["organismo"]
    if body not in FINDING_BODIES:
        raise _fail(f"{where}.organismo", "organismo fuera de la lista cerrada")
    return HistoricFinding(finding_id, part_id, page, url, ine, act, trail, body)


def parse_findings(raw: object) -> tuple[HistoricFinding, ...]:
    """Todo o nada: el primer hallazgo no válido levanta `InvalidHistoricFindingError`."""
    if not isinstance(raw, dict):
        raise _fail("raíz", "no es un objeto")
    if set(raw) != _TOP_KEYS:
        raise _fail("raíz", "claves no exactas (formato, fuente, licencia, hallazgos)")
    if raw["formato"] != FINDINGS_FORMAT:
        raise _fail("formato", f"se espera {FINDINGS_FORMAT}")
    if raw["fuente"] != HISTORIC_SOURCE:
        raise _fail("fuente", "no es la fuente del canal")
    if raw["licencia"] != HISTORIC_LICENSE:
        raise _fail("licencia", "no es la licencia del BOCM (BOCM_LICENSE)")
    items = raw["hallazgos"]
    if not isinstance(items, list):
        raise _fail("hallazgos", "se espera una lista")
    findings = tuple(_parse_finding(i, item) for i, item in enumerate(items))
    seen: set[str] = set()
    for i, finding in enumerate(findings):
        if finding.finding_id in seen:
            raise _fail(f"hallazgos[{i}].id", "repetido")
        seen.add(finding.finding_id)
    return findings


def finding_cache_problem(
    position: int, finding: HistoricFinding, record: BulletinTextRecord | None
) -> str | None:
    """Cruce con la caché: parte existente, página dentro y URL igual a la procedencia."""
    where = f"hallazgos[{position}]"
    if record is None:
        return f"{where}.boletin: la parte no está en la caché"
    if finding.page > record.pages:
        return f"{where}.pagina: fuera de las páginas de la parte"
    if finding.pdf_url != record.pdf_url:
        return f"{where}.url: distinta de la de su procedencia"
    return None


def not_located_lines(
    findings: Sequence[HistoricFinding],
    coverage: Sequence[YearCoverage],
    municipalities: Sequence[str] = HITO_MUNICIPALITY_CODES,
) -> tuple[str, ...]:
    """Por municipio y acto de fondo sin hallazgo: «no localizado», nunca «no existe»."""
    located = {(f.ine, f.act) for f in findings}
    read = sum(year.issues_done for year in coverage)
    unreadable = len({f.issue for year in coverage for f in year.failures})
    years = [year.year for year in coverage]
    span = f"{min(years)}–{max(years)}" if years else "sin años"
    suffix = f"no localizado en el BOCM {span} ({read} boletines leídos, {unreadable} no legibles)"
    return tuple(
        f"{ine}: {act}: {suffix}"
        for ine in municipalities
        for act in SUBSTANTIVE_ACTS
        if (ine, act) not in located
    )


# --- Hallazgos revisados (historia #810) ----------------------------------------------------

REVIEWED_FORMAT = "bocm_revisados@1"
REVIEWABLE_ACTS: tuple[HistoricActKind, ...] = ("amojonamiento", "referencia_clasificacion")
"""Los únicos actos que pueden pasar al estado jurídico de una ficha (decisión del fundador,
#810): ni ocupaciones temporales, ni planeamiento, ni informes «sin vías clasificadas»."""

_REVIEWED_TOP_KEYS = frozenset({"formato", "revisados"})
_REVIEWED_KEYS = frozenset({"id", "huella"})
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class InvalidReviewedFindingError(ValueError):
    """Revisión no válida: el mensaje da posición y campo, nunca el valor."""


@dataclass(frozen=True)
class ReviewedFinding:
    """Un hallazgo que el fundador ha revisado: su id y la huella que tenía al revisarlo."""

    finding_id: str
    fingerprint: str


def finding_fingerprint(finding: HistoricFinding) -> str:
    """sha256 de los campos del hallazgo, en orden fijo: si cambia uno, la revisión caduca."""
    fields = (
        finding.finding_id,
        finding.part_id,
        str(finding.page),
        finding.pdf_url,
        finding.ine,
        finding.act,
        finding.trail_name or "",
        finding.body,
    )
    return hashlib.sha256("\n".join(fields).encode("utf-8")).hexdigest()


def _reviewed_fail(where: str, why: str) -> InvalidReviewedFindingError:
    return InvalidReviewedFindingError(f"{where}: {why}")


def parse_reviewed(raw: object, findings: Sequence[HistoricFinding]) -> tuple[ReviewedFinding, ...]:
    """Todo o nada. Falla un id inexistente o repetido, un hallazgo de acto no admitido o
    una huella que no casa con el hallazgo actual (revisión obsoleta); sin valores."""
    if not isinstance(raw, dict):
        raise _reviewed_fail("raíz", "no es un objeto")
    if set(raw) != _REVIEWED_TOP_KEYS:
        raise _reviewed_fail("raíz", "claves no exactas (formato, revisados)")
    if raw["formato"] != REVIEWED_FORMAT:
        raise _reviewed_fail("formato", f"se espera {REVIEWED_FORMAT}")
    items = raw["revisados"]
    if not isinstance(items, list):
        raise _reviewed_fail("revisados", "se espera una lista")
    by_id = {f.finding_id: f for f in findings}
    seen: set[str] = set()
    result: list[ReviewedFinding] = []
    for position, item in enumerate(items):
        where = f"revisados[{position}]"
        if not isinstance(item, dict) or set(item) != _REVIEWED_KEYS:
            raise _reviewed_fail(where, "claves no exactas (id, huella)")
        finding_id, fingerprint = item["id"], item["huella"]
        if not isinstance(finding_id, str) or not isinstance(fingerprint, str):
            raise _reviewed_fail(where, "id y huella deben ser texto")
        if finding_id in seen:
            raise _reviewed_fail(f"{where}.id", "repetido")
        seen.add(finding_id)
        finding = by_id.get(finding_id)
        if finding is None:
            raise _reviewed_fail(f"{where}.id", "no existe en los hallazgos")
        if finding.act not in REVIEWABLE_ACTS:
            raise _reviewed_fail(
                f"{where}.id",
                "hallazgo de un acto no admitido (solo amojonamiento y referencia_clasificacion)",
            )
        if _SHA256_RE.fullmatch(fingerprint) is None:
            raise _reviewed_fail(f"{where}.huella", "se espera un sha256 en hexadecimal")
        if fingerprint != finding_fingerprint(finding):
            raise _reviewed_fail(f"{where}.huella", "no casa con el hallazgo actual (obsoleta)")
        result.append(ReviewedFinding(finding_id, fingerprint))
    return tuple(result)


def admitted_findings(
    findings: Sequence[HistoricFinding], reviewed: Sequence[ReviewedFinding]
) -> dict[str, HistoricFinding]:
    """Hallazgos que pueden citarse desde `estado_juridico.json`: revisados, de acto
    admitido y con la huella vigente."""
    by_id = {f.finding_id: f for f in findings}
    return {
        r.finding_id: by_id[r.finding_id]
        for r in reviewed
        if r.finding_id in by_id
        and by_id[r.finding_id].act in REVIEWABLE_ACTS
        and finding_fingerprint(by_id[r.finding_id]) == r.fingerprint
    }
