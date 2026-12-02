"""Lista de moderadoras de `curated/avisos/moderadoras.json` (historia #428, ADR 0099)."""

from pathlib import Path

from parcel_intel.domain.notice_moderation import ModeratorRoster, RosterError, parse_roster


class CuratedModeratorRoster:
    def __init__(self, path: Path = Path("curated/avisos/moderadoras.json")) -> None:
        self._path = path

    def read(self) -> ModeratorRoster:
        try:
            raw = self._path.read_bytes()
        except OSError:
            raise RosterError("moderadoras.json: no se puede leer el fichero.") from None
        return parse_roster(raw)
