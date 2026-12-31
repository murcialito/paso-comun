"""Contactos entre vías pecuarias: dónde se cruzan o se juntan sus franjas (historia #1151,
ADR 0185).

Dos vías con eje están en contacto donde sus franjas completas de la IDEM (EPSG:25830) se
solapan o quedan a `CONTACT_TOLERANCE_M` o menos. Los puntos de contacto son los de los bordes
de las DOS franjas (vértices y densificado a `CONTACT_SAMPLE_STEP_M`) que caen dentro de la otra
o a la tolerancia o menos de su borde: la unión de los dos lados hace el criterio simétrico.
Cada punto se proyecta sobre las líneas publicadas de cada vía (km interpolado entre vértices,
como `proyectar` de `site/eje.js`), con la misma preferencia del principal que `situarEnEje`; a
más de `CONTACT_MAX_AXIS_DISTANCE_M` de todo eje de su vía se descarta y se cuenta. Por pareja
de ejes, los puntos se agrupan por enlace simple con `CONTACT_MERGE_M` en los dos km a la vez
(distancia de Chebyshev en (km A, km B)); cada grupo es un contacto con sus dos lados, como
intervalo si ocupa más de `CONTACT_MERGE_M` de eje y como km puntual (el central) si no.

Geometría plana en Python puro: no depende de GEOS y da lo mismo en cualquier equipo. Solo
stdlib y `domain`. Sin red, sin LLM.
"""

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from parcel_intel.domain.geometry import BBox, Geometry, Point, Ring
from parcel_intel.domain.published_axis import PublishedAxisLine, PublishedRouteAxis

TRAIL_CONTACT_METHOD = "contacto_franjas@1"

# --- Umbrales de producto: valores iniciales, revisables (ADR 0185) -------------------------
CONTACT_TOLERANCE_M = 5.0
"""Franjas a esta distancia o menos se tocan (medido: 77 parejas a ≤ 5 m y el resto a > 5 m)."""
CONTACT_SAMPLE_STEP_M = 2.0
"""Densificado de los bordes (= `AXIS_DENSIFY_STEP_M`)."""
CONTACT_MERGE_M = 200.0
"""Agrupado de puntos (en cada eje) y anchura mínima de un contacto con intervalo (estricto)."""
CONTACT_MAX_AXIS_DISTANCE_M = 100.0
"""Un punto de contacto más lejos que esto de todo eje de su vía se descarta (estricto)."""
CONTACT_PRINCIPAL_PREFERENCE_M = 5.0
"""= `PREFERENCIA_PRINCIPAL_M` de `site/eje.js`."""

_CELL_M = 20.0  # rejilla de aristas; mayor que la tolerancia


class TrailContactError(ValueError):
    """Entrada no válida (vía repetida o sin líneas de eje)."""


@dataclass(frozen=True)
class ContactSide:
    route_id: str
    number: int  # n del eje (0 principal)
    km_from_m: float  # 0,1 m
    km_to_m: float  # == km_from_m si es puntual


@dataclass(frozen=True)
class TrailContact:
    a: ContactSide  # a.route_id < b.route_id
    b: ContactSide


@dataclass(frozen=True)
class ContactStrip:
    route_id: str
    strip: Geometry  # elemento completo de la IDEM, EPSG:25830
    axis: PublishedRouteAxis


@dataclass(frozen=True)
class ContactSummary:
    pairs_checked: int  # parejas con bbox de franjas a la tolerancia o menos
    pairs_in_contact: int
    contacts: int
    discarded_points: int  # a más de CONTACT_MAX_AXIS_DISTANCE_M de todo eje de su vía


# --- geometría ------------------------------------------------------------------------------


def _open_ring(ring: Ring) -> Ring:
    """El anillo sin el punto de cierre repetido."""
    if len(ring) > 1 and ring[0] == ring[-1]:
        return ring[:-1]
    return ring


def _edges(ring: Ring) -> list[tuple[Point, Point]]:
    points = _open_ring(ring)
    n = len(points)
    return [(points[i], points[(i + 1) % n]) for i in range(n) if points[i] != points[(i + 1) % n]]


def sample_boundary(geometry: Geometry, step_m: float = CONTACT_SAMPLE_STEP_M) -> tuple[Point, ...]:
    """Vértices de todos los anillos y puntos intermedios cada `step_m` como mucho, sin cerrar
    dos veces."""
    samples: list[Point] = []
    for ring in geometry.rings:
        for a, b in _edges(ring):
            samples.append(a)
            length = math.dist(a, b)
            pieces = math.ceil(length / step_m)
            for k in range(1, pieces):
                t = k / pieces
                samples.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return tuple(samples)


