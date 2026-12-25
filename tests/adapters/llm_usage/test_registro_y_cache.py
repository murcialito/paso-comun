from datetime import UTC, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.llm_usage.jsonl_log import CorruptLlmUsageLogError, JsonlLlmUsageLog
from parcel_intel.adapters.llm_usage.response_cache import JsonVisionReviewCache
from parcel_intel.domain.llm_budget import LlmUsageEntry


def test_el_registro_suma_y_una_linea_rota_para(tmp_path: Path) -> None:
    log = JsonlLlmUsageLog(tmp_path / "a" / "c.jsonl")
    assert log.spent_usd() == 0.0
    at = datetime(2026, 12, 25, tzinfo=UTC)
    log.append(LlmUsageEntry("llamada", "u", "m", "p", "0" * 64, 1, 2, 0.25, at))
    log.append(LlmUsageEntry("cache", "u", "m", "p", "0" * 64, 0, 0, 0.0, at))
    assert log.spent_usd() == 0.25
    with (tmp_path / "a" / "c.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("no json\n")
    with pytest.raises(CorruptLlmUsageLogError):
        log.spent_usd()


def test_la_cache_ignora_huellas_raras_y_entradas_rotas(tmp_path: Path) -> None:
    cache = JsonVisionReviewCache(tmp_path)
    assert cache.get("../../x") is None
    (tmp_path / f"{'a' * 64}.json").write_text("{", encoding="utf-8")
    assert cache.get("a" * 64) is None
