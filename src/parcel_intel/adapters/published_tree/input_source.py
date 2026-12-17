"""`PublicationInputSource` sobre `<entradas>/<ine>/` (espejo de `data/derived/`, historia #831)."""

import hashlib
import json
from pathlib import Path

from parcel_intel.domain.republication import (
    MANIFEST_NAME,
    PublicationInputError,
    PublicationInputManifest,
    required_input_members,
)


class FilePublicationInputSource:
    def __init__(self, root: Path) -> None:
        self._root = root

    def manifest(self, municipality_code: str) -> PublicationInputManifest | None:
        path = self._root / municipality_code / MANIFEST_NAME
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_bytes())
        except (ValueError, UnicodeDecodeError):
            raise PublicationInputError("manifiesto de entrada no válido") from None
        return PublicationInputManifest.from_mapping(data)

    def missing_members(self, municipality_code: str) -> tuple[str, ...]:
        manifest = self.manifest(municipality_code)
        if manifest is None:
            return ()
        listed = {path: (sha, size) for path, sha, size in manifest.members}
        missing = [m for m in required_input_members(municipality_code) if m not in listed]
        base = self._root / municipality_code
        for member, (sha, size) in sorted(listed.items()):
            path = base / member
            if not path.is_file() or path.is_symlink():
                missing.append(member)
                continue
            data = path.read_bytes()
            if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                missing.append(member)
        return tuple(sorted(set(missing)))
