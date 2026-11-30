"""Marca interna de «zona edificada» por trozo de indicio (historia #414, ADR 0084).

Un trozo de un indicio (`indicio_pieces`) es zona edificada (`si`) si tiene un tramo
CONTINUO de al menos `BUILT_ZONE_MIN_RUN_M` a no más de `BUILT_ZONE_DISTANCE_M` de alguna
construcción de Catastro; si no, `no`. Si falta el dato de construcciones que lo cubre, la
marca es `sin_datos` con su motivo: nunca `no`. Decisión del fundador del 2026-11-29 (#328);
los umbrales son valores iniciales no validados.

Funciones puras, deterministas, sin red ni LLM. Las huellas de construcción no llevan
referencia catastral ni ningún otro atributo: solo su tipo y su geometría. Solo stdlib.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, get_args

from parcel_intel.domain.geometry import (
    Geometry,
    Line,
    Point,
    distance_point_to_shape,
    shape_bbox,
    shape_segments,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex

BUILT_ZONE_METHOD = "zona_edificada@2"
BUILT_ZONE_DISTANCE_M = 25.0
"""Distancia máxima (inclusiva) a una construcción. Decisión del fundador 2026-11-29 (#328) con
10 m; sube a 25 m el 2026-11-30 tras la primera ejecución real (CA7, PR de #414): la referencia
de Colmenar pasa entre chalés a 15–25 m, detrás de su jardín (método `zona_edificada@2`)."""
BUILT_ZONE_MIN_RUN_M = 100.0
"""Longitud continua mínima (inclusiva) del tramo cercano. Ídem."""
BUILT_ZONE_STEP_M = 1.0
"""Paso de muestreo a lo largo del trozo."""
BUILT_ZONE_THRESHOLDS_NOTE = "valores iniciales no validados"
"""Los tres valores anteriores se revisan con el fundador sobre los casos reales; cambiar
cualquiera sube la versión de `BUILT_ZONE_METHOD`."""

BUILT_ZONE_COMPLETENESS_NOTE = (
    "respuesta válida sin numberMatched/numberReturned se da por completa: el límite del"
    " servicio es de área y se detecta por su excepción; si trae los contadores, se"
    " comprueba numberReturned < numberMatched"
)
"""Criterio de completitud de cada consulta de construcciones: `wfsBU.aspx` no devuelve los
contadores (primera ejecución real, 2026-11-30; decisión del fundador en la PR de #414). Se
anota en la procedencia de cada consulta del informe interno."""

BuiltZoneMark = Literal["si", "no", "sin_datos"]
ConstructionKind = Literal["edificio", "otra_construccion", "parte_edificio"]
"""`parte_edificio`: `bu:BuildingPart` con plantas sobre rasante (las de solo sótano no se
cuentan); algunas sobresalen de la huella de su `bu:Building` (decisión del fundador,
2026-11-30)."""

_METRIC_SRID = 25830
_RECORD_ID_RE = re.compile(r"[0-9a-f]{16}")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


@dataclass(frozen=True)
class ConstructionFootprint:
    """Huella de una construcción: tipo y anillos exteriores en EPSG:25830. Sin referencia
    catastral, sin identificador y sin ningún otro atributo."""

    kind: ConstructionKind
    geometry: Geometry

    def __post_init__(self) -> None:
        if self.kind not in get_args(ConstructionKind):
            raise ValueError(f"tipo de construcción desconocido: {self.kind!r}")
        if self.geometry.srid != _METRIC_SRID:
            raise ValueError(f"la huella debe estar en EPSG:{_METRIC_SRID}")


@dataclass(frozen=True)
class ConstructionsInArea:
    """Construcciones de un área y la procedencia de cada consulta, también si no hay
    ninguna construcción (lección de #27)."""

    footprints: tuple[ConstructionFootprint, ...]
    provenance: tuple[Provenance, ...]


def _finite_non_negative(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0.0
    )


@dataclass(frozen=True)
class BuiltZoneAssessment:
    mark: BuiltZoneMark
    length_m: float  # longitud del trozo
    longest_run_m: float | None  # mayor racha que atraviesa el trozo; None solo si sin_datos
    reason: str | None  # solo si sin_datos (y obligatorio entonces)

    def __post_init__(self) -> None:
        if self.mark not in get_args(BuiltZoneMark):
            raise ValueError(f"marca desconocida: {self.mark!r}")
        if not _finite_non_negative(self.length_m):
            raise ValueError("length_m debe ser un número finito no negativo")
        if self.mark == "sin_datos":
            if self.longest_run_m is not None:
                raise ValueError("sin_datos no lleva longest_run_m")
            if not isinstance(self.reason, str) or not self.reason.strip():
                raise ValueError("sin_datos exige un motivo")
            return
        if self.reason is not None:
            raise ValueError("solo sin_datos lleva motivo")
        if not _finite_non_negative(self.longest_run_m):
            raise ValueError("longest_run_m debe ser un número finito no negativo")
        assert self.longest_run_m is not None
        if (self.mark == "si") != (self.longest_run_m >= BUILT_ZONE_MIN_RUN_M):
            raise ValueError("la marca no casa con longest_run_m y BUILT_ZONE_MIN_RUN_M")


@dataclass(frozen=True)
class StretchBuiltZone:
    record_id: str  # 16 hexadecimales: el del registro del informe interno de discrepancias
    piece_index: int  # índice en indicio_pieces(zone)
    assessment: BuiltZoneAssessment

    def __post_init__(self) -> None:
        if not isinstance(self.record_id, str) or not _RECORD_ID_RE.fullmatch(self.record_id):
            raise ValueError("record_id debe ser 16 hexadecimales en minúscula")
        if (
            not isinstance(self.piece_index, int)
            or isinstance(self.piece_index, bool)
            or self.piece_index < 0
        ):
            raise ValueError("piece_index debe ser un entero no negativo")


@dataclass(frozen=True)
class MunicipalBuiltZoneReport:
    municipality_code: str
    method: str  # BUILT_ZONE_METHOD
    discrepancy_criterion_id: str  # el del informe interno leído
    indicio_count: int  # indicios publicables evaluados
    construction_provenance: tuple[Provenance, ...]  # ordenadas (source, url, fecha, licencia)
    tiles_requested: int
    tiles_failed: int
    stretches: tuple[StretchBuiltZone, ...]  # orden: indicio (orden del informe), luego trozo

    def __post_init__(self) -> None:
        if not _MUNICIPALITY_RE.fullmatch(self.municipality_code):
            raise ValueError("municipality_code debe tener 5 dígitos")
        if not 0 <= self.tiles_failed <= self.tiles_requested:
            raise ValueError("tiles_failed debe estar entre 0 y tiles_requested")


def line_length(line: Line) -> float:
    """Longitud de una polilínea abierta (0 con menos de 2 puntos)."""
    return sum(
        math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False)
    )


def piece_samples(line: Line, step_m: float = BUILT_ZONE_STEP_M) -> tuple[tuple[Point, float], ...]:
    """(punto medio, longitud) de cada pieza: cada segmento en ceil(L/step) piezas iguales;
    los segmentos de longitud 0 no aportan piezas y no rompen la continuidad."""
    if not step_m > 0.0:
        raise ValueError(f"step_m debe ser positivo: {step_m!r}")
    samples: list[tuple[Point, float]] = []
    for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False):
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= 0.0:
            continue
        n = math.ceil(length / step_m)
        for k in range(n):
            t = (k + 0.5) / n
            samples.append(((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t), length / n))
    return tuple(samples)


def _footprint_key(footprint: ConstructionFootprint) -> tuple[str, tuple[tuple[Point, ...], ...]]:
    return (footprint.kind, footprint.geometry.rings)


def index_footprints(
    footprints: Sequence[ConstructionFootprint],
) -> GridIndex[ConstructionFootprint]:
    """Descarta las que no tienen ningún segmento; deduplica por (kind, rings) (una
    construcción que cruza el borde de dos teselas llega dos veces y cuenta una); ordena por
    (kind, rings)."""
    unique: dict[tuple[str, tuple[tuple[Point, ...], ...]], ConstructionFootprint] = {}
    for footprint in footprints:
        if shape_segments(footprint.geometry):
            unique.setdefault(_footprint_key(footprint), footprint)
    ordered = [unique[key] for key in sorted(unique)]
    return GridIndex.build([(shape_bbox(fp.geometry), fp) for fp in ordered])


def is_near(
    point: Point,
    index: GridIndex[ConstructionFootprint],
    distance_m: float = BUILT_ZONE_DISTANCE_M,
) -> bool:
    """`distance_point_to_shape(point, fp.geometry) <= distance_m` para alguna candidata del
    índice (consulta: el punto ampliado `distance_m`). Dentro de la huella cuenta 0. Mira
    todas las partes de una construcción de varias (lección 0001)."""
    x, y = point
    candidates = index.query((x - distance_m, y - distance_m, x + distance_m, y + distance_m))
    return any(distance_point_to_shape(point, fp.geometry) <= distance_m for fp in candidates)


def longest_runs(
    flags: Sequence[bool], lengths: Sequence[float], circular: bool
) -> tuple[float, ...]:
    """Para cada pieza, la longitud de la racha de piezas cercanas consecutivas a la que
    pertenece (0.0 si no es cercana). `circular`: la última pieza es contigua a la primera;
    todo cercano = total."""
    n = len(flags)
    if len(lengths) != n:
        raise ValueError("flags y lengths deben tener la misma longitud")
    if n == 0:
        return ()
    if all(flags):
        total = math.fsum(lengths)
        return (total,) * n
    result = [0.0] * n
    if circular:
        first_gap = next(i for i, flag in enumerate(flags) if not flag)
        order = [(first_gap + 1 + k) % n for k in range(n)]
    else:
        order = list(range(n))
    run: list[int] = []

    def flush() -> None:
        total = math.fsum(lengths[i] for i in run)
        for i in run:
            result[i] = total
        run.clear()

    for i in order:
        if flags[i]:
            run.append(i)
        else:
            flush()
    flush()
    return tuple(result)


def _chains(pieces: Sequence[Line], loops: bool) -> list[tuple[list[int], bool]]:
    """Cadenas de trozos (lista de índices en orden, y si es circular). Con `loops`, cada
    trozo es un ciclo de uno."""
    n = len(pieces)
    if loops:
        return [([i], True) for i in range(n)]
    starts: dict[Point, list[int]] = {}
    for j, piece in enumerate(pieces):
        if piece:
            starts.setdefault(piece[0], []).append(j)
    successor: dict[int, int] = {}
    claimed: set[int] = set()
    for i, piece in enumerate(pieces):
        if not piece:
            continue
        candidates = starts.get(piece[-1])
        if not candidates:
            continue
        j = candidates[0]  # el menor j: `starts` se llenó en orden
        if j in claimed:  # otro i menor ya lo conserva
            continue
        claimed.add(j)
        successor[i] = j
    chains: list[tuple[list[int], bool]] = []
    visited: set[int] = set()
    for i in range(n):
        if i in claimed:
            continue
        members = [i]
        visited.add(i)
        while members[-1] in successor and successor[members[-1]] not in visited:
            members.append(successor[members[-1]])
            visited.add(members[-1])
        chains.append((members, False))
    for i in range(n):  # lo que queda son ciclos: desde su menor índice
        if i in visited:
            continue
        members = [i]
        visited.add(i)
        while successor[members[-1]] != i:
            members.append(successor[members[-1]])
            visited.add(members[-1])
        chains.append((members, True))
    return chains


def _assessment(length_m: float, longest_run_m: float) -> BuiltZoneAssessment:
    mark: BuiltZoneMark = "si" if longest_run_m >= BUILT_ZONE_MIN_RUN_M else "no"
    return BuiltZoneAssessment(mark, length_m, longest_run_m, None)


def assess_indicio(
    pieces: Sequence[Line],
    index: GridIndex[ConstructionFootprint],
    unavailable: Sequence[str | None],
    loops: bool = False,
) -> tuple[BuiltZoneAssessment, ...]:
    """Un resultado por trozo, en orden.

    Encadena trozos (CA10): succ(i) = menor j con pieces[j][0] == pieces[i][-1] (igualdad
    exacta); si varios i apuntan al mismo j, solo el menor lo conserva. Las cadenas empiezan
    en los trozos sin predecesor; lo que queda son ciclos (se recorren desde su menor índice,
    circulares). Un trozo cerrado sobre sí mismo es un ciclo de uno. Con `loops` (los trozos
    son el pseudo-eje de los anillos de una franja, que da la vuelta entera) cada trozo es un
    ciclo de uno aunque su primer y su último punto no coincidan: la racha puede cruzar el
    arranque del anillo (sesgo hacia `si`, ADR 0084 §4).

    `longest_run_m` de un trozo = máximo de `longest_runs` sobre sus piezas. Si un trozo de
    una cadena está sin datos (`unavailable[i]` con su motivo), toda la cadena sale
    `sin_datos` con el primer motivo de la cadena (nunca `no`, CA3)."""
    if len(unavailable) != len(pieces):
        raise ValueError("unavailable debe tener un elemento por trozo")
    lengths = [line_length(piece) for piece in pieces]
    results: list[BuiltZoneAssessment | None] = [None] * len(pieces)
    for members, circular in _chains(pieces, loops):
        reason = next((unavailable[i] for i in members if unavailable[i] is not None), None)
        if reason is not None:
            for i in members:
                results[i] = BuiltZoneAssessment("sin_datos", lengths[i], None, reason)
            continue
        flags: list[bool] = []
        sample_lengths: list[float] = []
        owners: list[int] = []
        for i in members:
            for point, length in piece_samples(pieces[i]):
                flags.append(is_near(point, index))
                sample_lengths.append(length)
                owners.append(i)
        best = dict.fromkeys(members, 0.0)
        for owner, run in zip(owners, longest_runs(flags, sample_lengths, circular), strict=True):
            best[owner] = max(best[owner], run)
        for i in members:
            results[i] = _assessment(lengths[i], best[i])
    assert all(result is not None for result in results)
    return tuple(result for result in results if result is not None)
