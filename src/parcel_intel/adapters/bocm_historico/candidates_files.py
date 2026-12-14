"""Escribe `data/derived/bocm_historico/candidatas.jsonl`: referencias y etiquetas, sin texto."""

import json
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.bocm_historico._atomic import write_replacing
from parcel_intel.domain.bocm_historic import PageCandidate

DEFAULT_CANDIDATES_PATH = Path("data/derived/bocm_historico/candidatas.jsonl")


class JsonlPageCandidateFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, candidates: Sequence[PageCandidate]) -> Path:
        lines = [
            json.dumps(
                {
                    "parte": c.part_id,
                    "pagina": c.page,
                    "url": c.pdf_url,
                    "municipios": list(c.municipalities),
                    "terminos_via": list(c.trail_terms),
                    "terminos_acto": list(c.act_terms),
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
            for c in candidates
        ]
        write_replacing(self._path, "".join(lines).encode("utf-8"))
        return self._path
