"""Espacio local de moderación `data/avisos/` (historia #428, ADR 0099).

Escritura atómica (temporal + `os.replace`); `comunicar.txt` con permisos 0600. Los códigos y
los nombres de foto se validan antes de tocar el disco (nada de rutas fuera de la raíz).
"""

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Final

from parcel_intel.domain.notice import NOTICE_CODE_RE
from parcel_intel.ports.moderation_workspace import WorkspaceMissing

NOTICE_FILE: Final = "aviso.json"
CHECKLIST_FILE: Final = "comprobacion.txt"
MANIFEST_FILE: Final = "tapado.json"
MESSAGE_FILE: Final = "comunicar.txt"
_PHOTO_RE: Final = re.compile(r"foto-([12])\.jpg")
_PREVIEW_RE: Final = re.compile(r"foto-[12]\.cuadricula\.png")
_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_RECORD_ID_RE: Final = re.compile(r"av-[0-9a-f]{16}")


def _stem(photo: str) -> str:
    match = _PHOTO_RE.fullmatch(photo)
    if match is None:
        raise ValueError("nombre de foto no válido")
    return f"foto-{match.group(1)}"


def _atomic_write(path: Path, data: bytes, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if mode is not None:
            tmp.chmod(mode)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class LocalModerationWorkspace:
    def __init__(self, root: Path = Path("data/avisos")) -> None:
        self._root = root

    def _dir(self, code: str) -> Path:
        if not NOTICE_CODE_RE.fullmatch(code):
            raise ValueError("código de aviso no válido")
        return self._root / code

    def _read(self, path: Path) -> bytes:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise WorkspaceMissing("falta un fichero del espacio local") from None

    def save_received(
        self, code: str, notice_json: bytes, photos: dict[str, bytes], previews: dict[str, bytes]
    ) -> Path:
        folder = self._dir(code)
        for name in photos:
            _stem(name)
        for name in previews:
            if not _PREVIEW_RE.fullmatch(name):
                raise ValueError("nombre de vista no válido")
        _atomic_write(folder / NOTICE_FILE, notice_json, 0o600)
        for name, data in photos.items():
            _atomic_write(folder / name, data, 0o600)
        for name, data in previews.items():
            _atomic_write(folder / name, data, 0o600)
        return folder

    def ensure_editable(self, code: str, checklist: str, photo_names: tuple[str, ...]) -> None:
        folder = self._dir(code)
        targets = {folder / CHECKLIST_FILE: checklist}
        for name in photo_names:
            targets[folder / f"{_stem(name)}.zonas.txt"] = ""
        for path, content in targets.items():
            if not path.exists():
                _atomic_write(path, content.encode("utf-8"))

    def read_received(self, code: str) -> tuple[bytes, dict[str, bytes]]:
        folder = self._dir(code)
        notice = self._read(folder / NOTICE_FILE)
        photos = {
            p.name: p.read_bytes()
            for p in sorted(folder.glob("foto-?.jpg"))
            if _PHOTO_RE.fullmatch(p.name)
        }
        return notice, photos

    def read_checklist(self, code: str) -> str:
        return self._read(self._dir(code) / CHECKLIST_FILE).decode("utf-8")

    def read_zones(self, code: str, photo: str) -> str:
        return self._read(self._dir(code) / f"{_stem(photo)}.zonas.txt").decode("utf-8")

    def save_redacted(self, code: str, outputs: dict[str, bytes], manifest: bytes) -> None:
        """Todo o nada: se preparan las copias y el manifiesto en una carpeta temporal y,
        solo si todo se escribió, se colocan; si algo falla no queda ninguna a medias."""
        folder = self._dir(code)
        folder.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=folder, prefix=".tapando-"))
        try:
            for name, data in outputs.items():
                _atomic_write(staging / f"{_stem(name)}.publicar.jpg", data, 0o600)
            _atomic_write(staging / MANIFEST_FILE, manifest, 0o600)
            for old in folder.glob("foto-?.publicar.jpg"):
                old.unlink()
            for staged in sorted(staging.iterdir()):
                os.replace(staged, folder / staged.name)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def read_redacted(self, code: str) -> tuple[dict[str, bytes], bytes]:
        folder = self._dir(code)
        manifest = self._read(folder / MANIFEST_FILE)
        outputs = {
            f"{p.name.removesuffix('.publicar.jpg')}.jpg": p.read_bytes()
            for p in sorted(folder.glob("foto-?.publicar.jpg"))
        }
        return outputs, manifest

    def write_proposal(self, municipality: str, record_id: str, data: bytes) -> Path:
        if not _MUNICIPALITY_RE.fullmatch(municipality) or not _RECORD_ID_RE.fullmatch(record_id):
            raise ValueError("municipio o id de registro no válidos")
        path = self._root / "propuestas" / municipality / f"{record_id}.json"
        _atomic_write(path, data)
        return path

    def write_message(self, code: str, text: str) -> Path:
        path = self._dir(code) / MESSAGE_FILE
        _atomic_write(path, text.encode("utf-8"), 0o600)
        return path

    def clear(self, code: str) -> None:
        folder = self._dir(code)
        if not folder.is_dir():
            return
        for child in folder.iterdir():
            if child.name == MESSAGE_FILE:
                continue
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
