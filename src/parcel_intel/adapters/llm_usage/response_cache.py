import json
import os
import tempfile
from pathlib import Path

from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    VisionAnswer,
    VisionReviewerIdentity,
    VisionReviewOutcome,
    is_request_sha256,
)


class JsonVisionReviewCache:
    """Respuestas en `data/derived/ia/respuestas/<sha>.json`, con escritura atómica y
    validación al leer (ADR 0172). Una entrada ilegible equivale a ausente."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def get(self, request_sha256: str) -> VisionReviewOutcome | None:
        if not is_request_sha256(request_sha256):
            return None
        path = self._dir / f"{request_sha256}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            usage = data["uso"]
            outcome = VisionReviewOutcome(
                answers=tuple(
                    VisionAnswer(a["clave"], a["valor"], a["justificacion"])
                    for a in data["respuestas"]
                ),
                suggestion=data["sugerencia"],
                justification=data["justificacion"],
                usage=LlmUsage(
                    str(usage["modelo"]),
                    int(usage["tokens_entrada"]),
                    int(usage["tokens_salida"]),
                    float(usage["coste_usd"]),
                ),
                identity=VisionReviewerIdentity(str(data["modelo"]), str(data["version_prompt"])),
                request_sha256=str(data["request_sha256"]),
                from_cache=False,
            )
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return outcome if outcome.request_sha256 == request_sha256 else None

    def put(self, outcome: VisionReviewOutcome) -> None:
        data = {
            "request_sha256": outcome.request_sha256,
            "modelo": outcome.identity.model,
            "version_prompt": outcome.identity.prompt_version,
            "sugerencia": outcome.suggestion,
            "justificacion": outcome.justification,
            "respuestas": [
                {"clave": a.key, "valor": a.value, "justificacion": a.justification}
                for a in outcome.answers
            ],
            "uso": {
                "modelo": outcome.usage.model,
                "tokens_entrada": outcome.usage.prompt_tokens,
                "tokens_salida": outcome.usage.completion_tokens,
                "coste_usd": outcome.usage.cost_usd,
            },
        }
        self._dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, sort_keys=True, ensure_ascii=False, indent=2)
            os.replace(tmp, self._dir / f"{outcome.request_sha256}.json")
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
