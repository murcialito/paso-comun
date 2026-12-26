"""Textos del motivo de rechazo de un indicio en el backoffice (historia #1047, parte de #1040).

Son los textos que ve la revisora al rechazar un indicio: la leyenda del grupo, su ayuda, el aviso
de que falta el motivo y la etiqueta de cada motivo de la lista cerrada
(`INDICIO_REJECTION_REASONS`, aprobada por el fundador el 2026-12-25). No hablan de corte, de
ilegalidad ni de propietarios y no piden nada que no sea elegir de la lista.

`INDICIO_REJECTION_REASON_TEXTS` es la única fuente en Python; `TEXTOS_MOTIVO_RECHAZO` de
`infra/revision-worker/public/js/config.js` es su copia exacta y un test las compara. La marca
`INDICIO_REJECTION_REASON_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador (lección de
#567): `CONFIG.motivoRechazo.activo` y `EXIGIR_MOTIVO_RECHAZO_INDICIOS` del Worker son `true` solo
si hay marca y su huella es la de los textos de hoy (un test lo comprueba). El armado del
backoffice no consulta esta marca (lección «sin bloqueo», #682). Solo stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.indicio_review import INDICIO_REJECTION_REASONS
from parcel_intel.domain.public_card import TextValidation, banned_words_in

INDICIO_REJECTION_REASON_TEXTS: Final[dict[str, str]] = {
    "leyenda": "Motivo del rechazo",
    "ayuda": (
        "Elige el que mejor encaje. Solo se guarda el motivo de la lista, no se publica y sirve "
        "para contar los rechazos. Si ninguno encaja, elige «Otro» y explícalo en la nota."
    ),
    "obligatorio": "Para rechazar un indicio elige un motivo de la lista.",
    "motivo.cruce_de_cauce": "Cruce de río o arroyo",
    "motivo.via_o_carretera": "Va por una carretera o vial",
    "motivo.camino_desplazado": "Camino desplazado (la vía oficial está mal dibujada)",
    "motivo.tramos_solapados": "Tramos solapados o duplicados",
    "motivo.trozo_corto_o_artefacto": "Trozo corto o artefacto del método",
    "motivo.zona_edificada_o_urbana": "Zona edificada o urbana",
    "motivo.trazado_no_coincide": (
        "El trazado real no coincide con la vía y no sé por qué (para revisar a mano)"
    ),
    "motivo.otro": "Otro",
}
"""Todos los textos, por clave; todos entran en la huella. Las claves `motivo.<código>` son las
de `INDICIO_REJECTION_REASONS`, en su orden."""

INDICIO_REJECTION_REASON_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 25),
    validation_url="https://github.com/murcialito/paso-comun/issues/1047#issuecomment-8075698622",
    text_hash="c9ddc8f1e2327b32eeada72f176f291157db939d821e5c46fe9d342bc1d972f3",
)
"""Marca de aprobación del fundador de `INDICIO_REJECTION_REASON_TEXTS` (2026-12-25, comentario
de #1047). `CONFIG.motivoRechazo.activo` y `EXIGIR_MOTIVO_RECHAZO_INDICIOS` están en `true` solo
mientras su huella sea la de los textos de hoy."""


class IndicioRejectionReasonTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def indicio_rejection_reason_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{INDICIO_REJECTION_REASON_TEXTS[key]}"
        for key in sorted(INDICIO_REJECTION_REASON_TEXTS)
    )


def compute_indicio_rejection_reason_text_hash() -> str:
    return hashlib.sha256(
        indicio_rejection_reason_text_fingerprint().encode("utf-8")
    ).hexdigest()


def indicio_rejection_reason_text_problems() -> tuple[str, ...]:
    """Claves con una palabra vetada (`banned_words_in`) y motivos de la lista cerrada sin
    texto o textos de motivo que no están en la lista; nunca el texto."""
    problems = [
        f"{key}: texto con una palabra vetada"
        for key in sorted(INDICIO_REJECTION_REASON_TEXTS)
        if banned_words_in(INDICIO_REJECTION_REASON_TEXTS[key])
    ]
    expected = {f"motivo.{reason}" for reason in INDICIO_REJECTION_REASONS}
    found = {key for key in INDICIO_REJECTION_REASON_TEXTS if key.startswith("motivo.")}
    problems.extend(f"{key}: motivo sin texto" for key in sorted(expected - found))
    problems.extend(
        f"{key}: texto de un motivo que no está en la lista" for key in sorted(found - expected)
    )
    return tuple(problems)


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_indicio_rejection_reason_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`IndicioRejectionReasonTextsError` si los textos llevan una palabra vetada, no hay marca
    o su huella no es la de los textos. Sin argumento lee la marca del módulo al llamar (así un
    test puede sustituirla)."""
    problems = indicio_rejection_reason_text_problems()
    if problems:
        raise IndicioRejectionReasonTextsError(problems[0])
    mark = (
        INDICIO_REJECTION_REASON_TEXT_VALIDATION
        if isinstance(validation, _Current)
        else validation
    )
    if mark is None:
        raise IndicioRejectionReasonTextsError(
            "textos del motivo de rechazo sin marca de validación del fundador"
        )
    if mark.text_hash != compute_indicio_rejection_reason_text_hash():
        raise IndicioRejectionReasonTextsError(
            "textos del motivo de rechazo distintos de los aprobados: pide un visto bueno nuevo"
        )