def _bbox(geometry: Geometry) -> BBox | None:
    xs = [x for ring in geometry.rings for x, _ in ring]
    ys = [y for ring in geometry.rings for _, y in ring]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_gap(a: BBox, b: BBox) -> float:
    dx = max(0.0, b[0] - a[2], a[0] - b[2])
    dy = max(0.0, b[1] - a[3], a[1] - b[3])
    return math.hypot(dx, dy)


def _point_segment(p: Point, a: Point, b: Point) -> tuple[float, float]:
    """(distancia, parámetro t en [0, 1]) de `p` al segmento `a`-`b`."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = (
        0.0
        if length2 == 0
        else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    )
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy), t


class _StripIndex:
    """Bordes de una franja en una rejilla (para la distancia) y en bandas de y (para el punto
    en polígono), lección de #793."""

    def __init__(self, geometry: Geometry, tolerance_m: float) -> None:
        self.tolerance_m = tolerance_m
        self.cells: dict[tuple[int, int], list[tuple[Point, Point]]] = defaultdict(list)
        self.bands: dict[int, list[tuple[Point, Point]]] = defaultdict(list)
        self.inside_cells: dict[tuple[int, int], bool] = {}
        for ring in geometry.rings:
            for a, b in _edges(ring):
                x0, x1 = sorted((a[0], b[0]))
                y0, y1 = sorted((a[1], b[1]))
                for i in range(_cell(x0 - tolerance_m), _cell(x1 + tolerance_m) + 1):
                    for j in range(_cell(y0 - tolerance_m), _cell(y1 + tolerance_m) + 1):
                        self.cells[(i, j)].append((a, b))
                for j in range(_cell(y0), _cell(y1) + 1):
                    self.bands[j].append((a, b))

    def _inside(self, point: Point) -> bool:
        """Ray casting hacia +x con las aristas de la banda del punto; varios anillos exteriores
        se suman como `point_in_any_ring` (las partes de la IDEM no se solapan)."""
        x, y = point
        crossings = 0
        for (x1, y1), (x2, y2) in self.bands.get(_cell(y), ()):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                crossings += 1
        return crossings % 2 == 1

    def touches(self, point: Point) -> bool:
        """Dentro de la franja o a la tolerancia o menos de su borde."""
        key = (_cell(point[0]), _cell(point[1]))
        edges = self.cells.get(key)
        if edges is None:
            # Ninguna arista cerca de la celda: la celda entera está dentro o fuera.
            known = self.inside_cells.get(key)
            if known is None:
                centre = ((key[0] + 0.5) * _CELL_M, (key[1] + 0.5) * _CELL_M)
                known = self._inside(centre)
                self.inside_cells[key] = known
            return known
        if any(_point_segment(point, a, b)[0] <= self.tolerance_m for a, b in edges):
            return True
        return self._inside(point)


def _cell(value: float) -> int:
    return math.floor(value / _CELL_M)


# --- proyección sobre el eje ----------------------------------------------------------------


def _project(point: Point, line: PublishedAxisLine) -> tuple[float, float]:
    """(distancia, km) del punto de `line` más cercano a `point`; km interpolado entre los km
    de los dos vértices del segmento (como `proyectar` de `site/eje.js`)."""
    best: tuple[float, float] | None = None
    for (a, b), (ka, kb) in zip(
        zip(line.points, line.points[1:], strict=False),
        zip(line.km_m, line.km_m[1:], strict=False),
        strict=True,
    ):
        distance, t = _point_segment(point, a, b)
        if best is None or distance < best[0]:
            best = (distance, ka + t * (kb - ka))
    assert best is not None  # una línea publicada tiene al menos 2 puntos
    return best


def project_on_axis(
    point: Point,
    axis: PublishedRouteAxis,
    preference_m: float = CONTACT_PRINCIPAL_PREFERENCE_M,
) -> tuple[int, float, float]:
    """(n, distancia, km) en la línea más cercana de la vía; el principal gana si está a
    `preference_m` o menos más que la mejor (como `situarEnEje`); empate, el menor `n`."""
    measures = sorted(
        ((*_project(point, line), line.number) for line in axis.lines),
        key=lambda m: (m[0], m[2]),
    )
    distance, km, number = measures[0]
    for d, k, n in measures:
        if n == 0 and d <= distance + preference_m:
            distance, km, number = d, k, n
    return number, distance, km


# --- agrupado -------------------------------------------------------------------------------

AxisPosition = tuple[int, float]
"""(n del eje, km en metros) sobre las líneas de una vía."""
ContactSample = tuple[int, float, int, float]
"""Un punto de contacto proyectado: (n A, km A, n B, km B)."""


