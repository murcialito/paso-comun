"""Lectura estricta de las anotaciones de hojas históricas — historia #306, ADR 0074.

`<root>/<ine>/anotaciones.json` (por defecto `curated/catastro_historico/`) es entrada humana
versionada en un repo **público**. Formato cerrado:

    {"municipio": "28043",
     "procedencia": "Dirección General del Catastro, cartografía histórica, Sede Electrónica",
     "anotaciones": [{"candidate_id": "<16 hex>", "hoja": "28043-3R-POL12",
                      "resultado": "consta|no_consta|no_concluyente",
                      "fecha_hoja": "2005", "fecha_acceso": "2026-11-28",
                      "reviewed_by": "<usuario de GitHub>",
                      "reviewed_at": "2026-11-28T10:00:00+01:00",
                      "huella_hoja": "<64 hex: la del encaje>",
                      "huella_candidato": "<64 hex: la del candidato>",
                      "separacion_confirmada": true, "nota": "opcional"}]}

`hoja` es el `unit_id` de la hoja encajada. En git no entra nada de la hoja (ni imagen ni
geometría), ni titularidad ni referencias catastrales. Cualquier clave, valor o texto fuera de
lo declarado rechaza el fichero entero. Con stdlib `json`, no pydantic: sus errores repiten el
valor de entrada (lección de #168). Los mensajes solo nombran campos, posiciones («anotación 3»)
y `candidate_id` ya validados; las claves desconocidas se cuentan sin nombrarlas.
"""

import json
import re
from datetime import date, datetime
from pathlib import Path

from parcel_intel.adapters.curated_candidates.files import _check_keys, _Invalid, _object
from parcel_intel.domain.candidate_review import is_candidate_id
from parcel_intel.domain.historic_sheet_annotation import (
    InvalidSheetAnnotationError,
    SheetAnnotation,
    SheetResult,
)
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.renovation_sheet import SOURCE_NAME
from parcel_intel.ports.errors import HistoricSheetAnnotationFileError

FILE_NAME = "anotaciones.json"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "procedencia", "anotaciones"})
_REQUIRED_KEYS = frozenset(
    {
        "candidate_id",
        "hoja",
        "resultado",
        "fecha_hoja",
        "fecha_acceso",
        "reviewed_by",
        "reviewed_at",
        "huella_hoja",
        "huella_candidato",
    }
)
_ALLOWED_KEYS = _REQUIRED_KEYS | {"separacion_confirmada", "nota"}
_RESULTS: dict[str, SheetResult] = {
    "consta": "consta",
    "no_consta": "no_consta",
    "no_concluyente": "no_concluyente",
}


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise _Invalid(f"{where}: {key} debe ser texto")
    return value


def _parse_annotation(raw: object, position: int) -> SheetAnnotation:
    where = f"anotación {position}"
    data = _object(raw, where)
    candidate_id = data.get("candidate_id")
    if not is_candidate_id(candidate_id):
        _check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, where)
        raise _Invalid(f"{where}: candidate_id no cumple ^[0-9a-f]{{16}}$")
    assert isinstance(candidate_id, str)  # garantizado por is_candidate_id
    _check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, candidate_id)
    result = _text(data, "resultado", candidate_id)
    if result not in _RESULTS:
        raise _Invalid(f"{candidate_id}: resultado no reconocido (válidos: {', '.join(_RESULTS)})")
    try:
        reviewed_at = datetime.fromisoformat(_text(data, "reviewed_at", candidate_id))
    except ValueError as exc:
        raise _Invalid(f"{candidate_id}: reviewed_at no es un instante ISO 8601") from exc
    try:
        access_date = date.fromisoformat(_text(data, "fecha_acceso", candidate_id))
    except ValueError as exc:
        raise _Invalid(f"{candidate_id}: fecha_acceso no es una fecha AAAA-MM-DD") from exc
    note = data.get("nota")
    if note is not None and not isinstance(note, str):
        raise _Invalid(f"{candidate_id}: nota debe ser texto")
    separation = data.get("separacion_confirmada")
    if separation is not None and not isinstance(separation, bool):
        raise _Invalid(f"{candidate_id}: separacion_confirmada debe ser true o false")
    try:
        return SheetAnnotation(
            candidate_id=candidate_id,
            unit_id=_text(data, "hoja", candidate_id),
            result=_RESULTS[result],
            sheet_date=_text(data, "fecha_hoja", candidate_id),
            access_date=access_date,
            reviewed_by=_text(data, "reviewed_by", candidate_id),
            reviewed_at=reviewed_at,
            sheet_fingerprint=_text(data, "huella_hoja", candidate_id),
            candidate_fingerprint=_text(data, "huella_candidato", candidate_id),
            separation_confirmed=separation,
            note=note,
        )
    except InvalidSheetAnnotationError as exc:
        raise _Invalid(str(exc)) from exc


def parse_annotations(text: str, municipality_code: str) -> tuple[SheetAnnotation, ...]:
    """Valida el texto completo de un `anotaciones.json`; lanza `_Invalid` con el motivo."""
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
    if top["procedencia"] != SOURCE_NAME:
        raise _Invalid("procedencia no es la de la Dirección General del Catastro")
    items = top["anotaciones"]
    if not isinstance(items, list):
        raise _Invalid("anotaciones debe ser una lista")
    annotations = [_parse_annotation(raw, position) for position, raw in enumerate(items, 1)]
    seen: set[tuple[str, str]] = set()
    for annotation in annotations:
        key = (annotation.candidate_id, annotation.unit_id)
        if key in seen:
            raise _Invalid(f"{annotation.candidate_id}: hoja repetida")
        seen.add(key)
    return tuple(annotations)


class CuratedSheetAnnotationFiles:
    """Implementa `HistoricSheetAnnotationSource` sobre `<root>/<ine>/anotaciones.json`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def annotations(self, municipality_code: str) -> tuple[SheetAnnotation, ...]:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self.path(municipality_code)
        if not path.is_file():
            return ()
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HistoricSheetAnnotationFileError(str(path), "no es UTF-8") from exc
        except OSError as exc:
            raise HistoricSheetAnnotationFileError(str(path), "no se puede leer") from exc
        try:
            return parse_annotations(text, municipality_code)
        except _Invalid as exc:
            raise HistoricSheetAnnotationFileError(str(path), str(exc)) from exc
