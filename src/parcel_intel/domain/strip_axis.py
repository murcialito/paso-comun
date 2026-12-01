"""Eje de una franja de vía pecuaria (historia #458, ADR 0091).

El eje de cada parte de un elemento de la IDEM es el camino que queda del esqueleto de
Voronoi (aristas que da `StripSkeletonPort`) tras podar las ramas terminales cortas. Las
partes se encadenan por sus extremos y el km 0 se pone en el extremo occidental. Si no hay un
camino único, no se fuerza: se devuelve un `AxisFailure` con su detalle.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.geometry import Geometry, Line, Point, Ring
from parcel_intel.domain.livestock_trail_route import SLIVER_MAX_MEAN_WIDTH_M, mean_width_m

Segment = tuple[Point, Point]

AXIS_METHOD = "eje_franja_voronoi@1"

# --- Umbrales: valores iniciales NO validados, a revisar con el fundador (ADR 0091) ---------
AXIS_DENSIFY_STEP_M = 2.0
"""Paso de densificación del contorno para el Voronoi."""
AXIS_SPUR_FACTOR = 2.0
"""Una rama terminal más corta que este factor × la anchura media de la parte se poda..."""
AXIS_SPUR_MIN_M = 10.0
"""... o más corta que este mínimo, lo que sea mayor."""
AXIS_SIMPLIFY_M = 0.5
"""Tolerancia de Douglas-Peucker del camino (quita el zigzag del Voronoi)."""
AXIS_PART_MAX_GAP_M = 250.0
"""Hueco máximo entre los extremos de dos partes que se encadenan."""
AXIS_ORIGIN_TIE_M = 1.0
"""|ΔX| entre los extremos por debajo del cual el origen se decide por Y."""

_METRIC_SRID = 25830

AxisDetail = Literal[
    "sin_geometria", "ramificado", "bucle", "partes_no_encadenables", "esqueleto_no_disponible"
]


@dataclass(frozen=True)
class StripAxis:
    route_id: str  # vp-…
    line: Line  # EPSG:25830, km 0 en line[0], simplificada
    length_m: float  # longitud de `line` (incluye los huecos entre partes)
    parts_used: int
    parts_discarded: int  # astillas o partes sin esqueleto útil
    gaps_m: tuple[float, ...]  # huecos de encadenado, en orden de km
    idem_length_m: float  # NM_LONG, para el diagnóstico


@dataclass(frozen=True)
class AxisFailure:
    route_id: str
    detail: AxisDetail


def line_length(line: Line) -> float:
    return sum(math.dist(a, b) for a, b in zip(line, line[1:], strict=False))


def spur_threshold_m(mean_width: float) -> float:
    return max(AXIS_SPUR_FACTOR * mean_width, AXIS_SPUR_MIN_M)


class _Graph:
    """Grafo no dirigido de aristas rectas, con nodos por coordenada exacta."""

    def __init__(self, edges: Sequence[Segment]) -> None:
        self.adj: dict[Point, set[Point]] = {}
        for a, b in edges:
            if a == b:
                continue
            self.adj.setdefault(a, set()).add(b)
            self.adj.setdefault(b, set()).add(a)

    def edge_count(self) -> int:
        return sum(len(n) for n in self.adj.values()) // 2

    def remove_edge(self, a: Point, b: Point) -> None:
        self.adj[a].discard(b)
        self.adj[b].discard(a)
        for node in (a, b):
            if not self.adj[node]:
                del self.adj[node]

    def components(self) -> list[list[Point]]:
        seen: set[Point] = set()
        found: list[list[Point]] = []
        for start in sorted(self.adj):
            if start in seen:
                continue
            seen.add(start)
            stack = [start]
            nodes: list[Point] = []
            while stack:
                node = stack.pop()
                nodes.append(node)
                for other in sorted(self.adj[node]):
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
            found.append(nodes)
        return found

    def component_length(self, nodes: Sequence[Point]) -> float:
        return sum(math.dist(a, b) for a in nodes for b in self.adj[a] if a < b)


def _terminal_branches(graph: _Graph) -> dict[Point, list[tuple[float, Point, list[Point]]]]:
    """Ramas terminales agrupadas por su nodo de unión (grado ≥ 3): (longitud, hoja, nodos
    de la hoja a la unión, sin la unión)."""
    branches: dict[Point, list[tuple[float, Point, list[Point]]]] = {}
    for leaf in sorted(graph.adj):
        if len(graph.adj[leaf]) != 1:
            continue
        path = [leaf]
        length = 0.0
        previous = leaf
        (current,) = graph.adj[leaf]
        while True:
            length += math.dist(previous, current)
            degree = len(graph.adj[current])
            if degree != 2:
                break
            path.append(current)
            (following,) = (n for n in graph.adj[current] if n != previous)
            previous, current = current, following
        if len(graph.adj[current]) >= 3:
            branches.setdefault(current, []).append((length, leaf, path))
    return branches


def _prune(graph: _Graph, threshold_m: float) -> None:
    """Poda por rondas (ADR 0091 §2): en cada ronda se quitan todas las ramas terminales
    más cortas que el umbral; si en una unión todas sus ramas terminales son cortas y
    quitarlas todas la dejaría como extremo (le queda como mucho una arista que no es rama
    terminal), se conserva la más larga (empate: la de hoja de menor clave). Si le quedan dos
    o más, la unión sigue en mitad del camino y se quitan todas (precisión de ADR 0091 §2)."""
    while True:
        removed = False
        for junction, found in sorted(_terminal_branches(graph).items()):
            short = [b for b in found if b[0] < threshold_m]
            if not short:
                continue
            through = len(graph.adj[junction]) - len(found)
            if len(short) == len(found) and through <= 1:
                keep = min(short, key=lambda b: (-b[0], b[1]))
                short = [b for b in short if b is not keep]
            for _, _, path in short:
                nodes = [*path, junction]
                for a, b in zip(nodes, nodes[1:], strict=False):
                    graph.remove_edge(a, b)
                removed = True
        if not removed:
            return


def part_path(edges: Sequence[Segment], mean_width: float) -> Line | AxisDetail | None:
    """Camino del esqueleto de una parte, desde la hoja de menor clave; `None` si no queda
    ningún componente útil (la parte se descarta); un `AxisDetail` si no es un camino."""
    graph = _Graph(edges)
    threshold = spur_threshold_m(mean_width)
    components = graph.components()
    useful = [c for c in components if graph.component_length(c) >= threshold]
    for component in components:
        if component not in useful:
            for node in component:
                for other in list(graph.adj.get(node, ())):
                    graph.remove_edge(node, other)
    if not useful:
        return None
    if len(useful) > 1:
        return "ramificado"
    if graph.edge_count() - len(graph.adj) + 1 > 0:
        return "bucle"
    _prune(graph, threshold)
    if any(len(neighbours) >= 3 for neighbours in graph.adj.values()):
        return "ramificado"
    leaves = sorted(node for node, neighbours in graph.adj.items() if len(neighbours) == 1)
    if len(leaves) != 2:
        return "bucle"
    path = [leaves[0]]
    previous: Point | None = None
    current = leaves[0]
    while current != leaves[1]:
        (following,) = (n for n in graph.adj[current] if n != previous)
        previous, current = current, following
        path.append(current)
    return tuple(path)


def chain_parts(paths: Sequence[Line]) -> tuple[Line, tuple[float, ...]] | AxisDetail:
    """Encadena los caminos de varias partes por sus extremos (Kruskal por distancia, cada
    extremo una vez). El hueco es un segmento recto. Algún enlace mayor que
    `AXIS_PART_MAX_GAP_M` da `partes_no_encadenables`."""
    if len(paths) == 1:
        return paths[0], ()
    ends = {
        (i, side): (path[0] if side == 0 else path[-1])
        for i, path in enumerate(paths)
        for side in (0, 1)
    }
    candidates = sorted(
        (math.dist(ends[a], ends[b]), ends[a], ends[b], a, b)
        for a in ends
        for b in ends
        if a[0] < b[0]
    )
    parent = list(range(len(paths)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    used: set[tuple[int, int]] = set()
    links: dict[tuple[int, int], tuple[int, int]] = {}
    for distance, _, _, a, b in candidates:
        if a in used or b in used or find(a[0]) == find(b[0]):
            continue
        if distance > AXIS_PART_MAX_GAP_M:
            return "partes_no_encadenables"
        used.update((a, b))
        links[a] = b
        links[b] = a
        parent[find(a[0])] = find(b[0])
        if len(used) == 2 * (len(paths) - 1):
            break
    free = sorted((e for e in ends if e not in used), key=lambda e: (ends[e], e))
    end = free[0]
    points: list[Point] = []
    gaps: list[float] = []
    while True:
        index, side = end
        path = paths[index] if side == 0 else tuple(reversed(paths[index]))
        if points:
            gaps.append(math.dist(points[-1], path[0]))
        points.extend(path)
        other_end = (index, 1 - side)
        if other_end not in links:
            break
        end = links[other_end]
    return tuple(points), tuple(gaps)


def orient(line: Line) -> Line:
    """km 0 en el extremo de menor X; si |ΔX| < `AXIS_ORIGIN_TIE_M`, en el de menor Y."""
    (x0, y0), (x1, y1) = line[0], line[-1]
    if abs(x1 - x0) < AXIS_ORIGIN_TIE_M:
        reverse = y1 < y0
    else:
        reverse = x1 < x0
    return tuple(reversed(line)) if reverse else line


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0.0 and dy == 0.0:
        return math.dist(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def simplify(line: Line, tolerance_m: float) -> Line:
    """Douglas-Peucker iterativo y determinista: conserva siempre los extremos; en cada
    tramo, el punto más alejado (empate: el primero) si pasa de la tolerancia."""
    if len(line) <= 2:
        return line
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        first, last = stack.pop()
        best, best_index = -1.0, -1
        for i in range(first + 1, last):
            distance = _point_segment_distance(line[i], line[first], line[last])
            if distance > best:
                best, best_index = distance, i
        if best_index >= 0 and best > tolerance_m:
            keep[best_index] = True
            stack.append((first, best_index))
            stack.append((best_index, last))
    return tuple(p for p, kept in zip(line, keep, strict=True) if kept)


def strip_axis(
    route_id: str,
    idem_length_m: float,
    parts: Sequence[tuple[Ring, Sequence[Segment] | None]],
) -> StripAxis | AxisFailure:
    """Eje de un elemento de la IDEM a partir de sus partes y de sus aristas de esqueleto
    (`None` = esqueleto no disponible). Se descartan las astillas y las partes sin esqueleto
    o sin camino; si una parte útil falla, falla el elemento con su detalle (la primera por
    índice)."""
    paths: list[Line] = []
    discarded = 0
    unavailable = False
    for ring, edges in parts:
        width = mean_width_m(Geometry((ring,), _METRIC_SRID))
        if width < SLIVER_MAX_MEAN_WIDTH_M:
            discarded += 1
            continue
        if edges is None:
            discarded += 1
            unavailable = True
            continue
        found = part_path(edges, width)
        if found is None:
            discarded += 1
            continue
        if isinstance(found, str):
            return AxisFailure(route_id, found)
        paths.append(found)
    if not paths:
        return AxisFailure(route_id, "esqueleto_no_disponible" if unavailable else "sin_geometria")
    chained = chain_parts(paths)
    if isinstance(chained, str):
        return AxisFailure(route_id, chained)
    line, gaps = chained
    oriented = orient(line)
    if oriented is not line:
        gaps = tuple(reversed(gaps))
    final = simplify(oriented, AXIS_SIMPLIFY_M)
    return StripAxis(
        route_id=route_id,
        line=final,
        length_m=line_length(final),
        parts_used=len(paths),
        parts_discarded=discarded,
        gaps_m=gaps,
        idem_length_m=idem_length_m,
    )
