"""Entrada humana de una hoja de renovación (historias #308 y #384; ADR 0074 y 0079).

`curated/catastro_historico/<unit_id>/` tiene `hoja.json` y, según su `formato`:
- `hoja_renovacion@1` (cuadrícula, #308): `cruces.csv` (obligatorio);
- `hoja_renovacion_puntos@1` (puntos de control sobre PNOA, #384): `puntos_control.csv`
  (obligatorio) y `margen.csv` (opcional);
y, en los dos, `comprobacion.csv` y `aprobacion.json` (opcionales). Todos son de formato cerrado.
Una unidad con ficheros del otro método falla. La escribe una persona en una PR revisada; ningún
agente escribe aquí.

Validación con stdlib (lección de #168): los mensajes nombran solo el fichero y el campo,
nunca el valor; las claves desconocidas se cuentan, no se nombran. Los CSV se leen como bytes
y se decodifican en UTF-8 estricto, con cabecera exacta.
"""

import csv
import io
import json
import math
import re
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import (
    DECLARED_CRS_OPTIONS,
    PRODUCTS,
    ApprovalStatus,
    CheckPoint,
    CrossKind,
    DeclaredCross,
    DeclaredCrs,
    DetectionParams,
    FitMethod,
    PixelPoint,
    RenovationProduct,
    SheetApproval,
    SheetSpec,
    UndeclaredCrsError,
)
from parcel_intel.domain.renovation_sheet_points import (
    CONTROL_DETAILS,
    CONTROL_STATUSES,
    DISCARD_REASONS,
    MARGIN_AXES,
    ControlDiscardReason,
    MarginReading,
    PointSheetSpec,
    SheetControlPoint,
)
from parcel_intel.ports.errors import (
    CuratedSheetFormatError,
    CuratedSheetNotFoundError,
    SheetSourceUnavailableError,
)

UNIT_ID_RE = re.compile(r"[0-9]{5}-(?:2R|3R)-[A-Za-z0-9_]{1,40}")

SHEET_FILE = "hoja.json"
CROSSES_FILE = "cruces.csv"
CHECKS_FILE = "comprobacion.csv"
APPROVAL_FILE = "aprobacion.json"
CONTROL_POINTS_FILE = "puntos_control.csv"
MARGIN_FILE = "margen.csv"

SHEET_FORMAT = "hoja_renovacion@1"
POINT_SHEET_FORMAT = "hoja_renovacion_puntos@1"
APPROVAL_FORMAT = "aprobacion_encaje@1"

_SHEET_KEYS = frozenset(
    {
        "formato",
        "unit_id",
        "municipio_ine",
        "producto",
        "poligono",
        "hoja",
        "pdf",
        "pdf_sha256",
        "imagen_sha256",
        "imagen_ancho_px",
        "imagen_alto_px",
        "procedencia",
        "fecha_acceso",
        "escala",
        "crs_declarado",
        "paso_rejilla_m",
        "deteccion",
        "encajado_por",
        "encajado_en",
    }
)
_SHEET_OPTIONAL = frozenset({"deteccion"})
_POINT_SHEET_KEYS = _SHEET_KEYS - {"paso_rejilla_m", "deteccion"}
_DETECTION_KEYS = {
    "radio_ancla_px": "anchor_radius_px",
    "radio_busqueda_px": "search_radius_px",
    "brazo_px": "arm_px",
    "puntuacion_minima": "min_score",
}
_APPROVAL_KEYS = frozenset(
    {"formato", "unit_id", "estado", "huella_sha256", "revisado_por", "revisado_en", "nota"}
)
_APPROVAL_OPTIONAL = frozenset({"nota"})
CROSSES_HEADER = ["cruce_id", "tipo", "col", "row", "x", "y"]
CHECKS_HEADER = ["punto_id", "col", "row", "x_25830", "y_25830", "fuente_coordenada"]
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
MARGIN_HEADER = ["lectura_id", "eje", "col", "row", "valor"]
# Ficheros propios de cada método (CA13 de #384).
_METHOD_FILES: dict[FitMethod, tuple[str, ...]] = {
    "cuadricula": (CROSSES_FILE,),
    "puntos_control_pnoa": (CONTROL_POINTS_FILE, MARGIN_FILE),
}
_CROSS_KINDS: tuple[CrossKind, ...] = ("ancla", "control")
_APPROVAL_STATES: tuple[ApprovalStatus, ...] = ("aprobado", "rechazado")


# -- helpers tipados (lección de #137) --------------------------------------------------------


def _fail(path: str, detail: str) -> CuratedSheetFormatError:
    return CuratedSheetFormatError(path, detail)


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


