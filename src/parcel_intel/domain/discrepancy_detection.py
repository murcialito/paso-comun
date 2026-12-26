"""Detección de discrepancias de un municipio (historia #31, ADR 0030).

Aplica el criterio de #14 (`compare_trail_versions`, ADR 0102) a todas las capas de un
municipio:
cada par ordenado de fuentes disponibles, con un índice de rejilla como
prefiltro exacto. Función pura, sin ports: así la equivalencia con la fuerza
bruta y el coste se prueban sin infraestructura.

Determinismo: capas y trazados se ordenan por fuente e identificador, y nunca
se itera un `set` sin ordenar; el resultado no depende del orden de entrada.
"""

import dataclasses
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import get_args

from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    DiscrepancyKind,
    SourceRef,
    TrailRef,
    compare_trail_versions,
    third_party_cover_applies,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CRITERION,
    PREVIOUS_CRITERION,
    THIRD_PARTY_COVER_PAIRS,
    THIRD_PARTY_COVER_SOURCE,
    correspondence_radius_m,
    third_party_cover_margin_m,
)
from parcel_intel.domain.discrepancy_policy import is_publishable_indicio, kinds_kept
from parcel_intel.domain.discrepancy_report import (
    ChangedIndicio,
    CriterionAppearedRow,
    CriterionChange,
    CriterionChangeRow,
    DiscrepancyRecord,
    LayerStatus,
    LayerSummary,
    MunicipalDiscrepancyReport,
    TrailEvidence,
    TrailLayer,
)
from parcel_intel.domain.geometry import (
    BBox,
    EmptyGeometryError,
    Geometry,
    bbox_of,
    expand_bbox,
)
from parcel_intel.domain.livestock_trail_route import mean_width_m, sliver_kind
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.trail import SourceKind, Trail

COORDINATE_DECIMALS = 2  # 0,01 m en el identificador de registro

CANONICAL_SOURCES: tuple[SourceKind, ...] = tuple(sorted(get_args(SourceKind)))
"""Todas las fuentes en orden canónico: `sorted()` de sus cadenas."""


class InconsistentLayersError(ValueError):
    """Las capas recibidas no son coherentes entre sí (fuente o municipio
    repetido, trazado de otra fuente o municipio, identificador duplicado).
    Mezclarlas en silencio falsearía las discrepancias."""


@dataclass(frozen=True)
class _Prepared:
    layer: TrailLayer
    source_ref: SourceRef
    items: tuple[tuple[BBox, ComparableTrail], ...]  # ya ordenados por identificador
    index: GridIndex[ComparableTrail]
    by_id: dict[str, Trail]
    empty_ids: tuple[str, ...]
    sliver_ids: frozenset[str] = frozenset()  # astillas del límite: nunca sujeto (#792)
    without_source_width: int = 0  # piezas de vía pecuaria sin anchura del elemento completo


def criterion_label() -> str:
    return f"{CRITERION.identifier}@{CRITERION.version}"


def previous_criterion_label() -> str:
    return f"{PREVIOUS_CRITERION.identifier}@{PREVIOUS_CRITERION.version}"


