from datetime import datetime

import pytest

from parcel_intel.domain.ai_settings import AiSettings
from parcel_intel.domain.llm_budget import (
    LlmUsageEntry,
    TokenEstimate,
    TokenPrice,
    budget_check,
    max_cost_usd,
)

SETTINGS = AiSettings(True, "deepseek", "m", 2.0, 10.0)


def test_max_cost_usd() -> None:
    estimate = TokenEstimate(1_000_000, 500_000, TokenPrice(0.30, 1.20))
    assert max_cost_usd(estimate) == pytest.approx(0.9)


def test_budget_check_para_si_se_pasa_y_no_si_se_iguala() -> None:
    assert budget_check(0.0, 0.0, 2.0, SETTINGS) == "ok"
    assert budget_check(1.5, 1.5, 0.6, SETTINGS) == "tope_pasada"
    assert budget_check(0.0, 9.5, 0.6, SETTINGS) == "tope_total"


def test_la_entrada_exige_zona_horaria() -> None:
    with pytest.raises(ValueError):
        LlmUsageEntry("llamada", "u", "m", "p", "0" * 64, 1, 1, 0.0, datetime(2026, 1, 1))
