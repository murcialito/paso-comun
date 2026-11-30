"""Conexiones y coincidencias de un tramo con las capas publicadas (historia #292, ADR 0076).

Produce la lista de `InventoryConnection` que la ficha de inventario del dossier (#289,
ADR 0070) muestra en «Conexiones y coincidencias con las capas consultadas», a partir de lo
ya publicado en `site/datos/`: las vías pecuarias (franjas poligonales de la IDEM) y la red
del IGN sin asfaltar (líneas partidas en cada cruce y sin nombre). Todo en EPSG:25830: la
reproyección la hace el adapter (el dominio no conoce EPSG:4326, ADR 0036).

Medida por muestreo (ADR 0025): el trazado se trocea con `trail_samples` en piezas de
≤ 5 m. Una pieza está cubierta por un elemento si su punto medio está a
≤ `MATCH_TOLERANCE_M` (0 dentro de una franja) **y** la pieza va paralela, a
≤ `PARALLEL_MAX_ANGLE_DEG`, al segmento más cercano del elemento. Sin la condición de
dirección, cruzar una cañada de 75 m se redactaría como «coincide unos 100 m». Los
recorridos continuos (piezas cubiertas seguidas de la misma parte) cuentan si miden
≥ `MIN_OVERLAP_M`.

Límites conocidos: en las «tapas» de una franja el borde más cercano puede ser
perpendicular y la coincidencia pierde como mucho una semianchura; un cambio de cubierto a
no cubierto en mitad de un segmento del trazado da un error de como mucho una pieza; una
vía que sigue en el municipio vecino se ve solo hasta el límite del término.

Los umbrales son valores iniciales NO calibrados («a calibrar con la medición de #111»).
Los textos fijos los propuso el arquitecto y los aprobó el fundador el 2026-11-29, con los
extremos «extremo inicial»/«extremo final» y la variante singular `CONNECTION_VP_MORE_ONE`
(`CONNECTION_TEXT_VALIDATION`).

Solo stdlib. Los mensajes de error nombran campo y motivo, nunca el valor (lección de #168).
"""

import hashlib
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.discrepancy import TrailSample, trail_samples
from parcel_intel.domain.dossier_inventory import (
    MAX_INVENTORY_CONNECTIONS,
    STRETCH_X_RANGE_M,
    STRETCH_Y_RANGE_M,
    InventoryConnection,
    InventoryConnectionKind,
    Stretch,
    round_half_up,
    start_end_points,
)
from parcel_intel.domain.dossier_validation import InvalidDossierError
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    MultiLineGeometry,
    Point,
    TrailShape,
    bbox_of,
    distance_point_to_shape,
    expand_bbox,
    point_in_any_ring,
    shape_segments,
)
from parcel_intel.domain.public_card import TextValidation

ConnectionLayerId = Literal["vias_pecuarias", "camino_actual"]
CONNECTION_LAYERS: tuple[ConnectionLayerId, ...] = ("vias_pecuarias", "camino_actual")
"""Capas que se leen, en el orden de `missing_layers` y de la lista."""
METRIC_SRID = 25830

# --- Umbrales: valores iniciales NO calibrados («a calibrar con la medición de #111») ------
MATCH_TOLERANCE_M = 15.0
"""Distancia máxima, inclusiva, del punto medio de una pieza del trazado al elemento."""
MIN_OVERLAP_M = 50.0
"""Longitud mínima, inclusiva, de un recorrido continuo coincidente."""
ENDPOINT_TOLERANCE_M = 25.0
"""Distancia máxima, inclusiva, de un extremo del trazado al elemento."""
PARALLEL_MAX_ANGLE_DEG = 30.0
"""Ángulo máximo, inclusivo, entre una pieza del trazado y el segmento más cercano."""
LENGTH_ROUNDING_M = 10
"""«unos N m»: `round_half_up(longitud / 10) * 10`."""

_COS_MAX_ANGLE = math.cos(math.radians(PARALLEL_MAX_ANGLE_DEG))
# Para que exactamente 30° siga contando: las piezas salen de restar coordenadas de seis
# cifras y su coseno se desvía ~1e-11 (2e-9 rad de margen, despreciable).
_ANGLE_EPSILON = 1e-9
_POSITION_DECIMALS = 2
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

