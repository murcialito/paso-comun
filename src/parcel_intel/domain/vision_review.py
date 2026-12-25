"""Revisión de un indicio por un modelo con visión: petición, preguntas y respuesta --
historia #1053, ADR 0172. Solo stdlib.

Todo lo que puede salir hacia un tercero se valida aquí: la lista blanca de vuelos
(`VISION_REVIEW_VINTAGES`), los pares señal/valor y la barrera de texto
(`outgoing_text_problem`).
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import InitVar, dataclass
from typing import Final, Literal

from parcel_intel.domain.comparison_image import FLIGHTS, RECENT_FLIGHT_YEAR
from parcel_intel.domain.orthophoto import HistoricalVintage
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.rule import LlmUsage

QUESTIONS_VERSION: Final = "preguntas_revision_ia@1"
VISION_REVIEW_VINTAGES: Final[tuple[HistoricalVintage, ...]] = (RECENT_FLIGHT_YEAR, "AMS_1956-1957")
"""Lista blanca de lo que puede salir hacia un tercero: ortofotos CC BY 4.0 del IGN. La IDEM
(`CM_*`), Street View, Bing y Google no entran."""
MAX_IMAGES: Final = 8
MAX_ANSWER_JUSTIFICATION = 300
MAX_GENERAL_JUSTIFICATION = 500
VisionSuggestion = Literal["parece_rechazable", "parece_aprobable", "no_concluyente"]
SUGGESTIONS: Final = ("parece_rechazable", "parece_aprobable", "no_concluyente")

_TRI = ("si", "no", "no_se_puede_saber")
_SLOT = re.compile(r"[0-9a-z_]{1,16}")
_HEX16 = re.compile(r"[0-9a-f]{16}")
_TI = re.compile(r"\bti-", re.IGNORECASE)
_BIG_INTEGER = re.compile(r"\d{6,}")
_LONG_DECIMAL = re.compile(r"\d[.,]\d{3,}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class VisionQuestion:
    key: str
    text: str
    values: tuple[str, ...]


QUESTIONS: Final = (
    VisionQuestion(
        "se_ve_camino",
        "¿Se ve un camino, senda o rodada sobre la línea roja en la ortofoto reciente?",
        _TRI,
    ),
    VisionQuestion(
        "camino_en_1956",
        "¿Se ve un camino sobre la línea en el vuelo de 1956-1957?",
        _TRI,
    ),
    VisionQuestion(
        "va_por_vial", "¿La línea va sobre una carretera, calle o vial asfaltado?", _TRI
    ),
    VisionQuestion("cruza_cauce", "¿La línea cruza un río, arroyo o cauce?", _TRI),
    VisionQuestion(
        "paso_sobre_cauce",
        "Si cruza un cauce, ¿se ve un puente o un vado?",
        ("si", "no", "no_aplica", "no_se_puede_saber"),
    ),
    VisionQuestion(
        "relacion_infraestructura",
        "Respecto a una carretera, autovía o ferrocarril cercanos, la línea…",
        ("la_cruza", "va_paralela", "ninguna_cerca", "no_se_puede_saber"),
    ),
    VisionQuestion(
        "ocupacion_visible",
        "¿Hay cultivo, vallado, edificación u otra ocupación sobre la línea?",
        _TRI,
    ),
    VisionQuestion("zona_edificada", "¿La línea va por zona urbana o edificada?", _TRI),
)
QUESTION_BY_KEY: Final = {q.key: q for q in QUESTIONS}


def outgoing_text_problem(text: str) -> str | None:
    """Motivo fijo (nunca el texto) por el que un texto no puede salir hacia un tercero, o None.

    Rechaza formas de referencia catastral o de localizador de parcela, de `tramo_id`
    (16 hexadecimales), de identificador `ti-` y de coordenadas (decimales largos o enteros de
    seis cifras o más)."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        return "referencia_catastral"
    if _HEX16.search(text):
        return "identificador_de_tramo"
    if _TI.search(text):
        return "identificador_ti"
    if _BIG_INTEGER.search(text) or _LONG_DECIMAL.search(text):
        return "coordenadas"
    return None