def _integer(data: dict[str, object], key: str, path: str) -> int:
    value = data[key]
    if not isinstance(value, int) or isinstance(value, bool):
        raise _fail(path, f"{key} debe ser un entero")
    return value


def _number(value: object, key: str, path: str) -> float:
    if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(value):
        raise _fail(path, f"{key} debe ser un número finito")
    return float(value)


def _choice[T: str](value: object, options: tuple[T, ...], key: str, path: str) -> T:
    for option in options:
        if value == option:
            return option
    raise _fail(path, f"{key} no es un valor admitido")


def _relative(data: dict[str, object], key: str, path: str) -> str:
    value = _text(data, key, path)
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts or "\\" in value or value.startswith("/"):
        raise _fail(path, f"{key} debe ser una ruta relativa y sin «..»")
    return value


def _date(data: dict[str, object], key: str, path: str) -> date:
    raw = _text(data, key, path)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise _fail(path, f"{key} no es una fecha ISO") from exc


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


def _no_cadastral_reference(row: list[str], header: list[str], number: int, path: str) -> None:
    """Ninguna celda puede llevar una referencia catastral (CA6 de #384)."""
    for column, value in zip(header, row, strict=True):
        if CADASTRAL_REFERENCE_RE.search(value):
            raise _fail(
                path, f"fila {number}, campo {column}: no puede llevar una referencia catastral"
            )


