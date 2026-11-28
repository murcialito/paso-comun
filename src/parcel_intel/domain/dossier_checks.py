"""Comprobación pura de seguridad de texto sobre el HTML del dossier (historia #191).

Opera sobre el HTML ya renderizado (lo que se escribe), no sobre el modelo, y devuelve
las violaciones encontradas: tupla vacía = válido. Una violación lleva solo el código de
la regla y cuántas veces salta; **nunca** el texto que la activó (ni un extracto). La
única excepción es `palabra_vetada`, que lleva el término de la lista propia (no es un
dato sensible).

Sin excepción para literales citados de la normativa hasta que exista #187/#189: una
palabra vetada se marca en cualquier parte. Solo stdlib y `domain`; determinista, sin E/S.
"""

import html
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from parcel_intel.domain.candidate_evaluation import has_cadastral_reference_shape
from parcel_intel.domain.dossier import DOSSIER_SITE_URL, DOSSIER_SUPPORT_LINE
from parcel_intel.domain.dossier_render import DOSSIER_IMAGE_SRC_PREFIXES
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import BANNED_WORDS, WARNING

RULE_BANNED_WORD = "palabra_vetada"
RULE_OWNERSHIP = "titularidad"
RULE_CADASTRAL_REFERENCE = "referencia_catastral"
RULE_FORBIDDEN_STRING = "cadena_prohibida"
RULE_EMAIL = "correo"
RULE_PHONE = "telefono"
RULE_EXTERNAL_RESOURCE = "recurso_externo"
RULE_MISSING_WARNING = "falta_aviso"
RULE_MISSING_SUPPORT_LINE = "falta_linea_fija"

DOSSIER_RULES: tuple[str, ...] = (
    RULE_BANNED_WORD,
    RULE_OWNERSHIP,
    RULE_CADASTRAL_REFERENCE,
    RULE_FORBIDDEN_STRING,
    RULE_EMAIL,
    RULE_PHONE,
    RULE_EXTERNAL_RESOURCE,
    RULE_MISSING_WARNING,
    RULE_MISSING_SUPPORT_LINE,
)
"""Lista cerrada de códigos de regla (para que #192 los traduzca a mensajes de CLI)."""

EXTRA_BANNED_TERMS: tuple[str, ...] = ("incumple", "infringe", "incumplimiento")
"""Términos de juicio que también se vetan en el dossier, además de `BANNED_WORDS`."""

OWNERSHIP_TERMS: tuple[str, ...] = (
    "titularidad",
    "propiedad de",
    "a nombre de",
    "parcela de",
    "titular",
    "propietario",
    "dueño",
)
"""Términos de titularidad propios de esta comprobación (no tocan `BANNED_WORDS`)."""

MIN_FORBIDDEN_STRING_LENGTH = 4


@dataclass(frozen=True)
class DossierViolation:
    rule: str
    count: int
    term: str = ""  # solo en `palabra_vetada`: el término de la lista propia

    def __post_init__(self) -> None:
        if self.rule not in DOSSIER_RULES:
            raise ValueError("regla de dossier desconocida")
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 0:
            raise ValueError("el recuento de la violación debe ser un entero no negativo")
        if self.term and self.rule != RULE_BANNED_WORD:
            raise ValueError("solo `palabra_vetada` lleva término")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