# --- Textos fijos (aprobados por el fundador, #277) ---------------------------------------
CONNECTION_VP_MATCH = "Coincide con la vía pecuaria «{nombre}» a lo largo de unos {metros} m"
CONNECTION_VP_MATCH_UNNAMED = "Coincide con una vía pecuaria a lo largo de unos {metros} m"
CONNECTION_IGN_MATCH = (
    "Coincide con trazados sin asfaltar de la red del IGN a lo largo de unos {metros} m"
)
CONNECTION_VP_LINK = "En el {extremo} conecta con la vía pecuaria «{nombre}»"
CONNECTION_VP_LINK_UNNAMED = "En el {extremo} conecta con una vía pecuaria"
CONNECTION_IGN_LINK_ONE = "En el {extremo} conecta con un trazado sin asfaltar de la red del IGN"
CONNECTION_IGN_LINK_MANY = "En el {extremo} conecta con {n} trazados sin asfaltar de la red del IGN"
CONNECTION_END_START = "extremo inicial"
CONNECTION_END_END = "extremo final"
CONNECTION_VP_MORE_ONE = "Y 1 coincidencia o conexión más con vías pecuarias"
CONNECTION_VP_MORE = "Y {n} coincidencias o conexiones más con vías pecuarias"
"""Para n ≥ 2; con n = 1 sale `CONNECTION_VP_MORE_ONE`."""

CONNECTION_TEXTS: dict[str, str] = {
    "CONNECTION_VP_MATCH": CONNECTION_VP_MATCH,
    "CONNECTION_VP_MATCH_UNNAMED": CONNECTION_VP_MATCH_UNNAMED,
    "CONNECTION_IGN_MATCH": CONNECTION_IGN_MATCH,
    "CONNECTION_VP_LINK": CONNECTION_VP_LINK,
    "CONNECTION_VP_LINK_UNNAMED": CONNECTION_VP_LINK_UNNAMED,
    "CONNECTION_IGN_LINK_ONE": CONNECTION_IGN_LINK_ONE,
    "CONNECTION_IGN_LINK_MANY": CONNECTION_IGN_LINK_MANY,
    "CONNECTION_END_START": CONNECTION_END_START,
    "CONNECTION_END_END": CONNECTION_END_END,
    "CONNECTION_VP_MORE": CONNECTION_VP_MORE,
    "CONNECTION_VP_MORE_ONE": CONNECTION_VP_MORE_ONE,
}
"""Todos los textos fijos de la lista, por nombre de constante."""

CONNECTION_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 11, 29),
    validation_url="https://github.com/murcialito/paso-comun/pull/376#issuecomment-7259191040",
    text_hash="f6cc53ff9a1c29fd808073c199e62fca67a1ba8d6e38324c0e89a3ea371258c3",
)
"""Marca de aprobación del fundador de `CONNECTION_TEXTS` (#277)."""


def connection_text_fingerprint() -> str:
    """Texto canónico de los textos fijos: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{CONNECTION_TEXTS[key]}" for key in sorted(CONNECTION_TEXTS))


def compute_connection_text_hash() -> str:
    return hashlib.sha256(connection_text_fingerprint().encode("utf-8")).hexdigest()


# --- Tipos -------------------------------------------------------------------------------
class ConnectionsError(ValueError):
    """Entrada no válida o sin ninguna capa publicada. `field` y `reason`; nunca el valor."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class ConnectionLayerElement:
    """Un elemento (feature) de una capa publicada, ya en EPSG:25830.

    `identifier` (el `id` de la feature) solo sirve para ordenar y nunca sale en un texto;
    `name` es el `nombre` de la capa (siempre `None` en `camino_actual`); `trail_type` no se
    usa en los textos."""

    layer: ConnectionLayerId
    identifier: str | None
    name: str | None
    trail_type: str | None
    shape: TrailShape

    def __post_init__(self) -> None:
        where = f"capa {self.layer}: elemento"
        if self.layer not in CONNECTION_LAYERS:
            raise ConnectionsError("capa: elemento", "no es una capa admitida")
        if self.shape.srid != METRIC_SRID:
            raise ConnectionsError(where, "no está en EPSG:25830")
        if self.layer == "vias_pecuarias" and not isinstance(self.shape, Geometry):
            raise ConnectionsError(where, "una vía pecuaria debe ser una superficie")
        if self.layer == "camino_actual" and not isinstance(self.shape, MultiLineGeometry):
            raise ConnectionsError(where, "un trazado de la red del IGN debe ser una línea")
        if not shape_segments(self.shape):
            raise ConnectionsError(where, "sin ningún segmento medible")


