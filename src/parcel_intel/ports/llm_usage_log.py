from typing import Protocol

from parcel_intel.domain.llm_budget import LlmUsageEntry


class LlmUsageLog(Protocol):
    """Capacidad: registro de solo añadir del consumo de un LLM (ADR 0172). Nunca guarda
    imágenes, prompts ni respuestas."""

    def append(self, entry: LlmUsageEntry) -> None: ...

    def spent_usd(self) -> float:
        """Suma del coste de todo el registro."""
        ...
