"""Lectura local de la entrada de publicación (historia #830, ADR 0146): `data/derived/`,
`site/datos` y la caché `data/raw/ign_planimetrias`. Sin red; solo ficheros regulares."""

import hashlib
import shutil
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.republication import PUBLICATION_INPUT_MEMBERS, published_paths


class LocalPublicationInputFiles:
    def __init__(self, derived_root: Path, published_root: Path, historic_root: Path) -> None:
        self._derived = derived_root
        self._published = published_root
        self._historic = historic_root

    def present_members(self, municipality_code: str) -> tuple[str, ...]:
        return tuple(
            member
            for member in PUBLICATION_INPUT_MEMBERS(municipality_code)
            if self._is_file(self._derived / member)
        )

    def copy_members(
        self, municipality_code: str, members: tuple[str, ...], target: Path
    ) -> tuple[tuple[str, str, int], ...]:
        allowed = set(PUBLICATION_INPUT_MEMBERS(municipality_code))
        copied: list[tuple[str, str, int]] = []
        for member in sorted(members):
            if member not in allowed:
                raise OSError("miembro no contemplado")
            destination = target / member
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self._derived / member, destination)
            data = destination.read_bytes()
            copied.append((member, hashlib.sha256(data).hexdigest(), len(data)))
        return tuple(copied)

    def published_files(self, municipality_code: str) -> Mapping[str, bytes | None]:
        return {
            path: (
                (self._published / path).read_bytes()
                if self._is_file(self._published / path)
                else None
            )
            for path in published_paths(municipality_code)
        }

    def historic_file_count(self) -> int:
        if not self._historic.is_dir():
            return 0
        return sum(1 for p in self._historic.rglob("*") if self._is_file(p))

    @staticmethod
    def _is_file(path: Path) -> bool:
        return path.is_file() and not path.is_symlink()
