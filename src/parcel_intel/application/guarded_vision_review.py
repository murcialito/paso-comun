"""Envoltorio de la revisión con visión: interruptor, caché, tope de gasto y registro --
historia #1053, ADR 0174. Es la única forma de llamar al proveedor."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Literal

from parcel_intel.domain.ai_settings import AiOff
from parcel_intel.domain.llm_budget import (
    LlmUsageEntry,
    LlmUsageEvent,
    TokenEstimate,
    budget_check,
    max_cost_usd,
)
from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionReviewRequest,
    request_sha256,
)
from parcel_intel.ports.ai_settings import AiSettingsSource
from parcel_intel.ports.errors import (
    AiSpendingCapReachedError,
    AiSwitchedOffError,
    InvalidLlmVisionReviewError,
)
from parcel_intel.ports.indicio_vision_review import IndicioVisionReviewPort
from parcel_intel.ports.llm_usage_log import LlmUsageLog
from parcel_intel.ports.vision_review_cache import VisionReviewCache


class GuardedIndicioVisionReviewer:
    """Implementa `IndicioVisionReviewPort` sobre otro. Orden: interruptor, caché, tope y
    llamada. El gasto de la pasada lo lleva esta instancia; el total, el registro."""

    def __init__(
        self,
        inner: IndicioVisionReviewPort,
        settings: AiSettingsSource,
        log: LlmUsageLog,
        cache: VisionReviewCache,
        clock: Callable[[], datetime],
        use: str,
    ) -> None:
        self._inner = inner
        self._settings = settings
        self._log = log
        self._cache = cache
        self._clock = clock
        self._use = use
        self._spent_run = 0.0

    def identity(self) -> VisionReviewerIdentity:
        return self._inner.identity()

    def estimate(self, request: VisionReviewRequest) -> TokenEstimate:
        return self._inner.estimate(request)

    def _entry(
        self,
        event: LlmUsageEvent,
        sha: str,
        usage: LlmUsage | None,
        cap: Literal["pasada", "total"] | None = None,
    ) -> LlmUsageEntry:
        identity = self._inner.identity()
        return LlmUsageEntry(
            event=event,
            use=self._use,
            model=identity.model,
            prompt_version=identity.prompt_version,
            request_sha256=sha,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            cost_usd=usage.cost_usd if usage else 0.0,
            at=self._clock(),
            cap=cap,
        )

    def review(self, request: VisionReviewRequest) -> VisionReviewOutcome:
        settings = self._settings.settings()
        if isinstance(settings, AiOff):
            raise AiSwitchedOffError(settings.reason)
        sha = request_sha256(self._inner.identity(), request)

        cached = self._cache.get(sha)
        if cached is not None:
            free = LlmUsage(cached.usage.model, 0, 0, 0.0)
            self._log.append(self._entry("cache", sha, None))
            return replace(cached, usage=free, from_cache=True)

        max_cost = max_cost_usd(self._inner.estimate(request))
        verdict = budget_check(self._spent_run, self._log.spent_usd(), max_cost, settings)
        if verdict != "ok":
            cap: Literal["pasada", "total"] = "pasada" if verdict == "tope_pasada" else "total"
            self._log.append(self._entry("tope_alcanzado", sha, None, cap))
            raise AiSpendingCapReachedError(cap)

        try:
            outcome = self._inner.review(request)
        except InvalidLlmVisionReviewError as error:
            self._spent_run += error.usage.cost_usd
            self._log.append(self._entry("respuesta_invalida", sha, error.usage))
            raise
        self._spent_run += outcome.usage.cost_usd
        self._log.append(self._entry("llamada", sha, outcome.usage))
        self._cache.put(replace(outcome, from_cache=False))
        return outcome
