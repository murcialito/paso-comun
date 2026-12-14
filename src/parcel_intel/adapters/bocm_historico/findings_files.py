"""Lee `curated/bocm_historico/hallazgos.json` (formato `bocm_hallazgos@1`, ADR 0141 §8)."""

import json
from pathlib import Path

from parcel_intel.ports.bocm_historic import HistoricFindingsFileError

DEFAULT_FINDINGS_PATH = Path("curated/bocm_historico/hallazgos.json")


class JsonHistoricFindingsFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> object:
        if not self._path.is_file():
            raise HistoricFindingsFileError(f"no existe {self._path}")
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HistoricFindingsFileError(
                f"{self._path} no es JSON en UTF-8 ({type(exc).__name__})"
            ) from None