@dataclass(frozen=True)
class MatchedLivestockElement:
    """Elemento de la capa publicada que participa en una coincidencia (historia #290,
    ADR 0085). `identifier` es el `id` de la feature (= `CD_VP` de la IDEM) y nunca sale en
    un texto; `name` es el `nombre` de la capa tal cual y `trail_type` su `tipo` (DS_TIPO)."""

    identifier: str | None
    name: str | None
    trail_type: str | None

    def sort_key(self) -> tuple[str, str, str]:
        return (self.identifier or "", self.name or "", self.trail_type or "")


@dataclass(frozen=True)
class LivestockTrailMatch:
    """Vía pecuaria con la que el tramo coincide, en el orden de su línea en `connections`
    (historia #290, ADR 0085). `name`: el nombre normalizado del grupo, o `None` si no
    tiene o #292 lo retiró. `elements` (≥ 1): los que cubren alguna pieza de un recorrido
    válido, ordenados por `MatchedLivestockElement.sort_key`."""

    name: str | None
    elements: tuple[MatchedLivestockElement, ...]


@dataclass(frozen=True)
class ConnectionsResult:
    connections: tuple[InventoryConnection, ...]
    """Ya ordenadas y con el tope aplicado: lo que va a `InventorySheet.connections`."""
    missing_layers: tuple[ConnectionLayerId, ...]
    """Capas no publicadas para el municipio, en el orden de `CONNECTION_LAYERS`."""
    names_withheld: int = 0
    """Entradas cuyo nombre de vía se sustituyó por «una vía pecuaria»."""
    livestock_matches: tuple[LivestockTrailMatch, ...] = ()
    """Una por cada línea «Coincide con …vía pecuaria…» que quedó en `connections`, en su
    orden (#290); ninguna por los enlaces en un extremo ni por las que el tope resume."""


# --- Validación de la entrada ------------------------------------------------------------
def _is_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int | float) and math.isfinite(value)


def check_connection_inputs(municipality_code: object, stretch_m: object) -> None:
    """Lanza `ConnectionsError` si el municipio o el trazado no son válidos."""
    if not isinstance(municipality_code, str) or not _MUNICIPALITY_RE.fullmatch(municipality_code):
        raise ConnectionsError("municipio", "no es un código INE de 5 cifras")
    _check_stretch(stretch_m)


def _check_stretch(stretch_m: object) -> None:
    if not isinstance(stretch_m, tuple) or not stretch_m:
        raise ConnectionsError("trazado", "debe tener al menos una parte")
    for k, part in enumerate(stretch_m, start=1):
        where = f"trazado, parte {k}"
        if not isinstance(part, tuple) or len(part) < 2:
            raise ConnectionsError(where, "debe tener al menos dos puntos")
        for j, point in enumerate(part, start=1):
            point_where = f"{where}, punto {j}"
            if not isinstance(point, tuple) or len(point) != 2:
                raise ConnectionsError(point_where, "no es un par (x, y)")
            x, y = point
            if not _is_number(x) or not _is_number(y):
                raise ConnectionsError(point_where, "coordenada no finita o no numérica")
            if not (
                STRETCH_X_RANGE_M[0] <= x <= STRETCH_X_RANGE_M[1]
                and STRETCH_Y_RANGE_M[0] <= y <= STRETCH_Y_RANGE_M[1]
            ):
                raise ConnectionsError(point_where, "fuera del rango de EPSG:25830")


# --- Medida ------------------------------------------------------------------------------
@dataclass(frozen=True)
class _Prepared:
    """Un elemento con sus segmentos no degenerados y su bbox, para medir deprisa."""

    element: ConnectionLayerElement
    segments: tuple[tuple[Point, Point], ...]
    bbox: BBox


def _prepare(elements: tuple[ConnectionLayerElement, ...], area: BBox) -> list[_Prepared]:
    prepared: list[_Prepared] = []
    for element in elements:
        box = bbox_of(element.shape)
        if not _bboxes_intersect(box, area):
            continue
        segments = tuple(
            (a, b) for a, b in shape_segments(element.shape) if a[0] != b[0] or a[1] != b[1]
        )
        prepared.append(_Prepared(element=element, segments=segments, bbox=box))
    return prepared


