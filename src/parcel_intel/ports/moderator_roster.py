"""Puerto de la lista de moderadoras (historia #428, ADR 0099)."""

from typing import Protocol

from parcel_intel.domain.notice_moderation import ModeratorRoster


class ModeratorRosterSource(Protocol):
    def read(self) -> ModeratorRoster:
        """`RosterError` (dominio) si falta o no vale."""
        ...