def _prepare(layer: TrailLayer) -> _Prepared:
    seen: set[str] = set()
    for trail in layer.trails:
        if trail.source != layer.source or trail.municipality_code != layer.municipality_code:
            raise InconsistentLayersError(
                f"el trazado {trail.identifier!r} ({trail.source}, {trail.municipality_code}) "
                f"no pertenece a la capa {layer.source}/{layer.municipality_code}"
            )
        if trail.identifier in seen:
            raise InconsistentLayersError(
                f"identificador repetido en la capa {layer.source}: {trail.identifier!r}"
            )
        seen.add(trail.identifier)

    dates = {trail.data_date for trail in layer.trails}
    common_date = next(iter(dates)) if len(dates) == 1 else None
    source_ref = SourceRef(kind=layer.source, provenance=layer.provenance, data_date=common_date)

    items: list[tuple[BBox, ComparableTrail]] = []
    empty: list[str] = []
    slivers: set[str] = set()
    is_livestock = layer.source == "via_pecuaria_oficial"
    for trail in sorted(layer.trails, key=lambda t: t.identifier):
        try:
            bbox = bbox_of(trail.geometry)
        except EmptyGeometryError:
            empty.append(trail.identifier)
            continue
        if (
            is_livestock
            and isinstance(trail.geometry, Geometry)
            and sliver_kind(mean_width_m(trail.geometry), trail.source_mean_width_m) is not None
        ):
            slivers.add(trail.identifier)
        comparable = ComparableTrail(
            ref=TrailRef(trail_id=trail.identifier, source=source_ref),
            shape=trail.geometry,
            paved_road=trail.counterpart_only,  # carretera asfaltada del IGN (ADR 0050, 0102)
        )
        items.append((bbox, comparable))
    return _Prepared(
        layer=layer,
        source_ref=source_ref,
        items=tuple(items),
        index=GridIndex.build(items),
        by_id={trail.identifier: trail for trail in layer.trails},
        empty_ids=tuple(empty),
        sliver_ids=frozenset(slivers),
        without_source_width=(
            sum(1 for t in layer.trails if t.source_mean_width_m is None) if is_livestock else 0
        ),
    )


def _evidence(trail: Trail) -> TrailEvidence:
    return TrailEvidence(
        trail_id=trail.identifier,
        source=trail.source,
        provenance=trail.provenance,
        data_date=trail.data_date,
        geometry=trail.geometry,
    )


def zone_coordinates(discrepancy: Discrepancy) -> list[list[list[float]]]:
    """Coordenadas de la zona por parte, redondeadas a 0,01 m (para identificadores)."""
    zone = discrepancy.zone
    parts = zone.rings if isinstance(zone, Geometry) else zone.lines
    return [
        [[round(x, COORDINATE_DECIMALS), round(y, COORDINATE_DECIMALS)] for x, y in part]
        for part in parts
    ]


