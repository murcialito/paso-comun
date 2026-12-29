"""Relatos de las vías y de la red (historia #1111, ADR 0180): formato `relato@1`, tabla cerrada
de fuentes, vetos de texto y huella para la marca de validación. Solo stdlib.

Ningún mensaje de error repite el valor rechazado: dice dónde está y qué campo falla.
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final, Literal, get_args

from parcel_intel.domain.georeferencing import IGN_HISTORIC_LICENSE
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BOPM_LICENSE,
    BOPM_URL_PREFIX,
    INVENTORY_LICENSE,
    INVENTORY_URL_PREFIX,
    PERSON_MARKERS,
)
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_LICENSE
from parcel_intel.domain.normative_citation import BOE_REUSE_LICENSE
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import TextValidation, banned_words_in

RELATO_FORMAT: Final = "relato@1"
RELATOS_FORMAT: Final = "relatos@1"
RELATO_VALIDATIONS_FORMAT: Final = "validaciones_relatos@1"
NETWORK_KEY: Final = "red"
TRAIL_KEY_RE: Final = re.compile(r"vp-[0-9A-Z]{7}(?:-\d{1,2})?")

FragmentKind = Literal["documentado", "tradicion"]
SourceKind = Literal["idem", "boe", "bocm", "biblioteca_digital_madrid", "inventario_cm", "ign"]

MAX_TITLE: Final = 80
MAX_TEXT: Final = 600
MAX_WHAT: Final = 160
MAX_NAME: Final = 200
MAX_URL: Final = 500
MAX_SOURCES: Final = 4
MAX_FRAGMENTS: Final = 12
MAX_NOT_LOCATED: Final = 12


@dataclass(frozen=True)
class RelatoSourcePolicy:
    license: str
    url_prefixes: tuple[str, ...]
    text_use: Literal["cita", "atribucion"]
    """BOCM: `cita`, solo datos de cita, nunca su texto."""


RELATO_SOURCE_POLICIES: Final[Mapping[SourceKind, RelatoSourcePolicy]] = MappingProxyType(
    {
        "idem": RelatoSourcePolicy(
            LIVESTOCK_TRAIL_LICENSE, ("https://idem.comunidad.madrid/",), "atribucion"
        ),
        "boe": RelatoSourcePolicy(BOE_REUSE_LICENSE, ("https://www.boe.es/",), "atribucion"),
        "bocm": RelatoSourcePolicy(BOCM_LICENSE, ("https://www.bocm.es/",), "cita"),
        "biblioteca_digital_madrid": RelatoSourcePolicy(
            BOPM_LICENSE, (BOPM_URL_PREFIX,), "atribucion"
        ),
        "inventario_cm": RelatoSourcePolicy(
            INVENTORY_LICENSE, (INVENTORY_URL_PREFIX,), "atribucion"
        ),
        "ign": RelatoSourcePolicy(
            IGN_HISTORIC_LICENSE,
            (
                "https://www.ign.es/",
                "https://centrodedescargas.cnig.es/",
                "https://fototeca.cnig.es/",
            ),
            "atribucion",
        ),
    }
)

RELATO_VETOED_TERMS: Final[tuple[str, ...]] = (
    "indicio",
    "indicios",
    "candidato",
    "candidatos",
    "candidata",
    "candidatas",
    "por comprobar",
    "a verificar",
    # Plurales de `PERSON_MARKERS`, que casa solo el singular.
    "fincas",
    "parcelas",
    "sociedades",
    "polígonos",
    "ocupación",
    "ocupaciones",
    "ocupar",
    "ocupa",
    "ocupan",
    "ocupó",
    "ocuparon",
    "ocupada",
    "ocupadas",
    "ocupado",
    "ocupados",
    "intrusión",
    "intrusiones",
    "usurpación",
    "usurpaciones",
    "usurpar",
    "usurpa",
    "usurpan",
    "usurpó",
    "usurparon",
    "usurpada",
    "usurpadas",
    "usurpado",
    "usurpados",
    "invadir",
    "invade",
    "invaden",
    "invadió",
    "invadieron",
    "invadida",
    "invadidas",
    "invadido",
    "invadidos",
    "cortar",
    "cortan",
    "cortó",
    "cortaron",
    "cortada",
    "cortadas",
    "cortado",
    "cortados",
    "vallar",
    "vallan",
    "valló",
    "vallaron",
    "vallada",
    "valladas",
    "vallado",
    "vallados",
    "cerrada al paso",
    "cerradas al paso",
    "cerrado al paso",
    "cerrados al paso",
)
"""El relato no trata de indicios ni de tramos por comprobar ni acusa; la lista lleva cada forma
flexionada porque se casa por palabra entera. No se vetan, por tener usos neutros: «corte» (la
Corte), «corta», «valla» ni «cerrado» fuera de «al paso». «invasión» ya la veta `BANNED_WORDS`."""


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _words(terms: Sequence[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(rf"(?<!\w){re.escape(_fold(term))}(?!\w)") for term in terms)


_PERSON_RES: Final = _words(PERSON_MARKERS)
_VETOED_RES: Final = _words(RELATO_VETOED_TERMS)
_IDENTIFIER_RE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,59}")


class InvalidRelatoError(ValueError):
    """`location` («fragmento 2: fuente 1») y `detail`; ninguno repite un valor."""

    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}" if location else detail)
        self.location = location
        self.detail = detail


@dataclass(frozen=True)
class RelatoCitation:
    kind: SourceKind
    name: str
    url: str
    consulted: date
    license: str
    identifier: str | None = None
    document_date: date | None = None


@dataclass(frozen=True)
class RelatoFragment:
    kind: FragmentKind
    text: str
    sources: tuple[RelatoCitation, ...]


@dataclass(frozen=True)
class NotLocated:
    what: str
    sources: tuple[RelatoCitation, ...]


@dataclass(frozen=True)
class Relato:
    key: str
    title: str
    fragments: tuple[RelatoFragment, ...]
    not_located: tuple[NotLocated, ...] = ()


@dataclass(frozen=True)
class PublishableRelatos:
    relatos: tuple[Relato, ...]
    unmarked: tuple[str, ...]
    """Claves sin marca vigente (sin marca o de otra huella); no es un error."""
    data_date: date
    """Fecha determinista del fichero publicado: la marca más reciente de los publicados y, si
    no hay ninguno, la consulta más reciente de los relatos."""


@dataclass(frozen=True)
class PublishedRelatosFile:
    paths: tuple[str, ...]
    network: bool
    trail_count: int


def is_relato_key(key: str) -> bool:
    return key == NETWORK_KEY or TRAIL_KEY_RE.fullmatch(key) is not None


def _plain_problem(text: object, max_len: int) -> str | None:
    """Forma del texto: sin marcado, enlaces, caracteres invisibles ni espacios raros."""
    if not isinstance(text, str) or not text:
        return "falta o no es texto"
    if len(text) > max_len:
        return f"supera los {max_len} caracteres"
    if "<" in text or ">" in text:
        return "lleva marcado"
    if any(unicodedata.category(c).startswith(("C", "Z")) and c != " " for c in text):
        return "lleva caracteres de control o espacios no admitidos"
    lowered = text.casefold()
    if "http" in lowered or "www." in lowered:
        return "lleva un enlace"
    if text != text.strip() or "  " in text:
        return "lleva espacios de borde o dobles"
    return None


def _content_problem(text: str) -> str | None:
    """Vetos comunes a todo texto, también a la atribución."""
    normalized = unicodedata.normalize("NFC", text)
    if banned_words_in(normalized):
        return "lleva una palabra vetada"
    folded = _fold(normalized)
    if any(_fold(term) in folded for term in OWNERSHIP_TERMS):
        return "lleva un término de titularidad"
    upper = normalized.upper()
    if CADASTRAL_REFERENCE_RE.search(upper) or PARCEL_LOCATOR_RE.search(normalized):
        return "lleva una referencia catastral o un localizador"
    return None


def relato_text_problem(text: object, max_len: int) -> str | None:
    """Motivo por el que un texto publicable se rechaza, sin repetirlo; `None` si vale."""
    problem = _plain_problem(text, max_len)
    if problem is not None:
        return problem
    assert isinstance(text, str)
    problem = _content_problem(text)
    if problem is not None:
        return problem
    folded = _fold(text)
    if any(pattern.search(folded) for pattern in _PERSON_RES):
        return "lleva una marca de persona, sociedad o finca"
    if any(pattern.search(folded) for pattern in _VETOED_RES):
        return "lleva un término vetado en los relatos"
    return None


def _name_problem(text: object) -> str | None:
    """Atribución: puede llevar al autor de una obra, así que no se le aplican las marcas de
    persona ni los términos de relato."""
    problem = _plain_problem(text, MAX_NAME)
    if problem is not None:
        return problem
    assert isinstance(text, str)
    return _content_problem(text)


def _fail(location: str, field: str, detail: str) -> InvalidRelatoError:
    return InvalidRelatoError(location, f"campo {field}: {detail}")


def _join(location: str, part: str) -> str:
    return f"{location}: {part}" if location else part


def _keys(
    payload: object, required: frozenset[str], optional: frozenset[str], location: str
) -> Mapping[str, object]:
    if not isinstance(payload, Mapping):
        raise InvalidRelatoError(location, "no es un objeto")
    missing = sorted(required - payload.keys())
    if missing:
        raise _fail(location, missing[0], "falta")
    if payload.keys() - required - optional:
        raise InvalidRelatoError(location, "campo no admitido")
    return payload


def _list(value: object, location: str, field: str, low: int, high: int) -> Sequence[object]:
    if not isinstance(value, list | tuple) or not low <= len(value) <= high:
        raise _fail(location, field, f"debe tener de {low} a {high} elementos")
    return value


def _date(value: object, location: str, field: str) -> date:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise _fail(location, field, "no es una fecha AAAA-MM-DD")


def _source(payload: object, location: str) -> RelatoCitation:
    item = _keys(
        payload,
        frozenset({"tipo", "nombre", "url", "consultado", "licencia"}),
        frozenset({"identificador", "fecha_documento"}),
        location,
    )
    kind = item["tipo"]
    if kind not in get_args(SourceKind):
        raise _fail(location, "tipo", "fuera de la tabla cerrada de fuentes")
    policy = RELATO_SOURCE_POLICIES[kind]  # type: ignore[index]
    name = item["nombre"]
    problem = _name_problem(name)
    if problem is not None:
        raise _fail(location, "nombre", problem)
    if item["licencia"] != policy.license:
        raise _fail(location, "licencia", "no es la de su tipo de fuente")
    url = item["url"]
    if (
        not isinstance(url, str)
        or len(url) > MAX_URL
        or not url.startswith(policy.url_prefixes)
        or any(c in "<>\"'\\" or c.isspace() or not c.isprintable() for c in url)
    ):
        raise _fail(location, "url", "no es un enlace https con el prefijo de su tipo de fuente")
    if PARCEL_LOCATOR_RE.search(url) or CADASTRAL_REFERENCE_RE.search(url.upper()):
        raise _fail(location, "url", "lleva una referencia catastral o un localizador")
    identifier = item.get("identificador")
    if identifier is not None and (
        not isinstance(identifier, str)
        or _IDENTIFIER_RE.fullmatch(identifier) is None
        or _content_problem(identifier) is not None
    ):
        raise _fail(location, "identificador", "no es un identificador de documento")
    document_date = item.get("fecha_documento")
    return RelatoCitation(
        kind=kind,  # type: ignore[arg-type]
        name=str(name),
        url=url,
        consulted=_date(item["consultado"], location, "consultado"),
        license=policy.license,
        identifier=identifier if isinstance(identifier, str) else None,
        document_date=None
        if document_date is None
        else _date(document_date, location, "fecha_documento"),
    )


def _sources(value: object, location: str) -> tuple[RelatoCitation, ...]:
    items = _list(value, location, "fuentes", 1, MAX_SOURCES)
    return tuple(
        _source(item, _join(location, f"fuente {index}")) for index, item in enumerate(items, 1)
    )


def _text(value: object, max_len: int, location: str, field: str) -> str:
    problem = relato_text_problem(value, max_len)
    if problem is not None:
        raise _fail(location, field, problem)
    return str(value)


def parse_relato(payload: Mapping[str, object]) -> Relato:
    """Valida un fichero `relato@1` (lista blanca de claves en cada nivel) y lo convierte."""
    root = _keys(
        payload,
        frozenset({"formato", "clave", "titulo", "fragmentos"}),
        frozenset({"no_localizado"}),
        "",
    )
    if root["formato"] != RELATO_FORMAT:
        raise _fail("", "formato", f"no es {RELATO_FORMAT}")
    key = root["clave"]
    if not isinstance(key, str) or not is_relato_key(key):
        raise _fail("", "clave", "no es «red» ni el id de una vía")
    title = _text(root["titulo"], MAX_TITLE, "", "titulo")
    fragments: list[RelatoFragment] = []
    for index, raw in enumerate(_list(root["fragmentos"], "", "fragmentos", 1, MAX_FRAGMENTS), 1):
        location = f"fragmento {index}"
        item = _keys(raw, frozenset({"tipo", "texto", "fuentes"}), frozenset(), location)
        kind = item["tipo"]
        if kind not in get_args(FragmentKind):
            raise _fail(location, "tipo", "no es documentado ni tradicion")
        fragments.append(
            RelatoFragment(
                kind=kind,  # type: ignore[arg-type]
                text=_text(item["texto"], MAX_TEXT, location, "texto"),
                sources=_sources(item["fuentes"], location),
            )
        )
    not_located: list[NotLocated] = []
    for index, raw in enumerate(
        _list(root.get("no_localizado", []), "", "no_localizado", 0, MAX_NOT_LOCATED), 1
    ):
        location = f"no localizado {index}"
        item = _keys(raw, frozenset({"que", "fuentes"}), frozenset(), location)
        not_located.append(
            NotLocated(
                what=_text(item["que"], MAX_WHAT, location, "que"),
                sources=_sources(item["fuentes"], location),
            )
        )
    return Relato(key, title, tuple(fragments), tuple(not_located))


def _source_line(source: RelatoCitation) -> str:
    return "|".join(
        (
            "S",
            source.kind,
            source.name,
            source.identifier or "",
            source.document_date.isoformat() if source.document_date else "",
            source.url,
            source.consulted.isoformat(),
            source.license,
        )
    )


def relato_fingerprint(relato: Relato) -> str:
    """sha256 de la forma canónica de líneas: cambiar una coma o una fuente caduca la marca."""
    lines = [f"CLAVE|{relato.key}", f"TITULO|{relato.title}"]
    for fragment in relato.fragments:
        lines.append(f"F|{fragment.kind}|{fragment.text}")
        lines.extend(_source_line(source) for source in fragment.sources)
    for entry in relato.not_located:
        lines.append(f"N|{entry.what}")
        lines.extend(_source_line(source) for source in entry.sources)
    canonical = unicodedata.normalize("NFC", "\n".join(lines))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relato_citations(relato: Relato) -> list[RelatoCitation]:
    fragments = [s for fragment in relato.fragments for s in fragment.sources]
    return fragments + [s for entry in relato.not_located for s in entry.sources]


def select_publishable(
    relatos: Sequence[Relato],
    marks: Mapping[str, TextValidation],
    trail_ids: frozenset[str],
) -> PublishableRelatos:
    """Los relatos con marca vigente. Toda clave de vía debe existir en `vias.json` y ninguna
    marca puede quedar sin su relato."""
    keys = {relato.key for relato in relatos}
    if len(keys) != len(relatos):
        raise InvalidRelatoError("relatos", "clave repetida")
    if marks.keys() - keys:
        raise InvalidRelatoError("validaciones", "hay una marca sin fichero de relato")
    for relato in relatos:
        if relato.key != NETWORK_KEY and relato.key not in trail_ids:
            raise InvalidRelatoError(f"relato {relato.key}", "la clave no está en vias.json")
    ordered = sorted(relatos, key=lambda relato: relato.key)
    publishable: list[Relato] = []
    unmarked: list[str] = []
    for relato in ordered:
        mark = marks.get(relato.key)
        if mark is not None and mark.text_hash == relato_fingerprint(relato):
            publishable.append(relato)
        else:
            unmarked.append(relato.key)
    if publishable:
        data_date = max(marks[relato.key].validated_by_founder for relato in publishable)
    else:
        data_date = max(s.consulted for relato in relatos for s in relato_citations(relato))
    return PublishableRelatos(tuple(publishable), tuple(unmarked), data_date)
