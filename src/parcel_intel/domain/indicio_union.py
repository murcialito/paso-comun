"""Unión de tramos por fuente de contraste en la publicación (historia #759, ADR 0133).

Un tramo que falta en el Catastro y en la red de transporte del IGN eran dos features con el
mismo tipo, criterio, geometría, tramo y trazado A que solo difieren en la contraparte. Se unen
**después** de calcular las features y **antes** de las marcas de revisión (ADR 0129 §1):

- clave de unión: tipo, criterio, zona (EPSG:25830), sujeto de la evidencia, procedencia del
  trazado A y tramo (`PublishedStretch` o `PublishedNoStretch` enteros), con la contraparte en
  `CONTRAST_ORDER`;
- se exige además el mismo estado jurídico, cita del callejero, planeamiento, rótulo, aviso y
  descripción del criterio, y la misma tabla de convergencia salvo las filas de ortofoto; si no,
  el grupo no se une y se cuenta (CA14). `DESPLAZAMIENTO` nunca se une (su medida es de cada
  contraparte);
- la feature unida conserva el id del primer origen en `CONTRAST_ORDER`; los demás pasan a
  `ids_anteriores` (con su id de indicio y su cadena solo si su indicio no conserva otra
  feature, ADR 0102 §6) y la feature publica el bloque `union` con la huella de cada origen.

Casi igualdad (historia #804, ADR 0140): dentro de la clave sin zona ni km, dos tramos de línea
de vía conocida y contrapartes distintas son candidatos si su solape mutuo a 10 m es >= 0,8; el
grupo (componente conexa de iguales y candidatos) se une solo si cada par es igual o tiene además
Hausdorff <= 100 m, no repite contraparte y cumple lo anterior; si no, se cuenta. La feature unida
toma geometría, tramo e id del primer origen en `CONTRAST_ORDER` (bloque `union` de método
`union_casi_igual@1`).

Resto (historia #930, ADR 0163): en una unión casi igual de tramos sobre eje, lo que un origen
absorbido deja fuera de la feature unida (`indicio_union_rest.union_rests`) se publica como tramo
propio si mide 50 m o más, con el contexto que calcula el caso de uso (`rest_contexts`); si no, se
cuenta. Sin eje, un grupo cuyo origen absorbido deja 50 m o más fuera no se une.

Sin la marca de los textos nuevos (`union_texts_approved`), ningún `AUSENTE_EN_FUENTE` ni
`SOLAPE` se une y el resultado lleva el aviso fijo `UNION_TEXTS_NOT_APPROVED` (CA10). Sin
grupos, la publicación sale idéntica (el mismo objeto, CA2). Solo stdlib y `domain`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from parcel_intel.domain import indicio_union_texts as texts
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_union_rest import (
    RestContext,
    RestKey,
    UnionRest,
    rest_feature,
    uncovered_m,
    union_rests,
)
from parcel_intel.domain.indicio_union_types import (
    CONTRAST_ORDER,
    NEAR_MAX_HAUSDORFF_M,
    NEAR_MIN_OVERLAP,
    NEAR_STEP_M,
    NEAR_TOLERANCE_M,
    REST_MIN_LENGTH_M,
    PublishedUnion,
    UnionNotes,
    UnionOrigin,
)
from parcel_intel.domain.line_similarity import hausdorff_m, mutual_overlap
from parcel_intel.domain.public_card import UNKNOWN_YEAR, ConfidenceLevel, PublicSource
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_convergence import PublishedConvergence
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
    check_feature_ids,
    stretch_key,
    stretch_notes,
)
from parcel_intel.domain.published_stretches import PublishedNoStretch, PublishedStretch

MERGEABLE_KINDS: Final[frozenset[DiscrepancyKind]] = frozenset({"AUSENTE_EN_FUENTE", "SOLAPE"})
GROUPED_KINDS: Final[frozenset[DiscrepancyKind]] = MERGEABLE_KINDS | {"DESPLAZAMIENTO"}
ORTHOPHOTO_ROW_PREFIX: Final = "ortofoto:"
CONFIDENCE_RANK: Final[Mapping[ConfidenceLevel, int]] = {"baja": 0, "media": 1, "alta": 2}


@dataclass(frozen=True)
class UnionResult:
    publication: DiscrepancyLayerPublication
    warning: str | None  # UNION_TEXTS_NOT_APPROVED si había AUSENTE_EN_FUENTE que unir sin marca


def _route_key(item: PublishedDiscrepancy) -> tuple[object, ...]:
    placement = item.placement
    if isinstance(placement, PublishedStretch):
        return ("eje", placement.axis_key)  # no se unen tramos de ejes distintos (ADR 0160 §6)
    return ("sin_eje", placement.route_id, placement.reason, placement.detail)


def _coarse_key(item: PublishedDiscrepancy) -> tuple[object, ...] | None:
    """Clave de unión sin zona ni km (ADR 0140 §1), o None si la feature no entra en ningún
    grupo. Dentro de ella, los grupos salen de la igualdad exacta y de la casi igualdad."""
    card = item.card
    if item.counterpart_kind not in CONTRAST_ORDER or card.kind not in GROUPED_KINDS:
        return None
    if len(card.sources) != 2 or card.sources[0].role != "sujeto":
        return None  # contraparte omitida: no hay de dónde sacar la fuente B
    return (card.kind, card.criterion, card.sources[0], item.provenance, _route_key(item))


def _exact(a: PublishedDiscrepancy, b: PublishedDiscrepancy) -> bool:
    """La igualdad de #759 (ADR 0133 §2): misma zona y mismo tramo."""
    return a.zone == b.zone and a.placement == b.placement


