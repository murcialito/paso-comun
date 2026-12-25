import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    MAX_ANSWER_JUSTIFICATION,
    MAX_GENERAL_JUSTIFICATION,
    QUESTIONS,
    VisionAnswer,
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionSuggestion,
)
from parcel_intel.ports.errors import InvalidLlmVisionReviewError

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class _AnswerSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valor: str
    justificacion: str = Field(min_length=1, max_length=MAX_ANSWER_JUSTIFICATION)


class _ReviewSchema(BaseModel):
    """Esquema estricto de la respuesta: una clave de más o de menos la invalida."""

    model_config = ConfigDict(extra="forbid")

    respuestas: dict[str, _AnswerSchema]
    sugerencia: VisionSuggestion
    justificacion: str = Field(max_length=MAX_GENERAL_JUSTIFICATION)


def parse_vision_review(
    content: str,
    usage: LlmUsage,
    identity: VisionReviewerIdentity,
    request_sha256: str,
) -> VisionReviewOutcome:
    """Valida la respuesta cruda. Cualquier fallo lanza `InvalidLlmVisionReviewError(usage)`,
    sin la respuesta, para que el envoltorio registre el coste (se pagó)."""
    text = content.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        schema = _ReviewSchema.model_validate_json(text)
        if set(schema.respuestas) != {q.key for q in QUESTIONS}:
            raise ValueError("preguntas")
        answers = tuple(
            VisionAnswer(
                q.key, schema.respuestas[q.key].valor, schema.respuestas[q.key].justificacion
            )
            for q in QUESTIONS
        )
        return VisionReviewOutcome(
            answers=answers,
            suggestion=schema.sugerencia,
            justification=schema.justificacion,
            usage=usage,
            identity=identity,
            request_sha256=request_sha256,
            from_cache=False,
        )
    except (ValidationError, ValueError):
        raise InvalidLlmVisionReviewError(usage) from None
