"""Adapter de DeepSeek para la revisión con visión (ADR 0174). Reutiliza `client.py` y la
clave de `adapter.py`. Todo lo del proveedor (endpoint, prompt, precio, parseo) vive aquí."""

import base64
import os
from typing import Final

from parcel_intel.adapters.deepseek.adapter import MissingDeepSeekApiKeyError
from parcel_intel.adapters.deepseek.client import (
    CHAT_COMPLETIONS_URL,
    LlmHttpPoster,
    default_llm_http_poster,
)
from parcel_intel.adapters.deepseek.vision_parsing import parse_vision_review
from parcel_intel.domain.llm_budget import TokenEstimate, TokenPrice
from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    QUESTIONS,
    InvalidVisionReviewRequestError,
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionReviewRequest,
    outgoing_text_problem,
    request_sha256,
)

MODEL: Final = "deepseek-flash"
PROMPT_VERSION: Final = "prompt_revision_ia@1"
MAX_TOKENS: Final = 1200
TOKENS_PER_IMAGE: Final = (
    1024  # tope documentado por DeepSeek (api-docs.deepseek.com/guides/vision)
)

# Precio por millón de tokens a hora PUNTA (cota superior), verificado el 2026-12-25 en
# https://api-docs.deepseek.com/quick_start/pricing. Se vuelve a verificar con el CA8.
PRICES: Final = {
    "deepseek-flash": TokenPrice(input_per_million_usd=0.30, output_per_million_usd=1.20)
}

SYSTEM_PROMPT: Final = """\
Eres un asistente que mira recortes de ortofoto con una línea roja que marca un tramo de camino \
y responde a preguntas cerradas. Tú opinas y no decides: una persona revisará tu respuesta. \
Responde solo con lo que ves en las imágenes y en las señales dadas; si no se puede saber, \
di no_se_puede_saber. No uses ni pidas nombres de personas.

Devuelve EXCLUSIVAMENTE un objeto JSON con esta forma, sin texto adicional:
{"respuestas": {"<clave>": {"valor": "<valor permitido>",
                           "justificacion": "<1 a 300 caracteres>"}, ...},
 "sugerencia": "parece_rechazable" | "parece_aprobable" | "no_concluyente",
 "justificacion": "<hasta 500 caracteres>"}
Incluye exactamente una respuesta por cada pregunta, con su clave y uno de sus valores \
permitidos."""


def _questions_text() -> str:
    return "\n".join(f"- {q.key}: {q.text} Valores: {', '.join(q.values)}" for q in QUESTIONS)


def _text_blocks(request: VisionReviewRequest) -> list[str]:
    context = (
        "\n".join(f"{signal}: {value}" for signal, value in request.context) or "(sin señales)"
    )
    head = f"Señales del tramo:\n{context}\n\nPreguntas:\n{_questions_text()}"
    blocks = [head] + [f"Ventana {i.slot}, vuelo {i.period}" for i in request.images]
    for block in [SYSTEM_PROMPT, *blocks]:
        if outgoing_text_problem(block) is not None:
            raise InvalidVisionReviewRequestError("texto_con_forma_prohibida")
    return blocks


def _cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    price = PRICES[MODEL]
    return (
        prompt_tokens * price.input_per_million_usd
        + completion_tokens * price.output_per_million_usd
    ) / 1_000_000


class DeepSeekVisionAdapter:
    """Implementa `IndicioVisionReviewPort` contra `deepseek-flash`. No se instancia sin pasar
    por `GuardedIndicioVisionReviewer` (tope de gasto) en el composition root."""

    def __init__(
        self,
        http_post: LlmHttpPoster = default_llm_http_poster,
        api_key: str | None = None,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise MissingDeepSeekApiKeyError
        self._api_key = key
        self._http_post = http_post

    def identity(self) -> VisionReviewerIdentity:
        return VisionReviewerIdentity(MODEL, PROMPT_VERSION)

    def estimate(self, request: VisionReviewRequest) -> TokenEstimate:
        text_bytes = sum(len(t.encode("utf-8")) for t in [SYSTEM_PROMPT, *_text_blocks(request)])
        return TokenEstimate(
            prompt_tokens=TOKENS_PER_IMAGE * len(request.images) + text_bytes,
            completion_tokens=MAX_TOKENS,
            price=PRICES[MODEL],
        )

    def review(self, request: VisionReviewRequest) -> VisionReviewOutcome:
        blocks = _text_blocks(request)
        content: list[dict[str, object]] = [{"type": "text", "text": blocks[0]}]
        for image, label in zip(request.images, blocks[1:], strict=True):
            encoded = base64.b64encode(image.jpeg).decode("ascii")
            content.append({"type": "text", "text": label})
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
            )
        json_body: dict[str, object] = {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        response = self._http_post(CHAT_COMPLETIONS_URL, headers, json_body)

        choices = response["choices"]
        assert isinstance(choices, list)
        message_content = choices[0]["message"]["content"]
        assert isinstance(message_content, str)
        usage_raw = response["usage"]
        assert isinstance(usage_raw, dict)
        prompt_tokens = int(usage_raw["prompt_tokens"])
        completion_tokens = int(usage_raw["completion_tokens"])
        usage = LlmUsage(
            MODEL, prompt_tokens, completion_tokens, _cost_usd(prompt_tokens, completion_tokens)
        )
        identity = self.identity()
        return parse_vision_review(
            message_content, usage, identity, request_sha256(identity, request)
        )
