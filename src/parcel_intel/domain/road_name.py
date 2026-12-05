"""Vocabulario y criterio de «es camino» de un vial del callejero (historia #624, ADR 0114).

Un vial es camino por su **tipo** (`CDTVIA` del Callejero de la Comunidad de Madrid, ya
descodificado en CP850) o por una **palabra entera** de su nombre, sin tildes ni mayúsculas.
Son valores iniciales NO validados (`ROAD_FILTER_VALIDATED`). Solo stdlib.

No reutiliza `legal_width.normalize_trail_name`: aquella conserva comas y recorta la
puntuación de borde para casar nombres de vías pecuarias; aquí se parten palabras.
"""

import re
import unicodedata
from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType
from typing import Final

ROAD_TYPE_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "Cmno": "Camino",
        "Vreda": "Vereda",
        "Cñada": "Cañada",
        "Senda": "Senda",
        "Crril": "Carril",
        "Pista": "Pista",
    }
)
"""Códigos de `CDTVIA` que son camino (descodificados en CP850) y su nombre completo."""

ROAD_NAME_WORDS: frozenset[str] = frozenset(
    {
        "camino",
        "vereda",
        "canada",
        "cordel",
        "colada",
        "senda",
        "carril",
        "pista",
        "azagador",
        "trocha",
        "abrevadero",
        "descansadero",
    }
)
"""Palabras del nombre que hacen camino a un vial, ya normalizadas (sin tildes, minúsculas)."""

ROAD_FILTER_VALIDATED: Final = False
"""Tipos y palabras son valores iniciales, no validados con el fundador."""

_WORD_RE = re.compile(r"[^\W_]+")
_SPACES_RE = re.compile(r"\s+")


class RoadCriterion(Enum):
    """Por qué un vial es camino."""

    TYPE = "tipo"
    NAME = "nombre"
    TYPE_AND_NAME = "tipo_y_nombre"


def normalize_road_text(text: str) -> str:
    """NFC → NFD sin marcas diacríticas → `casefold` → espacios colapsados y recortados.
    «Cañada  Morena» → «canada morena»."""
    decomposed = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _SPACES_RE.sub(" ", stripped.casefold()).strip()


def road_name_words(name: str) -> tuple[str, ...]:
    """Palabras normalizadas del nombre (letras y dígitos; la puntuación separa)."""
    return tuple(_WORD_RE.findall(normalize_road_text(name)))


def normalize_street_type(code: str) -> str:
    """Nombre completo de un tipo de camino; cualquier otro código, tal cual (sin espacios
    de borde): `Cñada` → «Cañada», `Calle` → «Calle»."""
    stripped = code.strip()
    return ROAD_TYPE_NAMES.get(stripped, stripped)


def is_road_by_type(code: str) -> bool:
    return code.strip() in ROAD_TYPE_NAMES


def is_road_by_name(name: str) -> bool:
    """Alguna palabra entera del nombre ∈ `ROAD_NAME_WORDS` («Caminos Nuevos» no lo es)."""
    return any(word in ROAD_NAME_WORDS for word in road_name_words(name))


def classify_road(type_code: str, name: str) -> RoadCriterion | None:
    """Criterio por el que el vial es camino, o `None` si no lo es."""
    by_type = is_road_by_type(type_code)
    by_name = is_road_by_name(name)
    if by_type and by_name:
        return RoadCriterion.TYPE_AND_NAME
    if by_type:
        return RoadCriterion.TYPE
    if by_name:
        return RoadCriterion.NAME
    return None