class AxisTree:
    """Las líneas publicadas de una vía como árbol: cada ramal cuelga de su `sale_de` en
    `km_empalme_m` y empieza en el empalme (km 0). Las partes separadas son árboles aparte."""

    def __init__(self, axis: PublishedRouteAxis) -> None:
        self.lines = {line.number: line for line in axis.lines}

    def chain(self, position: AxisPosition) -> list[tuple[int, float, float]]:
        """(línea, km en ella, metros recorridos) desde la posición hasta la raíz de su árbol."""
        number, km = position
        found = [(number, km, 0.0)]
        travelled = 0.0
        line = self.lines[number]
        seen = {number}
        while line.parent is not None and line.junction_km_m is not None:
            if line.parent in seen or line.parent not in self.lines:
                break
            travelled += km
            number, km = line.parent, line.junction_km_m
            seen.add(number)
            found.append((number, km, travelled))
            line = self.lines[number]
        return found

    def distance(self, p: AxisPosition, q: AxisPosition) -> float:
        """Metros de eje entre dos posiciones (por los empalmes); infinito en árboles distintos."""
        if p[0] == q[0]:
            return abs(p[1] - q[1])
        other = {n: (k, t) for n, k, t in self.chain(q)}
        best = math.inf
        for n, k, t in self.chain(p):
            if n in other:
                best = min(best, t + other[n][1] + abs(k - other[n][0]))
        return best

    def common(self, numbers: Iterable[int]) -> int:
        """La línea más profunda común a las cadenas de todas `numbers` (todas del mismo árbol)."""
        chains = [[n for n, _, _ in self.chain((number, 0.0))] for number in sorted(set(numbers))]
        shared = set(chains[0]).intersection(*chains[1:])
        return next(n for n in chains[0] if n in shared)

    def on_line(self, position: AxisPosition, number: int) -> float:
        """km de la posición llevada a la línea `number` de su cadena (por los empalmes)."""
        return next(k for n, k, _ in self.chain(position) if n == number)


class _Union:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, i: int, j: int) -> None:
        a, b = self.find(i), self.find(j)
        if a != b:
            self.parent[max(a, b)] = min(a, b)

    def groups(self) -> list[tuple[int, ...]]:
        by_root: dict[int, list[int]] = defaultdict(list)
        for i in range(len(self.parent)):
            by_root[self.find(i)].append(i)
        return sorted(tuple(sorted(c)) for c in by_root.values())


def _close(p: ContactSample, q: ContactSample, a: AxisTree, b: AxisTree, merge_m: float) -> bool:
    return (
        a.distance((p[0], p[1]), (q[0], q[1])) <= merge_m
        and b.distance((p[2], p[3]), (q[2], q[3])) <= merge_m
    )


def group_samples(
    samples: Sequence[ContactSample],
    a: AxisTree,
    b: AxisTree,
    merge_m: float = CONTACT_MERGE_M,
) -> list[tuple[int, ...]]:
    """Grupos (índices) por enlace simple: dos puntos van juntos si quedan a `merge_m` o menos
    de eje en las dos vías a la vez (Chebyshev; por los empalmes si van en líneas distintas).
    Primero, por pareja de líneas, con un barrido por km A; después se unen los grupos de
    líneas distintas que tengan dos puntos cerca."""
    union = _Union(len(samples))
    by_lines: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(samples):
        by_lines[(s[0], s[2])].append(i)
    for indices in by_lines.values():
        order = sorted(indices, key=lambda i: (samples[i][1], samples[i][3], i))
        start = 0
        for position, i in enumerate(order):
            ka, kb = samples[i][1], samples[i][3]
            while samples[order[start]][1] < ka - merge_m:
                start += 1
            for j in order[start:position]:
                if abs(samples[j][3] - kb) <= merge_m:
                    union.join(i, j)
    first = union.groups()
    lines_of = [(samples[g[0]][0], samples[g[0]][2]) for g in first]
    groups = _Union(len(first))
    for i, gi in enumerate(first):
        for j in range(i):
            if lines_of[i] == lines_of[j] or groups.find(i) == groups.find(j):
                continue
            if any(_close(samples[p], samples[q], a, b, merge_m) for p in gi for q in first[j]):
                groups.join(i, j)
    return sorted(
        tuple(sorted(index for g in merged for index in first[g])) for merged in groups.groups()
    )


def group_samples_brute_force(
    samples: Sequence[ContactSample],
    a: AxisTree,
    b: AxisTree,
    merge_m: float = CONTACT_MERGE_M,
) -> list[tuple[int, ...]]:
    """Lo mismo que `group_samples` comparando todas las parejas (solo para tests)."""
    union = _Union(len(samples))
    for i, p in enumerate(samples):
        for j in range(i):
            if _close(p, samples[j], a, b, merge_m):
                union.join(i, j)
    return union.groups()