def _bboxes_intersect(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _in_bbox(point: Point, box: BBox) -> bool:
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _covers(prepared: _Prepared, sample: TrailSample) -> bool:
    """¿El elemento cubre la pieza? Distancia y dirección sobre su segmento más cercano
    (a igual distancia, el primero en el orden de `shape_segments`)."""
    if not prepared.segments:
        return False
    if not _in_bbox(sample.point, expand_bbox(prepared.bbox, MATCH_TOLERANCE_M)):
        return False
    nearest = prepared.segments[0]
    nearest_distance = math.inf
    for a, b in prepared.segments:
        distance = _point_segment_distance(sample.point, a, b)
        if distance < nearest_distance:
            nearest, nearest_distance = (a, b), distance
    shape = prepared.element.shape
    if isinstance(shape, Geometry) and point_in_any_ring(sample.point, shape.rings):
        nearest_distance = 0.0
    if nearest_distance > MATCH_TOLERANCE_M:
        return False
    ux, uy = sample.end[0] - sample.start[0], sample.end[1] - sample.start[1]
    vx, vy = nearest[1][0] - nearest[0][0], nearest[1][1] - nearest[0][1]
    cosine = abs(ux * vx + uy * vy) / (math.hypot(ux, uy) * math.hypot(vx, vy))
    return cosine >= _COS_MAX_ANGLE - _ANGLE_EPSILON


@dataclass(frozen=True)
class _GroupMatch:
    length_m: float  # suma de los recorridos válidos
    position_m: float  # distancia a lo largo del trazado al inicio del primer recorrido válido
    participants: frozenset[int]  # índices (en el grupo) de los elementos que cubren alguno


def _measure_group(
    group: list[_Prepared], samples: tuple[TrailSample, ...], offsets: tuple[float, ...]
) -> _GroupMatch | None:
    """Recorridos continuos de muestras cubiertas por algún elemento del grupo."""
    coverers: list[frozenset[int]] = [
        frozenset(i for i, prepared in enumerate(group) if _covers(prepared, sample))
        for sample in samples
    ]
    runs: list[tuple[int, int]] = []  # [inicio, fin) en índices de muestra
    start: int | None = None
    for index, sample in enumerate(samples):
        covered = bool(coverers[index])
        same_part = start is not None and samples[index - 1].part == sample.part
        if covered and start is not None and not same_part:
            runs.append((start, index))
            start = index
        elif covered and start is None:
            start = index
        elif not covered and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(samples)))
    lengths: list[float] = []
    position: float | None = None
    participants: set[int] = set()
    for first, last in runs:
        length = math.fsum(samples[i].weight for i in range(first, last))
        if length < MIN_OVERLAP_M:
            continue
        lengths.append(length)
        if position is None:
            position = offsets[first]
        for i in range(first, last):
            participants.update(coverers[i])
    if position is None:
        return None
    return _GroupMatch(
        length_m=math.fsum(lengths),
        position_m=round(position, _POSITION_DECIMALS),
        participants=frozenset(participants),
    )


def _distance_to_group(point: Point, group: list[_Prepared]) -> float:
    return min(distance_point_to_shape(point, prepared.element.shape) for prepared in group)


# --- Redacción ---------------------------------------------------------------------------
def format_rounded_length(length_m: float) -> str:
    """«unos N m»: múltiplo de 10 por redondeo de la mitad hacia arriba, punto de miles."""
    metres = round_half_up(length_m / LENGTH_ROUNDING_M) * LENGTH_ROUNDING_M
    return f"{metres:,}".replace(",", ".")


def _normalize_name(name: str | None) -> str | None:
    if name is None:
        return None
    normalized = " ".join(name.split())
    return normalized or None


_LAYER_ORDER: dict[ConnectionLayerId, int] = {"vias_pecuarias": 0, "camino_actual": 1}
_RELATION_ORDER = {"inicio": 0, "coincide": 1, "fin": 2}
_EXTREMES = (("inicio", CONNECTION_END_START), ("fin", CONNECTION_END_END))


