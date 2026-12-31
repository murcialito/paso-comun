"""Eje de una franja de vía pecuaria (historia #458, ADR 0091; ejes secundarios, #904,
ADR 0160).

El eje de cada parte de un elemento de la IDEM sale del esqueleto de Voronoi (aristas que da
`StripSkeletonPort`) tras podar las ramas terminales cortas. Si queda un camino, es el de
siempre; si queda un árbol con uniones, se descompone en un camino principal y ramales. Los
caminos principales de las partes se encadenan por sus extremos y el km 0 se pone en el
extremo occidental. El grupo encadenado más largo es el eje principal; los ramales y los
demás grupos son ejes secundarios numerados. Un bucle o una vía sin esqueleto no se fuerzan:
se devuelve un `AxisFailure` con su detalle.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from parcel_intel.domain.geometry import Geometry, Line, Point, Ring
from parcel_intel.domain.livestock_trail_route import SLIVER_MAX_MEAN_WIDTH_M, mean_width_m

Segment = tuple[Point, Point]

AXIS_METHOD = "eje_franja_voronoi@2"
"""`@2` (#904, ADR 0160): ejes secundarios (ramales y partes separadas)."""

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
"""`ramificado` y `partes_no_encadenables` ya no se producen desde `@2` (ADR 0160 §2), pero
siguen siendo valores legibles: los lleva lo publicado antes."""

SecondaryAxisKind = Literal["ramal", "parte"]

_KM_DECIMALS = 2


@dataclass(frozen=True)
class SecondaryAxis:
    """Eje secundario de una vía (ADR 0160 §2)."""

    number: int  # ≥ 1, único en la vía
    kind: SecondaryAxisKind
    parent: int | None  # nº del eje del que sale (0 = principal); None en "parte"
    junction_km_m: float | None  # km del empalme sobre el padre, 0,01 m; None en "parte"
    line: Line  # EPSG:25830, km 0 en line[0] (el empalme o el extremo oeste), simplificada
    length_m: float
    gap_intervals_m: tuple[tuple[float, float], ...] = ()  # #1148: solo "parte" encadenada


@dataclass(frozen=True)
class SecondaryAxisSummary:
    """Lo que `vias.json` publica de un eje secundario, sin geometría (historia #906)."""

    number: int  # ≥ 1, único en la vía
    kind: SecondaryAxisKind
    parent: int | None  # None en "parte"
    junction_km_m: float | None  # None en "parte"
    length_m: float


@dataclass(frozen=True)
class StripAxis:
    """Eje de una vía. Los campos de siempre son los del eje principal (número 0)."""

    route_id: str  # vp-…
    line: Line  # EPSG:25830, km 0 en line[0], simplificada
    length_m: float  # longitud de `line` (incluye los huecos entre partes)
    parts_used: int
    parts_discarded: int  # astillas o partes sin esqueleto útil
    gaps_m: tuple[float, ...]  # huecos de encadenado, en orden de km
    idem_length_m: float  # NM_LONG, para el diagnóstico
    secondary: tuple[SecondaryAxis, ...] = ()  # por número
    gap_intervals_m: tuple[tuple[float, float], ...] = ()  # #1148: (km desde, km hasta)


@dataclass(frozen=True)
class AxisFailure:
    route_id: str
    detail: AxisDetail


def axis_key(route_id: str, axis_number: int) -> str:
    """Clave de vía de un eje para los hashes de id (ADR 0160 §4): la vía en el principal
    (los ids de siempre) y `<vía>~<n>` en un eje secundario."""
    if axis_number < 0:
        raise ValueError("axis_key: el número de eje no puede ser negativo")
    return route_id if axis_number == 0 else f"{route_id}~{axis_number}"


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


@dataclass(frozen=True)
class PartTree:
    """Árbol podado de una parte (ADR 0160 §1): su camino principal y sus ramales, cada uno
    con el índice de su padre (0 = el camino principal, k = `branches[k - 1]`). Un ramal
    empieza (`line[0]`) en su nodo de empalme."""

    main: Line
    branches: tuple[tuple[Line, int], ...] = ()


def _distances(
    graph: _Graph, start: Point, blocked: set[Point]
) -> tuple[dict[Point, float], dict[Point, Point]]:
    """Distancia a lo largo del árbol desde `start` a cada nodo alcanzable sin pasar por
    `blocked`, y el nodo anterior de cada uno."""
    distance: dict[Point, float] = {start: 0.0}
    previous: dict[Point, Point] = {}
    stack = [start]
    while stack:
        node = stack.pop()
        for other in sorted(graph.adj[node]):
            if other in distance or other in blocked:
                continue
            distance[other] = distance[node] + math.dist(node, other)
            previous[other] = node
            stack.append(other)
    return distance, previous


def _walk_back(previous: dict[Point, Point], start: Point, end: Point) -> Line:
    path = [end]
    while path[-1] != start:
        path.append(previous[path[-1]])
    return tuple(reversed(path))


def decompose_tree(
    graph_edges: Sequence[Segment], threshold_m: float
) -> tuple[Line, tuple[tuple[Line, int], ...], int]:
    """Principal y ramales de un árbol podado (ADR 0160 §1).

    El principal es el camino más largo entre dos hojas (empate: el par de hojas menor por
    coordenadas, ordenado), desde la hoja menor. Al quitarlo, cada subárbol que cuelga de un
    nodo da un ramal: el camino más largo desde ese nodo hasta una hoja (empate: la hoja
    menor); lo que cuelga de un ramal se trata igual. Devuelve (principal, ((ramal, índice
    del padre), …), ramales descartados por medir menos de `threshold_m`, con lo que cuelga
    de ellos). Los ramales salen recorriendo en anchura: los de un camino, en el orden de sus
    nodos y, en un mismo nodo, por el vecino menor."""
    graph = _Graph(graph_edges)
    leaves = sorted(node for node, neighbours in graph.adj.items() if len(neighbours) == 1)
    best: tuple[float, Point, Point] | None = None
    best_previous: dict[Point, Point] = {}
    for i, first in enumerate(leaves):
        distance, previous = _distances(graph, first, set())
        for second in leaves[i + 1 :]:
            key = (-distance[second], first, second)
            if best is None or key < best:
                best, best_previous = key, previous
    if best is None:
        raise ValueError("decompose_tree: el árbol necesita al menos dos hojas")
    main = _walk_back(best_previous, best[1], best[2])
    used: set[Point] = set(main)
    lines: list[Line] = [main]
    branches: list[tuple[Line, int]] = []
    discarded = 0
    position = 0
    while position < len(lines):
        path = lines[position]
        for node in path if position == 0 else path[1:]:
            for neighbour in sorted(graph.adj[node]):
                if neighbour in used:
                    continue
                distance, previous = _distances(graph, neighbour, used)
                tips = [n for n in distance if len(graph.adj[n]) == 1]
                leaf = min(tips, key=lambda n: (-distance[n], n))
                branch = (node, *_walk_back(previous, neighbour, leaf))
                subtree = list(distance)
                if line_length(branch) < threshold_m:
                    discarded += 1
                    used.update(subtree)
                    continue
                used.update(branch)
                lines.append(branch)
                branches.append((branch, position))
        position += 1
    return main, tuple(branches), discarded


def part_trees(edges: Sequence[Segment], mean_width: float) -> tuple[PartTree, ...] | AxisDetail:
    """Árboles del esqueleto de una parte, uno por componente útil (por su nodo menor); `()`
    si no queda ninguno (la parte se descarta); `"bucle"` si alguno tiene un ciclo. Un
    componente sin uniones de grado ≥ 3 tras la poda da su camino desde la hoja de menor clave
    (el de `eje_franja_voronoi@1`); uno con uniones, su principal y sus ramales
    (`decompose_tree`, ADR 0160)."""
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
        return ()
    if graph.edge_count() - len(graph.adj) + len(useful) > 0:
        return "bucle"
    _prune(graph, threshold)
    trees: list[PartTree] = []
    for component in graph.components():
        nodes = set(component)
        leaves = sorted(node for node in nodes if len(graph.adj[node]) == 1)
        if len(leaves) < 2:
            return "bucle"
        if any(len(graph.adj[node]) >= 3 for node in nodes):
            segments = [(a, b) for a in sorted(nodes) for b in sorted(graph.adj[a]) if a < b]
            main, branches, _ = decompose_tree(segments, threshold)
            trees.append(PartTree(main, branches))
            continue
        path = [leaves[0]]
        previous: Point | None = None
        current = leaves[0]
        while current != leaves[1]:
            (following,) = (n for n in graph.adj[current] if n != previous)
            previous, current = current, following
            path.append(current)
        trees.append(PartTree(tuple(path)))
    return tuple(trees)


def part_path(edges: Sequence[Segment], mean_width: float) -> Line | AxisDetail | None:
    """Camino de una parte de un solo componente sin ramales (el de `@1`); `None` si no
    queda nada; `"bucle"`; o `"ramificado"` si la parte da varios caminos o ramales (ya no
    falla el eje: lo descompone `part_trees`). Solo para pruebas y diagnóstico."""
    found = part_trees(edges, mean_width)
    if isinstance(found, str):
        return found
    if not found:
        return None
    if len(found) > 1 or found[0].branches:
        return "ramificado"
    return found[0].main


GapEnds = tuple[tuple[Point, Point], ...]
"""Extremos de cada hueco de encadenado (#1148), en el orden de la línea encadenada."""


def chain_parts(
    paths: Sequence[Line],
) -> tuple[tuple[Line, tuple[float, ...], tuple[int, ...], GapEnds], ...]:
    """Encadena los caminos de varias partes por sus extremos (Kruskal por distancia, cada
    extremo una vez). El hueco es un segmento recto. Los enlaces de más de
    `AXIS_PART_MAX_GAP_M` no se hacen: cada grupo de partes encadenables es una línea
    (ADR 0160 §2). Devuelve, por el índice menor de cada grupo, (línea, huecos, índices de
    sus caminos, extremos de cada hueco)."""
    if len(paths) == 1:
        return ((paths[0], (), (0,), ()),)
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
        if len(used) == 2 * (len(paths) - 1) or distance > AXIS_PART_MAX_GAP_M:
            break
        if a in used or b in used or find(a[0]) == find(b[0]):
            continue
        used.update((a, b))
        links[a] = b
        links[b] = a
        parent[find(a[0])] = find(b[0])
    members: dict[int, list[int]] = {}
    for i in range(len(paths)):
        members.setdefault(find(i), []).append(i)
    groups: list[tuple[Line, tuple[float, ...], tuple[int, ...], GapEnds]] = []
    for indices in sorted(members.values()):
        if len(indices) == 1:
            groups.append((paths[indices[0]], (), (indices[0],), ()))
            continue
        free = sorted(
            (e for e in ends if e[0] in indices and e not in used), key=lambda e: (ends[e], e)
        )
        end = free[0]
        points: list[Point] = []
        gaps: list[float] = []
        gap_ends: list[tuple[Point, Point]] = []
        while True:
            index, side = end
            path = paths[index] if side == 0 else tuple(reversed(paths[index]))
            if points:
                gaps.append(math.dist(points[-1], path[0]))
                gap_ends.append((points[-1], path[0]))
            points.extend(path)
            other_end = (index, 1 - side)
            if other_end not in links:
                break
            end = links[other_end]
        groups.append((tuple(points), tuple(gaps), tuple(indices), tuple(gap_ends)))
    return tuple(groups)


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
    return tuple(line[i] for i in simplify_indices(line, tolerance_m))


def simplify_indices(line: Line, tolerance_m: float) -> tuple[int, ...]:
    """Índices de los vértices que conserva `simplify` (#1148), ascendentes."""
    if len(line) <= 2:
        return tuple(range(len(line)))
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
    return tuple(i for i, kept in enumerate(keep) if kept)


def _project_m(line: Line, point: Point) -> float:
    """km del punto de `line` más cercano a `point` (empate de distancia: el menor km)."""
    best = (math.inf, math.inf)
    offset = 0.0
    for a, b in zip(line, line[1:], strict=False):
        dx, dy = b[0] - a[0], b[1] - a[1]
        span = math.hypot(dx, dy)
        t = 0.0
        if span > 0.0:
            t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / span**2))
        distance = math.hypot(point[0] - (a[0] + t * dx), point[1] - (a[1] + t * dy))
        if (distance, offset + t * span) < best:
            best = (distance, offset + t * span)
        offset += span
    return best[1]


