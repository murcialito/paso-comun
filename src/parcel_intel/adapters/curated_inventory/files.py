"""Lectura estricta del estado curado del inventario de caminos — historia #238, ADR 0144.

`curated/inventario/estado.json` es una entrada humana, versionada en un repo **público** y
bajo la guardia de `curated/**`. Formato cerrado:

    {"formato": "inventario_caminos@1",
     "municipios": [{"ine": "28043", "estado": "sin_localizar", "fecha": "2026-11-25"}]}

Claves de la raíz: `formato` y `municipios`. De cada municipio: `ine`, `estado`, `fecha` (ISO,
día, no posterior a hoy) y `enlace` (solo `publicado`, https). Con stdlib `json` (lección de
#168): los motivos nombran campo y posición («municipio 3: estado») y cuentan las claves
desconocidas sin nombrarlas; nunca repiten un valor del fichero. Un fichero ausente falla.
"""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

from parcel_intel.domain.inventory_status import (
    INVENTORY_FORMAT,
    InvalidInventoryStatusError,
    InventoryState,
    InventoryStatusCatalog,
    MunicipalInventoryStatus,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.inventory_status import InventoryStatusFileError

DEFAULT_PATH = Path("curated/inventario/estado.json")
_TOP_KEYS = frozenset({"formato", "municipios"})
_ENTRY_REQUIRED = frozenset({"ine", "estado", "fecha"})
_ENTRY_ALLOWED = _ENTRY_REQUIRED | {"enlace"}
_STATES = {state.value: state for state in InventoryState}


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `InventoryStatusFileError`."""


def _object(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise _Invalid(f"{what} debe ser un objeto JSON")
    return {str(k): v for k, v in value.items()}


def _check_keys(
    data: dict[str, object], required: frozenset[str], allowed: frozenset[str], what: str
) -> None:
    missing = sorted(required - set(data))
    unknown = len(set(data) - allowed)
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"falta {', '.join(missing)}")
        if unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{what}: {'; '.join(parts)}")


def _iso_date(value: object, where: str, today: date) -> date:
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise _Invalid(f"{where}: fecha no es una fecha ISO (AAAA-MM-DD)") from exc
    if parsed > today:
        raise _Invalid(f"{where}: fecha posterior a hoy")
    return parsed


def _parse_entry(raw: object, position: int, today: date) -> MunicipalInventoryStatus:
    where = f"municipio {position}"
    data = _object(raw, where)
    _check_keys(data, _ENTRY_REQUIRED, _ENTRY_ALLOWED, where)
    ine = data["ine"]
    if not isinstance(ine, str):
        raise _Invalid(f"{where}: ine debe ser texto")
    state_value = data["estado"]
    state = _STATES.get(state_value) if isinstance(state_value, str) else None
    if state is None:
        raise _Invalid(f"{where}: estado")
    status_date = _iso_date(data["fecha"], where, today)
    link = data.get("enlace")
    if link is not None and not isinstance(link, str):
        raise _Invalid(f"{where}: enlace debe ser texto")
    if "enlace" in data and link is None:
        raise _Invalid(f"{where}: enlace debe ser texto")
    try:
        return MunicipalInventoryStatus(ine, state, status_date, link)
    except InvalidInventoryStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def parse_inventory_status(text: str, today: date) -> InventoryStatusCatalog:
    """Valida el texto completo de `estado.json`; lanza `_Invalid` con el motivo."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    top = _object(loaded, "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["formato"] != INVENTORY_FORMAT:
        raise _Invalid(f"formato: se espera {INVENTORY_FORMAT}")
    raw_entries = top["municipios"]
    if not isinstance(raw_entries, list) or not raw_entries:
        raise _Invalid("municipios debe ser una lista no vacía")
    return InventoryStatusCatalog(
        tuple(
            _parse_entry(raw, position, today) for position, raw in enumerate(raw_entries, start=1)
        )
    )


class CuratedInventoryStatusFile:
    """Implementa `InventoryStatusSource` sobre `curated/inventario/estado.json`."""

    def __init__(self, path: Path = DEFAULT_PATH, today: Callable[[], date] = date.today) -> None:
        self._path = path
        self._today = today

    def location(self) -> str:
        return str(self._path)

    def load(self) -> InventoryStatusCatalog:
        if not self._path.is_file():
            raise InventoryStatusFileError(self.location(), "no existe")
        try:
            text = self._path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InventoryStatusFileError(self.location(), "no es UTF-8") from exc
        except OSError as exc:
            raise InventoryStatusFileError(self.location(), "no se puede leer") from exc
        try:
            return parse_inventory_status(text, self._today())
        except _Invalid as exc:
            raise InventoryStatusFileError(self.location(), str(exc)) from exc