@dataclass(frozen=True)
class _Entry:
    layer: ConnectionLayerId
    position_m: float
    relation: str
    name: str
    identifier: str
    connection: InventoryConnection
    livestock_match: LivestockTrailMatch | None = None  # solo `coincide` de vías (#290)

    def key(self) -> tuple[int, float, int, str, str, str]:
        return (
            _LAYER_ORDER[self.layer],
            self.position_m,
            _RELATION_ORDER[self.relation],
            self.name,
            self.identifier,
            self.connection.description,
        )


def _kind(layer: ConnectionLayerId) -> InventoryConnectionKind:
    return "via_pecuaria" if layer == "vias_pecuarias" else "red_ign"


def _livestock_connection(
    named: str, unnamed: str, name: str | None, **values: str
) -> tuple[InventoryConnection, bool]:
    """(conexión, nombre retirado). Con nombre, si no pasa la validación de
    `InventoryConnection`, sale la versión sin nombre."""
    if name is not None:
        try:
            return (
                InventoryConnection(
                    kind="via_pecuaria", description=named.format(nombre=name, **values)
                ),
                False,
            )
        except InvalidDossierError:
            return (
                InventoryConnection(kind="via_pecuaria", description=unnamed.format(**values)),
                True,
            )
    return InventoryConnection(kind="via_pecuaria", description=unnamed.format(**values)), False


def compute_connections(
    stretch_m: Stretch,
    livestock_trails: tuple[ConnectionLayerElement, ...] | None,
    road_network: tuple[ConnectionLayerElement, ...] | None,
) -> ConnectionsResult:
    """Conexiones y coincidencias del trazado (EPSG:25830) con las dos capas.

    `None` = capa no publicada para el municipio (va a `missing_layers`); con las dos `None`
    lanza `ConnectionsError("capas", …)`."""
    _check_stretch(stretch_m)
    if livestock_trails is None and road_network is None:
        raise ConnectionsError("capas", "ninguna capa publicada")
    missing: tuple[ConnectionLayerId, ...] = tuple(
        layer
        for layer, elements in zip(CONNECTION_LAYERS, (livestock_trails, road_network), strict=True)
        if elements is None
    )
    for layer, elements in zip(CONNECTION_LAYERS, (livestock_trails, road_network), strict=True):
        for element in elements or ():
            if not isinstance(element, ConnectionLayerElement) or element.layer != layer:
                raise ConnectionsError(f"capa {layer}: elemento", "no es de esta capa")

    stretch_shape = MultiLineGeometry(lines=stretch_m, srid=METRIC_SRID)
    area = expand_bbox(bbox_of(stretch_shape), max(MATCH_TOLERANCE_M, ENDPOINT_TOLERANCE_M))
    samples = trail_samples(stretch_shape)
    offsets_list: list[float] = []
    walked: list[float] = []
    for sample in samples:
        offsets_list.append(math.fsum(walked))
        walked.append(sample.weight)
    offsets = tuple(offsets_list)
    total_m = round(math.fsum(walked), _POSITION_DECIMALS)
    extremes = dict(zip(("inicio", "fin"), start_end_points(stretch_m), strict=True))

    entries: list[_Entry] = []
    names_withheld = 0

    # Vías pecuarias: un grupo por nombre normalizado; sin nombre, cada elemento el suyo.
    groups: dict[tuple[str, str], list[_Prepared]] = {}
    for index, prepared in enumerate(_prepare(livestock_trails or (), area)):
        name = _normalize_name(prepared.element.name)
        group_key = ("n", name) if name is not None else ("i", f"{index}")
        groups.setdefault(group_key, []).append(prepared)
    for group_key, group in groups.items():
        name = group_key[1] if group_key[0] == "n" else None
        identifier = min(prepared.element.identifier or "" for prepared in group)
        match = _measure_group(group, samples, offsets)
        if match is not None:
            connection, withheld = _livestock_connection(
                CONNECTION_VP_MATCH,
                CONNECTION_VP_MATCH_UNNAMED,
                name,
                metros=format_rounded_length(match.length_m),
            )
            names_withheld += withheld
            matched = sorted(
                (
                    MatchedLivestockElement(
                        identifier=group[i].element.identifier,
                        name=group[i].element.name,
                        trail_type=group[i].element.trail_type,
                    )
                    for i in match.participants
                ),
                key=MatchedLivestockElement.sort_key,
            )
            entries.append(
                _Entry(
                    "vias_pecuarias",
                    match.position_m,
                    "coincide",
                    name or "",
                    identifier,
                    connection,
                    LivestockTrailMatch(name=None if withheld else name, elements=tuple(matched)),
                )
            )
            continue
        for relation, word in _EXTREMES:
            if _distance_to_group(extremes[relation], group) > ENDPOINT_TOLERANCE_M:
                continue
            connection, withheld = _livestock_connection(
                CONNECTION_VP_LINK, CONNECTION_VP_LINK_UNNAMED, name, extremo=word
            )
            names_withheld += withheld
            entries.append(
                _Entry(
                    "vias_pecuarias",
                    0.0 if relation == "inicio" else total_m,
                    relation,
                    name or "",
                    identifier,
                    connection,
                )
            )

    # Red del IGN: una sola red.
    network = _prepare(road_network or (), area)
    road_entries: list[_Entry] = []
    if network:
        match = _measure_group(network, samples, offsets)
        participants = match.participants if match is not None else frozenset()
        if match is not None:
            road_entries.append(
                _Entry(
                    "camino_actual",
                    match.position_m,
                    "coincide",
                    "",
                    "",
                    InventoryConnection(
                        kind="red_ign",
                        description=CONNECTION_IGN_MATCH.format(
                            metros=format_rounded_length(match.length_m)
                        ),
                    ),
                )
            )
        for relation, word in _EXTREMES:
            n = sum(
                1
                for i, prepared in enumerate(network)
                if i not in participants
                and distance_point_to_shape(extremes[relation], prepared.element.shape)
                <= ENDPOINT_TOLERANCE_M
            )
            if n == 0:
                continue
            text = (
                CONNECTION_IGN_LINK_ONE.format(extremo=word)
                if n == 1
                else CONNECTION_IGN_LINK_MANY.format(extremo=word, n=n)
            )
            road_entries.append(
                _Entry(
                    "camino_actual",
                    0.0 if relation == "inicio" else total_m,
                    relation,
                    "",
                    "",
                    InventoryConnection(kind="red_ign", description=text),
                )
            )

    ordered = sorted(entries, key=_Entry.key)
    livestock = [entry.connection for entry in ordered]
    road = [entry.connection for entry in sorted(road_entries, key=_Entry.key)]
    slots = MAX_INVENTORY_CONNECTIONS - len(road)
    shown = ordered
    if len(livestock) > slots:
        kept = slots - 1
        omitted = len(livestock) - kept
        shown = ordered[:kept]
        livestock = [
            *livestock[:kept],
            InventoryConnection(
                kind="via_pecuaria",
                description=(
                    CONNECTION_VP_MORE_ONE if omitted == 1 else CONNECTION_VP_MORE.format(n=omitted)
                ),
            ),
        ]
    return ConnectionsResult(
        connections=(*livestock, *road),
        missing_layers=missing,
        names_withheld=names_withheld,
        livestock_matches=tuple(
            entry.livestock_match for entry in shown if entry.livestock_match is not None
        ),
    )