def gap_intervals(line: Line, ends: GapEnds) -> tuple[tuple[float, float], ...]:
    """Huecos de encadenado como intervalos de km sobre la línea final (#1148): los dos
    extremos de cada hueco proyectados sobre `line`, a 0,01 m, de menor a mayor."""
    found: list[tuple[float, float]] = []
    for a, b in ends:
        first = round(_project_m(line, a), _KM_DECIMALS) + 0.0
        second = round(_project_m(line, b), _KM_DECIMALS) + 0.0
        found.append((min(first, second), max(first, second)))
    return tuple(found)


@dataclass
class _Node:
    """Eje en construcción: su línea final y sus hijos (ramales y, en el principal, partes)."""

    kind: SecondaryAxisKind | None  # None = principal
    line: Line
    junction_km_m: float | None = None
    gap_intervals_m: tuple[tuple[float, float], ...] = ()
    children: list["_Node"] = field(default_factory=list)


def _attach_branches(tree: PartTree, main_node: _Node) -> None:
    """Cuelga los ramales del árbol de una parte de su eje (el del grupo que la contiene)."""
    nodes: list[_Node] = [main_node]
    for branch, parent_index in tree.branches:
        parent = nodes[parent_index]
        line = simplify(branch, AXIS_SIMPLIFY_M)
        km = round(_project_m(parent.line, line[0]), _KM_DECIMALS) + 0.0
        node = _Node("ramal", line, km)
        parent.children.append(node)
        nodes.append(node)