def record_id(discrepancy: Discrepancy) -> str:
    """16 primeros hexadecimales del sha256 de un JSON canónico de criterio,
    tipo, fuentes, trazados y zona (redondeada a 0,01 m). Estable entre
    ejecuciones; cambia si cambian los datos."""
    payload = {
        "criterio": [discrepancy.criterion.identifier, discrepancy.criterion.version],
        "tipo": discrepancy.kind,
        "fuente_a": discrepancy.subject.source.kind,
        "fuente_b": discrepancy.counterpart_source.kind,
        "trail_id": discrepancy.subject.trail_id,
        "counterpart_ids": [ref.trail_id for ref in discrepancy.counterpart_trails],
        "zona": zone_coordinates(discrepancy),
    }
    if discrepancy.cover_trails:  # historia #845: solo con cobertura de un tercero
        payload["cobertura_ids"] = [ref.trail_id for ref in discrepancy.cover_trails]
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def indicio_public_base_id(discrepancy: Discrepancy) -> str:
    """Id público base de un indicio (ADR 0044 §3), sin sufijo de colisión. Solo datos ya
    públicos: criterio, tipo, fuentes y zona redondeada. No usa `record_id`, cuyo hash lleva
    identificadores de trazado (posibles referencias de Catastro) y se podría invertir por
    fuerza bruta. Vive aquí (antes `_base_public_id` de `published_discrepancy`, mismos bytes)
    para calcular el predecesor de cada indicio (ADR 0102 §5)."""
    payload = {
        "criterio": [discrepancy.criterion.identifier, discrepancy.criterion.version],
        "tipo": discrepancy.kind,
        "fuente_a": discrepancy.subject.source.kind,
        "fuente_b": discrepancy.counterpart_source.kind,
        "zona": zone_coordinates(discrepancy),
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _record(
    discrepancy: Discrepancy, a: _Prepared, b: _Prepared, cover: _Prepared | None = None
) -> DiscrepancyRecord:
    subject = a.by_id[discrepancy.subject.trail_id]
    counterparts = [b.by_id[ref.trail_id] for ref in discrepancy.counterpart_trails]
    cover_trails: tuple[TrailEvidence, ...] = ()
    if discrepancy.cover_trails:
        assert cover is not None  # solo hay cobertura si se pasó su capa
        cover_trails = tuple(
            _evidence(cover.by_id[ref.trail_id]) for ref in discrepancy.cover_trails
        )
    return DiscrepancyRecord(
        record_id=record_id(discrepancy),
        discrepancy=discrepancy,
        trails=(_evidence(subject), *(_evidence(t) for t in counterparts)),
        zone_redacted=False,
        cover_trails=cover_trails,
    )


def _cover_trails(cover: _Prepared, bbox: BBox) -> list[ComparableTrail]:
    """Carreteras asfaltadas de la capa del IGN a menos del margen del bbox del sujeto, con la
    procedencia y la fecha de cada tramo (las que viajan en `trazados_cobertura`)."""
    found: list[ComparableTrail] = []
    for candidate in cover.index.query(expand_bbox(bbox, third_party_cover_margin_m())):
        if not candidate.paved_road:
            continue
        trail = cover.by_id[candidate.ref.trail_id]
        source = SourceRef(
            kind=trail.source, provenance=trail.provenance, data_date=trail.data_date
        )
        found.append(
            dataclasses.replace(candidate, ref=TrailRef(trail_id=trail.identifier, source=source))
        )
    return found


def _record_sort_key(record: DiscrepancyRecord) -> tuple[str, str, str, str, tuple[str, ...], str]:
    d = record.discrepancy
    return (
        d.kind,
        d.subject.source.kind,
        d.subject.trail_id,
        d.counterpart_source.kind,
        tuple(ref.trail_id for ref in d.counterpart_trails),
        record.record_id,
    )


@dataclass(frozen=True)
class _Outcome:
    """Un sujeto contra una fuente B: el registro actual (si se conserva), el anterior y los
    antecesores (ADR 0126 §5)."""

    key: tuple[SourceKind, str, SourceKind]  # (fuente A, trazado A, fuente B)
    record: DiscrepancyRecord | None  # criterio actual, conservado con `kinds_kept`
    previous: Discrepancy | None  # criterio anterior, conservado con el mismo `kinds_kept`
    newly_covered_bbox: BBox | None
    unpaved_strip_m: float
    # Uno por criterio de `ANCESTOR_CRITERIA`, conservado con el mismo `kinds_kept`.
    ancestors: tuple[Discrepancy | None, ...] = ()
    # Metros que cubre la carretera del IGN como tercero (#845, ADR 0151) y tipo sin ella.
    road_covered_m: float = 0.0
    road_from_kind: DiscrepancyKind | None = None


def _compare_pair(a: _Prepared, b: _Prepared, cover: _Prepared | None = None) -> list[_Outcome]:
    kind_a, kind_b = a.layer.source, b.layer.source
    radius = correspondence_radius_m(kind_a, kind_b)
    outcomes: list[_Outcome] = []
    for bbox, subject in a.items:
        trail = a.by_id[subject.ref.trail_id]
        if trail.counterpart_only:
            continue  # solo contraparte (tramos asfaltados del IGN, ADR 0050): nunca sujeto
        if trail.identifier in a.sliver_ids:
            continue  # astilla del límite: nunca sujeto (#792, ADR 0083)
        kept = kinds_kept(kind_a, kind_b, subject_is_anejo=trail.role == "anejo")
        if not kept:
            continue
        candidates = b.index.query(expand_bbox(bbox, radius))
        subject_ref = TrailRef(
            trail_id=trail.identifier,
            source=SourceRef(kind=kind_a, provenance=trail.provenance, data_date=trail.data_date),
        )
        comparable = ComparableTrail(ref=subject_ref, shape=subject.shape)
        cover_trails: list[ComparableTrail] = []
        if cover is not None and third_party_cover_applies(comparable, b.source_ref):
            cover_trails = _cover_trails(cover, bbox)
        comparison = compare_trail_versions(
            comparable, b.source_ref, candidates, cover_trails=cover_trails
        )
        current = comparison.current
        previous = comparison.previous
        record = (
            _record(current, a, b, cover) if current is not None and current.kind in kept else None
        )
        road_m = comparison.road_covered_m if comparison.road_from_kind in kept else 0.0
        if previous is not None and previous.kind not in kept:
            previous = None
        ancestors = tuple(
            ancestor if ancestor is not None and ancestor.kind in kept else None
            for ancestor in comparison.ancestors
        )
        if (
            record is None
            and previous is None
            and road_m == 0.0
            and all(a is None for a in ancestors)
        ):
            continue
        outcomes.append(
            _Outcome(
                key=(kind_a, trail.identifier, kind_b),
                record=record,
                previous=previous,
                newly_covered_bbox=comparison.newly_covered_bbox,
                unpaved_strip_m=comparison.unpaved_strip_m if record is not None else 0.0,
                ancestors=ancestors,
                road_covered_m=road_m,
                road_from_kind=comparison.road_from_kind if road_m > 0.0 else None,
            )
        )
    return outcomes


def indicio_metres(discrepancy: Discrepancy) -> float:
    """Metros de un indicio para el bloque `cambio_criterio` (ADR 0102 §5)."""
    if discrepancy.kind == "SOLAPE":
        return discrepancy.measurement("longitud_no_coincidente_m")
    if discrepancy.kind == "AUSENTE_EN_FUENTE":
        return discrepancy.measurement("longitud_sin_equivalente_m")
    return discrepancy.measurement("longitud_sujeto_m")


def _publishable_previous(discrepancy: Discrepancy) -> bool:
    zone = discrepancy.zone
    parts = zone.rings if isinstance(zone, Geometry) else zone.lines
    return is_publishable_indicio(discrepancy) and any(parts)


def _predecessor_ids(
    outcomes: Sequence[_Outcome], pick: Callable[[_Outcome], Discrepancy | None]
) -> dict[tuple[SourceKind, str, SourceKind], str]:
    """Id público base del indicio que `pick` elige (de un criterio anterior) en cada clave, si
    era publicable y su id era único entre los publicables de ese criterio en el municipio (una
    colisión llevaba sufijo `-N`; ADR 0102 §5, ADR 0126 §5)."""
    ids: dict[tuple[SourceKind, str, SourceKind], str] = {}
    for outcome in outcomes:
        picked = pick(outcome)
        if picked is not None and _publishable_previous(picked):
            ids[outcome.key] = indicio_public_base_id(picked)
    counts = Counter(ids.values())
    return {key: value for key, value in ids.items() if counts[value] == 1}


def _predecessors(outcomes: Sequence[_Outcome]) -> dict[tuple[SourceKind, str, SourceKind], str]:
    """Predecesor (criterio anterior, `PREVIOUS_CRITERION`) de cada clave."""
    return _predecessor_ids(outcomes, lambda outcome: outcome.previous)


def _ancestor_ids(
    outcomes: Sequence[_Outcome],
) -> list[dict[tuple[SourceKind, str, SourceKind], str]]:
    """Ids de cada criterio de `ANCESTOR_CRITERIA` (hoy @3, @2 y @1), en su orden."""

    def picker(position: int) -> Callable[[_Outcome], Discrepancy | None]:
        def pick(outcome: _Outcome) -> Discrepancy | None:
            ancestors = outcome.ancestors
            return ancestors[position] if position < len(ancestors) else None

        return pick

    return [_predecessor_ids(outcomes, picker(i)) for i in range(len(ANCESTOR_CRITERIA))]


def _earlier_ids(
    key: tuple[SourceKind, str, SourceKind],
    predecessor: str | None,
    ancestors: Sequence[dict[tuple[SourceKind, str, SourceKind], str]],
) -> tuple[str, ...]:
    earlier: list[str] = []
    for ids in ancestors:
        value = ids.get(key)
        if value is not None and value != predecessor and value not in earlier:
            earlier.append(value)
    return tuple(earlier)


def _same_evidence(a: Discrepancy, b: Discrepancy) -> bool:
    return tuple(ref.trail_id for ref in a.counterpart_trails) == tuple(
        ref.trail_id for ref in b.counterpart_trails
    ) and tuple((m.name, m.value, m.unit) for m in a.evidence) == tuple(
        (m.name, m.value, m.unit) for m in b.evidence
    )


def _round_m(value: float) -> float:
    return round(value, 3)


def _criterion_change(
    outcomes: Sequence[_Outcome],
    predecessors: dict[tuple[SourceKind, str, SourceKind], str],
    ancestors: Sequence[dict[tuple[SourceKind, str, SourceKind], str]] = (),
) -> CriterionChange:
    rows: dict[tuple[SourceKind, SourceKind, DiscrepancyKind], list[float]] = {}
    appeared: dict[tuple[SourceKind, SourceKind, DiscrepancyKind], list[float]] = {}
    unpaved: dict[tuple[SourceKind, SourceKind, DiscrepancyKind], list[float]] = {}
    road: dict[tuple[SourceKind, SourceKind, DiscrepancyKind], list[float]] = {}
    road_ids: set[str] = set()
    items: list[ChangedIndicio] = []
    # Columnas de `rows`: previous_count, unchanged, kind_changed, zone_changed,
    # confidence_changed, other_changed, disappeared, disappeared_m, lost_m.
    for outcome in outcomes:
        source_a, _, source_b = outcome.key
        if outcome.road_covered_m > 0.0 and outcome.road_from_kind is not None:
            # Cobertura de la red asfaltada del IGN (#845, ADR 0151): sujetos, metros y sus
            # ids públicos anteriores (predecesor y cadena), también si el indicio desaparece.
            bucket = road.setdefault((source_a, source_b, outcome.road_from_kind), [0.0, 0.0])
            bucket[0] += 1
            bucket[1] += outcome.road_covered_m
            predecessor = predecessors.get(outcome.key)
            if predecessor is not None:
                road_ids.add(predecessor)
            road_ids.update(_earlier_ids(outcome.key, predecessor, ancestors))
        current = outcome.record.discrepancy if outcome.record is not None else None
        if current is not None and outcome.unpaved_strip_m > 0.0:
            bucket = unpaved.setdefault((source_a, source_b, current.kind), [0.0, 0.0])
            bucket[0] += 1
            bucket[1] += outcome.unpaved_strip_m
        previous = outcome.previous
        if previous is None:
            if current is not None:
                bucket = appeared.setdefault((source_a, source_b, current.kind), [0.0, 0.0])
                bucket[0] += 1
                bucket[1] += indicio_metres(current)
            continue
        row = rows.setdefault((source_a, source_b, previous.kind), [0.0] * 9)
        row[0] += 1
        lost = 0.0
        if current is None:
            row[6] += 1
            lost = indicio_metres(previous)
            row[7] += lost
        else:
            lost = max(0.0, indicio_metres(previous) - indicio_metres(current))
            row[8] += lost
            if current.kind != previous.kind:
                row[2] += 1
            elif zone_coordinates(current) != zone_coordinates(previous):
                row[3] += 1
            elif current.confidence != previous.confidence:
                row[4] += 1
            elif not _same_evidence(current, previous):
                row[5] += 1
            else:
                row[1] += 1
        predecessor = predecessors.get(outcome.key)
        if predecessor is not None and (current is None or lost > 0.0):
            items.append(
                ChangedIndicio(
                    previous_public_id=predecessor,
                    previous_kind=previous.kind,
                    current_kind=current.kind if current is not None else None,
                    lost_m=_round_m(lost),
                    covered_bbox=outcome.newly_covered_bbox,
                )
            )
    return CriterionChange(
        previous_criterion=previous_criterion_label(),
        rows=tuple(
            CriterionChangeRow(
                source_a=a,
                source_b=b,
                previous_kind=k,
                previous_count=int(v[0]),
                unchanged=int(v[1]),
                kind_changed=int(v[2]),
                zone_changed=int(v[3]),
                confidence_changed=int(v[4]),
                other_changed=int(v[5]),
                disappeared=int(v[6]),
                disappeared_m=_round_m(v[7]),
                lost_m=_round_m(v[8]),
            )
            for (a, b, k), v in sorted(rows.items())
        ),
        appeared=tuple(
            CriterionAppearedRow(a, b, k, int(v[0]), _round_m(v[1]))
            for (a, b, k), v in sorted(appeared.items())
        ),
        unpaved_inside=tuple(
            CriterionAppearedRow(a, b, k, int(v[0]), _round_m(v[1]))
            for (a, b, k), v in sorted(unpaved.items())
        ),
        items=tuple(sorted(items, key=lambda item: (-item.lost_m, item.previous_public_id))),
        road_covered=tuple(
            CriterionAppearedRow(a, b, k, int(v[0]), _round_m(v[1]))
            for (a, b, k), v in sorted(road.items())
        ),
        road_covered_previous_ids=tuple(sorted(road_ids)),
    )


def detect_municipal_discrepancies(
    municipality_code: str,
    layers: Sequence[TrailLayer],
    missing: Sequence[LayerSummary],
) -> MunicipalDiscrepancyReport:
    """Compara cada par de fuentes disponibles de un municipio.

    `layers` son las capas disponibles; `missing` los resúmenes `AUSENTE` de
    las que no se pudieron obtener (con su motivo). Una fuente no puede estar
    en las dos listas ni repetirse."""
    sources = [layer.source for layer in layers] + [summary.source for summary in missing]
    if len(set(sources)) != len(sources):
        raise InconsistentLayersError("una fuente aparece más de una vez entre capas y ausentes")
    for layer in layers:
        if layer.municipality_code != municipality_code:
            raise InconsistentLayersError(
                f"la capa {layer.source} es del municipio {layer.municipality_code}, "
                f"no de {municipality_code}"
            )
    for summary in missing:
        if summary.status is not LayerStatus.AUSENTE:
            raise InconsistentLayersError(f"{summary.source} en `missing` no está AUSENTE")

    names = sorted({layer.municipality_name for layer in layers if layer.municipality_name})
    if len(names) > 1:
        raise InconsistentLayersError(
            f"las capas de {municipality_code} dan nombres de municipio distintos: {names}"
        )

    prepared = [_prepare(layer) for layer in sorted(layers, key=lambda layer: layer.source)]

    by_source = {p.layer.source: p for p in prepared}
    outcomes: list[_Outcome] = []
    for a in prepared:
        for b in prepared:
            if a.layer.source != b.layer.source:
                cover = (
                    by_source.get(THIRD_PARTY_COVER_SOURCE)
                    if (a.layer.source, b.layer.source) in THIRD_PARTY_COVER_PAIRS
                    else None
                )
                outcomes.extend(_compare_pair(a, b, cover))
    predecessors = _predecessors(outcomes)
    ancestors = _ancestor_ids(outcomes)
    records = [
        dataclasses.replace(
            o.record,
            predecessor_public_id=predecessors.get(o.key),
            earlier_public_ids=_earlier_ids(o.key, predecessors.get(o.key), ancestors),
        )
        for o in outcomes
        if o.record is not None
    ]
    records.sort(key=_record_sort_key)

    summaries = [
        LayerSummary(
            source=p.layer.source,
            status=LayerStatus.DISPONIBLE,
            provenance=p.layer.provenance,
            trail_count=len(p.layer.trails),
            empty_geometry_ids=p.empty_ids,
            missing_reason=None,
            sliver_subject_ids=tuple(sorted(p.sliver_ids)),
            without_source_width=p.without_source_width,
        )
        for p in prepared
    ]
    summaries.extend(missing)
    summaries.sort(key=lambda summary: summary.source)
    return MunicipalDiscrepancyReport(
        municipality_code=municipality_code,
        criterion_id=criterion_label(),
        layers=tuple(summaries),
        records=tuple(records),
        redacted=False,
        municipality_name=names[0] if names else None,
        criterion_change=_criterion_change(outcomes, predecessors, ancestors),
    )