__all__ = [
    "CONNECTION_END_END",
    "CONNECTION_END_START",
    "CONNECTION_IGN_LINK_MANY",
    "CONNECTION_IGN_LINK_ONE",
    "CONNECTION_IGN_MATCH",
    "CONNECTION_LAYERS",
    "CONNECTION_TEXTS",
    "CONNECTION_TEXT_VALIDATION",
    "CONNECTION_VP_LINK",
    "CONNECTION_VP_LINK_UNNAMED",
    "CONNECTION_VP_MATCH",
    "CONNECTION_VP_MATCH_UNNAMED",
    "CONNECTION_VP_MORE",
    "CONNECTION_VP_MORE_ONE",
    "ENDPOINT_TOLERANCE_M",
    "LENGTH_ROUNDING_M",
    "MATCH_TOLERANCE_M",
    "METRIC_SRID",
    "MIN_OVERLAP_M",
    "PARALLEL_MAX_ANGLE_DEG",
    "ConnectionLayerElement",
    "ConnectionLayerId",
    "ConnectionsError",
    "ConnectionsResult",
    "LivestockTrailMatch",
    "MatchedLivestockElement",
    "check_connection_inputs",
    "compute_connections",
    "compute_connection_text_hash",
    "connection_text_fingerprint",
    "format_rounded_length",
]
