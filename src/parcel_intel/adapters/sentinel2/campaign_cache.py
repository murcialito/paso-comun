"""Caché cruda e inmutable de Sentinel-2 por municipio, campaña y escena (ADR 0165, #953).

`<raíz>/busquedas/<ine>/<año>/<AAAA-MM-DD>.json` guarda cada petición y página STAC tal cual.
`<raíz>/escenas/<scene_id>/<ine>/{scl,red,nir}.npz` guarda las bandas recortadas a la ventana y
`escena.json` (sidecar, el último fichero que se escribe) marca la escena como completa.
Nada existente se sobrescribe; una escena sin `escena.json` es una escritura interrumpida y se
rehace desde cero.
"""

import hashlib
import io
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from parcel_intel.ports.sentinel_ndvi import SentinelNdviCacheError

SIDECAR = "escena.json"
STATE_COMPLETE = "completa"
STATE_NO_VALID_PIXELS = "sin_pixeles_validos"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def npz_bytes(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    np.savez_compressed(buffer, data=array)
    return buffer.getvalue()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class CampaignCache:
    def __init__(self, root: Path) -> None:
        self.root = root

    # --- búsquedas
    def _search_dir(self, municipality_code: str, year: int) -> Path:
        return self.root / "busquedas" / municipality_code / str(year)

    def latest_search(
        self, municipality_code: str, year: int
    ) -> tuple[date, dict[str, Any]] | None:
        directory = self._search_dir(municipality_code, year)
        if not directory.is_dir():
            return None
        files = sorted(directory.glob("*.json"))
        if not files:
            return None
        latest = files[-1]
        try:
            return date.fromisoformat(latest.stem), json.loads(latest.read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise SentinelNdviCacheError(f"búsqueda ilegible: {latest}") from error

    def write_search(
        self, municipality_code: str, year: int, day: date, payload: dict[str, Any]
    ) -> Path:
        """Inmutable: si ya hay una búsqueda con la fecha de hoy no se toca."""
        path = self._search_dir(municipality_code, year) / f"{day.isoformat()}.json"
        if not path.exists():
            _atomic_write(path, json.dumps(payload, ensure_ascii=False, sort_keys=True).encode())
        return path

    # --- escenas
    def scene_dir(self, scene_id: str, municipality_code: str) -> Path:
        return self.root / "escenas" / scene_id / municipality_code

    def sidecar(self, scene_id: str, municipality_code: str) -> dict[str, Any] | None:
        path = self.scene_dir(scene_id, municipality_code) / SIDECAR
        if not path.exists():
            return None
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise SentinelNdviCacheError(f"sidecar ilegible: {path}") from error
        return data

    def write_scene(
        self,
        scene_id: str,
        municipality_code: str,
        bands: dict[str, np.ndarray],
        sidecar: dict[str, Any],
    ) -> None:
        """Escribe las bandas y, al final, el sidecar con el sha256 de cada fichero."""
        directory = self.scene_dir(scene_id, municipality_code)
        for name, array in bands.items():
            data = npz_bytes(array)
            _atomic_write(directory / f"{name}.npz", data)
            sidecar["bandas"][name]["fichero"] = f"{name}.npz"
            sidecar["bandas"][name]["sha256"] = sha256_bytes(data)
        _atomic_write(
            directory / SIDECAR,
            json.dumps(sidecar, ensure_ascii=False, sort_keys=True, indent=1).encode(),
        )

    def read_band(self, scene_id: str, municipality_code: str, band: str) -> np.ndarray:
        sidecar = self.sidecar(scene_id, municipality_code)
        if sidecar is None or band not in sidecar.get("bandas", {}):
            raise SentinelNdviCacheError(f"falta la banda {band} de {scene_id}/{municipality_code}")
        info = sidecar["bandas"][band]
        path = self.scene_dir(scene_id, municipality_code) / str(info["fichero"])
        try:
            data = path.read_bytes()
        except OSError as error:
            raise SentinelNdviCacheError(f"banda ilegible: {path}") from error
        if sha256_bytes(data) != info["sha256"]:
            raise SentinelNdviCacheError(f"sha256 distinto al del sidecar: {path}")
        try:
            with np.load(io.BytesIO(data)) as archive:
                array: np.ndarray = archive["data"]
        except (ValueError, KeyError, OSError) as error:
            raise SentinelNdviCacheError(f"banda corrupta: {path}") from error
        return array

    def size_bytes(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(f.stat().st_size for f in self.root.rglob("*") if f.is_file())
