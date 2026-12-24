"""Lectura local de las descargas crudas manuales (historia #981, ADR 0167). Sin red.

Recorre un lote bajo `data/raw/<raíz>/<lote>` sin extraer nada a disco: los ZIP se abren con
`walk_input` (ADR 0075), de cada `.dbf` solo se leen las cabeceras (nombres de campo, nunca
registros) y los juegos de volúmenes `.z01`… se casan con un ZIP unido del lote por el
directorio central del último volumen (`split_zip`).
"""

import json
import os
import re
import zipfile
from pathlib import Path

from parcel_intel.adapters.catastro.shapefile.dbf import read_dbf_header
from parcel_intel.adapters.catastro.shapefile.files import walk_input
from parcel_intel.adapters.catastro.shapefile.split_zip import (
    ZipMemberKey,
    central_directory,
    last_volume_members,
    members_of,
    volume_count,
)
from parcel_intel.domain.raw_source import (
    LOT_NAME_RE,
    DbfTable,
    InspectedFile,
    LotInspection,
    LotMode,
    LotProvenance,
    RawSource,
    SplitSet,
    is_provenance_name,
)
from parcel_intel.ports.errors import ShapefileFormatError, ShapefileInputError

_VOLUME_RE = re.compile(r"\.z\d{2}$", re.IGNORECASE)


def _flatten(value: object, key: str) -> list[tuple[str, str]]:
    if isinstance(value, dict):
        items: list[tuple[str, str]] = []
        for name, inner in value.items():
            items += _flatten(inner, str(name))
        return items
    if isinstance(value, list):
        return [pair for inner in value for pair in _flatten(inner, key)]
    if value is None:
        return []
    return [(key, str(value))]


def _parse_provenance(path: str, data: bytes) -> LotProvenance | None:
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(document, dict):
        return None
    return LotProvenance(path, tuple(_flatten(document, "")))


class _Scan:
    def __init__(self) -> None:
        self.files: list[InspectedFile] = []
        self.tables: list[DbfTable] = []
        self.provenances: list[LotProvenance] = []
        self.unreadable: list[str] = []
        self.symlinks: list[str] = []
        self.hidden = 0
        self.disk: list[Path] = []

    def scan_disk(self, directory: Path, root: Path) -> None:
        for entry in sorted(os.scandir(directory), key=lambda e: e.name):
            relative = Path(entry.path).relative_to(root).as_posix()
            if entry.name.startswith("."):
                self.hidden += 1
            elif entry.is_symlink():
                self.symlinks.append(relative)
            elif entry.is_dir(follow_symlinks=False):
                self.scan_disk(Path(entry.path), root)
            elif entry.is_file(follow_symlinks=False):
                self.disk.append(Path(entry.path))
            else:
                self.unreadable.append(relative)

    def add_table(self, path: str, data: bytes) -> None:
        name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0].upper()
        try:
            header = read_dbf_header(data, path)
        except ShapefileFormatError:
            self.unreadable.append(path)
            return
        self.tables.append(DbfTable(path, name, header.field_names))

    def add_provenance(self, path: str, data: bytes) -> None:
        provenance = _parse_provenance(path, data)
        if provenance is None:
            self.unreadable.append(path)
        else:
            self.provenances.append(provenance)

    def add_content(self, path: str, name: str, read: bytes) -> None:
        lowered = name.lower()
        if lowered.endswith(".dbf"):
            self.add_table(path, read)
        elif is_provenance_name(name):
            self.add_provenance(path, read)


