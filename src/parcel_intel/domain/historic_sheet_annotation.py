"""Anotaciones de «consta / no consta» de los candidatos en las hojas de renovación del Catastro
— historia #306 (hija de #268), ADR 0074.

Una persona mira el recorte interno de una hoja encajada (2.ª o 3.ª renovación) con el trazado
de un candidato superpuesto y anota si el trazado **consta**, **no consta** o **no es
concluyente** en esa hoja. Este módulo valida esas anotaciones, detecta las caducadas (la hoja
se volvió a encajar o el candidato cambió, como en #168) y calcula el extremo documental de un
candidato: «consta en AAAA (2R)» y/o «no consta en AAAA (3R)». Nunca una fecha puntual del
corte ni su causa.

- Los mensajes de error nunca repiten el valor rechazado: el fichero vive en un repo público.
- Nada de la hoja (imagen, geometría) ni de Catastro entra aquí: solo ids, resultados y fechas.

Solo stdlib.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, get_args

from parcel_intel.domain.candidate_review import (
    candidate_fingerprint,
    is_candidate_id,
    is_sha256,
    note_problem,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.geometry import Point
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.renovation_sheet import (
    SOURCE_NAME,
    FittedSheet,
    RenovationProduct,
)

SheetResult = Literal["consta", "no_consta", "no_concluyente"]
AnnotationStatus = Literal["vigente", "caducada"]
ExtremeKind = Literal[
    "intervalo", "solo_consta", "solo_no_consta", "contradictorio", "sin_anotaciones"
]

# Un halo y un «consta/no consta» solo valen en una hoja `aproximada` si la persona confirma que
# el trazado queda a más del doble del RMSE LOO de cualquier lindera dudosa (nota de #437).
APPROXIMATE_SEPARATION_FACTOR = 2.0
# Margen del recorte alrededor del tramo, en metros sobre el terreno.
CROP_MARGIN_M = 150.0

_SHEET_DATE_RE = re.compile(r"([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?")
_UNIT_ID_RE = re.compile(r"[0-9]{5}-(?:2R|3R)-[A-Za-z0-9_]{1,40}")


class InvalidSheetAnnotationError(ValueError):
    """Una anotación no cumple sus invariantes. El mensaje empieza por «anotación N» o por el
    `candidate_id` (ya validado) y nunca repite el valor rechazado."""


def sheet_source_text(
    product: RenovationProduct, polygon: int, sheet_label: str, access_date: date
) -> str:
    """Procedencia de una anotación (CA6): la fuente, el producto, el polígono y la hoja, y la
    fecha de acceso."""
    return (
        f"{SOURCE_NAME}, {product}, polígono {polygon}, hoja {sheet_label}, "
        f"acceso {access_date.isoformat()}"
    )


def is_unit_id(value: object) -> bool:
    return isinstance(value, str) and _UNIT_ID_RE.fullmatch(value) is not None


def parse_sheet_date(text: str) -> tuple[int, str]:
    """`AAAA`, `AAAA-MM` o `AAAA-MM-DD` (fecha de la hoja) -> (año, texto). Otra forma o una
    fecha imposible: `ValueError` sin el valor."""
    match = _SHEET_DATE_RE.fullmatch(text)
    if match is None:
        raise ValueError("la fecha de la hoja debe ser AAAA, AAAA-MM o AAAA-MM-DD")
    year, month, day = match.group(1), match.group(2), match.group(3)
    try:
        date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        raise ValueError("la fecha de la hoja no existe") from None
    return int(year), text


@dataclass(frozen=True)
class SheetAnnotation:
    """Anotación de una persona sobre un par candidato-hoja."""

    candidate_id: str  # ^[0-9a-f]{16}$
    unit_id: str  # la hoja encajada: `28043-3R-POL12`
    result: SheetResult
    sheet_date: str  # AAAA[-MM[-DD]]: la de la hoja, nunca la de la consulta
    access_date: date  # fecha de acceso a la Sede Electrónica (procedencia)
    reviewed_by: str  # usuario de GitHub
    reviewed_at: datetime  # con zona horaria
    sheet_fingerprint: str  # `FittedSheet.fingerprint` que vio la persona
    candidate_fingerprint: str  # `candidate_fingerprint` que vio la persona
    separation_confirmed: bool | None = None  # solo en hojas `aproximada`
    note: str | None = None

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidSheetAnnotationError("anotación: candidate_id no cumple ^[0-9a-f]{16}$")
        if not is_unit_id(self.unit_id):
            self._fail("hoja no válida (<ine>-<2R|3R>-<polígono>)")
        if self.result not in get_args(SheetResult):
            self._fail("resultado no reconocido (consta, no_consta o no_concluyente)")
        try:
            parse_sheet_date(self.sheet_date)
        except ValueError as error:
            self._fail(str(error))
        if not isinstance(self.access_date, date) or isinstance(self.access_date, datetime):
            self._fail("fecha_acceso debe ser una fecha")
        if not is_github_user(self.reviewed_by):
            self._fail("necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail("necesita reviewed_at con zona horaria")
        if not is_sha256(self.sheet_fingerprint):
            self._fail("huella_hoja debe ser 64 hex minúsculas")
        if not is_sha256(self.candidate_fingerprint):
            self._fail("huella_candidato debe ser 64 hex minúsculas")
        if self.separation_confirmed is not None and not isinstance(
            self.separation_confirmed, bool
        ):
            self._fail("separacion_confirmada debe ser true o false")
        if self.note is not None:
            problem = note_problem(self.note)
            if problem is not None:
                self._fail(problem.replace("review_note", "nota"))

    @property
    def year(self) -> int:
        return parse_sheet_date(self.sheet_date)[0]

    def _fail(self, reason: str) -> None:
        raise InvalidSheetAnnotationError(f"{self.candidate_id}: {reason}")


# --- Geometría en píxeles (pura) ---------------------------------------------------------------


@dataclass(frozen=True)
class SheetImageRef:
    """Lo que hace falta de la imagen de trabajo de una hoja para ubicarla (`hoja.json`)."""

    unit_id: str
    image_sha256: str
    width_px: int
    height_px: int
    scale_denominator: int
    access_date: date


def invert_affine(
    a: float, b: float, c: float, d: float, e: float, f: float
) -> tuple[float, float, float, float, float, float]:
    """Inversa de `x = a + b·col + c·row`, `y = d + e·col + f·row` con la misma convención."""
    det = b * f - c * e
    if det == 0.0 or det != det:
        raise ValueError("la transformación no es invertible")
    ib, ic = f / det, -c / det
    ie, i_f = -e / det, b / det
    ia = -(ib * a + ic * d)
    id_ = -(ie * a + i_f * d)
    return ia, ib, ic, id_, ie, i_f


def to_pixels(sheet: FittedSheet, points: Sequence[Point]) -> tuple[tuple[float, float], ...]:
    """Puntos EPSG:25830 -> píxeles continuos de la imagen de trabajo."""
    t = sheet.transform
    ia, ib, ic, id_, ie, i_f = invert_affine(t.a, t.b, t.c, t.d, t.e, t.f)
    return tuple((ia + ib * x + ic * y, id_ + ie * x + i_f * y) for x, y in points)


def _segment_hits_rect(
    p: tuple[float, float], q: tuple[float, float], width: float, height: float
) -> bool:
    """Liang-Barsky: el segmento p-q toca el rectángulo [0, width] × [0, height]."""
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for pk, qk in ((-dx, p[0]), (dx, width - p[0]), (-dy, p[1]), (dy, height - p[1])):
        if pk == 0.0:
            if qk < 0.0:
                return False
            continue
        r = qk / pk
        if pk < 0.0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
    return True


def stretch_crosses_sheet(
    sheet: FittedSheet, image: SheetImageRef, lines: Sequence[Sequence[Point]]
) -> bool:
    """El tramo (líneas en EPSG:25830) toca la imagen de la hoja."""
    for line in lines:
        pixels = to_pixels(sheet, line)
        if len(pixels) == 1 and _segment_hits_rect(
            pixels[0], pixels[0], image.width_px, image.height_px
        ):
            return True
        for p, q in zip(pixels, pixels[1:], strict=False):
            if _segment_hits_rect(p, q, image.width_px, image.height_px):
                return True
    return False


def _inside_convex(hull: Sequence[tuple[float, float]], point: tuple[float, float]) -> bool:
    signs = []
    for i, (x1, y1) in enumerate(hull):
        x2, y2 = hull[(i + 1) % len(hull)]
        cross = (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1)
        if cross != 0.0:
            signs.append(cross > 0.0)
    return all(signs) or not any(signs)


def is_extrapolated(sheet: FittedSheet, lines: Sequence[Sequence[Point]]) -> bool:
    """Algún vértice del tramo queda fuera de la envolvente de los puntos de control (la afín
    extrapola, ADR 0043). Una hoja sin envolvente (por cuadrícula) no extrapola: `False`."""
    if not sheet.hull_px:
        return False
    hull = [(p.col, p.row) for p in sheet.hull_px]
    if len(hull) < 3:
        return True
    return any(
        not _inside_convex(hull, pixel) for line in lines for pixel in to_pixels(sheet, line)
    )


# --- Pares candidato-hoja ------------------------------------------------------------------------


@dataclass(frozen=True)
class SheetPair:
    candidate_id: str
    unit_id: str
    product: RenovationProduct
    polygon: int
    sheet_label: str
    accuracy: str
    loo_rmse_m: float
    extrapolated: bool
    sheet_fingerprint: str
    candidate_fingerprint: str


def list_pairs(
    candidates: Sequence[CutCandidate],
    sheets: Sequence[tuple[FittedSheet, SheetImageRef]],
) -> tuple[SheetPair, ...]:
    """Pares candidato-hoja en que el tramo toca la hoja, por candidate_id y unit_id."""
    pairs = []
    for candidate in sorted(candidates, key=lambda c: c.candidate_id):
        fingerprint = candidate_fingerprint(candidate)
        for sheet, image in sorted(sheets, key=lambda s: s[0].unit_id):
            if not stretch_crosses_sheet(sheet, image, candidate.stretch.lines):
                continue
            pairs.append(
                SheetPair(
                    candidate_id=candidate.candidate_id,
                    unit_id=sheet.unit_id,
                    product=sheet.product,
                    polygon=sheet.polygon,
                    sheet_label=sheet.sheet_label,
                    accuracy=sheet.accuracy,
                    loo_rmse_m=sheet.loo_rmse_m,
                    extrapolated=is_extrapolated(sheet, candidate.stretch.lines),
                    sheet_fingerprint=sheet.fingerprint,
                    candidate_fingerprint=fingerprint,
                )
            )
    return tuple(pairs)


@dataclass(frozen=True)
class SheetEvidenceRecord:
    """Lo que escribe el recorte interno de un par (CA2); sin imagen ni geometría de la hoja."""

    candidate_id: str
    unit_id: str
    product: RenovationProduct
    polygon: int
    sheet_label: str
    png_sha256: str
    png_file: str  # relativo al directorio de evidencia
    scale_denominator: int
    metres_per_pixel: float
    width_px: int
    height_px: int
    halo_m: float | None  # RMSE LOO si la hoja es `aproximada`
    extrapolated: bool


# --- Anotaciones frente al estado actual ---------------------------------------------------------


@dataclass(frozen=True)
class CheckedSheetAnnotation:
    annotation: SheetAnnotation
    status: AnnotationStatus
    stale_reasons: tuple[str, ...]  # «hoja» y/o «candidato» si caducada
    pair: SheetPair


@dataclass(frozen=True)
class SheetAnnotationState:
    municipality_code: str
    pairs: tuple[SheetPair, ...]
    annotations: tuple[CheckedSheetAnnotation, ...]  # por candidate_id y hoja

    def pending(self) -> tuple[SheetPair, ...]:
        """Pares sin anotación (una caducada cuenta como anotada: hay que renovarla)."""
        done = {(a.annotation.candidate_id, a.annotation.unit_id) for a in self.annotations}
        return tuple(p for p in self.pairs if (p.candidate_id, p.unit_id) not in done)

    def stale(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (a.annotation.candidate_id, a.annotation.unit_id)
            for a in self.annotations
            if a.status == "caducada"
        )

    def is_current(self) -> bool:
        return not self.stale()


def reconcile_annotations(
    municipality_code: str,
    candidates: Sequence[CutCandidate],
    sheets: Sequence[FittedSheet],
    pairs: Sequence[SheetPair],
    annotations: Sequence[SheetAnnotation],
) -> SheetAnnotationState:
    """Cruza anotaciones, candidatos, hojas y pares. Falla (`InvalidSheetAnnotationError`) ante
    un `candidate_id` inexistente, una hoja sin encaje, un par que no se cruza, un año fuera del
    periodo del producto, un par repetido o un resultado concluyente en una hoja `aproximada` sin
    la separación confirmada. Caducada = la huella de la hoja o la del candidato ya no es la que
    vio la persona."""
    by_candidate = {candidate.candidate_id for candidate in candidates}
    by_sheet = {sheet.unit_id: sheet for sheet in sheets}
    by_pair = {(p.candidate_id, p.unit_id): p for p in pairs}
    seen: set[tuple[str, str]] = set()
    checked: list[CheckedSheetAnnotation] = []
    for position, annotation in enumerate(annotations, 1):
        where = f"anotación {position} ({annotation.candidate_id})"
        key = (annotation.candidate_id, annotation.unit_id)
        if key in seen:
            raise InvalidSheetAnnotationError(f"{where}: par candidato-hoja repetido")
        seen.add(key)
        if annotation.candidate_id not in by_candidate:
            raise InvalidSheetAnnotationError(f"{where}: el candidato no existe")
        sheet = by_sheet.get(annotation.unit_id)
        if sheet is None:
            raise InvalidSheetAnnotationError(f"{where}: la hoja no tiene encaje")
        pair = by_pair.get(key)
        if pair is None:
            raise InvalidSheetAnnotationError(f"{where}: el tramo no cruza esa hoja")
        start, end = sheet.period
        if not start <= annotation.year <= end:
            raise InvalidSheetAnnotationError(
                f"{where}: la fecha de la hoja queda fuera del periodo del producto"
            )
        if (
            sheet.accuracy == "aproximada"
            and annotation.result != "no_concluyente"
            and annotation.separation_confirmed is not True
        ):
            raise InvalidSheetAnnotationError(
                f"{where}: en un encaje aproximado solo vale no_concluyente salvo que "
                "separacion_confirmada sea true (trazado a más del doble del LOO de toda "
                "lindera dudosa)"
            )
        reasons = tuple(
            reason
            for reason, ok in (
                ("hoja", annotation.sheet_fingerprint == sheet.fingerprint),
                ("candidato", annotation.candidate_fingerprint == pair.candidate_fingerprint),
            )
            if not ok
        )
        checked.append(
            CheckedSheetAnnotation(annotation, "caducada" if reasons else "vigente", reasons, pair)
        )
    checked.sort(key=lambda c: (c.annotation.candidate_id, c.annotation.unit_id))
    return SheetAnnotationState(municipality_code, tuple(pairs), tuple(checked))


# --- Extremo documental --------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtremeEnd:
    year: int
    product: RenovationProduct
    source: str  # `sheet_source_text`


@dataclass(frozen=True)
class DocumentaryExtreme:
    """«consta en AAAA (2R)» y/o «no consta en AAAA (3R)»: un intervalo documental con su
    fuente, nunca la fecha puntual del corte ni una causa."""

    candidate_id: str
    kind: ExtremeKind
    last_consta: ExtremeEnd | None
    first_no_consta: ExtremeEnd | None
    text: str

    @property
    def interval(self) -> tuple[int, int] | None:
        if self.kind != "intervalo" or self.last_consta is None or self.first_no_consta is None:
            return None
        return self.last_consta.year, self.first_no_consta.year


def _phrase(prefix: str, end: ExtremeEnd) -> str:
    return f"{prefix} en {end.year} ({end.product})"


def documentary_extreme(
    candidate_id: str, annotations: Sequence[CheckedSheetAnnotation]
) -> DocumentaryExtreme:
    """Con las anotaciones vigentes del candidato: el último año con «consta» y el primero con
    «no consta» (los `no_concluyente` cuentan como sin anotar). Un «consta» posterior a un «no
    consta» es `contradictorio`."""
    ends: dict[str, list[ExtremeEnd]] = {"consta": [], "no_consta": []}
    for item in annotations:
        a = item.annotation
        if a.candidate_id != candidate_id or item.status != "vigente":
            continue
        if a.result == "no_concluyente":
            continue
        ends[a.result].append(
            ExtremeEnd(
                a.year,
                item.pair.product,
                sheet_source_text(
                    item.pair.product, item.pair.polygon, item.pair.sheet_label, a.access_date
                ),
            )
        )
    last_consta = max(ends["consta"], key=lambda e: e.year, default=None)
    first_no = min(ends["no_consta"], key=lambda e: e.year, default=None)
    if last_consta is None and first_no is None:
        return DocumentaryExtreme(candidate_id, "sin_anotaciones", None, None, "sin anotaciones")
    if last_consta is not None and first_no is not None:
        if last_consta.year > first_no.year:
            return DocumentaryExtreme(
                candidate_id,
                "contradictorio",
                last_consta,
                first_no,
                f"no concluyente: {_phrase('consta', last_consta)} es posterior a "
                f"{_phrase('no consta', first_no)}",
            )
        return DocumentaryExtreme(
            candidate_id,
            "intervalo",
            last_consta,
            first_no,
            f"{_phrase('consta', last_consta)}; {_phrase('no consta', first_no)}",
        )
    if last_consta is not None:
        return DocumentaryExtreme(
            candidate_id, "solo_consta", last_consta, None, _phrase("consta", last_consta)
        )
    assert first_no is not None
    return DocumentaryExtreme(
        candidate_id, "solo_no_consta", None, first_no, _phrase("no consta", first_no)
    )
