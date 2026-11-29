"""Lectura estricta de las observaciones por vuelo de los candidatos — historia #252, ADR 0063.

`<root>/<ine>/observaciones.json` (por defecto `curated/candidatos/`) es entrada humana
versionada en un repo **público**. Formato cerrado:

    {"municipio": "28043",
     "observaciones": [{"candidate_id": "<16 hex>", "vuelo": "2006", "estado": "visible",
                        "reviewed_by": "<usuario de GitHub>",
                        "reviewed_at": "2026-11-28T10:00:00+01:00",
                        "imagen_sha256": "<64 hex: la huella de observaciones-candidatos>",
                        "nota": "opcional"}]}

`vuelo` es la etiqueta de `vintage_label` (clave de `FLIGHTS`). Cualquier clave, valor o
texto fuera de lo declarado rechaza el fichero entero. Con stdlib `json`, no pydantic: sus
errores repiten el valor de entrada (lección de #168). Los mensajes solo nombran campos,
posiciones («observación 3») y `candidate_id` ya validados; las claves desconocidas se
cuentan sin nombrarlas.
"""

import json
import re
from datetime import datetime
from pathlib import Path

from parcel_intel.adapters.curated_candidates.files import _check_keys, _Invalid, _object
from parcel_intel.domain.candidate_review import is_candidate_id
from parcel_intel.domain.disappearance import (
    InvalidYearObservationError,
    ObservationState,
    YearObservation,
    vintage_from_label,
    vintage_label,
)
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.errors import YearObservationFileError

FILE_NAME = "observaciones.json"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "observaciones"})
_REQUIRED_KEYS = frozenset(
    {"candidate_id", "vuelo", "estado", "reviewed_by", "reviewed_at", "imagen_sha256"}
)
_ALLOWED_KEYS = _REQUIRED_KEYS | {"nota"}
_STATES: dict[str, ObservationState] = {
    "visible": "visible",
    "no_visible": "no_visible",
    "no_concluyente": "no_concluyente",
}


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise _Invalid(f"{where}: {key} debe ser texto")
    return value


def _parse_observation(raw: object, position: int) -> YearObservation:
    where = f"observación {position}"
    data = _object(raw, where)
    candidate_id = data.get("candidate_id")
    if not is_candidate_id(candidate_id):
        _check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, where)
        raise _Invalid(f"{where}: candidate_id no cumple ^[0-9a-f]{{16}}$")
    assert isinstance(candidate_id, str)  # garantizado por is_candidate_id
    _check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, candidate_id)
    vintage = vintage_from_label(_text(data, "vuelo", candidate_id))
    if vintage is None:
        raise _Invalid(f"{candidate_id}: vuelo no reconocido")
    state = _text(data, "estado", candidate_id)
    if state not in _STATES:
        raise _Invalid(f"{candidate_id}: estado no reconocido (válidos: {', '.join(_STATES)})")
    try:
        reviewed_at = datetime.fromisoformat(_text(data, "reviewed_at", candidate_id))
    except ValueError as exc:
        raise _Invalid(f"{candidate_id}: reviewed_at no es un instante ISO 8601") from exc
    note = data.get("nota")
    if note is not None and not isinstance(note, str):
        raise _Invalid(f"{candidate_id}: nota debe ser texto")
    try:
        return YearObservation(
            candidate_id=candidate_id,
            vintage=vintage,
            state=_STATES[state],
            reviewed_by=_text(data, "reviewed_by", candidate_id),
            reviewed_at=reviewed_at,
            image_sha256=_text(data, "imagen_sha256", candidate_id),
            note=note,
        )
    except InvalidYearObservationError as exc:
        raise _Invalid(str(exc)) from exc


def parse_observations(text: str, municipality_code: str) -> tuple[YearObservation, ...]:
    """Valida el texto completo de un `observaciones.json`; lanza `_Invalid` con el motivo."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    top = _object(document, "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise _Invalid("municipio no coincide con el directorio")
    items = top["observaciones"]
    if not isinstance(items, list):
        raise _Invalid("observaciones debe ser una lista")
    observations = [_parse_observation(raw, position) for position, raw in enumerate(items, 1)]
    seen: set[tuple[str, str]] = set()
    for observation in observations:
        key = (observation.candidate_id, vintage_label(observation.vintage))
        if key in seen:
            raise _Invalid(f"{observation.candidate_id}: vuelo repetido")
        seen.add(key)
    return tuple(observations)


class CuratedYearObservationFiles:
    """Implementa `YearObservationSource` sobre `<root>/<ine>/observaciones.json`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def observations(self, municipality_code: str) -> tuple[YearObservation, ...]:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self.path(municipality_code)
        if not path.is_file():
            return ()
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise YearObservationFileError(str(path), "no es UTF-8") from exc
        except OSError as exc:
            raise YearObservationFileError(str(path), "no se puede leer") from exc
        try:
            return parse_observations(text, municipality_code)
        except _Invalid as exc:
            raise YearObservationFileError(str(path), str(exc)) from exc
