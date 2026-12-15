"""Estado del inventario de caminos por municipio — historia #238, ADR 0144.

Dato curado a mano (`curated/inventario/estado.json`) con tres estados cerrados, redactado
siempre como resultado de una búsqueda en fuentes públicas, nunca como valoración del
ayuntamiento. Los textos públicos (título, una plantilla por estado, rótulo del enlace y aviso)
son fijos y llevan la marca por huella del fundador (`INVENTORY_TEXT_VALIDATION`): sin marca
vigente no se publica nada. Los motivos de rechazo nombran campo y posición, nunca un valor del
fichero. Solo stdlib.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Final

from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES
from parcel_intel.domain.legal_status import format_act_date
from parcel_intel.domain.public_card import TextValidation, banned_words_in

INVENTORY_FORMAT: Final = "inventario_caminos@1"
_INE_RE: Final = re.compile(r"\d{5}")
_SECURE_LINK_RE: Final = re.compile(r"https://\S+")
_DATE_PLACEHOLDER: Final = "{fecha}"
FORBIDDEN_PHRASES: Final = ("no tiene inventario", "incumpl")
"""Además de `BANNED_WORDS`: nada que suene a incumplimiento del ayuntamiento (CA5)."""


class InventoryState(Enum):
    NOT_FOUND = "sin_localizar"
    PUBLISHED = "publicado"
    REQUESTED = "solicitado"


class InvalidInventoryStatusError(ValueError):
    """El estado del inventario no cumple sus invariantes; el motivo no repite valores."""


# --- Textos públicos (aprobados por el fundador; cambiar uno caduca la marca). -------------
INVENTORY_TITLE: Final = "Inventario de caminos del municipio"
INVENTORY_TEMPLATES: Final[Mapping[InventoryState, str]] = {
    InventoryState.NOT_FOUND: (
        "No hemos localizado un inventario de caminos publicado (búsqueda del {fecha}). "
        "Que no lo hayamos encontrado no significa que no exista."
    ),
    InventoryState.PUBLISHED: (
        "Hemos localizado un inventario de caminos publicado, con fecha del {fecha}."
    ),
    InventoryState.REQUESTED: (
        "Este inventario se ha pedido al ayuntamiento (solicitud del {fecha}). "
        "Aún no lo hemos localizado publicado."
    ),
}
INVENTORY_LINK_LABEL: Final = "Ver el inventario publicado"
INVENTORY_NOTICE: Final = (
    "Es el resultado de nuestra búsqueda en fuentes públicas, no una valoración del ayuntamiento."
)

INVENTORY_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 15),
    validation_url="https://github.com/murcialito/paso-comun/pull/816",
    text_hash="aaa3ce6a728708f51fb84638ebb82de040a4408062ca24f168255a98a3a8821a",
)
"""Marca de aprobación del fundador de los textos del inventario; `None` sin su visto bueno."""


def inventory_text_fingerprint() -> str:
    """Texto canónico de lo que valida el fundador: título, plantillas por estado (en el orden
    de `InventoryState`), rótulo del enlace y aviso, una línea cada uno."""
    lines = [f"TITULO|{INVENTORY_TITLE}"]
    lines.extend(f"ESTADO|{state.value}|{INVENTORY_TEMPLATES[state]}" for state in InventoryState)
    lines.append(f"ENLACE|{INVENTORY_LINK_LABEL}")
    lines.append(f"AVISO|{INVENTORY_NOTICE}")
    return "\n".join(lines)


def compute_inventory_text_hash() -> str:
    return hashlib.sha256(inventory_text_fingerprint().encode("utf-8")).hexdigest()


def inventory_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca (por defecto la del módulo) existe y su huella es la de los textos vigentes."""
    mark = INVENTORY_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_inventory_text_hash()


def forbidden_text_problems(text: str) -> tuple[str, ...]:
    """Palabras vetadas y frases prohibidas presentes en `text` (CA5)."""
    lowered = text.casefold()
    return banned_words_in(text) + tuple(p for p in FORBIDDEN_PHRASES if p in lowered)


# --- Entidades. ----------------------------------------------------------------------------
@dataclass(frozen=True)
class MunicipalInventoryStatus:
    """Estado del inventario de caminos de un municipio. `status_date` es la fecha de la
    búsqueda (`sin_localizar`), del inventario (`publicado`) o de la solicitud (`solicitado`)."""

    ine_code: str
    state: InventoryState
    status_date: date
    link: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ine_code, str) or not _INE_RE.fullmatch(self.ine_code):
            raise InvalidInventoryStatusError("ine: código INE de 5 dígitos esperado")
        if not isinstance(self.state, InventoryState):
            raise InvalidInventoryStatusError("estado: valor no admitido")
        if not isinstance(self.status_date, date):
            raise InvalidInventoryStatusError("fecha: fecha esperada")
        if self.state is InventoryState.PUBLISHED:
            if self.link is None:
                raise InvalidInventoryStatusError("enlace: obligatorio en estado publicado")
            if not isinstance(self.link, str) or not _SECURE_LINK_RE.fullmatch(self.link):
                raise InvalidInventoryStatusError("enlace: debe ser una URL https://")
        elif self.link is not None:
            raise InvalidInventoryStatusError(f"enlace: no se admite en estado {self.state.value}")