def _near_eligible(item: PublishedDiscrepancy) -> MultiLineGeometry | None:
    """La zona de línea de una feature que puede unirse por casi igualdad (ADR 0140 §1): tipo
    que se une, vía conocida y zona de línea. Las demás solo se unen por igualdad exacta."""
    if item.card.kind not in MERGEABLE_KINDS or item.placement.route_id is None:
        return None
    return item.zone if isinstance(item.zone, MultiLineGeometry) else None


@dataclass(frozen=True)
class _Pair:
    exact: bool
    near: bool  # candidato: contrapartes distintas y solape mutuo >= NEAR_MIN_OVERLAP
    close: bool  # candidato y además Hausdorff <= NEAR_MAX_HAUSDORFF_M


_UNRELATED: Final = _Pair(exact=False, near=False, close=False)


def _relate(a: PublishedDiscrepancy, b: PublishedDiscrepancy) -> _Pair:
    if _exact(a, b):
        return _Pair(exact=True, near=False, close=False)
    if a.counterpart_kind == b.counterpart_kind:
        return _UNRELATED
    zone_a, zone_b = _near_eligible(a), _near_eligible(b)
    if zone_a is None or zone_b is None:
        return _UNRELATED
    if mutual_overlap(zone_a, zone_b, NEAR_TOLERANCE_M, NEAR_STEP_M) < NEAR_MIN_OVERLAP:
        return _UNRELATED
    close = hausdorff_m(zone_a, zone_b, NEAR_STEP_M) <= NEAR_MAX_HAUSDORFF_M
    return _Pair(exact=False, near=True, close=close)


@dataclass(frozen=True)
class ContrastGroup:
    """Un grupo de features unibles: componente conexa (por igualdad exacta o casi igualdad) de
    dos o más features con la misma clave gruesa."""

    members: tuple[PublishedDiscrepancy, ...]  # en CONTRAST_ORDER
    exact: bool  # todos sus pares son iguales (#759); si no, es candidato a casi igualdad
    close: bool  # todos sus pares son iguales o casi iguales con Hausdorff dentro de la cota


