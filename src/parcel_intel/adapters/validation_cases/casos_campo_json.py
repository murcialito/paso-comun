"""Lectura y escritura de `curated/validacion/campo/<ine>.json` — historia #547, ADR 0125.

`CasosCampoFiles(root)` implementa `FieldCaseSource` y `FieldCaseSink`. Solo lee y escribe
`<root>/<ine>.json`: no toca `casos.json`, `casos_schema.py`, `geometrias_curadas.py` ni
`congelacion.py`. El render es único (orden de claves fijo, coordenadas a 0,1 m, `\\n` final),
así que dos derivaciones iguales dan los mismos bytes. Antes de escribir, el documento entero
pasa el esquema (`problemas_casos_campo`); la escritura es atómica (temporal en el mismo
directorio y `os.replace`).
"""

import json
import os
import re
import tempfile
from pathlib import Path

from parcel_intel.adapters.validation_cases.casos_campo_schema import (
    leer_documento,
    problemas_casos_campo,
)
from parcel_intel.domain.field_case import (
    EXCLUSION_REASONS,
    FIELD_CASE_USE,
    FIELD_CASES_FORMAT,
    CollectionSummary,
    DiscardReason,
    ExclusionReason,
    FieldCase,
    FieldCaseFile,
    FieldCaseRole,
    FieldLabel,
    InvalidFieldCaseError,
)
from parcel_intel.domain.field_check import FieldCollection
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.ports.errors import FieldCaseFileError, FieldCaseSinkError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_MAX_SHOWN = 5


def _case_document(case: FieldCase) -> dict[str, object]:
    return {
        "coleccion": case.collection,
        "id": case.element_id,
        "etiqueta": case.label,
        "resultado": case.result,
        "mes": case.month,
        "rol": case.role,
        "huella_sha256": case.fingerprint,
        "geometria": {
            "type": "MultiLineString",
            "srid": case.geometry.srid,
            "coordinates": [
                [[round(x, 1), round(y, 1)] for x, y in line] for line in case.geometry.lines
            ],
        },
    }


def _summary_document(summary: CollectionSummary) -> dict[str, object]:
    return {
        "positivo": summary.positives,
        "negativo": summary.negatives,
        "fuera": dict(summary.excluded),
        "descartadas": dict(summary.discarded),
    }


def casos_campo_document(file: FieldCaseFile) -> dict[str, object]:
    return {
        "formato": FIELD_CASES_FORMAT,
        "municipio": file.municipality_code,
        "uso": FIELD_CASE_USE,
        "casos": [_case_document(case) for case in file.cases],
        "resumen": {collection: _summary_document(s) for collection, s in file.summary},
    }


def render_casos_campo(file: FieldCaseFile) -> bytes:
    text = json.dumps(casos_campo_document(file), ensure_ascii=False, indent=2)
    return (text + "\n").encode("utf-8")


def _joined(problems: list[str]) -> str:
    shown = "; ".join(problems[:_MAX_SHOWN])
    rest = len(problems) - _MAX_SHOWN
    return shown if rest <= 0 else f"{shown}; y {rest} problemas más"


def _parse(document: dict[str, object]) -> FieldCaseFile:
    """Convierte un documento ya validado por el esquema en el objeto de dominio."""
    raw_cases = document["casos"]
    assert isinstance(raw_cases, list)
    cases = tuple(_case(raw) for raw in raw_cases)
    raw_summary = document["resumen"]
    assert isinstance(raw_summary, dict)
    summary: list[tuple[FieldCollection, CollectionSummary]] = []
    for collection in ("indicios", "candidatos"):
        block = raw_summary[collection]
        assert isinstance(block, dict)
        summary.append((_collection(collection), _summary(block)))
    code = document["municipio"]
    assert isinstance(code, str)
    return FieldCaseFile(code, cases, tuple(summary))


def _collection(value: object) -> FieldCollection:
    return "indicios" if value == "indicios" else "candidatos"