class LocalRawSourceDirectory:
    def __init__(self, raw_root: Path) -> None:
        self._raw_root = raw_root

    def lots(self, source: RawSource) -> tuple[str, ...]:
        root = self._raw_root / source.root
        if not root.is_dir():
            return ()
        if source.lot_mode is LotMode.WHOLE:
            return ("",)
        return tuple(
            sorted(
                entry.name
                for entry in os.scandir(root)
                if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(".")
            )
        )

    def inspect(self, source: RawSource, lot: str) -> LotInspection:
        if source.lot_mode is LotMode.WHOLE:
            if lot:
                raise ValueError("la fuente tiene un lote único")
            root = self._raw_root / source.root
        else:
            if not LOT_NAME_RE.fullmatch(lot):
                raise ValueError("nombre de lote no válido (^[A-Za-z0-9_-]{1,40}$)")
            root = self._raw_root / source.root / lot
        if not root.is_dir() or root.is_symlink():
            raise ValueError("el lote no existe")
        scan = _Scan()
        scan.scan_disk(root, root)
        split_sets = self._read_disk(scan, root)
        return LotInspection(
            files=tuple(scan.files),
            tables=tuple(scan.tables),
            split_sets=tuple(split_sets),
            provenances=tuple(scan.provenances),
            hidden=scan.hidden,
            unreadable=tuple(scan.unreadable),
            symlinks=tuple(scan.symlinks),
        )

    def _read_disk(self, scan: _Scan, root: Path) -> list[SplitSet]:
        volumes: dict[str, list[Path]] = {}
        for path in scan.disk:
            if _VOLUME_RE.search(path.name):
                volumes.setdefault(_VOLUME_RE.sub("", path.as_posix()).lower(), []).append(path)
        last: dict[str, Path] = {}
        joined: list[Path] = []
        for path in scan.disk:
            key = path.with_suffix("").as_posix().lower()
            if path.suffix.lower() == ".zip" and key in volumes:
                last[key] = path
            elif path.suffix.lower() == ".zip":
                joined.append(path)
        outer = _outer_volumes(joined)
        skip = frozenset(name for names in outer.values() for name in names)
        for path in scan.disk:
            relative = path.relative_to(root).as_posix()
            scan.files.append(InspectedFile(relative, path.stat().st_size))
            if path in joined:
                self._walk_zip(scan, root, path, skip)
            elif path.suffix.lower() in (".dbf",) or is_provenance_name(path.name):
                scan.add_content(relative, path.name, path.read_bytes())
        cache: dict[Path, frozenset[ZipMemberKey] | None] = {}
        split_sets: list[SplitSet] = []
        for key in sorted(volumes):
            if key not in last:
                orphan = volumes[key][0]
                split_sets.append(
                    SplitSet(_VOLUME_RE.sub(".zip", orphan.relative_to(root).as_posix()), False)
                )
                continue
            zip_path = last[key]
            result = last_volume_members(zip_path)
            covered = _covered(result, len(volumes[key]), joined, cache)
            split_sets.append(SplitSet(zip_path.relative_to(root).as_posix(), covered))
        for stem in sorted(outer):
            split_sets.append(self._outer_set(root, stem, outer[stem], joined, cache))
        return split_sets

    def _outer_set(
        self,
        root: Path,
        stem: str,
        names: frozenset[str],
        joined: list[Path],
        cache: dict[Path, frozenset[ZipMemberKey] | None],
    ) -> SplitSet:
        """Juego cuyos volúmenes están repartidos entre ZIP exteriores del lote."""
        volume_files = sum(1 for name in names if _VOLUME_RE.search(name))
        for path in joined:
            try:
                with zipfile.ZipFile(path) as archive:
                    for info in archive.infolist():
                        base = info.filename.rsplit("/", 1)[-1].lower()
                        if info.is_dir() or base != f"{stem}.zip":
                            continue
                        data = archive.read(info)
                        shown = f"{path.relative_to(root).as_posix()}!/{info.filename}"
                        result = _tail_members(data)
                        return SplitSet(shown, _covered(result, volume_files, joined, cache))
            except (zipfile.BadZipFile, OSError, ValueError):
                continue
        return SplitSet(f"{stem}.zip", False)

    def _walk_zip(self, scan: _Scan, root: Path, path: Path, skip: frozenset[str]) -> None:
        relative = path.relative_to(root).as_posix()
        try:
            walked = walk_input(path, skip)
        except ShapefileInputError:
            scan.unreadable.append(relative)
            return
        if walked.problems:
            scan.unreadable.append(relative)
        for item in walked.files:
            inner = relative + item.path[len(path.name) :]
            scan.files.append(InspectedFile(inner, 0, nested=True))
            if item.name.lower().endswith(".dbf") or is_provenance_name(item.name):
                try:
                    data = item.read()
                except ShapefileFormatError:
                    scan.unreadable.append(inner)
                    continue
                scan.add_content(inner, item.name, data)


def _outer_volumes(zips: list[Path]) -> dict[str, frozenset[str]]:
    """Juegos de volúmenes dentro de ZIP exteriores: `{stem: nombres en minúsculas}` con los
    `.z01`… y el `.zip` de cada juego. Solo el primer nivel de cada ZIP del lote."""
    names: dict[str, set[str]] = {}
    members: list[str] = []
    for path in zips:
        try:
            with zipfile.ZipFile(path) as archive:
                members += [
                    i.filename.rsplit("/", 1)[-1].lower()
                    for i in archive.infolist()
                    if not i.is_dir()
                ]
        except (zipfile.BadZipFile, OSError):
            continue
    stems = {_VOLUME_RE.sub("", name) for name in members if _VOLUME_RE.search(name)}
    for name in members:
        stem = _VOLUME_RE.sub("", name) if _VOLUME_RE.search(name) else name[:-4]
        if stem in stems and (_VOLUME_RE.search(name) or name.endswith(".zip")):
            names.setdefault(stem, set()).add(name)
    return {stem: frozenset(found) for stem, found in names.items()}


def _tail_members(data: bytes) -> tuple[tuple[ZipMemberKey, ...], int] | None:
    members = central_directory(data)
    volumes = volume_count(data)
    if members is None or volumes is None:
        return None
    return members, volumes


def _covered(
    result: tuple[tuple[ZipMemberKey, ...], int] | None,
    volume_files: int,
    joined: list[Path],
    cache: dict[Path, frozenset[ZipMemberKey] | None],
) -> bool:
    if result is None:
        return False
    members, volumes = result
    if volumes != volume_files + 1:
        return False
    wanted = frozenset(members)
    for candidate in joined:
        if candidate not in cache:
            found = members_of(candidate)
            cache[candidate] = None if found is None else frozenset(found)
        if cache[candidate] == wanted:
            return True
    return False
