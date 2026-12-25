"""Tope de gasto de las llamadas a un LLM y su registro -- historia #1053, ADR 0172. Solo stdlib."""

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from parcel_intel.domain.ai_settings import AiSettings

LlmUsageEvent = Literal["llamada", "cache", "tope_alcanzado", "respuesta_invalida"]
LLM_USAGE_EVENTS: Final = ("llamada", "cache", "tope_alcanzado", "respuesta_invalida")
BudgetVerdict = Literal["ok", "tope_pasada", "tope_total"]


@dataclass(frozen=True)
class TokenPrice:
    """Precio en USD por millón de tokens. Siempre el de hora punta: una cota superior."""

    input_per_million_usd: float
    output_per_million_usd: float


@dataclass(frozen=True)
class TokenEstimate:
    """Cota superior de los tokens de una petición y el precio con el que se cobra."""

    prompt_tokens: int
    completion_tokens: int
    price: TokenPrice


@dataclass(frozen=True)
class LlmUsageEntry:
    """Una línea del registro de consumo. Nunca lleva imágenes, textos ni respuestas."""

    event: LlmUsageEvent
    use: str
    model: str
    prompt_version: str
    request_sha256: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    at: datetime
    cap: Literal["pasada", "total"] | None = None

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("la fecha del registro de consumo lleva zona horaria")


def max_cost_usd(estimate: TokenEstimate) -> float:
    price = estimate.price
    return (
        estimate.prompt_tokens * price.input_per_million_usd
        + estimate.completion_tokens * price.output_per_million_usd
    ) / 1_000_000


def budget_check(
    spent_run: float, spent_total: float, max_cost: float, settings: AiSettings
) -> BudgetVerdict:
    """Para si lo gastado más el máximo de esta petición pasa el tope. La pasada se mira primero."""
    if spent_run + max_cost > settings.cap_per_run_usd:
        return "tope_pasada"
    if spent_total + max_cost > settings.cap_total_usd:
        return "tope_total"
    return "ok"
