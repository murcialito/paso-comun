"""Prioridad de red de un candidato a corte (historia #212, ADR 0065).

Señal **interna** para ordenar la revisión humana de los candidatos: si el tramo de
un candidato no se pudiera usar, ¿se parte la red pública (vías pecuarias y red del
IGN) en trozos? ¿Queda algún trozo sin otra salida (fondo de saco)? Es un **orden
relativo para revisar**, nunca gravedad, probabilidad ni dictamen, y no toca la
`confidence` del candidato ni su huella de revisión (ADR 0047).

Método (`prioridad_red@2`; @1 con el pseudo-eje anterior, historia #846): un grafo de
**piezas de 5 m** (`trail_samples`, ADR 0025) de las dos capas de red. Por candidato se
bloquea su tramo (y las piezas del mismo trazado sujeto a <= la tolerancia del par
sujeto–IGN) y se miran las componentes que tocaban el bloqueo. Determinista, sin LLM ni red.
Solo stdlib.

Sin ningún campo de titularidad, propietario, parcela ni referencia catastral: los
únicos identificadores que salen son de vías pecuarias e IGN (`NetworkTrailRef`).
"""

import math
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy import Measurement, trail_samples
from parcel_intel.domain.discrepancy_criterion import (
    METRIC_SRID,
    SAMPLE_STEP_M,
    SOURCE_PRECISION,
    CriterionRef,
    SourceKind,
    pair_tolerance_m,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Point,
    TrailShape,
    distance_point_to_shape,
    ring_perimeter,
    ring_signed_area,
    segment_distance,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.trail import Trail

NETWORK_PRIORITY_METHOD = CriterionRef("prioridad_red", 2)
"""Cualquier cambio de pesos, constantes o algoritmo sube la versión. @2 (historia #846, ADR
0147): las piezas salen del pseudo-eje con holgura de `trail_samples`."""

NETWORK_SOURCES: tuple[SourceKind, ...] = ("ign_red_transporte", "via_pecuaria_oficial")
"""Fuentes que forman red, en orden canónico. Ni Catastro ni los históricos."""

NETWORK_PRIORITY_WEIGHTS: Mapping[str, int] = MappingProxyType(
    {"une_partes": 2, "fondo_de_saco": 1}
)
"""Umbrales de producto razonados, no calibrados (ADR 0065, «a revisar con el fundador»)."""

MIN_PART_LENGTH_M = 25.0
"""Trozos más cortos se descartan como artefacto del borde del bloqueo."""

GRAPH_CELL_M = 50.0
"""Celda del índice de rejilla de las piezas del grafo."""

BOUNDARY_CELL_M = 250.0
"""Celda del índice de rejilla de los segmentos del límite municipal."""

PriorityStatus = Literal["calculada", "sin_datos"]
NetworkOutcome = Literal["une_partes", "alternativa", "sin_conexion"]
WeightKey = Literal["une_partes", "fondo_de_saco"]

_DECIMALS = 3
_POINT_DECIMALS = 2
_WEIGHT_ORDER: tuple[WeightKey, ...] = ("une_partes", "fondo_de_saco")
_EVIDENCE_ORDER = (
    "distancia_bloqueo_m",
    "pieza_m",
    "parte_minima_m",
    "longitud_tramo_m",
    "longitud_aislada_m",
)
CLOSING_SENTENCE = "Orden de revisión, no es gravedad ni dictamen."


def _rounded(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _rounded_point(point: Point) -> Point:
    return (round(point[0], _POINT_DECIMALS) + 0.0, round(point[1], _POINT_DECIMALS) + 0.0)


# --- Entidades ----------------------------------------------------------------


@dataclass(frozen=True)
class NetworkTrailRef:
    """Trazado de la red citado en la evidencia: solo vías pecuarias o IGN."""

    source: SourceKind
    trail_id: str

    def __post_init__(self) -> None:
        if self.source not in NETWORK_SOURCES:
            raise ValueError(f"fuente fuera de la red: {self.source!r}")
        if not isinstance(self.trail_id, str) or not self.trail_id.strip():
            raise ValueError("trail_id no puede estar vacío")


@dataclass(frozen=True)
class IsolatedPart:
    """Trozo de red separado del principal al bloquear el tramo."""

    length_m: float  # suma de pesos de sus piezas, 3 decimales
    has_exit: bool  # alguna pieza llega al límite del término
    dead_end: bool  # == not has_exit: fondo de saco
    trails: tuple[NetworkTrailRef, ...]  # ordenados (source, trail_id), sin repetidos
    nodes: tuple[Point, ...]  # unión de cada trazado con el tramo, a 0,01 m, ordenados

    def __post_init__(self) -> None:
        if self.length_m < 0.0:
            raise ValueError("length_m no puede ser negativa")
        if self.dead_end != (not self.has_exit):
            raise ValueError("dead_end debe ser lo contrario de has_exit")
        if not self.trails:
            raise ValueError("un trozo aislado necesita al menos un trazado")
        keys = [(t.source, t.trail_id) for t in self.trails]
        if keys != sorted(set(keys)):
            raise ValueError("trails debe ir ordenado por (source, trail_id) y sin repetidos")
        if list(self.nodes) != sorted(set(self.nodes)):
            raise ValueError("nodes debe ir ordenado y sin repetidos")


@dataclass(frozen=True)
class AppliedWeight:
    key: WeightKey
    weight: int  # el de NETWORK_PRIORITY_WEIGHTS
    count: int  # veces que se aplica (>= 1)

    def __post_init__(self) -> None:
        if self.key not in _WEIGHT_ORDER:
            raise ValueError(f"clave de peso desconocida: {self.key!r}")
        if self.count < 1:
            raise ValueError("un peso aplicado cuenta al menos una vez")


@dataclass(frozen=True)
class NetworkPriority:
    candidate_id: str
    municipality_code: str
    method: CriterionRef  # NETWORK_PRIORITY_METHOD
    status: PriorityStatus
    outcome: NetworkOutcome | None  # None solo si sin_datos
    score: int | None  # None solo si sin_datos; nunca 0 por falta de datos
    weights: tuple[AppliedWeight, ...]  # orden: une_partes, fondo_de_saco
    main_part_length_m: float | None  # solo con une_partes
    isolated_parts: tuple[IsolatedPart, ...]  # solo con une_partes
    discarded_parts: int  # trozos < MIN_PART_LENGTH_M descartados
    evidence: tuple[Measurement, ...]  # orden fijo; vacía si sin_datos
    reason: str | None  # solo si sin_datos

    def __post_init__(self) -> None:
        if self.discarded_parts < 0:
            raise ValueError("discarded_parts no puede ser negativo")
        if self.status == "sin_datos":
            self._check_no_data()
        elif self.status == "calculada":
            self._check_computed()
        else:
            raise ValueError(f"estado desconocido: {self.status!r}")

    def _check_no_data(self) -> None:
        if self.score is not None or self.outcome is not None:
            raise ValueError("una prioridad sin_datos no tiene puntuación ni resultado")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("una prioridad sin_datos necesita su motivo")
        if self.weights or self.isolated_parts or self.evidence:
            raise ValueError("una prioridad sin_datos no lleva pesos, partes ni evidencia")
        if self.main_part_length_m is not None or self.discarded_parts:
            raise ValueError("una prioridad sin_datos no lleva parte principal ni descartes")

    def _check_computed(self) -> None:
        if self.score is None or self.outcome is None:
            raise ValueError("una prioridad calculada lleva puntuación y resultado")
        if self.reason is not None:
            raise ValueError("una prioridad calculada no lleva motivo")
        if self.score < 0:
            raise ValueError("la puntuación no puede ser negativa")
        if self.score != sum(w.weight * w.count for w in self.weights):
            raise ValueError("la puntuación debe ser la suma de los pesos aplicados")
        for applied in self.weights:
            if applied.weight != NETWORK_PRIORITY_WEIGHTS[applied.key]:
                raise ValueError(f"peso de {applied.key!r} distinto del del método")
        keys = [w.key for w in self.weights]
        if keys != [k for k in _WEIGHT_ORDER if k in keys]:
            raise ValueError("pesos fuera de orden o repetidos")
        if [m.name for m in self.evidence] != list(_EVIDENCE_ORDER):
            raise ValueError("evidencia incompleta o fuera de orden")
        if self.outcome == "une_partes":
            if not self.isolated_parts:
                raise ValueError("une_partes necesita al menos un trozo aislado")
            if self.main_part_length_m is None or not keys or keys[0] != "une_partes":
                raise ValueError("une_partes necesita parte principal y su peso")
            dead_ends = sum(1 for part in self.isolated_parts if part.dead_end)
            expected = [AppliedWeight("une_partes", NETWORK_PRIORITY_WEIGHTS["une_partes"], 1)]
            if dead_ends:
                expected.append(
                    AppliedWeight(
                        "fondo_de_saco", NETWORK_PRIORITY_WEIGHTS["fondo_de_saco"], dead_ends
                    )
                )
            if list(self.weights) != expected:
                raise ValueError("pesos incoherentes con los trozos aislados")
        elif self.outcome in ("alternativa", "sin_conexion"):
            if self.weights or self.isolated_parts or self.score != 0:
                raise ValueError(f"{self.outcome} no lleva pesos, partes ni puntuación")
            if self.main_part_length_m is not None:
                raise ValueError(f"{self.outcome} no lleva parte principal")
        else:
            raise ValueError(f"resultado desconocido: {self.outcome!r}")


@dataclass(frozen=True)
class NetworkLayerSummary:
    source: SourceKind
    trail_count: int  # trazados con papel "via" y alguna muestra
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.source not in NETWORK_SOURCES:
            raise ValueError(f"fuente fuera de la red: {self.source!r}")
        if self.trail_count < 0:
            raise ValueError("trail_count no puede ser negativo")


@dataclass(frozen=True)
class MunicipalNetworkPriorityReport:
    municipality_code: str
    method: CriterionRef
    candidates_method: CriterionRef  # method del informe de candidatos leído
    status: PriorityStatus  # sin_datos si falta una capa o el límite
    reason: str | None
    layers: tuple[NetworkLayerSummary, ...]  # las disponibles, en orden de NETWORK_SOURCES
    boundary_provenance: Provenance | None
    priorities: tuple[NetworkPriority, ...]  # una por candidato, ordenadas por candidate_id

    def __post_init__(self) -> None:
        if self.status == "sin_datos":
            if not isinstance(self.reason, str) or not self.reason.strip():
                raise ValueError("un informe sin_datos necesita su motivo")
            if any(p.status != "sin_datos" for p in self.priorities):
                raise ValueError("en un informe sin_datos todas las prioridades son sin_datos")
        elif self.status == "calculada":
            if self.reason is not None:
                raise ValueError("un informe calculado no lleva motivo")
            if [layer.source for layer in self.layers] != list(NETWORK_SOURCES):
                raise ValueError("un informe calculado lleva las dos capas de la red")
            if self.boundary_provenance is None:
                raise ValueError("un informe calculado lleva la procedencia del límite")
        else:
            raise ValueError(f"estado desconocido: {self.status!r}")
        sources = [layer.source for layer in self.layers]
        if sources != [s for s in NETWORK_SOURCES if s in sources]:
            raise ValueError("capas fuera de orden o repetidas")
        ids = [p.candidate_id for p in self.priorities]
        if ids != sorted(set(ids)):
            raise ValueError("prioridades fuera de orden o repetidas")
        for priority in self.priorities:
            if priority.municipality_code != self.municipality_code:
                raise ValueError("una prioridad es de otro municipio")


# --- Grafo ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Piece:
    element: int  # ordinal del elemento (orden canónico); -1 = tramo del candidato
    source: SourceKind
    identifier: str
    part: int
    start: Point
    end: Point
    point: Point
    weight: float
    reach: float  # semianchura de la franja; 0 en líneas


def _segment_bbox(start: Point, end: Point, margin: float) -> BBox:
    return (
        min(start[0], end[0]) - margin,
        min(start[1], end[1]) - margin,
        max(start[0], end[0]) + margin,
        max(start[1], end[1]) + margin,
    )


def _shape_key(shape: TrailShape) -> tuple[tuple[Point, ...], ...]:
    parts = shape.rings if isinstance(shape, Geometry) else shape.lines
    return tuple(tuple(_rounded_point(p) for p in part) for part in parts)


def _pieces_of(
    shape: TrailShape, element: int, source: SourceKind, identifier: str
) -> list[_Piece]:
    """Piezas de `trail_samples`, con su alcance: la semianchura de su anillo en una
    franja (el mismo cálculo que `trail_samples`), 0 en una línea."""
    reaches: dict[int, float] = {}
    if isinstance(shape, Geometry):
        for index, ring in enumerate(shape.rings):
            if len(ring) >= 3 and ring_signed_area(ring) != 0.0:
                reaches[index] = abs(ring_signed_area(ring)) / ring_perimeter(ring)
    return [
        _Piece(
            element=element,
            source=source,
            identifier=identifier,
            part=sample.part,
            start=sample.start,
            end=sample.end,
            point=sample.point,
            weight=sample.weight,
            reach=reaches.get(sample.part, 0.0),
        )
        for sample in trail_samples(shape)
    ]


def _max_tolerance(source: SourceKind) -> float:
    return max(pair_tolerance_m(source, other) for other in NETWORK_SOURCES)


def _consecutive_edges(
    pieces: list[_Piece], offset: int, closed_parts: frozenset[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Aristas a): piezas consecutivas de la misma (elemento, parte); en anillos de
    franja, además la última con la primera. Nunca por cercanía dentro de una parte."""
    edges: list[tuple[int, int]] = []
    runs: dict[tuple[int, int], list[int]] = {}
    for position, piece in enumerate(pieces):
        runs.setdefault((piece.element, piece.part), []).append(position + offset)
    for key, run in sorted(runs.items()):
        edges.extend(zip(run, run[1:], strict=False))
        if key in closed_parts and len(run) > 2:
            edges.append((run[-1], run[0]))
    return edges


def _close_enough(p: _Piece, q: _Piece) -> bool:
    limit = p.reach + q.reach + pair_tolerance_m(p.source, q.source)
    return segment_distance(p.start, p.end, q.start, q.end) <= limit


class NetworkGraph:
    """Grafo de piezas de la red de un municipio. Inmutable tras construirse: el tramo
    de cada candidato se añade solo para su cálculo, sin tocar el grafo."""

    def __init__(
        self,
        municipality_code: str,
        pieces: tuple[_Piece, ...],
        adjacency: tuple[tuple[int, ...], ...],
        at_boundary: tuple[bool, ...],
        index: GridIndex[int],
        trail_counts: Mapping[SourceKind, int],
    ) -> None:
        self._municipality_code = municipality_code
        self._pieces = pieces
        self._adjacency = adjacency
        self._at_boundary = at_boundary
        self._index = index
        self._trail_counts = MappingProxyType(dict(trail_counts))

    @property
    def municipality_code(self) -> str:
        return self._municipality_code

    def __len__(self) -> int:
        return len(self._pieces)

    def trail_count(self, source: SourceKind) -> int:
        """Trazados de la fuente con papel «via» y alguna muestra (elementos de la red)."""
        return self._trail_counts.get(source, 0)

    def _neighbours_of(self, piece: _Piece) -> list[int]:
        """Piezas de la red unidas a `piece` por cercanía (aristas b))."""
        query = _segment_bbox(piece.start, piece.end, piece.reach + _max_tolerance(piece.source))
        return [
            position
            for position in self._index.query(query)
            if self._pieces[position].element != piece.element
            and _close_enough(self._pieces[position], piece)
        ]


def _boundary_flags(pieces: list[_Piece], boundary: MunicipalBoundary) -> list[bool]:
    segments: list[tuple[Point, Point]] = []
    for ring in boundary.geometry.rings:
        if len(ring) < 2:
            continue
        closed = ring if ring[0] == ring[-1] else (*ring, ring[0])
        segments.extend(zip(closed, closed[1:], strict=False))
    if not segments:
        raise ValueError("el límite municipal no tiene ningún segmento")
    index = GridIndex.build(
        [(_segment_bbox(a, b, 0.0), position) for position, (a, b) in enumerate(segments)],
        cell_size_m=BOUNDARY_CELL_M,
    )
    flags: list[bool] = []
    for piece in pieces:
        limit = piece.reach + SOURCE_PRECISION[piece.source].positional_tolerance_m
        x, y = piece.point
        found = any(
            segment_distance(piece.point, piece.point, *segments[position]) <= limit
            for position in index.query((x - limit, y - limit, x + limit, y + limit))
        )
        flags.append(found)
    return flags


def is_network_trail(trail: Trail) -> bool:
    """¿Forma parte de la red? Fuente de red, papel «via» (los anejos quedan fuera, como
    en el ADR 0030) y al menos una muestra."""
    return (
        trail.source in NETWORK_SOURCES
        and trail.role == "via"
        and bool(trail_samples(trail.geometry))
    )


def build_network_graph(trails: Iterable[Trail], boundary: MunicipalBoundary) -> NetworkGraph:
    """Grafo de piezas de 5 m con los trazados de papel «via» de las fuentes de red.

    Lanza `ValueError` si un trazado no es de una fuente de red o de otro municipio, o
    si el límite no está en EPSG:25830 o no tiene segmentos."""
    if boundary.geometry.srid != METRIC_SRID:
        raise ValueError(f"el límite debe estar en EPSG:{METRIC_SRID}")
    chosen: list[Trail] = []
    for trail in trails:
        if trail.source not in NETWORK_SOURCES:
            raise ValueError(f"fuente fuera de la red: {trail.source!r}")
        if trail.municipality_code != boundary.ine_code:
            raise ValueError("un trazado de la red es de otro municipio")
        if is_network_trail(trail):
            chosen.append(trail)
    chosen.sort(key=lambda t: (t.source, t.identifier, _shape_key(t.geometry)))

    pieces: list[_Piece] = []
    closed: set[tuple[int, int]] = set()
    counts: dict[SourceKind, int] = {}
    for ordinal, trail in enumerate(chosen):
        counts[trail.source] = counts.get(trail.source, 0) + 1
        element_pieces = _pieces_of(trail.geometry, ordinal, trail.source, trail.identifier)
        if isinstance(trail.geometry, Geometry):
            closed.update((ordinal, piece.part) for piece in element_pieces)
        pieces.extend(element_pieces)

    adjacency: list[set[int]] = [set() for _ in pieces]
    for a, b in _consecutive_edges(pieces, 0, frozenset(closed)):
        adjacency[a].add(b)
        adjacency[b].add(a)
    index = GridIndex.build(
        [(_segment_bbox(p.start, p.end, p.reach), position) for position, p in enumerate(pieces)],
        cell_size_m=GRAPH_CELL_M,
    )
    for position, piece in enumerate(pieces):
        query = _segment_bbox(piece.start, piece.end, piece.reach + _max_tolerance(piece.source))
        for other in index.query(query):
            if other <= position:
                continue
            candidate = pieces[other]
            if (candidate.element, candidate.part) == (piece.element, piece.part):
                continue
            if _close_enough(piece, candidate):
                adjacency[position].add(other)
                adjacency[other].add(position)

    return NetworkGraph(
        municipality_code=boundary.ine_code,
        pieces=tuple(pieces),
        adjacency=tuple(tuple(sorted(n)) for n in adjacency),
        at_boundary=tuple(_boundary_flags(pieces, boundary)),
        index=index,
        trail_counts=counts,
    )


# --- Prioridad por candidato ------------------------------------------------------


def _evidence(blocking_m: float, stretch_m: float, isolated_m: float) -> tuple[Measurement, ...]:
    return (
        Measurement("distancia_bloqueo_m", _rounded(blocking_m), "m"),
        Measurement("pieza_m", _rounded(SAMPLE_STEP_M), "m"),
        Measurement("parte_minima_m", _rounded(MIN_PART_LENGTH_M), "m"),
        Measurement("longitud_tramo_m", _rounded(stretch_m), "m"),
        Measurement("longitud_aislada_m", _rounded(isolated_m), "m"),
    )


def network_priority(graph: NetworkGraph, candidate: CutCandidate) -> NetworkPriority:
    """Prioridad de red del candidato (ADR 0065 §5). No modifica el grafo ni el
    candidato. `ValueError` si el candidato es de otro municipio."""
    if candidate.municipality_code != graph.municipality_code:
        raise ValueError("el candidato es de otro municipio que el grafo")
    pieces = graph._pieces
    adjacency = graph._adjacency
    subject_kind = candidate.subject.source.kind
    subject_id = candidate.subject.trail_id
    blocking_m = pair_tolerance_m(subject_kind, "ign_red_transporte")

    # 1. Piezas del tramo, solo para este cálculo.
    stretch = _pieces_of(candidate.stretch, -1, subject_kind, subject_id)
    stretch_m = math.fsum(piece.weight for piece in stretch)

    # 2. Bloqueadas: el tramo y las piezas del mismo trazado sujeto cerca de él.
    blocked: set[int] = set()
    for position, piece in enumerate(pieces):
        if (
            piece.source == subject_kind
            and piece.identifier == subject_id
            and distance_point_to_shape(piece.point, candidate.stretch) <= blocking_m
        ):
            blocked.add(position)

    # 3. Frontera: piezas libres unidas a una bloqueada (o a una del tramo).
    frontier: set[int] = set()
    for position in blocked:
        frontier.update(n for n in adjacency[position] if n not in blocked)
    for piece in stretch:
        frontier.update(n for n in graph._neighbours_of(piece) if n not in blocked)

    # 4. Trozos: componentes sin las bloqueadas que tocan la frontera.
    seen: set[int] = set()
    components: list[list[int]] = []
    for start in sorted(frontier):
        if start in seen:
            continue
        seen.add(start)
        queue = deque([start])
        members: list[int] = []
        while queue:
            current = queue.popleft()
            members.append(current)
            for neighbour in adjacency[current]:
                if neighbour not in blocked and neighbour not in seen:
                    seen.add(neighbour)
                    queue.append(neighbour)
        components.append(sorted(members))

    kept: list[tuple[float, list[int]]] = []
    discarded = 0
    for members in components:
        length = _rounded(math.fsum(pieces[m].weight for m in members))
        if length < MIN_PART_LENGTH_M:
            discarded += 1
        else:
            kept.append((length, members))

    if len(kept) < 2:
        return NetworkPriority(
            candidate_id=candidate.candidate_id,
            municipality_code=candidate.municipality_code,
            method=NETWORK_PRIORITY_METHOD,
            status="calculada",
            outcome="sin_conexion" if not kept else "alternativa",
            score=0,
            weights=(),
            main_part_length_m=None,
            isolated_parts=(),
            discarded_parts=discarded,
            evidence=_evidence(blocking_m, stretch_m, 0.0),
            reason=None,
        )

    # 5. Principal: el más largo; empate, la menor clave canónica de pieza.
    kept.sort(key=lambda item: (-item[0], item[1][0]))
    main_length, _ = kept[0]
    parts = [
        _isolated_part(graph, candidate, length, members, frontier) for length, members in kept[1:]
    ]
    dead_ends = sum(1 for part in parts if part.dead_end)
    weights = [AppliedWeight("une_partes", NETWORK_PRIORITY_WEIGHTS["une_partes"], 1)]
    if dead_ends:
        weights.append(
            AppliedWeight("fondo_de_saco", NETWORK_PRIORITY_WEIGHTS["fondo_de_saco"], dead_ends)
        )
    isolated_m = math.fsum(part.length_m for part in parts)
    return NetworkPriority(
        candidate_id=candidate.candidate_id,
        municipality_code=candidate.municipality_code,
        method=NETWORK_PRIORITY_METHOD,
        status="calculada",
        outcome="une_partes",
        score=sum(w.weight * w.count for w in weights),
        weights=tuple(weights),
        main_part_length_m=main_length,
        isolated_parts=tuple(parts),
        discarded_parts=discarded,
        evidence=_evidence(blocking_m, stretch_m, isolated_m),
        reason=None,
    )


def _isolated_part(
    graph: NetworkGraph,
    candidate: CutCandidate,
    length: float,
    members: list[int],
    frontier: set[int],
) -> IsolatedPart:
    pieces = graph._pieces
    has_exit = any(graph._at_boundary[m] for m in members)
    refs = sorted({(pieces[m].source, pieces[m].identifier) for m in members})
    nearest: dict[tuple[SourceKind, str], tuple[float, int]] = {}
    for m in members:  # `members` va en orden canónico: el primero gana el empate
        if m not in frontier:
            continue
        key = (pieces[m].source, pieces[m].identifier)
        distance = distance_point_to_shape(pieces[m].point, candidate.stretch)
        if key not in nearest or distance < nearest[key][0]:
            nearest[key] = (distance, m)
    nodes = sorted({_rounded_point(pieces[m].point) for _, m in nearest.values()})
    return IsolatedPart(
        length_m=length,
        has_exit=has_exit,
        dead_end=not has_exit,
        trails=tuple(NetworkTrailRef(source, trail_id) for source, trail_id in refs),
        nodes=tuple(nodes),
    )


def no_data_priority(candidate: CutCandidate, reason: str) -> NetworkPriority:
    """Prioridad «sin datos» con su motivo: nunca puntuación 0 por falta de datos."""
    return NetworkPriority(
        candidate_id=candidate.candidate_id,
        municipality_code=candidate.municipality_code,
        method=NETWORK_PRIORITY_METHOD,
        status="sin_datos",
        outcome=None,
        score=None,
        weights=(),
        main_part_length_m=None,
        isolated_parts=(),
        discarded_parts=0,
        evidence=(),
        reason=reason,
    )


def review_queue_key(
    score: int | None, confidence: float, candidate_id: str
) -> tuple[int, int, float, str]:
    """Orden de la cola (#215, ADR 0065 y 0078 §10): prioridad calculada primero por score
    desc; luego confidence desc y candidate_id asc. Sin prioridad (score None), al final con
    el mismo desempate. La usan `revision-candidatos` y el índice de los paquetes de
    evidencia (#393): un cambio del orden de la cola es un cambio de esta función."""
    return (1 if score is None else 0, -(score or 0), -confidence, candidate_id)


DESCRIPTION_TEMPLATES: Mapping[str, str] = MappingProxyType(
    {
        "une_partes": (
            "Si el tramo no se pudiera usar, {n} parte(s) de la red pública ({longitud:.0f} m) "
            "quedarían separadas del resto; {k} sin otra salida (fondo de saco)."
        ),
        "alternativa": "Hay otro recorrido público entre los extremos del tramo.",
        "sin_conexion": "El tramo no toca ningún otro trazado público de las capas.",
        "sin_datos": "Prioridad de red sin datos: {motivo}.",
    }
)
"""Plantillas internas fijas, sin palabras vetadas; siempre cierran con
`CLOSING_SENTENCE`."""


def describe_priority(priority: NetworkPriority) -> str:
    """Descripción interna de la prioridad, en lenguaje de orden de revisión."""
    if priority.status == "sin_datos":
        text = DESCRIPTION_TEMPLATES["sin_datos"].format(motivo=priority.reason)
    elif priority.outcome == "une_partes":
        text = DESCRIPTION_TEMPLATES["une_partes"].format(
            n=len(priority.isolated_parts),
            longitud=math.fsum(part.length_m for part in priority.isolated_parts),
            k=sum(1 for part in priority.isolated_parts if part.dead_end),
        )
    else:
        assert priority.outcome is not None
        text = DESCRIPTION_TEMPLATES[priority.outcome]
    return f"{text} {CLOSING_SENTENCE}"
