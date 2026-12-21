"""Colección revisable interna de los indicios (historia #870, ADR 0152).

Lo que la tubería publicaría sin aplicar ninguna decisión. Lo publicado es la revisable menos
los tramos con rechazo vigente (hija B, #871); mientras no se retire ninguno, son las mismas
features. Revisión, campo, importadores y paquetes leen lo publicado más las features de la
revisable que no están publicadas, al final y marcadas como retiradas. Solo stdlib; los
mensajes son fijos y nunca llevan ids ni valores."""

from dataclasses import replace
from typing import Final

from parcel_intel.domain.indicio_package import (
    PublishedIndicioFile,
    indicio_fingerprint,
    reviewable_indicios,
)

REVISABLES_MISMATCH: Final = (
    "indicios revisables de otra publicación; vuelve a publicar con publicar-discrepancias "
    "y sube la entrada de publicación"
)
REVISABLES_MISSING: Final = "faltan los indicios revisables; sube la entrada de publicación"
REVISABLES_NOT_WRITTEN: Final = (
    "colección interna de indicios revisables: no se ha podido escribir; "
    "la publicación sí se ha escrito"
)


class RevisableMismatchError(ValueError):
    """La revisable no casa con lo publicado. El texto es fijo, nunca lleva ids."""


def merge_revisable(
    published: PublishedIndicioFile,
    revisable: PublishedIndicioFile | None,
    retired_count: int,
) -> PublishedIndicioFile:
    """Sin revisable: `published` si `retired_count` es 0; si no, `REVISABLES_MISSING`. Con
    revisable: cada feature publicada está en ella con la misma `huella_indicio@1` y las de más,
    en el orden de la revisable, son exactamente `retired_count`. Devuelve las publicadas, en su
    orden y con sus marcas, seguidas de las de más, con `retired_by_review` = sus ids. Si no,
    `REVISABLES_MISMATCH`."""
    if revisable is None:
        if retired_count > 0:
            raise RevisableMismatchError(REVISABLES_MISSING)
        return published
    try:
        published_items = reviewable_indicios(published)
        revisable_items = reviewable_indicios(revisable)
    except ValueError as error:
        raise RevisableMismatchError(REVISABLES_MISMATCH) from error
    by_id = {item.tramo_id: item for item in revisable_items}
    for item in published_items:
        other = by_id.get(item.tramo_id)
        if other is None or indicio_fingerprint(other) != indicio_fingerprint(item):
            raise RevisableMismatchError(REVISABLES_MISMATCH)
    published_ids = {item.tramo_id for item in published_items}
    extra = tuple(item for item in revisable_items if item.tramo_id not in published_ids)
    if len(extra) != retired_count:
        raise RevisableMismatchError(REVISABLES_MISMATCH)
    if not extra:
        return published
    return replace(
        published,
        features=published.features + tuple(item.feature for item in extra),
        retired_by_review=frozenset(item.tramo_id for item in extra),
    )