def _summary(block: dict[str, object]) -> CollectionSummary:
    excluded = block["fuera"]
    discarded = block["descartadas"]
    assert isinstance(excluded, dict) and isinstance(discarded, dict)
    positives, negatives = block["positivo"], block["negativo"]
    assert isinstance(positives, int) and isinstance(negatives, int)
    return CollectionSummary(
        positives=positives,
        negatives=negatives,
        excluded=tuple((_exclusion(k), int(v)) for k, v in excluded.items()),
        discarded=tuple((_discard(k), int(v)) for k, v in discarded.items()),
    )


def _exclusion(value: str) -> ExclusionReason:
    for reason in EXCLUSION_REASONS:
        if reason == value:
            return reason
    raise InvalidFieldCaseError("casos: motivo desconocido")


def _discard(value: str) -> DiscardReason:
    return "campo_caducado" if value == "campo_caducado" else "campo_huerfano"


def _case(raw: object) -> FieldCase:
    assert isinstance(raw, dict)
    geometry = raw["geometria"]
    assert isinstance(geometry, dict)
    lines = geometry["coordinates"]
    assert isinstance(lines, list)
    label: FieldLabel = "positivo" if raw["etiqueta"] == "positivo" else "negativo"
    role: FieldCaseRole = "desempate" if raw["rol"] == "desempate" else "revisora"
    return FieldCase(
        collection=_collection(raw["coleccion"]),
        element_id=str(raw["id"]),
        geometry=MultiLineGeometry(
            tuple(tuple((float(x), float(y)) for x, y in line) for line in lines), 25830
        ),
        label=label,
        month=str(raw["mes"]),
        role=role,
        fingerprint=str(raw["huella_sha256"]),
    )


def parse_casos_campo(data: bytes, file_name: str) -> FieldCaseFile:
    """Valida los bytes de un fichero; lanza `FieldCaseFileError` (sin valores) si no vale."""
    document, problems = leer_documento(data)
    if not problems:
        problems = problemas_casos_campo(document, file_name)
    if problems:
        raise FieldCaseFileError(f"{file_name}: {_joined(problems)}")
    assert isinstance(document, dict)
    try:
        return _parse(document)
    except InvalidFieldCaseError as error:
        raise FieldCaseFileError(f"{file_name}: {error}") from error


class CasosCampoFiles:
    """`FieldCaseSource` y `FieldCaseSink` sobre `<root>/<ine>.json`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        return self._root / f"{municipality_code}.json"

    def read(self, municipality_code: str) -> FieldCaseFile | None:
        path = self.path(municipality_code)
        if not path.is_file():
            return None
        try:
            data = path.read_bytes()
        except OSError as error:
            raise FieldCaseFileError(f"{path.name}: no se puede leer") from error
        return parse_casos_campo(data, path.name)

    def write(self, file: FieldCaseFile) -> None:
        path = self.path(file.municipality_code)
        data = render_casos_campo(file)
        try:
            parse_casos_campo(data, path.name)
        except FieldCaseFileError as error:
            raise FieldCaseSinkError(
                f"el documento no cumple su esquema: {error.detail}"
            ) from error
        temporary: str | None = None
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(
                prefix=f".{file.municipality_code}.", suffix=".tmp", dir=self._root
            )
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            os.replace(temporary, path)
            temporary = None
        except OSError as error:
            raise FieldCaseSinkError(f"{path.name}: no se pudo escribir") from error
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)

    def remove(self, municipality_code: str) -> None:
        path = self.path(municipality_code)
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            raise FieldCaseSinkError(f"{path.name}: no se pudo borrar") from error

    def matches(self, municipality_code: str, file: FieldCaseFile | None) -> bool:
        path = self.path(municipality_code)
        if file is None:
            return not path.exists()
        if not path.is_file():
            return False
        try:
            return path.read_bytes() == render_casos_campo(file)
        except OSError:
            return False
