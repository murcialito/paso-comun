import json
from pathlib import Path

from parcel_intel.domain.ai_settings import AiOff, AiSettings, parse_ai_settings


class JsonAiSettingsSource:
    """Lee `config/ia.json` (`ajustes_ia@1`). Falla cerrado: ausente o ilegible es `AiOff`."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def settings(self) -> AiSettings | AiOff:
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return AiOff("sin_fichero")
        except (OSError, UnicodeDecodeError):
            return AiOff("fichero_invalido")
        try:
            raw = json.loads(text)
        except ValueError:
            return AiOff("fichero_invalido")
        if not isinstance(raw, dict):
            return AiOff("fichero_invalido")
        return parse_ai_settings(raw)
