"""Núcleo de dominio del aviso ciudadano (historia #367, ADR 0058).

Un aviso es la declaración de una persona sobre un tramo o indicio ya publicado:
confirma, desmiente o no concluye. Este módulo fija, en un solo sitio, las reglas
que aplicarán la recepción, la moderación, el borrado y la publicación:

- estados y transiciones (nada se aprueba sin un moderador humano con nombre);
- las tres plantillas públicas validadas por el fundador, protegidas por hash (R8);
- el código de aviso, aleatorio y sin relación con ningún contacto;
- los plazos de conservación del ADR 0058;
- el registro de decisión, sin foto, contacto ni punto.

El aviso **no lleva** GPS, punto marcado, foto, contacto, referencia catastral ni
titularidad: esos datos viven (con plazo) en el almacenamiento de #368, no aquí.
Funciones puras: los instantes entran por parámetro, sin reloj. Solo stdlib.
"""

import calendar
import hashlib
import re
import secrets
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from typing import Final

from parcel_intel.domain.dossier import PUBLIC_ID_RE
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation

# --- Código de aviso ------------------------------------------------------------
NOTICE_CODE_ALPHABET: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32
NOTICE_CODE_RE: Final = re.compile(
    r"[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}"
)
_CODE_CHARS: Final = 12  # 12 × 5 bits = 60 bits

VISIT_MONTH_RE: Final = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")


def generate_notice_code() -> str:
    """Código aleatorio `XXXX-XXXX-XXXX` (60 bits). No deriva de ningún dato de la persona."""
    value = secrets.randbits(5 * _CODE_CHARS)
    chars = [NOTICE_CODE_ALPHABET[(value >> (5 * i)) & 31] for i in range(_CODE_CHARS)]
    text = "".join(chars)
    return f"{text[:4]}-{text[4:8]}-{text[8:]}"


# --- Sentidos y estados ------------------------------------------------------------
class NoticeStance(StrEnum):
    CONFIRMA = "confirma"
    DESMIENTE = "desmiente"
    NO_CONCLUYENTE = "no_concluyente"


class NoticeStatus(StrEnum):
    PENDIENTE = "pendiente"
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    CADUCADO = "caducado"
    RETIRADO = "retirado"


ALLOWED_TRANSITIONS: Final[dict[NoticeStatus, frozenset[NoticeStatus]]] = {
    NoticeStatus.PENDIENTE: frozenset(
        {
            NoticeStatus.APROBADO,
            NoticeStatus.RECHAZADO,
            NoticeStatus.CADUCADO,
            NoticeStatus.RETIRADO,
        }
    ),
    NoticeStatus.APROBADO: frozenset({NoticeStatus.RETIRADO}),
    NoticeStatus.RECHAZADO: frozenset(),
    NoticeStatus.CADUCADO: frozenset(),
    NoticeStatus.RETIRADO: frozenset(),
}


class RejectionReason(StrEnum):
    """Lista cerrada de motivos: cada uno es un punto de la lista de comprobación del ADR 0058."""

    CON_METADATOS = "con_metadatos"
    IDENTIFICA_PERSONA = "identifica_persona"
    LENGUAJE_DE_ACUSACION = "lenguaje_de_acusacion"
    CARAS_O_MATRICULAS = "caras_o_matriculas"
    REFERENCIA_CATASTRAL_O_TITULARIDAD = "referencia_catastral_o_titularidad"
    NO_CORRESPONDE_AL_TRAMO = "no_corresponde_al_tramo"
    INTERIOR_MENORES_O_PRIVADO = "interior_menores_o_privado"


class InvalidTransitionError(ValueError):
    """Transición de estado no permitida."""


