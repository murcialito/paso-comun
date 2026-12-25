import json
from pathlib import Path

from parcel_intel.domain.llm_budget import LLM_USAGE_EVENTS, LlmUsageEntry


class CorruptLlmUsageLogError(Exception):
    """Una línea del registro de consumo no se puede leer: se para, no se adivina el gasto."""


class JsonlLlmUsageLog:
    """Registro de solo añadir en `data/derived/ia/consumo.jsonl`. Nunca guarda imágenes,
    prompts ni respuestas (ADR 0174)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def append(self, entry: LlmUsageEntry) -> None:
        line = {
            "evento": entry.event,
            "uso": entry.use,
            "modelo": entry.model,
            "version_prompt": entry.prompt_version,
            "request_sha256": entry.request_sha256,
            "tokens_entrada": entry.prompt_tokens,
            "tokens_salida": entry.completion_tokens,
            "coste_usd": entry.cost_usd,
            "fecha": entry.at.isoformat(),
        }
        if entry.cap is not None:
            line["tope"] = entry.cap
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")

    def spent_usd(self) -> float:
        if not self._path.exists():
            return 0.0
        total = 0.0
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                cost = data["coste_usd"]
                if data["evento"] not in LLM_USAGE_EVENTS or isinstance(cost, bool):
                    raise ValueError
                total += float(cost)
            except (ValueError, KeyError, TypeError) as error:
                raise CorruptLlmUsageLogError from error
        return total
