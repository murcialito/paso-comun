from typing import Protocol

from parcel_intel.domain.ai_settings import AiOff, AiSettings


class AiSettingsSource(Protocol):
    """Capacidad: leer los ajustes y el interruptor único de la capa de IA (ADR 0172). Falla
    cerrado: un origen ausente o inválido devuelve `AiOff`, nunca lanza."""

    def settings(self) -> AiSettings | AiOff: ...
