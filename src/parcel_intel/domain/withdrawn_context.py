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
from typing import Final, Literal

from parcel_intel.domain.piece_withdrawal import WithdrawalReason
from parcel_intel.domain.public_card import TextValidation, banned_words_in

WITHDRAWN_CONTEXT_FORMAT: Final = "contexto_retirado@2"
WITHDRAWN_CONTEXT_KEYS: Final = ("formato", "encabezado", "vias")
WITHDRAWN_CONTEXT_ROUTE_KEYS: Final = ("via", "textos")
WITHDRAWN_CONTEXT_TEXT_KEYS: Final = ("motivo", "texto")

WithdrawnContextMotive = Literal[
    "parcelacion_catalogada", "zona_edificada", "suelo_urbano_o_urbanizable", "infraestructura"
]
WITHDRAWN_CONTEXT_MOTIVES: Final[tuple[WithdrawnContextMotive, ...]] = (
    "parcelacion_catalogada",
    "zona_edificada",
    "suelo_urbano_o_urbanizable",
    "infraestructura",
)
"""Orden fijo publicado (#751); una clave por texto, no por `WithdrawalReason`."""

# --- Textos y marca ------------------------------------------------------------------------

WITHDRAWN_CONTEXT_HEADER: Final = (
    "Partes de esta vía que no se señalan por comprobar: en este municipio, algunos trozos "
    "no se dibujan porque cruzan suelo urbano, urbanizable, edificado o reservado a "
    "infraestructuras. Qué comprobar en ellos:"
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
WITHDRAWN_CONTEXT_INFRASTRUCTURE: Final = (
    "La vía cruza suelo reservado a infraestructuras (una autovía o un ferrocarril); "
    "comprobar si hay paso habilitado."
)

WITHDRAWN_CONTEXT_TEXTS: Final[dict[str, str]] = {
    "ENCABEZADO": WITHDRAWN_CONTEXT_HEADER,
    "PARCELACION_CATALOGADA": WITHDRAWN_CONTEXT_CATALOGUED,
    "ZONA_EDIFICADA": WITHDRAWN_CONTEXT_BUILT,
    "SUELO_URBANO_O_URBANIZABLE": WITHDRAWN_CONTEXT_URBAN,
    "INFRAESTRUCTURA": WITHDRAWN_CONTEXT_INFRASTRUCTURE,
}
"""Propuesta de #730 y #751 (encabezado y cuatro textos; el fundador los decide)."""

_MOTIVE_BY_REASON: Final[dict[WithdrawalReason, WithdrawnContextMotive]] = {
    "parcelacion_catalogada": "parcelacion_catalogada",
    "zona_edificada": "zona_edificada",
    "suelo_urbano": "suelo_urbano_o_urbanizable",
    "suelo_urbanizable": "suelo_urbano_o_urbanizable",
}
_TEXT_BY_MOTIVE: Final[dict[WithdrawnContextMotive, str]] = {
    "parcelacion_catalogada": WITHDRAWN_CONTEXT_CATALOGUED,
    "zona_edificada": WITHDRAWN_CONTEXT_BUILT,
    "suelo_urbano_o_urbanizable": WITHDRAWN_CONTEXT_URBAN,
    "infraestructura": WITHDRAWN_CONTEXT_INFRASTRUCTURE,
}

WITHDRAWN_CONTEXT_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="80cca10bfa63e732ca9ac95d87edded7b496d3798a10051dfb64f2cce513bf31",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 de
`withdrawn_context_text_fingerprint()`. La de #730 caducó con #751 (encabezado y quinto texto
nuevos); el fundador dio la nueva el 2026-12-10 (comentario de #751). Sin ella vigente el bloque
no se publica."""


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
class PublishedWithdrawnText:
    motive: WithdrawnContextMotive
    text: str

    def __post_init__(self) -> None:
        if not self.text:
            raise InvalidWithdrawnContextError("texto vacío")


@dataclass(frozen=True)
class PublishedWithdrawnRoute:
    route: str  # id público de la vía (`vp-…`)
    texts: tuple[PublishedWithdrawnText, ...]  # un texto por motivo, en el orden fijo

    def __post_init__(self) -> None:
        object.__setattr__(self, "texts", tuple(self.texts))
        if not self.route or not self.texts:
            raise InvalidWithdrawnContextError("vía o textos vacíos")
        positions = [WITHDRAWN_CONTEXT_MOTIVES.index(t.motive) for t in self.texts]
        if positions != sorted(set(positions)):
            raise InvalidWithdrawnContextError("motivos repetidos o desordenados")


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


def _route_texts(
    reasons: Sequence[WithdrawalReason], infrastructure: bool
) -> tuple[PublishedWithdrawnText, ...]:
    found: set[WithdrawnContextMotive] = {_MOTIVE_BY_REASON[reason] for reason in reasons}
    if infrastructure:
        found.add("infraestructura")
    return tuple(
        PublishedWithdrawnText(motive=motive, text=_TEXT_BY_MOTIVE[motive])
        for motive in WITHDRAWN_CONTEXT_MOTIVES
        if motive in found
    )


def _merged_routes(
    by_route: Sequence[tuple[str, tuple[WithdrawalReason, ...]]],
    infrastructure_routes: Sequence[str],
) -> dict[str, tuple[PublishedWithdrawnText, ...]]:
    reasons = {route: rs for route, rs in by_route if rs}
    infra = set(infrastructure_routes)
    return {
        route: _route_texts(reasons.get(route, ()), route in infra)
        for route in sorted(set(reasons) | infra)
    }


def withdrawn_context_notes(
    by_route: Sequence[tuple[str, tuple[WithdrawalReason, ...]]],
    infrastructure_routes: Sequence[str] = (),
) -> WithdrawnContextNotes | None:
    """Notas del `.procedencia.json`; None si no hay vías con trozos retirados o recortados."""
    routes = len(_merged_routes(by_route, infrastructure_routes))
    if routes == 0:
        return None
    validation = current_withdrawn_context_validation()
    return WithdrawnContextNotes(
        routes=routes,
        validation=validation if withdrawn_context_texts_approved(validation) else None,
    )


def withdrawn_context(
    by_route: Sequence[tuple[str, tuple[WithdrawalReason, ...]]],
    infrastructure_routes: Sequence[str] = (),
) -> PublishedWithdrawnContext | None:
    """El bloque de un municipio desde `WithdrawalNotes` (vía → motivos y vías con cruce), o
    None sin nada que explicar o sin la marca del fundador vigente."""
    if not withdrawn_context_texts_approved(current_withdrawn_context_validation()):
        return None
    routes = tuple(
        PublishedWithdrawnRoute(route=route, texts=texts)
        for route, texts in _merged_routes(by_route, infrastructure_routes).items()
    )
    if not routes:
        return None
    return PublishedWithdrawnContext(header=WITHDRAWN_CONTEXT_HEADER, routes=routes)
