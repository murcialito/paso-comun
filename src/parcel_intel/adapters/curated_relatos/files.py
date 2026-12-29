"""`curated/relatos/<clave>.json` y `validaciones.json` (historia #1111, ADR 0180).

Pydantic valida solo la forma (claves cerradas); el contenido lo valida `parse_relato`. Ningún
mensaje repite un valor ni una clave desconocida del fichero.
"""

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import (
    RELATO_VALIDATIONS_FORMAT,
    InvalidRelatoError,
    Relato,
    is_relato_key,
    parse_relato,
)
from parcel_intel.ports.relatos import RelatoFileError

VALIDATIONS_NAME = "validaciones.json"
_SAFE_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,40}\.json")
_COMMENT_URL = r"^https://github\.com/murcialito/paso-comun/(?:issues|pull)/\d+#issuecomment-\d+$"
_SHAPE_FIELDS = frozenset(
    "formato clave titulo fragmentos no_localizado tipo texto fuentes que nombre url "
    "consultado licencia identificador fecha_documento relatos fecha comentario sha256".split()
)


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Source(_Shape):
    tipo: str
    nombre: str
    url: str
    consultado: str
    licencia: str
    identificador: str | None = None
    fecha_documento: str | None = None


class _Fragment(_Shape):
    tipo: str
    texto: str
    fuentes: list[_Source]


class _NotLocated(_Shape):
    que: str
    fuentes: list[_Source]


class _Relato(_Shape):
    formato: str
    clave: str
    titulo: str
    fragmentos: list[_Fragment]
    no_localizado: list[_NotLocated] = Field(default_factory=list)


class _Mark(_Shape):
    fecha: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    comentario: str = Field(pattern=_COMMENT_URL)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _Marks(_Shape):
    formato: str
    relatos: dict[str, _Mark]


_SINGULAR = {"fragmentos": "fragmento", "fuentes": "fuente", "no_localizado": "no localizado"}


def _shape_error(where: str, error: ValidationError) -> RelatoFileError:
    """Ubicación y campo del primer fallo, solo con nombres de la lista cerrada."""
    first = error.errors(include_input=False, include_url=False)[0]
    loc = list(first["loc"])
    extra = first["type"] == "extra_forbidden"
    if extra:
        loc.pop()
    parts = [where]
    field: str | None = None
    index = 0
    while index < len(loc):
        item = loc[index]
        following = loc[index + 1] if index + 1 < len(loc) else None
        if isinstance(item, str) and item in _SINGULAR and isinstance(following, int):
            parts.append(f"{_SINGULAR[item]} {following + 1}")
            index += 2
            continue
        field = item if isinstance(item, str) and item in _SHAPE_FIELDS else None
        index += 1
    if extra:
        detail = "campo no admitido"
    else:
        problem = "falta" if first["type"] == "missing" else "forma no válida"
        detail = f"campo {field}: {problem}" if field else problem
    return RelatoFileError(": ".join(parts), detail)


def _read_object(path: Path, where: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise RelatoFileError(where, "no se puede leer como JSON") from None
    if not isinstance(payload, dict):
        raise RelatoFileError(where, "no es un objeto")
    return payload


class CuratedRelatoFiles:
    """Implementa `CuratedRelatoSource` sobre `curated/relatos/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def location(self) -> str:
        return str(self._root)

    def load(self) -> tuple[Sequence[Relato], Mapping[str, TextValidation]]:
        paths = (
            sorted(p for p in self._root.glob("*.json") if p.name != VALIDATIONS_NAME)
            if self._root.is_dir()
            else []
        )
        if not paths:
            raise RelatoFileError(self.location(), "sin relatos")
        relatos = tuple(self._relato(path, number) for number, path in enumerate(paths, 1))
        return relatos, self._marks()

    def _relato(self, path: Path, number: int) -> Relato:
        safe = _SAFE_NAME_RE.fullmatch(path.name) and not CADASTRAL_REFERENCE_RE.search(
            path.name.upper()
        )
        where = f"{self._root}/{path.name}" if safe else f"{self._root}: fichero {number}"
        payload = _read_object(path, where)
        try:
            _Relato.model_validate(payload)
        except ValidationError as error:
            raise _shape_error(where, error) from None
        try:
            relato = parse_relato(payload)
        except InvalidRelatoError as error:
            location = f"{where}: {error.location}" if error.location else where
            raise RelatoFileError(location, error.detail) from None
        if path.name != f"{relato.key}.json":
            raise RelatoFileError(where, "campo clave: no coincide con el nombre del fichero")
        return relato

    def _marks(self) -> dict[str, TextValidation]:
        path = self._root / VALIDATIONS_NAME
        if not path.exists():
            return {}
        where = str(path)
        try:
            marks = _Marks.model_validate(_read_object(path, where))
        except ValidationError as error:
            raise _shape_error(where, error) from None
        if marks.formato != RELATO_VALIDATIONS_FORMAT:
            raise RelatoFileError(where, f"campo formato: no es {RELATO_VALIDATIONS_FORMAT}")
        result: dict[str, TextValidation] = {}
        for key, mark in marks.relatos.items():
            if not is_relato_key(key):
                raise RelatoFileError(where, "clave de marca no válida")
            try:
                day = date.fromisoformat(mark.fecha)
            except ValueError:
                raise RelatoFileError(where, "campo fecha: no es una fecha") from None
            result[key] = TextValidation(day, mark.comentario, mark.sha256)
        return result