class InvalidVisionReviewRequestError(Exception):
    """La petición no cumple la lista blanca de lo que puede salir. Texto fijo, sin el valor."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Petición de revisión con visión no permitida: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class VisionReviewerIdentity:
    model: str
    prompt_version: str


@dataclass(frozen=True)
class VisionImage:
    slot: str
    period: str
    vintage: HistoricalVintage
    jpeg: bytes

    def __post_init__(self) -> None:
        if self.vintage not in VISION_REVIEW_VINTAGES or self.vintage not in FLIGHTS:
            raise InvalidVisionReviewRequestError("vuelo_fuera_de_la_lista_blanca")
        if self.period != FLIGHTS[self.vintage].period:
            raise InvalidVisionReviewRequestError("periodo_distinto_del_vuelo")
        if not _SLOT.fullmatch(self.slot):
            raise InvalidVisionReviewRequestError("ventana_invalida")
        if not self.jpeg:
            raise InvalidVisionReviewRequestError("imagen_vacia")


@dataclass(frozen=True)
class VisionReviewRequest:
    """Imágenes y pares (señal, valor). `allowed_context` (señal -> valores permitidos) lo da
    quien construye la petición y solo se usa para validar."""

    images: tuple[VisionImage, ...]
    context: tuple[tuple[str, str], ...]
    allowed_context: InitVar[Mapping[str, tuple[str, ...]]]

    def __post_init__(self, allowed_context: Mapping[str, tuple[str, ...]]) -> None:
        if not 1 <= len(self.images) <= MAX_IMAGES:
            raise InvalidVisionReviewRequestError("numero_de_imagenes")
        for signal, value in self.context:
            if signal not in allowed_context or value not in allowed_context[signal]:
                raise InvalidVisionReviewRequestError("par_fuera_del_catalogo")
            if outgoing_text_problem(f"{signal} {value}") is not None:
                raise InvalidVisionReviewRequestError("texto_con_forma_prohibida")


@dataclass(frozen=True)
class VisionAnswer:
    key: str
    value: str
    justification: str

    def __post_init__(self) -> None:
        question = QUESTION_BY_KEY.get(self.key)
        if question is None or self.value not in question.values:
            raise ValueError("respuesta fuera del catálogo de preguntas")
        if not 1 <= len(self.justification) <= MAX_ANSWER_JUSTIFICATION:
            raise ValueError("justificación fuera de rango")


@dataclass(frozen=True)
class VisionReviewOutcome:
    answers: tuple[VisionAnswer, ...]
    suggestion: VisionSuggestion
    justification: str
    usage: LlmUsage
    identity: VisionReviewerIdentity
    request_sha256: str
    from_cache: bool

    def __post_init__(self) -> None:
        if tuple(a.key for a in self.answers) != tuple(q.key for q in QUESTIONS):
            raise ValueError("una respuesta por pregunta del catálogo, en su orden")
        if self.suggestion not in SUGGESTIONS:
            raise ValueError("sugerencia fuera de la lista")
        if len(self.justification) > MAX_GENERAL_JUSTIFICATION:
            raise ValueError("justificación general demasiado larga")
        if not _SHA256.fullmatch(self.request_sha256):
            raise ValueError("huella de petición inválida")


def is_request_sha256(text: str) -> bool:
    return _SHA256.fullmatch(text) is not None


def request_sha256(identity: VisionReviewerIdentity, request: VisionReviewRequest) -> str:
    """sha256 del JSON canónico de modelo, versión de prompt, versión de preguntas, cada imagen
    (ventana, periodo y sha256 del JPEG, en orden) y el contexto."""
    canonical = json.dumps(
        {
            "modelo": identity.model,
            "prompt": identity.prompt_version,
            "preguntas": QUESTIONS_VERSION,
            "imagenes": [
                [i.slot, i.period, hashlib.sha256(i.jpeg).hexdigest()] for i in request.images
            ],
            "contexto": [list(pair) for pair in request.context],
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