def _components(bucket: Sequence[PublishedDiscrepancy]) -> list[ContrastGroup]:
    members = sorted(bucket, key=lambda i: i.public_id)  # orden canónico (CA5)
    n = len(members)
    pairs = {(i, j): _relate(members[i], members[j]) for i in range(n) for j in range(i + 1, n)}
    seen: set[int] = set()
    groups: list[ContrastGroup] = []
    for start in range(n):
        if start in seen:
            continue
        component = [start]
        seen.add(start)
        for current in component:  # recorrido en anchura; `component` crece mientras se recorre
            for other in range(n):
                if other in seen:
                    continue
                pair = pairs[(min(current, other), max(current, other))]
                if pair.exact or pair.near:
                    seen.add(other)
                    component.append(other)
        if len(component) < 2:
            continue
        inside = [pairs[(i, j)] for i in sorted(component) for j in sorted(component) if i < j]
        groups.append(
            ContrastGroup(
                members=tuple(sorted((members[i] for i in component), key=_order)),
                exact=all(p.exact for p in inside),
                close=all(p.exact or p.close for p in inside),
            )
        )
    return groups


def contrast_groups(publication: DiscrepancyLayerPublication) -> tuple[ContrastGroup, ...]:
    """Los grupos de unión de `publication` (sin calcular huellas), en orden canónico."""
    buckets: dict[tuple[object, ...], list[PublishedDiscrepancy]] = {}
    for item in publication.content.items:
        key = _coarse_key(item)
        if key is not None:
            buckets.setdefault(key, []).append(item)
    return tuple(
        group for bucket in buckets.values() if len(bucket) > 1 for group in _components(bucket)
    )


def _order(item: PublishedDiscrepancy) -> int:
    assert item.counterpart_kind is not None  # garantizado por `_coarse_key`
    return CONTRAST_ORDER.index(item.counterpart_kind)


def _is_orthophoto(source_key: str) -> bool:
    return source_key.startswith(ORTHOPHOTO_ROW_PREFIX)


def _table_signature(table: PublishedConvergence) -> tuple[object, ...]:
    """Lo que debe coincidir en la convergencia: todo salvo las filas de ortofoto y su nota."""
    layers = tuple(
        (row.source_key, row.value, row.years)
        for row in table.rows
        if not _is_orthophoto(row.source_key)
    )
    return (table.title, table.warning, table.method, table.criterion, layers)


def _mergeable(members: Sequence[PublishedDiscrepancy]) -> bool:
    first = members[0]
    if first.card.kind not in MERGEABLE_KINDS:
        return False
    if len({m.counterpart_kind for m in members}) != len(members):
        return False  # dos features de la misma contraparte
    signature = _table_signature(first.convergence)
    return all(
        m.legal_status == first.legal_status
        and m.street_citation == first.street_citation
        and m.planning_context == first.planning_context
        and m.card.label == first.card.label
        and m.card.warning == first.card.warning
        and m.card.criterion_description == first.card.criterion_description
        and _table_signature(m.convergence) == signature
        for m in members[1:]
    )


def _year(source: PublicSource) -> str:
    return str(source.data_year) if source.data_year is not None else UNKNOWN_YEAR


def _merged_convergence(
    first: PublishedDiscrepancy, images_origin: PublishedDiscrepancy
) -> PublishedConvergence:
    """Filas de capa del primero; filas de ortofoto y nota del origen de las imágenes."""
    if images_origin is first:
        return first.convergence
    layers = {r.source_key: r for r in first.convergence.rows if not _is_orthophoto(r.source_key)}
    rows = tuple(
        r if _is_orthophoto(r.source_key) else layers[r.source_key]
        for r in images_origin.convergence.rows
    )
    return replace(first.convergence, rows=rows, images_note=images_origin.convergence.images_note)