class CuratedSheetFiles:
    """`RenovationSheetInputPort` sobre `root` (= `curated/catastro_historico/`). Las rutas
    `pdf` y `procedencia` de `hoja.json` son relativas a `data_root`."""

    def __init__(self, root: Path, data_root: Path) -> None:
        self._root = root
        self._data_root = data_root

    def list_units(self) -> tuple[str, ...]:
        if not self._root.is_dir():
            return ()
        return tuple(
            sorted(
                child.name
                for child in self._root.iterdir()
                if child.is_dir() and UNIT_ID_RE.fullmatch(child.name)
            )
        )

    def _unit_dir(self, unit_id: str) -> Path:
        if not UNIT_ID_RE.fullmatch(unit_id):
            raise CuratedSheetNotFoundError(unit_id, "identificador de unidad no válido")
        directory = self._root / unit_id
        if not directory.is_dir():
            raise CuratedSheetNotFoundError(unit_id, "no existe el directorio de la unidad")
        return directory

    def _read(self, unit_id: str, name: str, required: bool) -> bytes | None:
        file = self._unit_dir(unit_id) / name
        if not file.is_file():
            if required:
                raise CuratedSheetNotFoundError(unit_id, f"falta {name}")
            return None
        return file.read_bytes()

    # -- método (#384) ----------------------------------------------------------------------

    def read_method(self, unit_id: str) -> FitMethod:
        raw = self._read(unit_id, SHEET_FILE, required=True)
        assert raw is not None
        data = _json_object(raw, SHEET_FILE)
        method: FitMethod
        if data.get("formato") == SHEET_FORMAT:
            method = "cuadricula"
        elif data.get("formato") == POINT_SHEET_FORMAT:
            method = "puntos_control_pnoa"
        else:
            raise _fail(SHEET_FILE, "formato no admitido")
        directory = self._unit_dir(unit_id)
        for other, names in _METHOD_FILES.items():
            if other == method:
                continue
            for name in names:
                if (directory / name).exists():
                    raise _fail(name, "no corresponde al método de la unidad")
        return method

    # -- hoja.json ------------------------------------------------------------------------

    def read_sheet(self, unit_id: str) -> SheetSpec:
        raw = self._read(unit_id, SHEET_FILE, required=True)
        assert raw is not None
        path = SHEET_FILE
        data = _json_object(raw, path)
        if data.get("formato") == POINT_SHEET_FORMAT:
            raise _fail(path, f"formato debe ser {SHEET_FORMAT}")
        # CA3: sin crs admitido no se asume ninguno; se comprueba antes que el resto.
        crs = data.get("crs_declarado")
        if crs not in DECLARED_CRS_OPTIONS:
            raise UndeclaredCrsError()
        declared_crs: DeclaredCrs = _choice(crs, DECLARED_CRS_OPTIONS, "crs_declarado", path)
        _keys(data, _SHEET_KEYS, _SHEET_OPTIONAL, path)
        if data["formato"] != SHEET_FORMAT:
            raise _fail(path, f"formato debe ser {SHEET_FORMAT}")
        product: RenovationProduct = _choice(data["producto"], PRODUCTS, "producto", path)
        detection = self._detection(data.get("deteccion", {}), path)
        try:
            spec = SheetSpec(
                unit_id=_text(data, "unit_id", path),
                municipality_code=_text(data, "municipio_ine", path),
                product=product,
                polygon=_integer(data, "poligono", path),
                sheet_label=_text(data, "hoja", path),
                pdf=_relative(data, "pdf", path),
                pdf_sha256=_text(data, "pdf_sha256", path),
                image_sha256=_text(data, "imagen_sha256", path),
                image_width_px=_integer(data, "imagen_ancho_px", path),
                image_height_px=_integer(data, "imagen_alto_px", path),
                provenance_file=_relative(data, "procedencia", path),
                accessed_at=_date(data, "fecha_acceso", path),
                scale_denominator=_integer(data, "escala", path),
                declared_crs=declared_crs,
                grid_step_m=_integer(data, "paso_rejilla_m", path),
                detection=detection,
                fitted_by=_text(data, "encajado_por", path),
                fitted_at=_instant(data, "encajado_en", path),
            )
        except UndeclaredCrsError:
            raise
        except ValueError as exc:  # invariantes del dominio, sin valores en el mensaje
            raise _fail(path, str(exc)) from exc
        if spec.unit_id != unit_id:
            raise _fail(path, "unit_id no coincide con el directorio de la unidad")
        return spec

    @staticmethod
    def _detection(value: object, path: str) -> DetectionParams:
        if not isinstance(value, dict):
            raise _fail(path, "deteccion debe ser un objeto JSON")
        unknown = len(set(value) - set(_DETECTION_KEYS))
        if unknown:
            raise _fail(path, f"deteccion: {unknown} clave(s) desconocida(s)")
        params = {
            _DETECTION_KEYS[key]: _number(raw, f"deteccion.{key}", path)
            for key, raw in value.items()
        }
        try:
            return DetectionParams(**params)
        except ValueError as exc:
            raise _fail(path, str(exc)) from exc

    def read_point_sheet(self, unit_id: str) -> PointSheetSpec:
        """`hoja.json` de una unidad por puntos de control (#384): las claves de #308 sin
        `paso_rejilla_m` ni `deteccion`, que aquí son claves desconocidas."""
        raw = self._read(unit_id, SHEET_FILE, required=True)
        assert raw is not None
        path = SHEET_FILE
        data = _json_object(raw, path)
        crs = data.get("crs_declarado")
        if crs not in DECLARED_CRS_OPTIONS:
            raise UndeclaredCrsError()
        declared_crs: DeclaredCrs = _choice(crs, DECLARED_CRS_OPTIONS, "crs_declarado", path)
        if data.get("formato") == SHEET_FORMAT:
            raise _fail(path, f"formato debe ser {POINT_SHEET_FORMAT}")
        _keys(data, _POINT_SHEET_KEYS, frozenset(), path)
        if data["formato"] != POINT_SHEET_FORMAT:
            raise _fail(path, f"formato debe ser {POINT_SHEET_FORMAT}")
        product: RenovationProduct = _choice(data["producto"], PRODUCTS, "producto", path)
        try:
            spec = PointSheetSpec(
                unit_id=_text(data, "unit_id", path),
                municipality_code=_text(data, "municipio_ine", path),
                product=product,
                polygon=_integer(data, "poligono", path),
                sheet_label=_text(data, "hoja", path),
                pdf=_relative(data, "pdf", path),
                pdf_sha256=_text(data, "pdf_sha256", path),
                image_sha256=_text(data, "imagen_sha256", path),
                image_width_px=_integer(data, "imagen_ancho_px", path),
                image_height_px=_integer(data, "imagen_alto_px", path),
                provenance_file=_relative(data, "procedencia", path),
                accessed_at=_date(data, "fecha_acceso", path),
                scale_denominator=_integer(data, "escala", path),
                declared_crs=declared_crs,
                fitted_by=_text(data, "encajado_por", path),
                fitted_at=_instant(data, "encajado_en", path),
            )
        except UndeclaredCrsError:
            raise
        except ValueError as exc:  # invariantes del dominio, sin valores en el mensaje
            raise _fail(path, str(exc)) from exc
        if spec.unit_id != unit_id:
            raise _fail(path, "unit_id no coincide con el directorio de la unidad")
        return spec

    # -- puntos_control.csv y margen.csv (#384) --------------------------------------------

    def read_control_points(self, unit_id: str) -> tuple[SheetControlPoint, ...]:
        raw = self._read(unit_id, CONTROL_POINTS_FILE, required=True)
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

    def read_margin_readings(self, unit_id: str) -> tuple[MarginReading, ...]:
        raw = self._read(unit_id, MARGIN_FILE, required=False)
        if raw is None:
            return ()
        path = MARGIN_FILE
        readings: list[MarginReading] = []
        seen: set[str] = set()
        for number, row in enumerate(_csv_rows(raw, MARGIN_HEADER, path), start=2):
            _no_cadastral_reference(row, MARGIN_HEADER, number, path)
            reading_id, axis, col, row_px, value = row
            try:
                reading = MarginReading(
                    reading_id=reading_id,
                    axis=_choice(axis, MARGIN_AXES, f"fila {number}, campo eje", path),
                    pixel=PixelPoint(
                        col=_csv_number(col, "col", number, path),
                        row=_csv_number(row_px, "row", number, path),
                    ),
                    value=_csv_number(value, "valor", number, path),
                )
            except ValueError as exc:
                raise _fail(path, f"fila {number}: {exc}") from exc
            if reading.reading_id in seen:
                raise _fail(path, f"fila {number}: lectura_id repetido")
            seen.add(reading.reading_id)
            readings.append(reading)
        return tuple(sorted(readings, key=lambda r: r.reading_id))

    # -- cruces.csv -----------------------------------------------------------------------

    def read_declared_crosses(self, unit_id: str) -> tuple[DeclaredCross, ...]:
        raw = self._read(unit_id, CROSSES_FILE, required=True)
        assert raw is not None
        path = CROSSES_FILE
        crosses: list[DeclaredCross] = []
        seen: set[str] = set()
        for number, row in enumerate(_csv_rows(raw, CROSSES_HEADER, path), start=2):
            cross_id, kind, col, row_px, x, y = row
            try:
                cross = DeclaredCross(
                    cross_id=cross_id,
                    kind=_choice(kind, _CROSS_KINDS, f"fila {number}, campo tipo", path),
                    approx=PixelPoint(
                        col=_csv_number(col, "col", number, path),
                        row=_csv_number(row_px, "row", number, path),
                    ),
                    coordinate=(
                        _csv_number(x, "x", number, path),
                        _csv_number(y, "y", number, path),
                    ),
                )
            except ValueError as exc:
                raise _fail(path, f"fila {number}: {exc}") from exc
            if cross.cross_id in seen:
                raise _fail(path, f"fila {number}: cruce_id repetido")
            seen.add(cross.cross_id)
            crosses.append(cross)
        return tuple(sorted(crosses, key=lambda c: c.cross_id))

    # -- comprobacion.csv -----------------------------------------------------------------

    def read_check_points(self, unit_id: str) -> tuple[CheckPoint, ...]:
        raw = self._read(unit_id, CHECKS_FILE, required=False)
        if raw is None:
            return ()
        path = CHECKS_FILE
        points: list[CheckPoint] = []
        seen: set[str] = set()
        for number, row in enumerate(_csv_rows(raw, CHECKS_HEADER, path), start=2):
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

    # -- aprobacion.json ------------------------------------------------------------------

    def read_approval(self, unit_id: str) -> SheetApproval | None:
        raw = self._read(unit_id, APPROVAL_FILE, required=False)
        if raw is None:
            return None
        path = APPROVAL_FILE
        data = _json_object(raw, path)
        _keys(data, _APPROVAL_KEYS, _APPROVAL_OPTIONAL, path)
        if data["formato"] != APPROVAL_FORMAT:
            raise _fail(path, f"formato debe ser {APPROVAL_FORMAT}")
        note = data.get("nota")
        if note is not None and not isinstance(note, str):
            raise _fail(path, "nota debe ser texto")
        try:
            approval = SheetApproval(
                unit_id=_text(data, "unit_id", path),
                status=_choice(data["estado"], _APPROVAL_STATES, "estado", path),
                fingerprint_sha256=_text(data, "huella_sha256", path),
                reviewed_by=_text(data, "revisado_por", path),
                reviewed_at=_instant(data, "revisado_en", path),
                note=note,
            )
        except ValueError as exc:
            raise _fail(path, str(exc)) from exc
        if approval.unit_id != unit_id:
            raise _fail(path, "unit_id no coincide con el directorio de la unidad")
        return approval

    # -- procedencia ----------------------------------------------------------------------

    def check_provenance(self, spec: SheetSpec | PointSheetSpec) -> None:
        file = self._data_root.joinpath(*PurePosixPath(spec.provenance_file).parts)
        try:
            raw = file.read_bytes()
        except OSError as exc:
            raise SheetSourceUnavailableError("falta el fichero de procedencia de la hoja") from exc
        try:
            document = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise _fail("procedencia", "no es JSON válido en UTF-8") from exc
        if not isinstance(document, dict) or document.get("publicable", None) is not False:
            raise _fail("procedencia", 'debe declarar "publicable": false')
