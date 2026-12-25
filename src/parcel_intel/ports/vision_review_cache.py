from typing import Protocol

from parcel_intel.domain.vision_review import VisionReviewOutcome


class VisionReviewCache(Protocol):
    """Capacidad: guardar y recuperar respuestas por `request_sha256`, para reproducir un
    informe sin pagar otra vez (ADR 0172). Una entrada ilegible equivale a ausente."""

    def get(self, request_sha256: str) -> VisionReviewOutcome | None: ...

    def put(self, outcome: VisionReviewOutcome) -> None: ...