# --- Plantillas públicas (R8) --------------------------------------------------------
PUBLIC_TEMPLATES: Final[dict[NoticeStance, str]] = {
    NoticeStance.CONFIRMA: (
        "Aviso ciudadano ({mes_anyo}): quien lo envía indica que en su visita no se podía "
        "pasar por este tramo. Es un indicio más que hay que verificar; no es un dictamen."
    ),
    NoticeStance.DESMIENTE: (
        "Aviso ciudadano ({mes_anyo}): quien lo envía indica que en su visita el camino se "
        "podía recorrer por este tramo. El indicio puede no corresponder a un corte; hay "
        "que verificarlo."
    ),
    NoticeStance.NO_CONCLUYENTE: (
        "Aviso ciudadano ({mes_anyo}): la visita no permitió saber si se puede pasar por "
        "este tramo. Hace falta verificarlo sobre el terreno."
    ),
}

NOTICE_TEXT_VALIDATION: Final = TextValidation(
    validated_by_founder=date(2026, 11, 29),
    validation_url="https://github.com/murcialito/paso-comun/issues/108#issuecomment-7253263340",
    text_hash="22fa3f72d47392335d62ab64a7e0791920edbcc470113ebd7c19b0802ca0fcd1",
)

_FORBIDDEN_IN_TEMPLATES: Final = (*BANNED_WORDS, "denuncia")

MONTH_NAMES: Final = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def notice_text_fingerprint() -> str:
    """Forma canónica de lo que el fundador validó: sentido y plantilla, en orden alfabético."""
    return "\n".join(f"{s.value}|{PUBLIC_TEMPLATES[s]}" for s in sorted(PUBLIC_TEMPLATES))


def compute_notice_text_hash() -> str:
    return hashlib.sha256(notice_text_fingerprint().encode("utf-8")).hexdigest()


def forbidden_words_in(text: str) -> tuple[str, ...]:
    lowered = text.casefold()
    return tuple(w for w in _FORBIDDEN_IN_TEMPLATES if w.casefold() in lowered)


def format_visit_month(visit_month: str) -> str:
    """`2026-03` → `marzo de 2026`."""
    if not VISIT_MONTH_RE.fullmatch(visit_month):
        raise ValueError("El mes de la visita debe ser AAAA-MM.")
    year, month = visit_month.split("-")
    return f"{MONTH_NAMES[int(month) - 1]} de {year}"


def public_text(stance: str, visit_month: str) -> str:
    """Texto público de un aviso: solo una de las tres plantillas validadas (CA3, R8).

    Un sentido desconocido (o texto libre en su lugar) se rechaza; no hay otra vía.
    """
    try:
        known = NoticeStance(stance)
    except ValueError:
        raise ValueError(
            "Sentido de aviso desconocido: solo hay plantillas para "
            "confirma, desmiente y no_concluyente."
        ) from None
    return PUBLIC_TEMPLATES[known].format(mes_anyo=format_visit_month(visit_month))


# --- El aviso -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Notice:
    """Aviso ciudadano. Sin GPS, punto, foto, contacto, referencia catastral ni titularidad."""

    notice_code: str
    trail_public_id: str
    stance: NoticeStance
    visit_month: str
    received_on: date
    status: NoticeStatus = NoticeStatus.PENDIENTE
    decided_on: date | None = None
    reviewed_by: str | None = None
    reason: RejectionReason | None = None
    withdrawn_on: date | None = None

    def __post_init__(self) -> None:
        if not NOTICE_CODE_RE.fullmatch(self.notice_code):
            raise ValueError("Código de aviso con formato no válido.")
        if not PUBLIC_ID_RE.fullmatch(self.trail_public_id):
            raise ValueError("Identificador público de tramo no válido.")
        if not isinstance(self.stance, NoticeStance):
            raise ValueError("Sentido de aviso no válido.")
        if not VISIT_MONTH_RE.fullmatch(self.visit_month):
            raise ValueError("El mes de la visita debe ser AAAA-MM.")
        if self.status in (NoticeStatus.APROBADO, NoticeStatus.RECHAZADO) and (
            self.decided_on is None or not is_github_user(self.reviewed_by)
        ):
            raise ValueError("Una decisión humana exige moderador y fecha.")
        if (self.status is NoticeStatus.RECHAZADO) != (self.reason is not None):
            raise ValueError("Solo un aviso rechazado lleva motivo, y lo lleva siempre.")
        if (self.status is NoticeStatus.RETIRADO) != (self.withdrawn_on is not None):
            raise ValueError("Solo un aviso retirado lleva fecha de retirada, y la lleva siempre.")
        if self.status is NoticeStatus.CADUCADO and self.decided_on is None:
            raise ValueError("Un aviso caducado lleva la fecha en que se marcó.")
        if self.status is NoticeStatus.PENDIENTE and (
            self.decided_on is not None or self.reviewed_by is not None
        ):
            raise ValueError("Un aviso pendiente no lleva decisión.")


