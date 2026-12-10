"""Qué comprobar donde se retiraron trozos de indicio, en la ficha de la vía (historia #730).

#416 deja de publicar como indicio los trozos que atraviesan suelo urbano, urbanizable,
edificado o parcelación catalogada, y no dibuja nada en su lugar. La vía pecuaria sigue en el
mapa y cruza esa zona: su ficha dice, por vía y municipio, qué comprobar. **Sin km, sin metros,
sin recuentos y sin ids** (un km de lo retirado, derivado de las construcciones de Catastro,
volvería a situar el trozo sobre las casas).

Los textos son públicos y propios. Son **propuesta** hasta que el fundador da el visto bueno
(lección de #567): llevan marca por huella (`WITHDRAWN_CONTEXT_TEXT_VALIDATION`, None hasta
entonces). Sin la marca, o con otra huella, no sale el bloque y nada falla (patrón «sin
bloqueo» de #682 y ADR 0124 §4). La marca se lee del módulo en cada llamada.

Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS, WithdrawalReason
from parcel_intel.domain.public_card import TextValidation, banned_words_in

WITHDRAWN_CONTEXT_FORMAT: Final = "contexto_retirado@1"
WITHDRAWN_CONTEXT_KEYS: Final = ("formato", "encabezado", "vias")
WITHDRAWN_CONTEXT_ROUTE_KEYS: Final = ("via", "textos")

# --- Textos y marca ------------------------------------------------------------------------

WITHDRAWN_CONTEXT_HEADER: Final = (
    "Partes de esta vía que no se señalan como indicio: en este municipio, algunos trozos "
    "atraviesan suelo urbano, urbanizable o edificado y no se dibujan. Qué comprobar en ellos:"
)
WITHDRAWN_CONTEXT_CATALOGUED: Final = (
    "La vía cruza una zona que el planeamiento municipal clasifica como parcelación catalogada; "
    "se ve en la capa «Planeamiento». La comprobación es consultar a la Comunidad de Madrid si "
    "la vía pecuaria está deslindada o si se modificó su trazado."
)
WITHDRAWN_CONTEXT_BUILT: Final = (
    "La vía atraviesa una zona edificada; consultar a la Comunidad de Madrid si hay deslinde o "
    "modificación de trazado."
)
WITHDRAWN_CONTEXT_URBAN: Final = (
    "La vía cruza suelo urbano o urbanizable según el planeamiento; consultar si el planeamiento "
    "aprobó una modificación de trazado."
)

WITHDRAWN_CONTEXT_TEXTS: Final[dict[str, str]] = {
    "ENCABEZADO": WITHDRAWN_CONTEXT_HEADER,
    "PARCELACION_CATALOGADA": WITHDRAWN_CONTEXT_CATALOGUED,
    "ZONA_EDIFICADA": WITHDRAWN_CONTEXT_BUILT,
    "SUELO_URBANO_O_URBANIZABLE": WITHDRAWN_CONTEXT_URBAN,
}
"""Propuesta de #730 (cuatro textos de la issue; el fundador los decide)."""

_TEXT_BY_REASON: Final[dict[WithdrawalReason, str]] = {
    "parcelacion_catalogada": WITHDRAWN_CONTEXT_CATALOGUED,
    "zona_edificada": WITHDRAWN_CONTEXT_BUILT,
    "suelo_urbano": WITHDRAWN_CONTEXT_URBAN,
    "suelo_urbanizable": WITHDRAWN_CONTEXT_URBAN,
}

WITHDRAWN_CONTEXT_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 10),
    validation_url="https://github.com/murcialito/paso-comun/issues/730#issuecomment-7580015060",
    text_hash="7c7988ce761fd408817c5deadcc80a87d9592f1410d90bd0e15de4cf6ec08fe9",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 de
