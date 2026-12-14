"""Escritura atómica que nunca sobrescribe (temporal + `os.replace`)."""

import os
import tempfile
from pathlib import Path

from parcel_intel.ports.bocm_historic import HistoricBulletinCacheError


def write_new(path: Path, data: bytes) -> None:
    """Escribe `path` de forma atómica; `HistoricBulletinCacheError` si ya existe."""
    if path.exists():
        raise HistoricBulletinCacheError(f"ya existe {path.name}; no se sobrescribe")
    write_replacing(path, data)


def write_replacing(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
