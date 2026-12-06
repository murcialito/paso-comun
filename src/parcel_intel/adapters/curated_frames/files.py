"""Entrada humana del encaje de fotogramas históricos (historia #627; ADR de #621 §3 y §5).

`curated/fotogramas/<ine>/<candidate_id>/<vuelo>/` tiene `fotograma.json`
(`fotograma_puntos@1`), `puntos_control.csv` y `comprobacion.csv` (obligatorios: la
comprobación independiente lo es) y `aprobacion.json` (`aprobacion_encaje_fotograma@1`,
opcional). Son de formato cerrado y los escribe una persona en una PR revisada; ningún agente
escribe aquí. Mismo patrón que `catastro_historico/curated.py` (ADR 0079): los ayudantes de
lectura se copian, no se importan entre adapters.

Los mensajes nombran solo el fichero y el campo, nunca el valor; las claves desconocidas se
cuentan, no se nombran. Los CSV se leen como bytes y se decodifican en UTF-8 estricto.
"""

import csv
import io
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

from parcel_intel.domain.historic_frame import FRAME_FLIGHT_ORDER, FrameFlightId
from parcel_intel.domain.historic_frame_fit import (
    FRAME_APPROVAL_FORMAT,
    FRAME_SPEC_FORMAT,
    FrameApproval,
    FrameFitSpec,
    FrameUnitInput,
    FrameUnitRead,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import CheckPoint, PixelPoint
from parcel_intel.domain.renovation_sheet_points import (
    CONTROL_DETAILS,
    CONTROL_STATUSES,
    DISCARD_REASONS,
    ControlDiscardReason,
    SheetControlPoint,
)
from parcel_intel.ports.errors import CuratedFrameFormatError

SPEC_FILE = "fotograma.json"
CONTROL_POINTS_FILE = "puntos_control.csv"
CHECKS_FILE = "comprobacion.csv"
APPROVAL_FILE = "aprobacion.json"

_SPEC_KEYS = frozenset(
    {
        "formato",
        "municipio_ine",
        "candidato",
        "vuelo",
        "fotograma",
        "imagen_sha256",
        "encajado_por",
        "encajado_en",
    }
)
_APPROVAL_KEYS = frozenset(
    {"formato", "estado", "huella_sha256", "revisado_por", "revisado_en", "nota"}
)
_APPROVAL_OPTIONAL = frozenset({"nota"})
CONTROL_POINTS_HEADER = [
    "punto_id",
    "col",
    "row",
    "x_25830",
    "y_25830",
    "fuente_coordenada",
    "detalle",
    "estado",
    "motivo_descarte",
]
CHECKS_HEADER = ["punto_id", "col", "row", "x_25830", "y_25830", "fuente_coordenada"]
_APPROVAL_STATES: tuple[Literal["aprobado", "rechazado"], ...] = ("aprobado", "rechazado")
_INE_RE = re.compile(r"[0-9]{5}")
_CANDIDATE_RE = re.compile(r"[0-9a-f]{16}")


def _fail(path: str, detail: str) -> CuratedFrameFormatError:
    return CuratedFrameFormatError(path, detail)


def _keys(
    data: dict[str, object], allowed: frozenset[str], optional: frozenset[str], path: str
) -> None:
    unknown = len(set(data) - allowed)
    if unknown:
        raise _fail(path, f"{unknown} clave(s) desconocida(s)")
    for key in sorted(allowed - optional):
        if key not in data:
            raise _fail(path, f"falta el campo {key}")


def _text(data: dict[str, object], key: str, path: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value:
        raise _fail(path, f"{key} debe ser texto no vacío")
    return value


def _instant(data: dict[str, object], key: str, path: str) -> datetime:
    raw = _text(data, key, path)
    try:
        value = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise _fail(path, f"{key} no es un instante ISO 8601") from exc
    if value.tzinfo is None:
        raise _fail(path, f"{key} debe llevar zona horaria")
    return value


def _json_object(raw: bytes, path: str) -> dict[str, object]:
    try:
        document = json.loads(raw.decode("utf-8"))
    except ValueError as exc:  # UTF-8 o JSON inválidos
        raise _fail(path, "no es JSON válido en UTF-8") from exc
    if not isinstance(document, dict):
        raise _fail(path, "debe ser un objeto JSON")
    return {str(k): v for k, v in document.items()}


def _csv_rows(raw: bytes, header: list[str], path: str) -> list[list[str]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(path, "no es UTF-8") from exc
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or rows[0] != header:
        raise _fail(path, f"la cabecera debe ser exactamente {','.join(header)}")
    body: list[list[str]] = []
    for number, row in enumerate(rows[1:], start=2):
        if not row:
            continue
        if len(row) != len(header):
            raise _fail(path, f"fila {number}: número de columnas distinto de la cabecera")
        body.append(row)
    return body


def _csv_number(value: str, column: str, number: int, path: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise _fail(path, f"fila {number}, campo {column}: no es un número") from exc
    if not math.isfinite(parsed):
        raise _fail(path, f"fila {number}, campo {column}: no es un número finito")
    return parsed


def _choice[T: str](value: object, options: tuple[T, ...], where: str, path: str) -> T:
    for option in options:
        if value == option:
            return option
    raise _fail(path, f"{where} no es un valor admitido")


def _no_cadastral_reference(row: list[str], header: list[str], number: int, path: str) -> None:
    for column, value in zip(header, row, strict=True):
        if CADASTRAL_REFERENCE_RE.search(value):
            raise _fail(
                path, f"fila {number}, campo {column}: no puede llevar una referencia catastral"
            )


class CuratedFrameFiles:
    """Implementa `FrameControlPointSource` sobre `root` (= `curated/fotogramas/`)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def units(self, municipality_code: str) -> tuple[FrameUnitRead, ...]:
        if not _INE_RE.fullmatch(municipality_code):
            raise _fail("fotogramas", "código de municipio no válido")
        base = self._root / municipality_code
        if not base.is_dir():
            return ()
        found: list[FrameUnitRead] = []
        for candidate_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            for flight_dir in sorted(p for p in candidate_dir.iterdir() if p.is_dir()):
                names = (candidate_dir.name, flight_dir.name)
                try:
                    if not _CANDIDATE_RE.fullmatch(candidate_dir.name):
                        raise _fail("fotogramas", "un directorio de candidato no es un id")
                    if flight_dir.name not in FRAME_FLIGHT_ORDER:
                        raise _fail("fotogramas", "un directorio de vuelo no es un vuelo")
                    unit = self._unit(municipality_code, candidate_dir.name, flight_dir)
                except CuratedFrameFormatError as error:
                    found.append(FrameUnitRead(*names, error=str(error)))
                else:
                    found.append(FrameUnitRead(*names, unit=unit))
        return tuple(found)

    @staticmethod
    def _read(directory: Path, name: str, required: bool) -> bytes | None:
        file = directory / name
        if not file.is_file():
            if required:
                raise _fail(name, "falta el fichero")
            return None
        return file.read_bytes()

    def _unit(self, code: str, candidate_id: str, directory: Path) -> FrameUnitInput:
        spec = self._spec(directory)
        if (
            spec.municipality_code != code
            or spec.candidate_id != candidate_id
            or spec.flight_id != directory.name
        ):
            raise _fail(SPEC_FILE, "no coincide con el directorio de la unidad")
        return FrameUnitInput(
            spec=spec,
            control_points=self._control_points(directory),
            check_points=self._check_points(directory),
            approval=self._approval(directory),
        )

    def _spec(self, directory: Path) -> FrameFitSpec:
        raw = self._read(directory, SPEC_FILE, required=True)
        assert raw is not None
        path = SPEC_FILE
        data = _json_object(raw, path)
        _keys(data, _SPEC_KEYS, frozenset(), path)
        if data["formato"] != FRAME_SPEC_FORMAT:
            raise _fail(path, f"formato debe ser {FRAME_SPEC_FORMAT}")
        flight: FrameFlightId = _choice(data["vuelo"], FRAME_FLIGHT_ORDER, "vuelo", path)
        try:
            return FrameFitSpec(
                municipality_code=_text(data, "municipio_ine", path),
                candidate_id=_text(data, "candidato", path),
                flight_id=flight,
                frame_code=_text(data, "fotograma", path),
                image_sha256=_text(data, "imagen_sha256", path),
                fitted_by=_text(data, "encajado_por", path),
                fitted_at=_instant(data, "encajado_en", path),
            )
        except ValueError as exc:  # invariantes del dominio, sin valores en el mensaje
            raise _fail(path, str(exc)) from exc

    def _control_points(self, directory: Path) -> tuple[SheetControlPoint, ...]:
        raw = self._read(directory, CONTROL_POINTS_FILE, required=True)
        assert raw is not None
        path = CONTROL_POINTS_FILE
        points: list[SheetControlPoint] = []
        seen: set[str] = set()
        for number, row in enumerate(_csv_rows(raw, CONTROL_POINTS_HEADER, path), start=2):
            _no_cadastral_reference(row, CONTROL_POINTS_HEADER, number, path)
            point_id, col, row_px, x, y, source, detail, status, reason = row
            discard: ControlDiscardReason | None = None
            if reason:
                discard = _choice(
                    reason, DISCARD_REASONS, f"fila {number}, campo motivo_descarte", path
                )
            try:
                point = SheetControlPoint(
                    point_id=point_id,
                    pixel=PixelPoint(
                        col=_csv_number(col, "col", number, path),
                        row=_csv_number(row_px, "row", number, path),
                    ),
                    target_25830=(
                        _csv_number(x, "x_25830", number, path),
                        _csv_number(y, "y_25830", number, path),
                    ),
                    coordinate_source=source,
                    detail=_choice(detail, CONTROL_DETAILS, f"fila {number}, campo detalle", path),
                    status=_choice(status, CONTROL_STATUSES, f"fila {number}, campo estado", path),
                    discard_reason=discard,
                )
            except ValueError as exc:
                raise _fail(path, f"fila {number}: {exc}") from exc
            if point.point_id in seen:
                raise _fail(path, f"fila {number}: punto_id repetido")
            seen.add(point.point_id)
            points.append(point)
        return tuple(sorted(points, key=lambda p: p.point_id))

    def _check_points(self, directory: Path) -> tuple[CheckPoint, ...]:
        raw = self._read(directory, CHECKS_FILE, required=True)
        assert raw is not None
        path = CHECKS_FILE
        points: list[CheckPoint] = []
        seen: set[str] = set()
        for number, row in enumerate(_csv_rows(raw, CHECKS_HEADER, path), start=2):
            _no_cadastral_reference(row, CHECKS_HEADER, number, path)
            point_id, col, row_px, x, y, source = row
            try:
                point = CheckPoint(
                    point_id=point_id,
                    pixel=PixelPoint(
                        col=_csv_number(col, "col", number, path),
                        row=_csv_number(row_px, "row", number, path),
                    ),
                    target_25830=(
                        _csv_number(x, "x_25830", number, path),
                        _csv_number(y, "y_25830", number, path),
                    ),
                    coordinate_source=source,
                )
            except ValueError as exc:
                raise _fail(path, f"fila {number}: {exc}") from exc
            if point.point_id in seen:
                raise _fail(path, f"fila {number}: punto_id repetido")
            seen.add(point.point_id)
            points.append(point)
        return tuple(sorted(points, key=lambda p: p.point_id))

    def _approval(self, directory: Path) -> FrameApproval | None:
        raw = self._read(directory, APPROVAL_FILE, required=False)
        if raw is None:
            return None
        path = APPROVAL_FILE
        data = _json_object(raw, path)
        _keys(data, _APPROVAL_KEYS, _APPROVAL_OPTIONAL, path)
        if data["formato"] != FRAME_APPROVAL_FORMAT:
            raise _fail(path, f"formato debe ser {FRAME_APPROVAL_FORMAT}")
        note = data.get("nota")
        if note is not None and not isinstance(note, str):
            raise _fail(path, "nota debe ser texto")
        status = _choice(data["estado"], _APPROVAL_STATES, "estado", path)
        try:
            return FrameApproval(
                status=status,
                fingerprint_sha256=_text(data, "huella_sha256", path),
                reviewed_by=_text(data, "revisado_por", path),
                reviewed_at=_instant(data, "revisado_en", path),
                note=note,
            )
        except ValueError as exc:
            raise _fail(path, str(exc)) from exc