def new_notice(
    trail_public_id: str,
    stance: NoticeStance,
    visit_month: str,
    received_on: date,
    notice_code: str | None = None,
) -> Notice:
    """Crea un aviso `pendiente` con código aleatorio (CA1)."""
    return Notice(
        notice_code=notice_code if notice_code is not None else generate_notice_code(),
        trail_public_id=trail_public_id,
        stance=stance,
        visit_month=visit_month,
        received_on=received_on,
    )


def _require(notice: Notice, target: NoticeStatus) -> None:
    if target not in ALLOWED_TRANSITIONS[notice.status]:
        raise InvalidTransitionError(
            f"Transición no permitida: {notice.status.value} → {target.value}."
        )


def approve(notice: Notice, reviewed_by: str, decided_on: date) -> Notice:
    """`pendiente` → `aprobado`: solo un moderador con nombre y fecha (CA4, R3)."""
    _require(notice, NoticeStatus.APROBADO)
    if not is_github_user(reviewed_by):
        raise ValueError("Aprobar exige un moderador (usuario de GitHub) no vacío.")
    return replace(
        notice, status=NoticeStatus.APROBADO, reviewed_by=reviewed_by, decided_on=decided_on
    )


def reject(notice: Notice, reviewed_by: str, decided_on: date, reason: RejectionReason) -> Notice:
    """`pendiente` → `rechazado`, con un motivo de la lista cerrada."""
    _require(notice, NoticeStatus.RECHAZADO)
    if not is_github_user(reviewed_by):
        raise ValueError("Rechazar exige un moderador (usuario de GitHub) no vacío.")
    if not isinstance(reason, RejectionReason):
        raise ValueError("El motivo debe ser uno de la lista cerrada de comprobación.")
    return replace(
        notice,
        status=NoticeStatus.RECHAZADO,
        reviewed_by=reviewed_by,
        decided_on=decided_on,
        reason=reason,
    )


def expire(notice: Notice, on: date) -> Notice:
    """`pendiente` → `caducado`, desde el día en que vence el plazo sin moderar."""
    _require(notice, NoticeStatus.CADUCADO)
    if on < unmoderated_expiry(notice.received_on):
        raise InvalidTransitionError("Todavía no ha vencido el plazo sin moderar.")
    return replace(notice, status=NoticeStatus.CADUCADO, decided_on=on)


def withdraw(notice: Notice, on: date) -> Notice:
    """`pendiente` o `aprobado` → `retirado` (borrado a petición, o el tramo deja de publicarse)."""
    _require(notice, NoticeStatus.RETIRADO)
    return replace(notice, status=NoticeStatus.RETIRADO, withdrawn_on=on)


def notice_public_text(notice: Notice) -> str:
    """Texto público de un aviso aprobado; los demás no se publican."""
    if notice.status is not NoticeStatus.APROBADO:
        raise ValueError("Solo se publica un aviso aprobado.")
    return public_text(notice.stance, notice.visit_month)