@dataclass(frozen=True)
class InventoryStatusCatalog:
    """Los estados en el orden del fichero (la posición de los motivos es la de aquí)."""

    statuses: tuple[MunicipalInventoryStatus, ...]


def check_scope(catalog: InventoryStatusCatalog, scope: Sequence[str]) -> None:
    """Duplicados, fuera del ámbito y ausentes (CA4, CA8): `InvalidInventoryStatusError`."""
    allowed = set(scope)
    seen: set[str] = set()
    for position, status in enumerate(catalog.statuses, start=1):
        if status.ine_code in seen:
            raise InvalidInventoryStatusError(f"municipio {position}: ine repetido")
        if status.ine_code not in allowed:
            raise InvalidInventoryStatusError(f"municipio {position}: ine fuera del ámbito")
        seen.add(status.ine_code)
    missing = [code for code in scope if code not in seen]
    if missing:
        raise InvalidInventoryStatusError(
            f"faltan municipios del ámbito ({', '.join(missing)}): "
            "no se publica un inventario incompleto"
        )


def inventory_text(status: MunicipalInventoryStatus) -> str:
    """Plantilla fija del estado con la fecha en castellano (CA5)."""
    return INVENTORY_TEMPLATES[status.state].replace(
        _DATE_PLACEHOLDER, format_act_date(status.status_date, "dia")
    )


@dataclass(frozen=True)
class PublishedInventoryEntry:
    ine_code: str
    name: str
    state: InventoryState
    status_date: date
    link: str | None
    text: str


@dataclass(frozen=True)
class PublishedInventory:
    title: str
    notice: str
    link_label: str
    entries: tuple[PublishedInventoryEntry, ...]  # ordenadas por ine
    data_date: date  # máxima `status_date`: la fecha de la procedencia
    validation: TextValidation


@dataclass(frozen=True)
class PublishedInventoryFile:
    """Fichero escrito: ruta relativa al directorio publicado, peso y municipios."""

    path: str
    size_bytes: int
    municipality_codes: tuple[str, ...]


class InventoryTextsNotApprovedError(ValueError):
    def __init__(self) -> None:
        super().__init__("los textos del inventario no tienen el visto bueno del fundador")


_NAMES: Final[Mapping[str, str]] = {m.ine_code: m.name for m in CADASTRE_MUNICIPALITIES}


def build_published_inventory(
    catalog: InventoryStatusCatalog,
    scope: Sequence[str],
    validation: TextValidation | None,
) -> PublishedInventory:
    """Exige marca vigente (CA9), ámbito completo (CA8) y textos limpios (CA5)."""
    if validation is None or not inventory_texts_approved(validation):
        raise InventoryTextsNotApprovedError()
    if not catalog.statuses:
        raise InvalidInventoryStatusError("municipios: lista vacía")
    check_scope(catalog, scope)
    for fixed in (INVENTORY_TITLE, INVENTORY_LINK_LABEL, INVENTORY_NOTICE):
        if forbidden_text_problems(fixed):
            raise InvalidInventoryStatusError("textos fijos: palabra o frase no admitida")
    entries: list[PublishedInventoryEntry] = []
    for position, status in enumerate(catalog.statuses, start=1):
        name = _NAMES.get(status.ine_code)
        if name is None:
            raise InvalidInventoryStatusError(f"municipio {position}: ine sin nombre conocido")
        text = inventory_text(status)
        if forbidden_text_problems(text):
            raise InvalidInventoryStatusError(
                f"municipio {position}: texto con una palabra o frase no admitida"
            )
        entries.append(
            PublishedInventoryEntry(
                ine_code=status.ine_code,
                name=name,
                state=status.state,
                status_date=status.status_date,
                link=status.link,
                text=text,
            )
        )
    entries.sort(key=lambda entry: entry.ine_code)
    return PublishedInventory(
        title=INVENTORY_TITLE,
        notice=INVENTORY_NOTICE,
        link_label=INVENTORY_LINK_LABEL,
        entries=tuple(entries),
        data_date=max(status.status_date for status in catalog.statuses),
        validation=validation,
    )