`withdrawn_context_text_fingerprint()`. La dio el fundador el 2026-12-10 (comentario de #730);
sin ella vigente el bloque no se publica."""


def withdrawn_context_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador: «CLAVE|texto» ordenado por clave."""
    return "\n".join(
        f"{key}|{WITHDRAWN_CONTEXT_TEXTS[key]}" for key in sorted(WITHDRAWN_CONTEXT_TEXTS)
    )


def compute_withdrawn_context_text_hash() -> str:
    return hashlib.sha256(withdrawn_context_text_fingerprint().encode("utf-8")).hexdigest()


def withdrawn_context_texts_approved(validation: TextValidation | None) -> bool:
    """La marca existe y su huella es la de los textos de hoy."""
    return validation is not None and validation.text_hash == compute_withdrawn_context_text_hash()


def current_withdrawn_context_validation() -> TextValidation | None:
    """La marca vigente del módulo, leída en cada llamada (los tests la cambian)."""
    return WITHDRAWN_CONTEXT_TEXT_VALIDATION


def withdrawn_context_text_problems() -> tuple[str, ...]:
    """Una entrada «CLAVE: palabra» por palabra vetada en cada texto."""
    return tuple(
        f"{key}: {word}"
        for key in sorted(WITHDRAWN_CONTEXT_TEXTS)
        for word in banned_words_in(WITHDRAWN_CONTEXT_TEXTS[key])
    )


# --- Bloque publicable ---------------------------------------------------------------------


class InvalidWithdrawnContextError(ValueError):
    """Un bloque de contexto retirado no cumple sus invariantes (mensajes sin valores)."""


@dataclass(frozen=True)
class PublishedWithdrawnRoute:
    route: str  # id público de la vía (`vp-…`)
    texts: tuple[str, ...]  # un texto por motivo, en el orden fijo de `WITHDRAWAL_REASONS`

    def __post_init__(self) -> None:
        object.__setattr__(self, "texts", tuple(self.texts))
        if not self.route or not self.texts:
            raise InvalidWithdrawnContextError("vía o textos vacíos")


@dataclass(frozen=True)
class PublishedWithdrawnContext:
    """Miembro `contexto_retirado` de la colección: sin km, metros, recuentos ni ids de indicio."""

    header: str
    routes: tuple[PublishedWithdrawnRoute, ...]  # ordenadas por id de vía

    def __post_init__(self) -> None:
        object.__setattr__(self, "routes", tuple(self.routes))
        if not self.routes:
            raise InvalidWithdrawnContextError("contexto retirado sin vías")
        ids = [route.route for route in self.routes]
        if ids != sorted(set(ids)):
            raise InvalidWithdrawnContextError("vías repetidas o desordenadas")


@dataclass(frozen=True)
class WithdrawnContextNotes:
    """Bloque `contexto_retirado` del `.procedencia.json`: sin ids."""

    routes: int  # vías con algo retirado (se cuentan aunque el bloque no salga)
    validation: TextValidation | None  # None: el bloque no se publica


def _reason_texts(reasons: Sequence[WithdrawalReason]) -> tuple[str, ...]:
    found = set(reasons)
    texts: list[str] = []
    for reason in WITHDRAWAL_REASONS:
        if reason in found and _TEXT_BY_REASON[reason] not in texts:
            texts.append(_TEXT_BY_REASON[reason])
    return tuple(texts)


def withdrawn_context_notes(
    by_route: Sequence[tuple[str, tuple[WithdrawalReason, ...]]],
) -> WithdrawnContextNotes | None:
    """Notas del `.procedencia.json`; None si no hay trozos retirados en vías pecuarias."""
    routes = sum(1 for _, reasons in by_route if reasons)
    if routes == 0:
        return None
    validation = current_withdrawn_context_validation()
    return WithdrawnContextNotes(
        routes=routes,
        validation=validation if withdrawn_context_texts_approved(validation) else None,
    )


def withdrawn_context(
    by_route: Sequence[tuple[str, tuple[WithdrawalReason, ...]]],
) -> PublishedWithdrawnContext | None:
    """El bloque de un municipio desde `WithdrawalNotes.by_route` (vía → motivos), o None sin
    trozos retirados en vías pecuarias o sin la marca del fundador vigente."""
    if not withdrawn_context_texts_approved(current_withdrawn_context_validation()):
        return None
    routes = tuple(
        PublishedWithdrawnRoute(route=route, texts=_reason_texts(reasons))
        for route, reasons in sorted(by_route)
        if reasons
    )
    if not routes:
        return None
    return PublishedWithdrawnContext(header=WITHDRAWN_CONTEXT_HEADER, routes=routes)
