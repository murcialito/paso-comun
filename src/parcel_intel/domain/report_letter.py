"""Carta modelo de presentación de un informe, en lenguaje de indicio (historia #569, ADR 0105).

La carta acompaña a cada informe por (destinatario, municipio). Sale de plantillas cerradas
con huecos tipados (destinatario, copia informativa, municipio, número de tramos, fecha),
sin texto libre. Aportación al inventario de caminos del municipio, no lista de denuncias.
**Sin firma**: el espacio queda vacío y lo rellena la asociación que presenta (ADR 0056).

Los textos llevan una marca de validación con huella (`REPORT_LETTER_TEXT_VALIDATION`, como
`OFFICIAL_WIDTH_TEXT_VALIDATION`). Mientras no exista (o su huella no sea la de los textos
actuales) la carta no se genera; solo con `allow_draft=True` sale un borrador marcado, que
`require_presentable` rechaza: ningún comando puede producir con él un informe presentable.

Todo texto final pasa por las palabras vetadas del dossier (#191) y por las comprobaciones de
titularidad, referencia catastral, localizador, correo y teléfono. Los mensajes de error
nombran campo y motivo, nunca el valor. Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from parcel_intel.domain.dossier_checks import EXTRA_BANNED_TERMS
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation
from parcel_intel.domain.report_recipient import RecipientAssignment, text_problem

# --- Textos fijos (BORRADOR del agente; pendiente del visto bueno del fundador) ------------
LETTER_DRAFT_BANNER = (
    "BORRADOR sin aprobar: este texto no ha recibido el visto bueno del fundador y no es "
    "presentable."
)
LETTER_SUBJECT = "Aportación al inventario de caminos de {municipio}"
LETTER_GREETING = "A la atención de {destinatario}:"
LETTER_INTRO_ONE = (
    "Se presenta, como aportación al inventario de caminos de {municipio}, un informe con "
    "{n} tramo señalado como indicio a verificar."
)
LETTER_INTRO_MANY = (
    "Se presenta, como aportación al inventario de caminos de {municipio}, un informe con "
    "{n} tramos señalados como indicios a verificar."
)
LETTER_NATURE = (
    "Cada tramo es un indicio: marca un lugar donde las fuentes públicas consultadas no "
    "coinciden entre sí y que conviene comprobar sobre el terreno o en los archivos. "
    "El informe no afirma nada sobre la situación jurídica de ningún tramo ni atribuye "
    "responsabilidad alguna."
)
LETTER_REQUEST = (
    "Se agradecería que el órgano competente los examine y, si procede, los contraste con "
    "el inventario de caminos del municipio."
)
LETTER_COPY = "Se remite copia informativa a {copia}."
LETTER_DATE = "Fecha: {fecha}"
LETTER_CLOSING = "Atentamente,"
LETTER_SIGNATURE_HEADING = "Firma de la asociación que presenta el informe:"

REPORT_LETTER_TEXTS: dict[str, str] = {
    "LETTER_CLOSING": LETTER_CLOSING,
    "LETTER_COPY": LETTER_COPY,
    "LETTER_DATE": LETTER_DATE,
    "LETTER_DRAFT_BANNER": LETTER_DRAFT_BANNER,
    "LETTER_GREETING": LETTER_GREETING,
    "LETTER_INTRO_MANY": LETTER_INTRO_MANY,
    "LETTER_INTRO_ONE": LETTER_INTRO_ONE,
    "LETTER_NATURE": LETTER_NATURE,
    "LETTER_REQUEST": LETTER_REQUEST,
    "LETTER_SIGNATURE_HEADING": LETTER_SIGNATURE_HEADING,
    "LETTER_SUBJECT": LETTER_SUBJECT,
}
"""Todas las plantillas, por nombre de constante. Entran en la huella de validación."""

REPORT_LETTER_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 23),
    validation_url="#569 issuecomment-7984442074",
    text_hash="abec70d01ab2f797e780ff92c0b51d0f8c221ac8acc039b8db07e41769950f13",
)
"""Marca de aprobación del fundador (fecha, URL de su comentario y huella de
`compute_report_letter_text_hash()`). Aprobada el 2026-12-23 (#569);
con `None` la carta es un borrador."""

MAX_STRETCH_COUNT = 9999
MAX_NAME_LENGTH = 200

LetterFailure = Literal[
    "texto_sin_aprobar",
    "huella_distinta",
    "hueco_no_valido",
    "sin_tramos",
    "texto_vetado",
    "borrador",
]
LETTER_FAILURES: tuple[LetterFailure, ...] = get_args(LetterFailure)


class ReportLetterError(ValueError):
    """No se puede generar la carta. `reason` es un valor cerrado; nunca lleva el valor."""

    def __init__(self, reason: LetterFailure, detail: str) -> None:
        super().__init__(f"carta: {reason}: {detail}")
        self.reason: LetterFailure = reason
        self.detail = detail


def report_letter_text_fingerprint() -> str:
    """Texto canónico de las plantillas: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{REPORT_LETTER_TEXTS[key]}" for key in sorted(REPORT_LETTER_TEXTS))


def compute_report_letter_text_hash() -> str:
    return hashlib.sha256(report_letter_text_fingerprint().encode("utf-8")).hexdigest()


def report_letter_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de las plantillas actuales."""
    mark = REPORT_LETTER_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_report_letter_text_hash()


@dataclass(frozen=True)
class ReportLetter:
    """Carta generada: párrafos en orden y espacio de firma vacío."""

    paragraphs: tuple[str, ...]
    draft: bool
    signature: str = ""  # siempre vacío: la firma la pone la asociación

    @property
    def presentable(self) -> bool:
        return not self.draft


def require_presentable(letter: ReportLetter) -> ReportLetter:
    """Devuelve la carta si está aprobada; si es borrador, falla (CA5)."""
    if letter.draft:
        raise ReportLetterError(
            "borrador", "el texto de la carta no tiene el visto bueno del fundador"
        )
    return letter


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _banned_terms_in(text: str) -> tuple[str, ...]:
    folded = _fold(text)
    return tuple(term for term in (*BANNED_WORDS, *EXTRA_BANNED_TERMS) if _fold(term) in folded)


def _check_name(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ReportLetterError("hueco_no_valido", f"{field}: debe ser texto")
    problem = text_problem(value)
    if problem is None and (len(value) > MAX_NAME_LENGTH or "\n" in value):
        problem = "es demasiado largo o tiene saltos de línea"
    if problem is not None:
        raise ReportLetterError("hueco_no_valido", f"{field}: {problem}")
    return value


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


def build_report_letter(
    assignment: RecipientAssignment,
    municipality_name: str,
    stretch_count: int,
    on: date,
    *,
    validation: TextValidation | None = None,
    allow_draft: bool = False,
) -> ReportLetter:
    """Carta de presentación de un informe para `assignment.principal`.

    Sin marca de validación vigente (la de `validation` o, si es `None`, la del módulo)
    falla con `texto_sin_aprobar` o `huella_distinta`, salvo `allow_draft=True`, que
    devuelve un borrador marcado. Falla con `hueco_no_valido`, `sin_tramos` o
    `texto_vetado` ante un hueco inválido, cero tramos o una palabra vetada."""
    mark = REPORT_LETTER_TEXT_VALIDATION if validation is None else validation
    draft = not report_letter_texts_approved(mark)
    if draft and not allow_draft:
        if mark is None:
            raise ReportLetterError("texto_sin_aprobar", "los textos no tienen marca de validación")
        raise ReportLetterError("huella_distinta", "la huella de la marca no es la de los textos")
    destinatario = _check_name(assignment.principal.name, "destinatario")
    municipio = _check_name(municipality_name, "municipio")
    if isinstance(stretch_count, bool) or not isinstance(stretch_count, int):
        raise ReportLetterError("hueco_no_valido", "tramos: debe ser un entero")
    if stretch_count < 1:
        raise ReportLetterError("sin_tramos", "no hay tramos que presentar")
    if stretch_count > MAX_STRETCH_COUNT:
        raise ReportLetterError("hueco_no_valido", f"tramos: máximo {MAX_STRETCH_COUNT}")
    if not isinstance(on, date):
        raise ReportLetterError("hueco_no_valido", "fecha: debe ser una fecha")

    paragraphs: list[str] = []
    if draft:
        paragraphs.append(LETTER_DRAFT_BANNER)
    paragraphs.append(LETTER_SUBJECT.format(municipio=municipio))
    paragraphs.append(LETTER_GREETING.format(destinatario=destinatario))
    intro = LETTER_INTRO_ONE if stretch_count == 1 else LETTER_INTRO_MANY
    paragraphs.append(intro.format(municipio=municipio, n=stretch_count))
    paragraphs.append(LETTER_NATURE)
    paragraphs.append(LETTER_REQUEST)
    for copy in assignment.informative_copies:
        paragraphs.append(LETTER_COPY.format(copia=_check_name(copy.name, "copia")))
    paragraphs.append(LETTER_DATE.format(fecha=_format_date(on)))
    paragraphs.append(LETTER_CLOSING)
    paragraphs.append(LETTER_SIGNATURE_HEADING)

    full = "\n".join(paragraphs)
    if _banned_terms_in(full):
        raise ReportLetterError("texto_vetado", "el texto contiene una palabra vetada")
    problem = text_problem(full)
    if problem is not None:
        raise ReportLetterError("texto_vetado", f"el texto {problem}")
    return ReportLetter(paragraphs=tuple(paragraphs), draft=draft)


__all__ = [
    "LETTER_FAILURES",
    "REPORT_LETTER_TEXTS",
    "REPORT_LETTER_TEXT_VALIDATION",
    "ReportLetter",
    "ReportLetterError",
    "build_report_letter",
    "compute_report_letter_text_hash",
    "report_letter_text_fingerprint",
    "report_letter_texts_approved",
    "require_presentable",
]