def _merge(
    members: Sequence[PublishedDiscrepancy],
    fingerprints: Mapping[str, str],
    surviving_indicios: frozenset[str],
    exact: bool,
) -> PublishedDiscrepancy:
    first = members[0]
    images_origin = next((m for m in members if m.images.window is not None), first)
    subject = first.card.sources[0]
    counterparts = tuple(m.card.sources[1] for m in members)
    text = texts.union_card_text(
        (subject.label, _year(subject)),
        [(c.label, _year(c)) for c in counterparts],
        first.card.kind,
    )
    card = replace(
        first.card,
        sources=(subject, *counterparts),
        text=text,
        confidence_level=max(
            (m.card.confidence_level for m in members), key=CONFIDENCE_RANK.__getitem__
        ),
        omission_notice=next(
            (m.card.omission_notice for m in members if m.card.omission_notice is not None),
            None,
        ),
    )
    previous: list[str] = list(first.previous_ids)
    for member in members[1:]:
        previous.append(member.public_id)
        if member.indicio_id not in surviving_indicios:
            previous.extend(member.previous_ids)
    origins: list[UnionOrigin] = []
    for member in members:
        fingerprint = fingerprints.get(member.public_id)
        if fingerprint is None:
            raise ValueError("merge_contrast_sources: falta la huella de un tramo de origen")
        origins.append(UnionOrigin(member.public_id, member.indicio_id, fingerprint))
    return replace(
        first,
        previous_ids=tuple(dict.fromkeys(p for p in previous if p != first.public_id)),
        card=card,
        convergence=_merged_convergence(first, images_origin),
        images=images_origin.images,
        recorrido=images_origin.recorrido,
        union=PublishedUnion(
            sources=tuple(c.label for c in counterparts), origins=tuple(origins), near=not exact
        ),
    )


def has_contrast_groups(publication: DiscrepancyLayerPublication) -> bool:
    """Hay al menos un grupo de unión (sin calcular huellas)."""
    return bool(contrast_groups(publication))


def _no_axis_uncovered(members: Sequence[PublishedDiscrepancy]) -> tuple[float, ...]:
    """Por origen absorbido de un grupo casi igual sin eje, lo que deja a más de 10 m de la
    feature unida (CA8 de #930). Vacío si el grupo va sobre eje."""
    first = members[0]
    if not isinstance(first.placement, PublishedNoStretch):
        return ()
    zone = first.zone
    if not isinstance(zone, MultiLineGeometry):
        return ()
    return tuple(
        uncovered_m(m.zone, zone) if isinstance(m.zone, MultiLineGeometry) else 0.0
        for m in members[1:]
    )


@dataclass(frozen=True)
class _Plan:
    """Lo que `merge_contrast_sources` hará con los grupos, sin calcular huellas."""

    to_merge: tuple[ContrastGroup, ...]
    not_merged: int
    near_not_merged: int
    rests: tuple[UnionRest, ...]  # candidatos de los grupos casi iguales sobre eje que se unen
    no_axis_rests: int  # orígenes de grupos sin eje unidos que dejan algo a más de 10 m
    warning: str | None


def _plan(groups: Sequence[ContrastGroup]) -> _Plan:
    approved = texts.union_texts_approved()
    warning: str | None = None
    to_merge: list[ContrastGroup] = []
    rests: list[UnionRest] = []
    not_merged = near_not_merged = no_axis_rests = 0
    for group in groups:
        members = group.members
        if not group.exact and not (group.close and _mergeable(members)):
            near_not_merged += 1  # ADR 0140 §2: no se une ninguno y se cuenta
            continue
        if group.exact and not _mergeable(members):
            not_merged += 1
            continue
        uncovered: tuple[float, ...] = () if group.exact else _no_axis_uncovered(members)
        if any(u >= REST_MIN_LENGTH_M for u in uncovered):
            near_not_merged += 1  # ADR 0163 §6: sin eje no hay km donde poner el resto
            continue
        if not approved:
            warning = texts.UNION_TEXTS_NOT_APPROVED
            continue
        to_merge.append(group)
        no_axis_rests += sum(1 for u in uncovered if u > 0.0)
        if not group.exact:
            rests.extend(union_rests(members))
    return _Plan(tuple(to_merge), not_merged, near_not_merged, tuple(rests), no_axis_rests, warning)


