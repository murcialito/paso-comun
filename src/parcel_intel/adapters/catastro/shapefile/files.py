"""Recorrido de la descarga (historia #299, ADR 0075 §5): una carpeta o un `.zip`, con ZIP
anidados, sin extraer nada a disco y sin suponer ninguna disposición.

Cada fichero se representa por su carpeta «visible» (relativa a la entrada; dentro de un ZIP,
`a.zip!/b/c`), su nombre, su fecha y una función que lee sus bytes. Un volumen `.z01`, `.z02`…
o un ZIP que `zipfile` no abre es un problema del inventario, nunca un fallo silencioso.
"""

import io
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from parcel_intel.ports.errors import ShapefileFormatError, ShapefileInputError

_SPLIT_RE = re.compile(r"\.z\d{2}$", re.IGNORECASE)
_MAX_ZIP_DEPTH = 8


def split_zip_problem(path: str) -> str:
    return f"ZIP partido o ilegible: {path}; une los volúmenes con 7-Zip y extráelo"


@dataclass(frozen=True)
class SourceFile:
    folder: str  # "" en la raíz; "a.zip!" en la raíz de un ZIP
    name: str
    modified: date | None
    read: Callable[[], bytes] = field(repr=False, compare=False)

    @property
    def path(self) -> str:
        return join_path(self.folder, self.name)


@dataclass(frozen=True)
class WalkResult:
    files: tuple[SourceFile, ...]
    problems: tuple[str, ...]


def join_path(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def parent_folder(folder: str) -> str:
    """Carpeta madre visible: `a/b` → `a`; `x.zip!/b` → `x.zip!`; `b` → ``."""
    if "/" not in folder:
        return ""
    return folder.rsplit("/", 1)[0]


def last_component(folder: str) -> str:
    return folder.rsplit("/", 1)[-1]


def _split_stems(names: list[str]) -> set[str]:
    return {_SPLIT_RE.sub("", name).lower() for name in names if _SPLIT_RE.search(name)}


class _Walker:
    def __init__(self, skip_names: frozenset[str] = frozenset()) -> None:
        self.skip_names = skip_names  # nombres (minúsculas) de volúmenes que el llamante ya trata
        self.files: list[SourceFile] = []
        self.problems: list[str] = []

    def walk_disk(self, root: Path) -> None:
        paths = sorted(p for p in root.rglob("*") if p.is_file())
        split = _split_stems([p.as_posix() for p in paths])
        for path in paths:
            relative = path.relative_to(root).as_posix()
            folder = path.parent.relative_to(root).as_posix()
            folder = "" if folder == "." else folder
            if _SPLIT_RE.search(path.name):
                self.problems.append(split_zip_problem(relative))
            elif path.suffix.lower() == ".zip":
                if path.with_suffix("").as_posix().lower() in split:
                    continue  # el .zip de un juego partido: ya se informa por su .z01
                self._walk_zip_file(path, relative, 0)
            else:
                self.files.append(
                    SourceFile(folder, path.name, _disk_date(path), _disk_reader(path))
                )

    def walk_zip_root(self, path: Path) -> None:
        self._walk_zip_file(path, path.name, 0)

    def _walk_zip_file(self, path: Path, display: str, depth: int) -> None:
        try:
            archive = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError):
            self.problems.append(split_zip_problem(display))
            return
        self._walk_archive(archive, display, depth)

    def _walk_zip_bytes(self, data: bytes, display: str, depth: int) -> None:
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            self.problems.append(split_zip_problem(display))
            return
        self._walk_archive(archive, display, depth)

    def _walk_archive(self, archive: zipfile.ZipFile, display: str, depth: int) -> None:
        if depth >= _MAX_ZIP_DEPTH:
            self.problems.append(f"ZIP anidado a más de {_MAX_ZIP_DEPTH} niveles: {display}")
            return
        members = sorted(
            (info for info in archive.infolist() if not info.is_dir()), key=lambda i: i.filename
        )
        split = _split_stems([info.filename for info in members])
        base = f"{display}!"
        for info in members:
            name = info.filename.rsplit("/", 1)[-1]
            inner_folder = info.filename.rsplit("/", 1)[0] if "/" in info.filename else ""
            folder = join_path(base, inner_folder) if inner_folder else base
            member_path = join_path(folder, name)
            if name.lower() in self.skip_names:
                continue
            if _SPLIT_RE.search(name):
                self.problems.append(split_zip_problem(member_path))
            elif name.lower().endswith(".zip"):
                if info.filename[:-4].lower() in split:
                    continue
                try:
                    data = archive.read(info)
                except (zipfile.BadZipFile, OSError, ValueError):
                    self.problems.append(split_zip_problem(member_path))
                    continue
                self._walk_zip_bytes(data, member_path, depth + 1)
            else:
                self.files.append(
                    SourceFile(
                        folder,
                        name,
                        date(*info.date_time[:3]),
                        _zip_reader(archive, info, member_path),
                    )
                )


def _disk_date(path: Path) -> date:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).date()


def _disk_reader(path: Path) -> Callable[[], bytes]:
    def read() -> bytes:
        return path.read_bytes()

    return read


def _zip_reader(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, display: str
) -> Callable[[], bytes]:
    def read() -> bytes:
        try:
            return archive.read(info)
        except (zipfile.BadZipFile, OSError, ValueError) as error:
            raise ShapefileFormatError(f"{display}: no se puede leer del ZIP") from error

    return read


def walk_input(root: Path, skip_names: frozenset[str] = frozenset()) -> WalkResult:
    """Ficheros de la entrada. `ShapefileInputError` si no existe. `skip_names` (minúsculas):
    miembros de ZIP que se omiten sin problema (volúmenes que trata el llamante, #981)."""
    if not root.exists():
        raise ShapefileInputError(f"la entrada no existe: {root}")
    walker = _Walker(skip_names)
    if root.is_dir():
        walker.walk_disk(root)
    elif root.suffix.lower() == ".zip":
        walker.walk_zip_root(root)
    elif _SPLIT_RE.search(root.name):
        walker.problems.append(split_zip_problem(root.name))
    else:
        raise ShapefileInputError(f"la entrada no es una carpeta ni un .zip: {root}")
    return WalkResult(tuple(walker.files), tuple(walker.problems))
