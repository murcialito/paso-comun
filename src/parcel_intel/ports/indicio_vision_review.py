from typing import Protocol

from parcel_intel.domain.llm_budget import TokenEstimate
from parcel_intel.domain.vision_review import (
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionReviewRequest,
)


class IndicioVisionReviewPort(Protocol):
    """Capacidad: responder a las preguntas cerradas de `preguntas_revision_ia@1` sobre un
    indicio a partir de sus imágenes y señales, con una sugerencia que opina y no decide
    (ADR 0174). Un método por capacidad, no un `complete()` genérico (ADR 0019): el proveedor
    vive en el adapter."""

    def identity(self) -> VisionReviewerIdentity: ...

    def estimate(self, request: VisionReviewRequest) -> TokenEstimate: ...

    def review(self, request: VisionReviewRequest) -> VisionReviewOutcome: ...
