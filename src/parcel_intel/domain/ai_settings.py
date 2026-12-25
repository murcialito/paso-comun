"""Ajustes de la capa de IA y su interruptor único -- historia #1053, ADR 0174. Solo stdlib.

El fichero `config/ia.json` (`ajustes_ia@1`) es el único sitio donde se enciende o apaga todo uso
de un LLM con visión. Falla cerrado: ausente o inválido equivale a apagado.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

AI_SETTINGS_FORMAT: Final = "ajustes_ia@1"
AI_SETTINGS_KEYS: Final = frozenset(
    {"formato", "activa", "proveedor", "modelo", "tope_usd_pasada", "tope_usd_total"}
)
AiOffReason = Literal["apagada", "sin_fichero", "fichero_invalido"]


@dataclass(frozen=True)
class AiSettings:
    active: bool
    provider: Literal["deepseek"]
    model: str
    cap_per_run_usd: float
    cap_total_usd: float


@dataclass(frozen=True)
class AiOff:
    """La capa de IA no se puede usar, con un motivo fijo (nunca el valor leído)."""

    reason: AiOffReason


def _positive_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) and number > 0 else None


def parse_ai_settings(raw: Mapping[str, object]) -> AiSettings | AiOff:
    """`AiSettings` si el fichero es válido y está encendido; `AiOff` en cualquier otro caso."""
    if set(raw) != AI_SETTINGS_KEYS or raw["formato"] != AI_SETTINGS_FORMAT:
        return AiOff("fichero_invalido")
    active = raw["activa"]
    model = raw["modelo"]
    cap_run = _positive_number(raw["tope_usd_pasada"])
    cap_total = _positive_number(raw["tope_usd_total"])
    if (
        not isinstance(active, bool)
        or raw["proveedor"] != "deepseek"
        or not isinstance(model, str)
        or not model.strip()
        or cap_run is None
        or cap_total is None
    ):
        return AiOff("fichero_invalido")
    if not active:
        return AiOff("apagada")
    return AiSettings(True, "deepseek", model, cap_run, cap_total)