def _number(principal: _Node) -> tuple[SecondaryAxis, ...]:
    """Números 1…n en anchura desde el principal (ADR 0160 §2): los hijos de cada eje, primero
    los ramales por km de empalme (empate: primer punto tras el empalme) y después las partes
    por su km 0."""
    found: list[SecondaryAxis] = []
    queue: list[tuple[_Node, int]] = [(principal, 0)]
    position = 0
    while position < len(queue):
        node, number = queue[position]
        position += 1
        children = node.children
        ramales = sorted(
            (c for c in children if c.kind == "ramal"),
            key=lambda c: (c.junction_km_m or 0.0, c.line[1]),
        )
        partes = sorted((c for c in children if c.kind == "parte"), key=lambda c: c.line[0])
        for child in (*ramales, *partes):
            child_number = len(queue)
            if child.kind is None:  # pragma: no cover - solo el principal no lleva tipo
                raise ValueError("un eje secundario lleva tipo")
            found.append(
                SecondaryAxis(
                    number=child_number,
                    kind=child.kind,
                    parent=number if child.kind == "ramal" else None,
                    junction_km_m=child.junction_km_m,
                    line=child.line,
                    length_m=line_length(child.line),
                    gap_intervals_m=child.gap_intervals_m,
                )
            )
            queue.append((child, child_number))
    return tuple(found)