# --- Plazos de conservación (ADR 0058) -------------------------------------------------------
UNMODERATED_MONTHS: Final = 3
REJECTED_PHOTO_DAYS: Final = 7
CONTACT_DAYS_AFTER_DECISION: Final = 30
CONTACT_MAX_DAYS_FROM_RECEIPT: Final = 120


def add_months(day: date, months: int) -> date:
    """Suma meses de calendario; si el día no existe en el mes de llegada, el último día."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def unmoderated_expiry(received_on: date) -> date:
    """Día desde el que un aviso sin moderar caduca: 3 meses desde la recepción."""
    return add_months(received_on, UNMODERATED_MONTHS)


@dataclass(frozen=True)
class RetentionDeadlines:
    """Último día de conservación de cada dato; `None` = no caduca."""

    photo_delete_on: date | None
    point_delete_on: date
    contact_delete_on: date


def retention_deadlines(notice: Notice) -> RetentionDeadlines:
    """Plazos de borrado de un aviso (CA5). El que se cumpla antes, gana.

    - Foto: sin moderar y caducada, al caducar; rechazada, 7 días tras la decisión; aprobada,
      la copia publicada no caduca (el original ya no se conserva); retirada, el día de la retirada.
    - Punto marcado: al decidir (al caducar o retirar, ese día; pendiente: al caducar el plazo).
    - Contacto: 30 días tras la decisión o la caducidad y, como máximo, 120 desde la recepción.
    """
    expiry = unmoderated_expiry(notice.received_on)
    # Caducado: el plazo parte del vencimiento, no del día en que el lote lo marcó.
    caducado = notice.status is NoticeStatus.CADUCADO
    base = notice.decided_on if notice.decided_on is not None and not caducado else expiry
    photo: date | None = None  # aprobado (y retirado tras aprobar): la copia publicada no caduca
    if notice.status is NoticeStatus.RECHAZADO:
        photo = base + timedelta(days=REJECTED_PHOTO_DAYS)
    elif notice.status in (NoticeStatus.PENDIENTE, NoticeStatus.CADUCADO):
        photo = base
    elif notice.status is NoticeStatus.RETIRADO and notice.decided_on is None:
        photo = base
    contact = min(
        base + timedelta(days=CONTACT_DAYS_AFTER_DECISION),
        notice.received_on + timedelta(days=CONTACT_MAX_DAYS_FROM_RECEIPT),
    )
    if notice.status is NoticeStatus.RETIRADO and notice.withdrawn_on is not None:
        gone = notice.withdrawn_on
        return RetentionDeadlines(
            photo_delete_on=gone if photo is None else min(photo, gone),
            point_delete_on=min(base, gone),
            contact_delete_on=min(contact, gone),
        )
    return RetentionDeadlines(
        photo_delete_on=photo, point_delete_on=base, contact_delete_on=contact
    )


# --- Registro de decisión (sin datos personales) ----------------------------------------------
DECIDED_STATUSES: Final = frozenset(
    {
        NoticeStatus.APROBADO,
        NoticeStatus.RECHAZADO,
        NoticeStatus.CADUCADO,
        NoticeStatus.RETIRADO,
    }
)


@dataclass(frozen=True)
class NoticeDecisionRecord:
    """Lo único que se conserva de un aviso decidido: ni foto, ni contacto, ni punto."""

    notice_code: str
    trail_public_id: str
    status: NoticeStatus
    reason: RejectionReason | None
    decided_on: date
    visit_month: str


def decision_record(notice: Notice) -> NoticeDecisionRecord:
    if notice.status not in DECIDED_STATUSES:
        raise ValueError("Un aviso pendiente no tiene decisión que registrar.")
    decided = notice.decided_on if notice.decided_on is not None else notice.withdrawn_on
    assert decided is not None
    return NoticeDecisionRecord(
        notice_code=notice.notice_code,
        trail_public_id=notice.trail_public_id,
        status=notice.status,
        reason=notice.reason,
        decided_on=decided,
        visit_month=notice.visit_month,
    )
