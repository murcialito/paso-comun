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

Sin la marca de los textos nuevos (`union_texts_approved`), los `AUSENTE_EN_FUENTE` no se unen y
el resultado lleva el aviso fijo `UNION_TEXTS_NOT_APPROVED` (CA10). Sin grupos, la publicación
sale idéntica (el mismo objeto, CA2). Solo stdlib y `domain`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from parcel_intel.domain import indicio_union_texts as texts
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_union_types import (
    CONTRAST_ORDER,
    PublishedUnion,
    UnionNotes,
    UnionOrigin,
)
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
from parcel_intel.domain.published_stretches import PublishedStretch

MERGEABLE_KINDS: Final[frozenset[DiscrepancyKind]] = frozenset({"AUSENTE_EN_FUENTE", "SOLAPE"})
GROUPED_KINDS: Final[frozenset[DiscrepancyKind]] = MERGEABLE_KINDS | {"DESPLAZAMIENTO"}
ORTHOPHOTO_ROW_PREFIX: Final = "ortofoto:"
CONFIDENCE_RANK: Final[Mapping[ConfidenceLevel, int]] = {"baja": 0, "media": 1, "alta": 2}


@dataclass(frozen=True)
class UnionResult:
    publication: DiscrepancyLayerPublication
    warning: str | None  # UNION_TEXTS_NOT_APPROVED si había AUSENTE_EN_FUENTE que unir sin marca


def _key(item: PublishedDiscrepancy) -> tuple[object, ...] | None:
    """Clave de unión, o None si la feature no entra en ningún grupo."""
    card = item.card
    if item.counterpart_kind not in CONTRAST_ORDER or card.kind not in GROUPED_KINDS:
        return None
    if len(card.sources) != 2 or card.sources[0].role != "sujeto":
        return None  # contraparte omitida: no hay de dónde sacar la fuente B
    return (card.kind, card.criterion, item.zone, card.sources[0], item.provenance, item.placement)


def _order(item: PublishedDiscrepancy) -> int:
    assert item.counterpart_kind is not None  # garantizado por `_key`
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
) -> PublishedDiscrepancy:
    first = members[0]
    images_origin = next((m for m in members if m.images.window is not None), first)
    subject = first.card.sources[0]
    counterparts = tuple(m.card.sources[1] for m in members)
    if first.card.kind == "AUSENTE_EN_FUENTE":
        text = texts.union_card_text(
            (subject.label, _year(subject)), [(c.label, _year(c)) for c in counterparts]
        )
    else:  # SOLAPE: la plantilla de hoy no nombra la fuente B
        text = first.card.text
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
        union=PublishedUnion(sources=tuple(c.label for c in counterparts), origins=tuple(origins)),
    )


def _groups(
    items: Sequence[PublishedDiscrepancy],
) -> dict[tuple[object, ...], list[PublishedDiscrepancy]]:
    groups: dict[tuple[object, ...], list[PublishedDiscrepancy]] = {}
    for item in items:
        key = _key(item)
        if key is not None:
            groups.setdefault(key, []).append(item)
    return groups


def has_contrast_groups(publication: DiscrepancyLayerPublication) -> bool:
    """Hay al menos dos features con la misma clave de unión (sin calcular huellas)."""
    return any(len(group) > 1 for group in _groups(publication.content.items).values())


def merge_contrast_sources(
    publication: DiscrepancyLayerPublication, fingerprints: Mapping[str, str]
) -> UnionResult:
    """Une las features de `publication` que solo difieren en la fuente de contraste.
    `fingerprints`: por `tramo_id`, la huella `huella_indicio@1` de la colección sin unir (una
    que falte en un origen es un error de programación, `ValueError`)."""
    items = publication.content.items
    groups = _groups(items)
    approved = texts.union_texts_approved()
    warning: str | None = None
    to_merge: list[list[PublishedDiscrepancy]] = []
    not_merged = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        members = sorted(group, key=_order)
        if not _mergeable(members):
            not_merged += 1
            continue
        if members[0].card.kind == "AUSENTE_EN_FUENTE" and not approved:
            warning = texts.UNION_TEXTS_NOT_APPROVED
            continue
        to_merge.append(members)
    if not to_merge and not not_merged:
        return UnionResult(publication, warning)
    absorbed = {m.public_id for members in to_merge for m in members[1:]}
    surviving = frozenset(i.indicio_id for i in items if i.public_id not in absorbed)
    merged = {
        members[0].public_id: _merge(members, fingerprints, surviving) for members in to_merge
    }
    kept = [merged.get(i.public_id, i) for i in items if i.public_id not in absorbed]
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
                merged=len(to_merge), absorbed=len(absorbed), not_merged=not_merged
            ),
        ),
        warning,
    )