def strip_axis(
    route_id: str,
    idem_length_m: float,
    parts: Sequence[tuple[Ring, Sequence[Segment] | None]],
) -> StripAxis | AxisFailure:
    """Eje de un elemento de la IDEM a partir de sus partes y de sus aristas de esqueleto
    (`None` = esqueleto no disponible). Se descartan las astillas y las partes sin esqueleto
    útil; si una parte útil tiene un bucle, falla el elemento (la primera por índice). Una vía
    con ramales o con partes que no se encadenan da ejes secundarios (ADR 0160)."""
    trees: list[PartTree] = []
    used = 0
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
        found = part_trees(edges, width)
        if isinstance(found, str):
            return AxisFailure(route_id, found)
        if not found:
            discarded += 1
            continue
        used += 1
        trees.extend(found)
    if not trees:
        return AxisFailure(route_id, "esqueleto_no_disponible" if unavailable else "sin_geometria")
    groups: list[tuple[Line, tuple[float, ...], tuple[int, ...], GapEnds]] = []
    for line, gaps, members, ends in chain_parts([t.main for t in trees]):
        oriented = orient(line)
        if oriented is not line:
            gaps = tuple(reversed(gaps))
            ends = tuple((b, a) for a, b in reversed(ends))
        groups.append((simplify(oriented, AXIS_SIMPLIFY_M), gaps, members, ends))
    principal_index = min(
        range(len(groups)), key=lambda i: (-line_length(groups[i][0]), groups[i][0][0])
    )
    final, gaps, _, ends = groups[principal_index]
    principal = _Node(None, final, gap_intervals_m=gap_intervals(final, ends))
    group_nodes: dict[int, _Node] = {principal_index: principal}
    for index, (line, _, _, group_ends) in enumerate(groups):
        if index != principal_index:
            node = _Node("parte", line, gap_intervals_m=gap_intervals(line, group_ends))
            principal.children.append(node)
            group_nodes[index] = node
    for index, (_, _, members, _) in enumerate(groups):
        for member in members:
            _attach_branches(trees[member], group_nodes[index])
    return StripAxis(
        route_id=route_id,
        line=final,
        length_m=line_length(final),
        parts_used=used,
        parts_discarded=discarded,
        gaps_m=gaps,
        idem_length_m=idem_length_m,
        secondary=_number(principal),
        gap_intervals_m=principal.gap_intervals_m,
    )