_SRC_VALUE_RE = re.compile(r"""(\bsrc\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)


def _blank_image_sources(raw: str) -> str:
    """Vacía el valor de los `src` que son una imagen incrustada admitida: en varios MB de
    base64 aparecen por azar formas de referencia, dígitos y palabras."""

    def blank(match: re.Match[str]) -> str:
        value = match.group(3)
        for prefix in DOSSIER_IMAGE_SRC_PREFIXES:
            if value.startswith(prefix):
                return f"{match.group(1)}{match.group(2)}{prefix}{match.group(2)}"
        return match.group(0)

    return _SRC_VALUE_RE.sub(blank, raw)


def _count(haystack: str, needle: str) -> int:
    return haystack.count(needle) if needle else 0


# --- Palabras vetadas y titularidad --------------------------------------------
def _banned_word_violations(folded: str) -> list[DossierViolation]:
    found: list[DossierViolation] = []
    for term in (*BANNED_WORDS, *EXTRA_BANNED_TERMS):
        n = _count(folded, _fold(term))
        if n:
            found.append(DossierViolation(RULE_BANNED_WORD, n, term))
    return found


def _ownership_violation(folded: str) -> list[DossierViolation]:
    # La línea fija contiene «en su nombre»: solo esa literal exacta se quita.
    cleaned = folded.replace(_fold(DOSSIER_SUPPORT_LINE), "")
    total = sum(_count(cleaned, _fold(term)) for term in OWNERSHIP_TERMS)
    return [DossierViolation(RULE_OWNERSHIP, total)] if total else []


# --- Referencias catastrales ---------------------------------------------------
_TOKEN_RE = re.compile(r"[0-9A-Za-z]+")
_SEPARATOR_RE = re.compile(r"[  \-]+")
_MAX_REFERENCE_TOKENS = 8


def _spaced_reference_count(text: str) -> int:
    """Referencias con espacios o guiones intercalados: grupos de fichas contiguas, unidas
    solo por espacios o guiones, cuya unión es exactamente una referencia."""
    tokens = list(_TOKEN_RE.finditer(text))
    total = 0
    for i in range(len(tokens)):
        joined = tokens[i].group()
        for j in range(i + 1, min(i + _MAX_REFERENCE_TOKENS, len(tokens))):
            if not _SEPARATOR_RE.fullmatch(text[tokens[j - 1].end() : tokens[j].start()]):
                break
            joined += tokens[j].group()
            if len(joined) > 20:
                break
            if len(joined) in (14, 20) and CADASTRAL_REFERENCE_RE.fullmatch(joined.upper()):
                total += 1
                break
    return total


def _cadastral_violation(text: str) -> list[DossierViolation]:
    contiguous = len(CADASTRAL_REFERENCE_RE.findall(text.upper()))
    total = contiguous + _spaced_reference_count(text)
    if total == 0 and has_cadastral_reference_shape(text):
        total = 1
    return [DossierViolation(RULE_CADASTRAL_REFERENCE, total)] if total else []


# --- Cadenas prohibidas --------------------------------------------------------
def _forbidden_string_violation(
    folded_squashed: str, forbidden_strings: Iterable[str]
) -> list[DossierViolation]:
    total = 0
    for value in forbidden_strings:
        needle = _squash(_fold(value)).strip()
        if len(needle) >= MIN_FORBIDDEN_STRING_LENGTH:
            total += _count(folded_squashed, needle)
    return [DossierViolation(RULE_FORBIDDEN_STRING, total)] if total else []


# --- Contacto ------------------------------------------------------------------
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(
    r"(?<![\w.,])(?:(?:\+|00)34[ .-]?)?[6-9]\d{2}[ .-]?\d{3}[ .-]?\d{3}(?![\w]|[.,]\d)"
)


def _contact_violations(text: str) -> list[DossierViolation]:
    found: list[DossierViolation] = []
    emails = len(_EMAIL_RE.findall(text))
    if emails:
        found.append(DossierViolation(RULE_EMAIL, emails))
    phones = len(_PHONE_RE.findall(text))
    if phones:
        found.append(DossierViolation(RULE_PHONE, phones))
    return found


# --- Recursos externos ---------------------------------------------------------
_FORBIDDEN_TAG_RE = re.compile(
    r"<\s*(?:script|iframe|link|form|object|embed|base)\b", re.IGNORECASE
)
_TAG_RE = re.compile(r"<[a-zA-Z][^>]*>")
_EVENT_ATTR_RE = re.compile(r"""[\s"'/]on[a-z]+\s*=""", re.IGNORECASE)
_LINK_ATTR_RE = re.compile(
    r"""\b(?P<name>src|href|action|formaction|poster|xlink:href)\s*=\s*(?:"(?P<d>[^"]*)"|'(?P<s>[^']*)'|(?P<u>[^\s>]+))""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(r"""url\(\s*["']?\s*(?:[a-z][a-z0-9+.-]*:)?//""", re.IGNORECASE)
_HTTP_EQUIV_RE = re.compile(r"\bhttp-equiv\s*=", re.IGNORECASE)


def _external_resource_violation(raw: str) -> list[DossierViolation]:
    total = len(_FORBIDDEN_TAG_RE.findall(raw))
    total += len(_CSS_URL_RE.findall(raw))
    total += raw.lower().count("@import")
    site_link_seen = False
    for tag in _TAG_RE.findall(raw):
        total += len(_EVENT_ATTR_RE.findall(tag))
        total += len(_HTTP_EQUIV_RE.findall(tag))
        for attr in _LINK_ATTR_RE.finditer(tag):
            name = attr.group("name").lower()
            value = next(
                g for g in (attr.group("d"), attr.group("s"), attr.group("u"), "") if g is not None
            )
            if name == "src" and value.startswith(DOSSIER_IMAGE_SRC_PREFIXES):
                continue
            if name == "href" and value == DOSSIER_SITE_URL and not site_link_seen:
                site_link_seen = True
                continue
            total += 1
    return [DossierViolation(RULE_EXTERNAL_RESOURCE, total)] if total else []


# --- Presencia obligatoria -----------------------------------------------------
def _presence_violations(raw: str) -> list[DossierViolation]:
    found: list[DossierViolation] = []
    warning = _count(raw, html.escape(WARNING))
    if warning != 1:
        found.append(DossierViolation(RULE_MISSING_WARNING, warning))
    line = _count(raw, html.escape(DOSSIER_SUPPORT_LINE))
    if line != 1:
        found.append(DossierViolation(RULE_MISSING_SUPPORT_LINE, line))
    return found


def check_dossier(
    html_text: str, forbidden_strings: Iterable[str] = ()
) -> tuple[DossierViolation, ...]:
    """Violaciones de seguridad de texto del HTML de un dossier (vacía = válido).

    `forbidden_strings`: cadenas de Catastro con forma de nombre que el HTML no puede
    contener (sin tildes, mayúsculas ni espacios repetidos; las de menos de 4 caracteres
    se ignoran). Las violaciones nunca contienen el texto que las activó."""
    raw = _blank_image_sources(html_text)
    text = html.unescape(raw)
    folded = _fold(text)
    violations: list[DossierViolation] = []
    violations.extend(_banned_word_violations(folded))
    violations.extend(_ownership_violation(folded))
    violations.extend(_cadastral_violation(text))
    violations.extend(_forbidden_string_violation(_squash(folded), forbidden_strings))
    violations.extend(_contact_violations(text))
    violations.extend(_external_resource_violation(raw))
    violations.extend(_presence_violations(raw))
    return tuple(violations)
