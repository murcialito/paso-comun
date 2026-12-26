"""Discrepancia entre los trazados de dos fuentes: entidad y criterio
(historia #14, ADR 0025).

Una `Discrepancy` es un **indicio a verificar**, nunca un dictamen: registra
que un trazado de la fuente A no aparece, aparece desplazado o solo coincide
en parte con los trazados de la fuente B, con la evidencia medida, la
confianza y el criterio (con versión) que la produjo. No tiene ningún campo
de titularidad ni de propietario.

Precisión conocida del método: la fracción solapada tiene un error de hasta
`SAMPLE_STEP_M` por cada transición cubierta/no cubierta; la semianchura de
una franja se estima como área/perímetro (en un rectángulo 200 × 20 m sale
9,09 m, no 10), así que un desplazamiento medido contra una franja se
subestima en torno a un metro. Franjas muy curvas o de anchura irregular
alejan el pseudo-eje del eje real. Desde el criterio @4 (historia #846, ADR 0147) el
pseudo-eje no sale de la franja: donde la sección es más estrecha que `h` más una holgura
(puntas, cabeceras recortadas) el punto se queda a esa holgura del borde opuesto
(`strip_pseudo_axis.py`). Fuera de las puntas sigue a `h` del borde aunque la vía se estreche.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from types import MappingProxyType
from typing import Literal

from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CONFIDENCE_SCALE_M,
    COVER_ANGLE_SUBJECTS,
    COVER_HEAD_SECTION_FACTOR,
    COVER_MAX_ANGLE_DEG,
    CRITERION,
    DECIMALS,
    DISPLACEMENT_MIN_LENGTH_M,
    METRIC_SRID,
    MIN_SIGNIFICANT_LENGTH_M,
    PREVIOUS_CRITERION,
    SAMPLE_STEP_M,
    SOURCE_LABEL,
    STRIP_COVER_COUNTERPARTS,
    STRIP_COVER_UNPAVED_SUBJECTS,
    THIRD_PARTY_COVER_PAIRS,
    THIRD_PARTY_COVER_SOURCE,
    CriterionRef,
    SourceKind,
    pair_tolerance_m,
    search_radius_m,
    strip_border_margin_m,
    third_party_cover_margin_m,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Line,
    MultiLineGeometry,
    Point,
    TrailShape,
    distance_point_to_shape,
    nearest_segment,
    ring_perimeter,
    ring_signed_area,
    shape_bbox,
    shape_segments,
)
from parcel_intel.domain.polygon_direction import polygon_pass_direction
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_cover import strip_cover, strip_sections_of
from parcel_intel.domain.strip_pseudo_axis import AxisPiece, shifted, strip_axis_pieces

DiscrepancyKind = Literal["AUSENTE_EN_FUENTE", "DESPLAZAMIENTO", "SOLAPE"]


class NonMetricCrsError(ValueError):
    """Algún trazado no está en EPSG:25830. El criterio no reproyecta (CA11)."""


@dataclass(frozen=True)
class SourceRef:
    kind: SourceKind
    provenance: Provenance  # fuente, URL, fecha de descarga, licencia
    data_date: date | None  # fecha del DATO (no de descarga); None si la fuente no la declara


@dataclass(frozen=True)
class TrailRef:
    # id estable del TRAZADO en su fuente: CD_VP, ref. catastral de la parcela
    # 9xxx del propio camino (dominio público), id del roadlink… Nunca la
    # finca colindante.
    trail_id: str
    source: SourceRef


@dataclass(frozen=True)
class ComparableTrail:
    ref: TrailRef
    shape: TrailShape  # EPSG:25830
    # Carretera asfaltada de la red del IGN (`Trail.counterpart_only`, ADR 0050): la única
    # contraparte que puede cubrir una franja por dentro (historia #542, ADR 0102), salvo en los
    # sujetos de `STRIP_COVER_UNPAVED_SUBJECTS`, donde cubren también los caminos sin asfaltar
    # (historia #703, ADR 0126).
    paved_road: bool = False


@dataclass(frozen=True)
class Measurement:
    name: str  # clave estable snake_case
    value: float  # redondeado a 3 decimales
    unit: Literal["m", "fraccion"]


@dataclass(frozen=True)
class Discrepancy:
    kind: DiscrepancyKind
    zone: TrailShape  # zona en discrepancia, EPSG:25830, siempre del trazado sujeto (lado A)
    subject: TrailRef  # trazado de la fuente A (presente)
    counterpart_source: SourceRef  # fuente B (en la que falta / con la que no coincide)
    counterpart_trails: tuple[TrailRef, ...]  # de B, ordenados por trail_id; vacío si AUSENTE
    confidence: float  # [0, 1], redondeada a 3 decimales; orden relativo, no probabilidad
    evidence: tuple[Measurement, ...]  # orden fijo
    # CRITERION; PREVIOUS_CRITERION y ANCESTOR_CRITERIA solo en `TrailComparison.previous` y
    # `.ancestors`
    criterion: CriterionRef
    # Tramos de la red asfaltada del IGN que cubren parte del sujeto como tercero (historia
    # #845, ADR 0151), ordenados por trail_id; vacío si no hay. Nunca son contrapartes de B.
    cover_trails: tuple[TrailRef, ...] = ()

    def measurement(self, name: str) -> float:
        """Valor de la medida `name` de la evidencia; `KeyError` si no está."""
        for item in self.evidence:
            if item.name == name:
                return item.value
        raise KeyError(name)


@dataclass(frozen=True)
class TrailSample:
    """Muestra del eje de un trazado (ADR 0025 §2): punto medio de una pieza,
    con su peso (longitud), la parte a la que pertenece y los extremos."""

    point: Point
    weight: float
    part: int  # índice global de anillo/parte del sujeto
    start: Point  # extremos de la pieza (ya desplazados si el sujeto es franja)
    end: Point


def _lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _pieces(
    a: Point, b: Point, offset: Point, weight_factor: float, part: int
) -> list[TrailSample]:
    """Trocea el segmento `a`-`b` en `ceil(L / SAMPLE_STEP_M)` piezas
    iguales; muestra en el punto medio de cada pieza, desplazada `offset`."""
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length <= 0.0:
        return []
    n = math.ceil(length / SAMPLE_STEP_M)
    ox, oy = offset

    def shifted(p: Point) -> Point:
        return (p[0] + ox, p[1] + oy)

    samples: list[TrailSample] = []
    for k in range(n):
        start = _lerp(a, b, k / n)
        end = b if k + 1 == n else _lerp(a, b, (k + 1) / n)
        samples.append(
            TrailSample(
                point=shifted(_lerp(a, b, (k + 0.5) / n)),
                weight=weight_factor * length / n,
                part=part,
                start=shifted(start),
                end=shifted(end),
            )
        )
    return samples


def _line_samples(shape: MultiLineGeometry) -> tuple[TrailSample, ...]:
    samples: list[TrailSample] = []
    for part, line in enumerate(shape.lines):
        if len(line) < 2:
            continue
        for a, b in zip(line, line[1:], strict=False):
            samples.extend(_pieces(a, b, (0.0, 0.0), 1.0, part))
    return tuple(samples)


def axis_samples(pieces: Sequence[AxisPiece]) -> tuple[TrailSample, ...]:
    """Muestras de las piezas del pseudo-eje con holgura (`strip_axis_pieces`)."""
    return tuple(
        TrailSample(
            point=shifted(piece.border_mid, piece.normal, piece.mid_offset_m),
            weight=0.5 * piece.edge_length_m / piece.pieces_in_edge,
            part=piece.part,
            start=shifted(piece.border_start, piece.normal, piece.start_offset_m),
            end=shifted(piece.border_end, piece.normal, piece.end_offset_m),
        )
        for piece in pieces
    )


def trail_samples(shape: TrailShape) -> tuple[TrailSample, ...]:
    """Muestras ordenadas y deterministas del trazado sujeto (§1c, paso 3).

    Polilíneas: cada segmento troceado, peso L/n. Franjas: pseudo-eje con holgura al borde
    opuesto (`strip_pseudo_axis.py`, ADR 0147): cada punto se desplaza por la normal interior la
    semianchura media `h = |área| / perímetro`, salvo donde la sección es más estrecha que
    `h + STRIP_AXIS_CLEARANCE_M`; peso 0,5·L/n (la longitud total del sujeto es el
    semiperímetro). Anillos de < 3 puntos o área 0 y líneas de < 2 puntos no aportan
    muestras."""
    if isinstance(shape, MultiLineGeometry):
        return _line_samples(shape)
    return axis_samples(strip_axis_pieces(shape))


def legacy_trail_samples(shape: TrailShape) -> tuple[TrailSample, ...]:
    """El pseudo-eje anterior a la historia #846 (desplazamiento `h` en todo el anillo), tal
    cual. Solo para los predecesores del ADR 0147; ningún criterio nuevo lo usa."""
    if isinstance(shape, MultiLineGeometry):
        return _line_samples(shape)

    samples: list[TrailSample] = []
    for part, ring in enumerate(shape.rings):
        if len(ring) < 3:
            continue
        area = ring_signed_area(ring)
        if area == 0.0:
            continue
        half_width = abs(area) / ring_perimeter(ring)
        counter_clockwise = area > 0.0
        for a, b in zip(ring, (*ring[1:], ring[0]), strict=False):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length <= 0.0:
                continue
            # Normal interior: izquierda si antihorario, derecha si horario.
            nx, ny = (
                (-dy / length, dx / length) if counter_clockwise else (dy / length, -dx / length)
            )
            samples.extend(_pieces(a, b, (nx * half_width, ny * half_width), 0.5, part))
    return tuple(samples)


def _expand(bbox: BBox, margin: float) -> BBox:
    return (bbox[0] - margin, bbox[1] - margin, bbox[2] + margin, bbox[3] + margin)


def _bboxes_intersect(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _check_crs(shape: TrailShape) -> None:
    if shape.srid != METRIC_SRID:
        raise NonMetricCrsError(
            f"El criterio de discrepancia solo mide en EPSG:{METRIC_SRID}; "
            f"recibido EPSG:{shape.srid}. No se reproyecta en silencio."
        )


def _uncovered_zone(samples: Sequence[TrailSample], covered: Sequence[bool]) -> MultiLineGeometry:
    """Piezas no cubiertas, uniendo en una sola polilínea las consecutivas
    del mismo anillo/parte."""
    lines: list[Line] = []
    current: list[Point] = []
    previous: int | None = None
    for index, (sample, is_covered) in enumerate(zip(samples, covered, strict=True)):
        if is_covered:
            continue
        joins = previous == index - 1 and samples[index - 1].part == sample.part
        if not joins and current:
            lines.append(tuple(current))
            current = []
        if not current or current[-1] != sample.start:
            current.append(sample.start)
        current.append(sample.end)
        previous = index
    if current:
        lines.append(tuple(current))
    return MultiLineGeometry(lines=tuple(lines), srid=METRIC_SRID)


def samples_stretch(samples: Sequence[TrailSample], selected: Sequence[bool]) -> MultiLineGeometry:
    """Tramo formado por las piezas de las muestras `selected`, uniendo en una
    sola polilínea las consecutivas de la misma parte (mismo criterio que la
    zona no cubierta). Lo usa el método de candidatos a corte (ADR 0039 §3)."""
    return _uncovered_zone(samples, [not flag for flag in selected])


def _rounded(value: float) -> float:
    return round(value, DECIMALS)


@dataclass(frozen=True)
class _Context:
    """Pasos 1-5 del criterio, comunes a los criterios que comparten pseudo-eje: se calculan
    una vez por pseudo-eje (ADR 0147 §4)."""

    subject: ComparableTrail
    counterpart_source: SourceRef
    tolerance: float
    radius: float
    samples: tuple[TrailSample, ...]
    candidates: tuple[ComparableTrail, ...]
    distances: tuple[float, ...]
    nearest: tuple[int | None, ...]


def _check_inputs(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
) -> None:
    # 1. CRS.
    _check_crs(subject.shape)
    for trail in counterpart_trails:
        _check_crs(trail.shape)
    for trail in counterpart_trails:
        if trail.ref.source != counterpart_source:
            raise ValueError(
                f"La contraparte {trail.ref.trail_id!r} no es de la fuente indicada "
                f"({counterpart_source.kind})."
            )


def _context(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
    samples: tuple[TrailSample, ...],
) -> _Context | None:
    """Pasos 2-5 con las muestras `samples` del sujeto (paso 3: del pseudo-eje actual o, para
    los predecesores, del anterior). `None` si no hay muestras."""
    # 2. Tolerancia y radio.
    tolerance = pair_tolerance_m(subject.ref.source.kind, counterpart_source.kind)
    radius = search_radius_m(tolerance)

    # 3. Muestreo del sujeto.
    if not samples:
        return None

    # 4. Candidatos: con algún segmento medible y bbox dentro del radio. Orden
    # fijo por trail_id para que el desempate no dependa del orden de entrada.
    search_box = _expand(shape_bbox(subject.shape), radius)
    candidates = [
        trail
        for trail in sorted(counterpart_trails, key=lambda t: t.ref.trail_id)
        if shape_segments(trail.shape) and _bboxes_intersect(shape_bbox(trail.shape), search_box)
    ]

    # 5. Distancia por muestra y candidato más cercano (desempate: el primero).
    distances: list[float] = []
    nearest: list[int | None] = []
    for sample in samples:
        best = math.inf
        best_index: int | None = None
        for index, candidate in enumerate(candidates):
            distance = distance_point_to_shape(sample.point, candidate.shape)
            if distance < best:
                best, best_index = distance, index
        distances.append(best)
        nearest.append(best_index)
    return _Context(
        subject=subject,
        counterpart_source=counterpart_source,
        tolerance=tolerance,
        radius=radius,
        samples=samples,
        candidates=tuple(candidates),
        distances=tuple(distances),
        nearest=tuple(nearest),
    )


def _is_head(piece: AxisPiece) -> bool:
    section = piece.mid_section_m
    return section is None or section > COVER_HEAD_SECTION_FACTOR * 2.0 * piece.half_width_m


def _misaligned(ctx: _Context, pieces: Sequence[AxisPiece], covered: Sequence[bool]) -> list[bool]:
    """Por muestra, ¿la contraparte más cercana cruza el eje con más de `COVER_MAX_ANGLE_DEG`?
    (historia #1039, ADR 0177). Ángulo entre rectas (0° a 90°). Solo se mira en las muestras
    `covered` (en las demás no hay nada que descartar), y tampoco sin candidato o con una muestra
    sin dirección. En una franja (`pieces`, una por muestra) las cabeceras (borde que cruza el eje:
    su sección transversal es None o supera `COVER_HEAD_SECTION_FACTOR` anchuras `2·h`) no tienen
    dirección de eje y no se descartan. Con una contraparte lineal, la pieza del sujeto frente al
    segmento más cercano. Con una poligonal (historia #1074, ADR 0178), la dirección de paso del
    polígono (`polygon_pass_direction`) frente a la del sujeto en el mismo punto si es una franja,
    o la de su pieza si es una línea; si alguna no está definida, no se descarta."""
    min_cos = math.cos(math.radians(COVER_MAX_ANGLE_DEG))
    subject_shape = ctx.subject.shape
    result: list[bool] = []
    for i, (sample, index) in enumerate(zip(ctx.samples, ctx.nearest, strict=True)):
        candidate = None if index is None else ctx.candidates[index].shape
        if not covered[i] or candidate is None or (pieces and _is_head(pieces[i])):
            result.append(False)
            continue
        u: Point | None
        v: Point | None
        if isinstance(candidate, Geometry):
            v = polygon_pass_direction(sample.point, candidate)
            if isinstance(subject_shape, Geometry):
                u = polygon_pass_direction(sample.point, subject_shape)
            else:
                u = (sample.end[0] - sample.start[0], sample.end[1] - sample.start[1])
        else:
            segment = nearest_segment(sample.point, candidate)
            u = (sample.end[0] - sample.start[0], sample.end[1] - sample.start[1])
            v = (
                None
                if segment is None
                else (
                    segment[1][0] - segment[0][0],
                    segment[1][1] - segment[0][1],
                )
            )
        if u is None or v is None or (u[0] == 0.0 and u[1] == 0.0):
            result.append(False)
            continue
        norm = math.hypot(u[0], u[1]) * math.hypot(v[0], v[1])
        result.append(norm > 0.0 and abs(u[0] * v[0] + u[1] * v[1]) / norm < min_cos)
    return result


@dataclass(frozen=True)
class _StripExtra:
    """Lo que @2 o @3 añaden a @1 cuando la franja cubre algo (ADR 0102 §3)."""

    counterpart_indices: frozenset[int]
    margin_m: float
    strip_length_m: float  # pesos de las muestras cubiertas por franja y no por @1


@dataclass(frozen=True)
class _RoadCover:
    """Lo que la cobertura de un tercero añade a la del par (historia #845, ADR 0151)."""

    cover_refs: tuple[TrailRef, ...]  # tramos del IGN que cubren, ordenados por trail_id
    margin_m: float
    own_covered: tuple[bool, ...]  # cobertura del par sin la carretera, por muestra
    length_m: float  # pesos de las muestras cubiertas por la carretera y no por el par


def _classify(
    ctx: _Context,
    covered: Sequence[bool],
    criterion: CriterionRef,
    strip: _StripExtra | None,
    road: _RoadCover | None = None,
) -> Discrepancy | None:
    """Pasos 6-10 del criterio con la cobertura `covered` (por muestra). Con `road`, `covered`
    incluye la carretera, pero `fraccion_solapada` cuenta solo `road.own_covered` (ADR 0151 §3)."""
    samples, distances = ctx.samples, ctx.distances
    tolerance, radius = ctx.tolerance, ctx.radius
    # 6. Clasificación, contando muestras.
    total_length = math.fsum(s.weight for s in samples)
    covered_length = math.fsum(s.weight for s, c in zip(samples, covered, strict=True) if c)
    uncovered_length = total_length - covered_length
    own_length = covered_length
    if road is not None:
        own_length = math.fsum(
            s.weight for s, c in zip(samples, road.own_covered, strict=True) if c
        )
    covered_count = sum(covered)

    if covered_count == len(samples):
        return None

    kind: DiscrepancyKind
    median = math.inf
    if covered_count > 0:
        if uncovered_length <= tolerance:
            return None
        kind = "SOLAPE"
    else:
        order = sorted(range(len(samples)), key=lambda i: (distances[i], i))
        accumulated = 0.0
        for i in order:
            accumulated += samples[i].weight
            if accumulated >= total_length / 2:
                median = distances[i]
                break
        kind = "DESPLAZAMIENTO" if median <= radius else "AUSENTE_EN_FUENTE"

    # 7. Zona (siempre del lado del sujeto).
    zone: TrailShape = _uncovered_zone(samples, covered) if kind == "SOLAPE" else ctx.subject.shape

    # 8. Trazados de B implicados (con @2 y @3, también los que cubren por franja).
    implicated: tuple[TrailRef, ...] = ()
    if kind != "AUSENTE_EN_FUENTE":
        refs = {
            ctx.candidates[index].ref
            for index, distance in zip(ctx.nearest, distances, strict=True)
            if index is not None and distance <= radius
        }
        if strip is not None:
            refs.update(ctx.candidates[index].ref for index in strip.counterpart_indices)
        implicated = tuple(sorted(refs, key=lambda ref: ref.trail_id))

    # 9. Evidencia.
    evidence = [
        Measurement("tolerancia_par_m", _rounded(tolerance), "m"),
        Measurement("radio_busqueda_m", _rounded(radius), "m"),
        Measurement("paso_muestreo_m", _rounded(SAMPLE_STEP_M), "m"),
        Measurement("longitud_sujeto_m", _rounded(total_length), "m"),
    ]
    if kind == "AUSENTE_EN_FUENTE":
        evidence.append(Measurement("longitud_sin_equivalente_m", _rounded(uncovered_length), "m"))
    elif kind == "DESPLAZAMIENTO":
        finite = [d for d in distances if math.isfinite(d)]
        evidence.extend(
            [
                Measurement("desplazamiento_mediano_m", _rounded(median), "m"),
                Measurement("desplazamiento_min_m", _rounded(min(finite)), "m"),
                Measurement("desplazamiento_max_m", _rounded(max(finite)), "m"),
            ]
        )
    else:
        evidence.extend(
            [
                Measurement("fraccion_solapada", _rounded(own_length / total_length), "fraccion"),
                Measurement("longitud_no_coincidente_m", _rounded(uncovered_length), "m"),
            ]
        )
    if strip is not None:
        evidence.extend(
            [
                Measurement("margen_borde_m", _rounded(strip.margin_m), "m"),
                Measurement("longitud_cubierta_por_franja_m", _rounded(strip.strip_length_m), "m"),
            ]
        )
    if road is not None:
        evidence.extend(
            [
                Measurement("margen_borde_red_ign_m", _rounded(road.margin_m), "m"),
                Measurement("longitud_cubierta_por_red_ign_m", _rounded(road.length_m), "m"),
            ]
        )

    # 10. Confianza: baja estrictamente al crecer la tolerancia del par.
    precision_factor = CONFIDENCE_SCALE_M / (CONFIDENCE_SCALE_M + tolerance)
    if kind == "DESPLAZAMIENTO":
        strength = min(1.0, (median - tolerance) / tolerance)
    else:
        strength = min(1.0, uncovered_length / MIN_SIGNIFICANT_LENGTH_M)

    return Discrepancy(
        kind=kind,
        zone=zone,
        subject=ctx.subject.ref,
        counterpart_source=ctx.counterpart_source,
        counterpart_trails=implicated,
        confidence=_rounded(strength * precision_factor),
        evidence=tuple(evidence),
        criterion=criterion,
        cover_trails=road.cover_refs if road is not None else (),
    )


@dataclass(frozen=True)
class TrailComparison:
    """Un sujeto con el criterio actual, el anterior y los antecesores (ADR 0102, ADR 0126,
    ADR 0147)."""

    current: Discrepancy | None  # criterio CRITERION (@5)
    # Criterio PREVIOUS_CRITERION (@4), idéntico al publicado: con el pseudo-eje con holgura.
    previous: Discrepancy | None
    # Bbox (EPSG:25830) de las piezas del pseudo-eje actual cubiertas con el criterio actual y no
    # con el anterior; None si ninguna (siempre con @5, que no cambia la cobertura).
    newly_covered_bbox: BBox | None = None
    # Metros (pesos 0,5·L/n) que siguen sin cubrir con @4 pero que un camino SIN asfaltar
    # recorre por dentro de la franja: solo se cuentan, nunca tapan el indicio (decisión del
    # fundador en #542). Solo en sujetos fuera de `STRIP_COVER_UNPAVED_SUBJECTS` (#703); 0 si
    # no aplica.
    unpaved_strip_m: float = 0.0
    # Un resultado por criterio de `ANCESTOR_CRITERIA` (@3, @2, @1), en su orden y con el
    # pseudo-eje anterior; vacío si no hay muestras o si @1 no ve discrepancia (ADR 0126 §5).
    ancestors: tuple[Discrepancy | None, ...] = ()
    # Metros (pesos) que cubre la carretera asfaltada del IGN como tercero y no el par (historia
    # #845, ADR 0151), aunque el indicio desaparezca; 0 si no aplica o no se aplica (CA9).
    road_covered_m: float = 0.0
    # Tipo que tendría el actual sin la carretera, cuando `road_covered_m > 0`; None si no.
    road_from_kind: DiscrepancyKind | None = None


def strip_cover_applies(subject: ComparableTrail, counterpart_source: SourceRef) -> bool:
    """La regla de franja aplica a un sujeto polígono contra una fuente B de
    `STRIP_COVER_COUNTERPARTS` (ADR 0102 §1)."""
    return isinstance(subject.shape, Geometry) and (
        counterpart_source.kind in STRIP_COVER_COUNTERPARTS
    )


def unpaved_strip_cover_applies(subject: ComparableTrail, counterpart_source: SourceRef) -> bool:
    """Con la franja, cubren también los caminos sin asfaltar: el sujeto es de
    `STRIP_COVER_UNPAVED_SUBJECTS` (vía pecuaria; historia #703, ADR 0126 §1)."""
    return strip_cover_applies(subject, counterpart_source) and (
        subject.ref.source.kind in STRIP_COVER_UNPAVED_SUBJECTS
    )


def third_party_cover_applies(subject: ComparableTrail, counterpart_source: SourceRef) -> bool:
    """Sujeto franja y par (A, B) en `THIRD_PARTY_COVER_PAIRS` (historia #845, ADR 0151)."""
    return isinstance(subject.shape, Geometry) and (
        (subject.ref.source.kind, counterpart_source.kind) in THIRD_PARTY_COVER_PAIRS
    )


def _check_cover(cover_trails: Sequence[ComparableTrail]) -> None:
    for trail in cover_trails:
        _check_crs(trail.shape)
    for trail in cover_trails:
        if trail.ref.source.kind != THIRD_PARTY_COVER_SOURCE:
            raise ValueError(
                f"La cobertura {trail.ref.trail_id!r} no es de {THIRD_PARTY_COVER_SOURCE}."
            )
        if not trail.paved_road:
            raise ValueError(
                f"La cobertura {trail.ref.trail_id!r} no es una carretera asfaltada (ADR 0151)."
            )


@dataclass(frozen=True)
class _RoadOutcome:
    current: Discrepancy | None
    covered: tuple[bool, ...]  # cobertura total (par más carretera) por muestra
    gained_m: float
    from_kind: DiscrepancyKind


def _with_road(
    ctx: _Context,
    pieces: Sequence[AxisPiece],
    own: Sequence[bool],
    strip: _StripExtra | None,
    current: Discrepancy,
    cover_trails: Sequence[ComparableTrail],
) -> _RoadOutcome | None:
    """La carretera asfaltada del IGN como cobertura de un tercero sobre el criterio actual
    (historia #845, ADR 0151 §3). None si no cubre nada que no cubra ya el par, o si el par no
    cubre ninguna muestra y la carretera no deja el sujeto sin indicio (regla de tipo, CA9)."""
    margin = third_party_cover_margin_m()
    box = _expand(shape_bbox(ctx.subject.shape), margin)
    cover = [
        trail
        for trail in sorted(cover_trails, key=lambda t: t.ref.trail_id)
        if shape_segments(trail.shape) and _bboxes_intersect(shape_bbox(trail.shape), box)
    ]
    if not cover:
        return None
    parts = [sample.part for sample in ctx.samples]
    result = strip_cover(
        strip_sections_of(pieces), parts, [(i, t.shape) for i, t in enumerate(cover)], margin
    )
    gained = [r and not o for r, o in zip(result.covered, own, strict=True)]
    if not any(gained):
        return None
    total = tuple(o or r for o, r in zip(own, result.covered, strict=True))
    gained_m = math.fsum(s.weight for s, g in zip(ctx.samples, gained, strict=True) if g)
    if not any(own):
        # La carretera nunca convierte una ausencia o un desplazamiento en SOLAPE: solo cuenta
        # si deja el sujeto sin indicio.
        if _classify(ctx, total, current.criterion, None) is not None:
            return None
        return _RoadOutcome(None, total, gained_m, current.kind)
    refs = tuple(
        sorted((cover[i].ref for i in result.counterpart_indices), key=lambda ref: ref.trail_id)
    )
    road = _RoadCover(cover_refs=refs, margin_m=margin, own_covered=tuple(own), length_m=gained_m)
    return _RoadOutcome(
        _classify(ctx, total, current.criterion, strip, road), total, gained_m, current.kind
    )


def _samples_bbox(samples: Sequence[TrailSample], selected: Sequence[bool]) -> BBox | None:
    xs: list[float] = []
    ys: list[float] = []
    for sample, flag in zip(samples, selected, strict=True):
        if flag:
            xs.extend((sample.start[0], sample.end[0]))
            ys.extend((sample.start[1], sample.end[1]))
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _with_strip(
    ctx: _Context,
    covered_v1: Sequence[bool],
    strip_covered: Sequence[bool],
    counterpart_indices: frozenset[int],
    margin: float,
) -> tuple[list[bool], _StripExtra | None]:
    """Cobertura @1 más la de franja, y lo que añade (None si no añade nada)."""
    gained = [c and not v1 for c, v1 in zip(strip_covered, covered_v1, strict=True)]
    if not any(gained):
        return list(covered_v1), None
    covered = [v1 or c for v1, c in zip(covered_v1, strip_covered, strict=True)]
    return covered, _StripExtra(
        counterpart_indices=counterpart_indices,
        margin_m=margin,
        strip_length_m=math.fsum(s.weight for s, g in zip(ctx.samples, gained, strict=True) if g),
    )


def _compare_v4(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
    cover_trails: Sequence[ComparableTrail],
    *,
    angle_rule: bool = False,
) -> TrailComparison:
    """El @4 (en `current`, con la etiqueta `PREVIOUS_CRITERION`), el @3 (en `previous`) y el @2 y
    el @1 (en `ancestors`) con las mismas secciones (ADR 0102 §4, ADR 0126 §3, ADR 0147 §4):
    exactamente el cálculo de `compare_trail_versions` antes del @5 (historia #1033, ADR 0176).

    `cover_trails` (historia #845, ADR 0151): tramos asfaltados (`paved_road`) de
    `THIRD_PARTY_COVER_SOURCE` en EPSG:25830 (si no, `ValueError` o `NonMetricCrsError` antes de
    calcular nada). Solo cuentan si `third_party_cover_applies`, y solo en el criterio actual:
    cubren la franja con `strip_cover` y el margen `third_party_cover_margin_m`, sobre la
    cobertura del par (ver `_with_road`). Si no aplica, se ignoran enteros.

    @1 = ADR 0025 tal cual. @2 = @1 más el cubrimiento por franja (`strip_cover`) de las
    contrapartes `paved_road`, solo si `strip_cover_applies`. @3 = @2, salvo que en los sujetos de
    `STRIP_COVER_UNPAVED_SUBJECTS` la franja se forma con todas las contrapartes a la vez,
    asfaltadas o no (una racha mixta cuenta entera). @4 = la regla de @3 con el pseudo-eje con
    holgura (`trail_samples`); @3, @2 y @1 se calculan con el pseudo-eje anterior
    (`legacy_trail_samples`), así que el predecesor es el id publicado. Si ninguna pieza se
    mueve (o el sujeto es una línea) los dos pseudo-ejes coinciden y las distancias se calculan
    una sola vez. Las secciones y el cubrimiento por franja dependen del borde, no del eje:
    se calculan una vez. Si @1 no ve discrepancia con ninguno de los dos pseudo-ejes, ninguno
    la ve (la cobertura solo crece) y no se calculan secciones.

    Con `angle_rule` (solo el cálculo del @5, historia #1039), la cobertura del par en `current`
    (`v1_new`) excluye las muestras de `_misaligned`; solo `current` y lo que se deriva de él
    son válidos entonces, el resto es un subproducto."""
    setup = _v4_setup(subject, counterpart_source, counterpart_trails, cover_trails)
    if setup is None:
        return TrailComparison(current=None, previous=None)
    return _v4_from(setup, subject, counterpart_source, cover_trails, angle_rule=angle_rule)


@dataclass(frozen=True)
class _V4Setup:
    """Contextos del sujeto (el actual y el anterior) y sus piezas, calculados una sola vez para
    el @4 y para el @5 de `compare_trail_versions`."""

    pieces: tuple[AxisPiece, ...]
    ctx: _Context
    old: _Context
    with_cover: bool


def _v4_setup(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
    cover_trails: Sequence[ComparableTrail],
) -> _V4Setup | None:
    _check_inputs(subject, counterpart_source, counterpart_trails)
    _check_cover(cover_trails)
    with_cover = bool(cover_trails) and third_party_cover_applies(subject, counterpart_source)
    shape = subject.shape
    pieces: tuple[AxisPiece, ...] = ()
    if isinstance(shape, Geometry):
        pieces = strip_axis_pieces(shape)
        samples = axis_samples(pieces)
        moved = any(piece.moved for piece in pieces)
        legacy = legacy_trail_samples(shape) if moved else samples
    else:
        samples = legacy = trail_samples(shape)
        moved = False
    ctx = _context(subject, counterpart_source, counterpart_trails, samples)
    if ctx is None:
        return None
    old = _context(subject, counterpart_source, counterpart_trails, legacy) if moved else ctx
    assert old is not None  # mismo número de muestras que `ctx`
    return _V4Setup(pieces=pieces, ctx=ctx, old=old, with_cover=with_cover)


def _v4_from(
    setup: _V4Setup,
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    cover_trails: Sequence[ComparableTrail],
    *,
    angle_rule: bool,
) -> TrailComparison:
    pieces, ctx, old, with_cover = setup.pieces, setup.ctx, setup.old, setup.with_cover
    shape = subject.shape

    v1_new = [d <= ctx.tolerance for d in ctx.distances]
    if angle_rule:
        misaligned = _misaligned(ctx, pieces, v1_new)
        v1_new = [c and not m for c, m in zip(v1_new, misaligned, strict=True)]
    v1_old = (
        v1_new if old is ctx and not angle_rule else [d <= old.tolerance for d in old.distances]
    )
    v3_criterion, v2_criterion, v1_criterion = ANCESTOR_CRITERIA
    base = _classify(old, v1_old, v1_criterion, None)
    if base is None and (
        (old is ctx and not angle_rule) or _classify(ctx, v1_new, v1_criterion, None) is None
    ):
        return TrailComparison(current=None, previous=None)

    def ancestors_of(v2: Discrepancy | None) -> tuple[Discrepancy | None, ...]:
        return () if base is None else (v2, base)

    def road_of(
        own: Sequence[bool], strip: _StripExtra | None, current: Discrepancy | None
    ) -> _RoadOutcome | None:
        if not with_cover or current is None:
            return None
        return _with_road(ctx, pieces, own, strip, current, cover_trails)

    if not isinstance(shape, Geometry) or not strip_cover_applies(subject, counterpart_source):
        current = _classify(ctx, v1_new, PREVIOUS_CRITERION, None)
        road = road_of(v1_new, None, current)
        return TrailComparison(
            current=current if road is None else road.current,
            previous=None if base is None else _classify(old, v1_old, v3_criterion, None),
            newly_covered_bbox=None
            if road is None
            else _samples_bbox(
                ctx.samples, [t and not o for t, o in zip(road.covered, v1_new, strict=True)]
            ),
            ancestors=ancestors_of(
                None if base is None else _classify(old, v1_old, v2_criterion, None)
            ),
            road_covered_m=0.0 if road is None else _rounded(road.gained_m),
            road_from_kind=None if road is None else road.from_kind,
        )

    sections = strip_sections_of(pieces)
    parts = [sample.part for sample in ctx.samples]
    margin = strip_border_margin_m(counterpart_source.kind)
    paved = [(i, c.shape) for i, c in enumerate(ctx.candidates) if c.paved_road]
    unpaved = [(i, c.shape) for i, c in enumerate(ctx.candidates) if not c.paved_road]
    no_cover = (tuple(False for _ in ctx.samples), frozenset[int]())

    def cover_of(trails: list[tuple[int, TrailShape]]) -> tuple[tuple[bool, ...], frozenset[int]]:
        if not trails:
            return no_cover
        result = strip_cover(sections, parts, trails, margin)
        return result.covered, result.counterpart_indices

    paved_cover = cover_of(paved)
    with_unpaved = unpaved_strip_cover_applies(subject, counterpart_source)
    all_cover = cover_of(paved + unpaved) if with_unpaved and unpaved else paved_cover

    previous: Discrepancy | None = None
    v2: Discrepancy | None = None
    covered_v3 = v1_old
    if base is not None:
        covered_v2, strip_v2 = _with_strip(old, v1_old, *paved_cover, margin)
        v2 = _classify(old, covered_v2, v2_criterion, strip_v2)
        covered_v3, strip_v3 = _with_strip(old, v1_old, *all_cover, margin)
        previous = _classify(old, covered_v3, v3_criterion, strip_v3)
    else:
        covered_v3, _ = _with_strip(old, v1_old, *all_cover, margin)
    covered_v4, strip_v4 = _with_strip(ctx, v1_new, *all_cover, margin)
    current = _classify(ctx, covered_v4, PREVIOUS_CRITERION, strip_v4)
    road = road_of(covered_v4, strip_v4, current)
    if road is not None:
        current, covered_v4 = road.current, list(road.covered)
    newly = _samples_bbox(
        ctx.samples, [c4 and not c3 for c3, c4 in zip(covered_v3, covered_v4, strict=True)]
    )

    unpaved_m = 0.0
    if current is not None and unpaved and not with_unpaved:
        dirt, _ = cover_of(unpaved)
        unpaved_m = math.fsum(
            s.weight for s, c, d in zip(ctx.samples, covered_v4, dirt, strict=True) if d and not c
        )
    return TrailComparison(
        current=current,
        previous=previous,
        newly_covered_bbox=newly,
        unpaved_strip_m=_rounded(unpaved_m),
        ancestors=ancestors_of(v2),
        road_covered_m=0.0 if road is None else _rounded(road.gained_m),
        road_from_kind=None if road is None else road.from_kind,
    )


def significant_displacement(discrepancy: Discrepancy) -> Discrepancy | None:
    """Paso 11 del criterio, solo @5 (historia #1033, ADR 0176): el resultado @4 con la etiqueta
    `CRITERION`. Un DESPLAZAMIENTO cuyo `longitud_sujeto_m` (de la evidencia, ya redondeada) es
    menor que `DISPLACEMENT_MIN_LENGTH_M` no es indicio (None); el resto multiplica su confianza
    por `min(1, L / MIN_SIGNIFICANT_LENGTH_M)`, redondeada a `DECIMALS`. Ningún otro campo cambia:
    basta la evidencia publicada para reproducirlo."""
    if discrepancy.kind != "DESPLAZAMIENTO":
        return replace(discrepancy, criterion=CRITERION)
    length = discrepancy.measurement("longitud_sujeto_m")
    if length < DISPLACEMENT_MIN_LENGTH_M:
        return None
    factor = min(1.0, length / MIN_SIGNIFICANT_LENGTH_M)
    return replace(
        discrepancy, criterion=CRITERION, confidence=_rounded(discrepancy.confidence * factor)
    )


def compare_trail_versions(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
    *,
    cover_trails: Sequence[ComparableTrail] = (),
    displacement_floor: bool = True,
) -> TrailComparison:
    """El criterio actual (@5), el anterior (@4) y los antecesores (@3, @2, @1) (ADR 0102 §4,
    ADR 0126 §3, ADR 0147 §4, ADR 0176 §6).

    El @4, el @3, el @2 y el @1 se calculan como en `_compare_v4` (ver allí `cover_trails`, la
    franja y los dos pseudo-ejes). El @5 es el @4 con dos reglas, solo en `current`: en los
    sujetos de `COVER_ANGLE_SUBJECTS` una muestra no cuenta como cubierta si el segmento más
    cercano de la contraparte forma más de `COVER_MAX_ANGLE_DEG` con su eje (historia #1039; se
    calcula con `_compare_v4(angle_rule=True)`, y de ahí sale
    también `unpaved_strip_m`), y `significant_displacement` (historia #1033). En
    cualquier otro sujeto, todo lo que no es DESPLAZAMIENTO es el @4 con otra etiqueta, por
    construcción. Con `displacement_floor=False` (la convergencia, ADR 0176 §5) no se aplica
    `significant_displacement`, pero sí la regla del ángulo (ADR 0177 §4). La cobertura por
    franja no cambia, así que `newly_covered_bbox` es None, y `road_covered_m` es 0
    (`road_from_kind` None): ningún cambio de @4 a @5 se debe a la carretera, y `cambio_criterio`
    no los cuenta en `cubierto_por_red_ign`. `unpaved_strip_m` es el del cálculo del @5, o 0 si
    no ve indicio."""
    setup = _v4_setup(subject, counterpart_source, counterpart_trails, cover_trails)
    if setup is None:
        return TrailComparison(current=None, previous=None)
    v4 = _v4_from(setup, subject, counterpart_source, cover_trails, angle_rule=False)
    previous = v4.current
    v5 = v4
    if subject.ref.source.kind in COVER_ANGLE_SUBJECTS:
        v5 = _v4_from(setup, subject, counterpart_source, cover_trails, angle_rule=True)
    current: Discrepancy | None = None
    if v5.current is not None:
        current = (
            significant_displacement(v5.current)
            if displacement_floor
            else replace(v5.current, criterion=CRITERION)
        )
    return TrailComparison(
        current=current,
        previous=previous,
        newly_covered_bbox=None,
        unpaved_strip_m=v5.unpaved_strip_m if current is not None else 0.0,
        ancestors=(v4.previous, *v4.ancestors) if v4.ancestors else (),
    )


def compare_trail(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
    *,
    displacement_floor: bool = True,
) -> Discrepancy | None:
    """¿Está el trazado `subject` (fuente A) en la fuente B? Compara en UN
    sentido; recorrer los dos sentidos y todos los pares de fuentes es del
    caso de uso (#15). Devuelve `None` si no hay discrepancia o si el
    sujeto no tiene ningún trazado medible (geometría vacía).

    Determinista: el resultado no depende del orden de `counterpart_trails`
    (CA12). Lanza `NonMetricCrsError` si algún trazado no está en
    EPSG:25830 y `ValueError` si alguna contraparte no es de
    `counterpart_source`. Algoritmo en ADR 0025 y en la historia #14 (§1c), con el
    cubrimiento por franja del ADR 0102: es `compare_trail_versions(...).current`, con el paso 11
    del @5 salvo `displacement_floor=False` (la convergencia, ADR 0176 §5).
    """
    return compare_trail_versions(
        subject, counterpart_source, counterpart_trails, displacement_floor=displacement_floor
    ).current


DESCRIPTION_TEMPLATES: Mapping[DiscrepancyKind, str] = MappingProxyType(
    {
        "AUSENTE_EN_FUENTE": (
            "Trazado en {a} ({fecha_a}) sin equivalente en {b} ({fecha_b}) a menos de "
            "{radio:.0f} m. Indicio a verificar, no es un dictamen."
        ),
        "DESPLAZAMIENTO": (
            "Trazado en {a} ({fecha_a}) desplazado unos {desplazamiento:.0f} m respecto a "
            "{b} ({fecha_b}); tolerancia {tolerancia:.0f} m. Indicio a verificar, no es un "
            "dictamen."
        ),
        "SOLAPE": (
            "El {porcentaje:.0f} % del trazado en {a} ({fecha_a}) coincide con {b} "
            "({fecha_b}); {no_coincidente:.0f} m no coinciden. Indicio a verificar, no es un "
            "dictamen."
        ),
    }
)
"""Plantillas internas y de depuración, en lenguaje de indicio (CA7). El
texto público lo redacta #16 y lo valida el fundador."""


def _date_label(value: date | None) -> str:
    return value.isoformat() if value is not None else "sin fecha"


def describe(discrepancy: Discrepancy) -> str:
    """Descripción interna de la discrepancia, solo con lenguaje de indicio."""
    subject_source = discrepancy.subject.source
    other = discrepancy.counterpart_source
    values: dict[str, object] = {
        "a": SOURCE_LABEL[subject_source.kind],
        "fecha_a": _date_label(subject_source.data_date),
        "b": SOURCE_LABEL[other.kind],
        "fecha_b": _date_label(other.data_date),
    }
    if discrepancy.kind == "AUSENTE_EN_FUENTE":
        values["radio"] = discrepancy.measurement("radio_busqueda_m")
    elif discrepancy.kind == "DESPLAZAMIENTO":
        values["desplazamiento"] = discrepancy.measurement("desplazamiento_mediano_m")
        values["tolerancia"] = discrepancy.measurement("tolerancia_par_m")
    else:
        values["porcentaje"] = discrepancy.measurement("fraccion_solapada") * 100
        values["no_coincidente"] = discrepancy.measurement("longitud_no_coincidente_m")
    return DESCRIPTION_TEMPLATES[discrepancy.kind].format(**values)
