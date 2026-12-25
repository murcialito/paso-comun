"""El envoltorio se prueba en profundidad en tests/acceptance/test_historia_1053.py (CA1, CA2,
CA4, CA5); aquí, el orden interruptor-caché-tope."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.ai_settings.json_reader import JsonAiSettingsSource
from parcel_intel.adapters.llm_usage.jsonl_log import JsonlLlmUsageLog
from parcel_intel.adapters.llm_usage.response_cache import JsonVisionReviewCache
from parcel_intel.application.guarded_vision_review import GuardedIndicioVisionReviewer
from parcel_intel.domain.llm_budget import TokenEstimate, TokenPrice
from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    QUESTIONS,
    VisionAnswer,
    VisionImage,
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionReviewRequest,
    request_sha256,
)
from parcel_intel.ports.errors import AiSpendingCapReachedError


class _Inner:
    def __init__(self) -> None:
        self.calls = 0

    def identity(self) -> VisionReviewerIdentity:
        return VisionReviewerIdentity("m", "p@1")

    def estimate(self, request: VisionReviewRequest) -> TokenEstimate:
        return TokenEstimate(1_000_000, 0, TokenPrice(1.0, 1.0))

    def review(self, request: VisionReviewRequest) -> VisionReviewOutcome:
        self.calls += 1
        identity = self.identity()
        return VisionReviewOutcome(
            tuple(VisionAnswer(q.key, q.values[0], "ok") for q in QUESTIONS),
            "no_concluyente",
            "",
            LlmUsage("m", 1, 1, 0.9),
            identity,
            request_sha256(identity, request),
            False,
        )


def test_el_gasto_de_la_pasada_se_acumula_y_la_segunda_peticion_distinta_para(
    tmp_path: Path,
) -> None:
    ajustes = tmp_path / "ia.json"
    ajustes.write_text(
        json.dumps(
            {
                "formato": "ajustes_ia@1",
                "activa": True,
                "proveedor": "deepseek",
                "modelo": "m",
                "tope_usd_pasada": 1.5,
                "tope_usd_total": 10.0,
            }
        ),
        encoding="utf-8",
    )
    inner = _Inner()
    guard = GuardedIndicioVisionReviewer(
        inner,
        JsonAiSettingsSource(ajustes),
        JsonlLlmUsageLog(tmp_path / "c.jsonl"),
        JsonVisionReviewCache(tmp_path / "r"),
        lambda: datetime(2026, 12, 25, tzinfo=UTC),
        "t",
    )

    def request(b: bytes) -> VisionReviewRequest:
        return VisionReviewRequest((VisionImage("1", "2023", 2023, b),), (), {})

    guard.review(request(b"a"))
    with pytest.raises(AiSpendingCapReachedError):
        guard.review(request(b"b"))
    assert inner.calls == 1
