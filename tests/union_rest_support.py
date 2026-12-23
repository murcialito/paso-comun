"""Apoyo SINTÉTICO de los restos de unión por casi igualdad (historia #930, ADR 0163).

Publicaciones con tramos sobre un mismo eje recto (km = metros desde `X0`): la zona de cada tramo
es el trozo del eje entre sus km, como `IndicioStretch.line`. Coordenadas e ids inventados."""

import dataclasses
from collections.abc import Mapping, Sequence

from parcel_intel.domain.discrepancy_report import DiscrepancyRecord
from parcel_intel.domain.indicio_union import ContrastGroup, planned_rests
from parcel_intel.domain.indicio_union_rest import RestContext, RestKey
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
    stretch_key,
    stretch_notes,
)
from parcel_intel.domain.published_stretches import (
    STRETCH_KM_WARNING,
    PublishedStretch,
    public_stretch_id,
    stretch_label,
)
from parcel_intel.domain.trail import SourceKind
from tests.union_support import NAME, ROUTE, publication, record, straight

Km = tuple[int, int]


def axis_records(
    catastro: Sequence[Km], ign: Sequence[Km]
) -> tuple[list[DiscrepancyRecord], dict[str, list[Km]]]:
    """Un indicio frente al Catastro y otro frente al IGN; cada uno con sus tramos (km). La zona
    del indicio es la de su primer tramo (basta para que tengan id distinto)."""
    records = [
        record("catastro_vt", zone=straight(*catastro[0])),
        record("ign_red_transporte", zone=straight(*ign[0])),
    ]
    return records, {"catastro_vt": list(catastro), "ign_red_transporte": list(ign)}


def axis_publication(catastro: Sequence[Km], ign: Sequence[Km]) -> DiscrepancyLayerPublication:
    """Publicación con cada indicio partido en los tramos de `catastro` e `ign` sobre el eje
    recto de `ROUTE`: zona = `straight(inicio, fin)`, id público de tramo (ADR 0097)."""
    records, km = axis_records(catastro, ign)
    base = publication(*records)
    items: list[PublishedDiscrepancy] = []
    for item in base.content.items:
        assert item.counterpart_kind is not None
        kind: SourceKind = item.counterpart_kind
        for start, end in km[kind]:
            placement = PublishedStretch(
                route_id=ROUTE,
                km_start_m=start,
                km_end_m=end,
                length_m=end - start,
                too_short=end - start < 50,
                label=stretch_label(start, end, item.card.kind, NAME),
                warning=STRETCH_KM_WARNING,
            )
            items.append(
                dataclasses.replace(
                    item,
                    public_id=public_stretch_id(item.indicio_id, ROUTE, start, end),
                    previous_ids=(item.indicio_id,),
                    placement=placement,
                    zone=straight(start, end),
                )
            )
    items.sort(key=stretch_key)
    return dataclasses.replace(
        base,
        content=PublishableLayer[PublishedDiscrepancy](name=base.content.name, items=tuple(items)),
        stretch_notes=stretch_notes(items),
    )


def plain_contexts(groups: Sequence[ContrastGroup]) -> Mapping[RestKey, RestContext]:
    """El contexto de cada resto que se publica: las imágenes de su origen, sin recorrido, cita
    ni planeamiento (el caso de uso los calcula de verdad; aquí basta con algo coherente)."""
    return {
        rest.key: RestContext(rest.origin.images, None, None, None)
        for rest in planned_rests(groups)
    }


def by_kind(pub: DiscrepancyLayerPublication, kind: SourceKind) -> list[PublishedDiscrepancy]:
    return [i for i in pub.content.items if i.counterpart_kind == kind]