def planned_rests(groups: Sequence[ContrastGroup]) -> tuple[UnionRest, ...]:
    """Los restos que se publicarán como feature (#930, ADR 0163): el caso de uso calcula su
    contexto (`RestContext`) antes de llamar a `merge_contrast_sources`."""
    return tuple(rest for rest in _plan(groups).rests if rest.published)


def merge_contrast_sources(
    publication: DiscrepancyLayerPublication,
    fingerprints: Mapping[str, str],
    groups: Sequence[ContrastGroup] | None = None,
    rest_contexts: Mapping[RestKey, RestContext] | None = None,
) -> UnionResult:
    """Une las features de `publication` que solo difieren en la fuente de contraste.
    `fingerprints`: por `tramo_id`, la huella `huella_indicio@1` de la colección sin unir (una
    que falte en un origen es un error de programación, `ValueError`). `groups`: los de
    `contrast_groups(publication)` si ya se calcularon (la geometría se mide una sola vez).
    `rest_contexts`: por `UnionRest.key`, el contexto de cada resto de `planned_rests(groups)`
    (#930, ADR 0163); uno que falte es un error de programación (`ValueError`)."""
    items = publication.content.items
    if groups is None:
        groups = contrast_groups(publication)
    plan = _plan(groups)
    to_merge = plan.to_merge
    if not to_merge and not plan.not_merged and not plan.near_not_merged:
        return UnionResult(publication, plan.warning)
    absorbed = {m.public_id for group in to_merge for m in group.members[1:]}
    surviving = frozenset(i.indicio_id for i in items if i.public_id not in absorbed)
    merged = {
        group.members[0].public_id: _merge(group.members, fingerprints, surviving, group.exact)
        for group in to_merge
    }
    contexts = rest_contexts or {}
    rest_items: list[PublishedDiscrepancy] = []
    for rest in plan.rests:
        if not rest.published:
            continue
        context = contexts.get(rest.key)
        fingerprint = fingerprints.get(rest.origin.public_id)
        if context is None or fingerprint is None:
            raise ValueError("merge_contrast_sources: falta el contexto o la huella de un resto")
        union = next(
            merged[g.members[0].public_id] for g in to_merge if rest.origin in g.members[1:]
        )
        rest_items.append(
            rest_feature(rest, union, fingerprint, context, publication.municipality_name)
        )
    kept = [merged.get(i.public_id, i) for i in items if i.public_id not in absorbed]
    kept.extend(rest_items)
    with_axis = sorted(
        (i for i in kept if isinstance(i.placement, PublishedStretch)), key=stretch_key
    )
    without_axis = [i for i in kept if not isinstance(i.placement, PublishedStretch)]
    result = with_axis + without_axis
    check_feature_ids(result)
    citation_notes = publication.street_citation_notes
    if citation_notes is not None and to_merge:
        cited = sum(1 for i in result if i.street_citation is not None)
        citation_notes = replace(
            citation_notes, with_citation=cited, without_citation=len(result) - cited
        )
    content = PublishableLayer[PublishedDiscrepancy](
        name=publication.content.name,
        items=tuple(result),
        layer_provenance=publication.content.layer_provenance,
    )
    return UnionResult(
        replace(
            publication,
            content=content,
            stretch_notes=stretch_notes(result) if to_merge else publication.stretch_notes,
            street_citation_notes=citation_notes,
            union_notes=UnionNotes(
                merged=len(to_merge),
                absorbed=len(absorbed),
                not_merged=plan.not_merged,
                merged_near=sum(1 for group in to_merge if not group.exact),
                near_not_merged=plan.near_not_merged,
                rests_published=len(rest_items),
                rests_not_published=plan.no_axis_rests
                + sum(1 for rest in plan.rests if not rest.published),
            ),
        ),
        plan.warning,
    )