def _km(value: float, length_m: float) -> float:
    """A 0,1 m y dentro de `[0, longitud]` (la longitud va a 0,01 m: no se redondea por encima)."""
    rounded = round(min(max(value, 0.0), length_m), 1)
    if rounded > length_m:
        rounded = math.floor(length_m * 10) / 10
    return rounded + 0.0


def _side(route_id: str, tree: AxisTree, positions: Sequence[AxisPosition]) -> ContactSide:
    """Un lado del contacto: en la línea común más profunda de las del grupo (por los empalmes,
    a `CONTACT_MERGE_M` o menos de donde está cada punto); intervalo si ocupa más de
    `CONTACT_MERGE_M` y si no, el km central."""
    number = tree.common(n for n, _ in positions)
    values = [tree.on_line(p, number) for p in positions]
    length = tree.lines[number].length_m
    low, high = min(values), max(values)
    if high - low > CONTACT_MERGE_M:
        return ContactSide(route_id, number, _km(low, length), _km(high, length))
    centre = _km((low + high) / 2, length)
    return ContactSide(route_id, number, centre, centre)


# --- cálculo --------------------------------------------------------------------------------


def _pair_points(
    a: ContactStrip,
    b: ContactStrip,
    samples: dict[str, tuple[Point, ...]],
    indexes: dict[str, _StripIndex],
    bboxes: dict[str, BBox],
) -> list[Point]:
    found: set[Point] = set()
    for this, other in ((a, b), (b, a)):
        minx, miny, maxx, maxy = bboxes[other.route_id]
        t = CONTACT_TOLERANCE_M
        index = indexes[other.route_id]
        for p in samples[this.route_id]:
            if minx - t <= p[0] <= maxx + t and miny - t <= p[1] <= maxy + t and index.touches(p):
                found.add(p)
    return sorted(found)


def _pair_contacts(
    a: ContactStrip, b: ContactStrip, points: Sequence[Point]
) -> tuple[list[TrailContact], int]:
    tree_a, tree_b = AxisTree(a.axis), AxisTree(b.axis)
    projected: list[ContactSample] = []
    discarded = 0
    for p in points:
        na, da, ka = project_on_axis(p, a.axis)
        nb, db, kb = project_on_axis(p, b.axis)
        if da > CONTACT_MAX_AXIS_DISTANCE_M or db > CONTACT_MAX_AXIS_DISTANCE_M:
            discarded += 1
            continue
        projected.append((na, ka, nb, kb))
    contacts = [
        TrailContact(
            _side(a.route_id, tree_a, [(projected[i][0], projected[i][1]) for i in group]),
            _side(b.route_id, tree_b, [(projected[i][2], projected[i][3]) for i in group]),
        )
        for group in group_samples(projected, tree_a, tree_b)
    ]
    return contacts, discarded


def contact_order(contact: TrailContact) -> tuple[str, str, int, float, int, float]:
    return (
        contact.a.route_id,
        contact.b.route_id,
        contact.a.number,
        contact.a.km_from_m,
        contact.b.number,
        contact.b.km_from_m,
    )


def trail_contacts(
    strips: Sequence[ContactStrip],
) -> tuple[tuple[TrailContact, ...], ContactSummary]:
    """Los contactos entre las vías de `strips` (ADR 0185), ordenados, y su resumen."""
    by_id: dict[str, ContactStrip] = {}
    for strip in strips:
        if strip.route_id in by_id:
            raise TrailContactError(f"vía repetida: {strip.route_id}")
        if not strip.axis.lines or strip.axis.route_id != strip.route_id:
            raise TrailContactError(f"vía sin líneas de eje: {strip.route_id}")
        by_id[strip.route_id] = strip
    ordered = [by_id[k] for k in sorted(by_id)]
    bboxes = {s.route_id: box for s in ordered if (box := _bbox(s.strip)) is not None}
    ordered = [s for s in ordered if s.route_id in bboxes]
    samples: dict[str, tuple[Point, ...]] = {}
    indexes: dict[str, _StripIndex] = {}
    contacts: list[TrailContact] = []
    checked = in_contact = discarded = 0
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            if _bbox_gap(bboxes[a.route_id], bboxes[b.route_id]) > CONTACT_TOLERANCE_M:
                continue
            checked += 1
            for s in (a, b):
                if s.route_id not in samples:
                    samples[s.route_id] = sample_boundary(s.strip)
                    indexes[s.route_id] = _StripIndex(s.strip, CONTACT_TOLERANCE_M)
            points = _pair_points(a, b, samples, indexes, bboxes)
            found, lost = _pair_contacts(a, b, points)
            discarded += lost
            if found:
                in_contact += 1
                contacts.extend(found)
    result = tuple(sorted(contacts, key=contact_order))
    return result, ContactSummary(checked, in_contact, len(result), discarded)
