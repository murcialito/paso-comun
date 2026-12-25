"""Directorio central de un ZIP partido en volúmenes (historia #981, ADR 0167 §2).

`zipfile` no abre un juego `.z01` + `.zip`, pero el último volumen lleva el directorio
central entero si el EOCD dice que está en su mismo disco. Se lee con stdlib, sin extraer ni
descomprimir nada: solo nombre, CRC-32 y tamaño de cada miembro. ZIP64 o un directorio en otro
disco devuelven `None` (juego opaco).
"""

import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

_EOCD_SIGNATURE = 0x06054B50
_EOCD = struct.Struct("<IHHHHIIH")
_CENTRAL_SIGNATURE = 0x02014B50
_CENTRAL = struct.Struct("<IHHHHHHIIIHHHHHII")
_TAIL = 70_000  # 22 B del EOCD + 65.535 B de comentario


@dataclass(frozen=True)
class ZipMemberKey:
    name: str
    crc: int
    size: int


@dataclass(frozen=True)
class _Eocd:
    disk: int
    directory_disk: int
    entries: int
    directory_size: int
    directory_offset: int


def _find_eocd(data: bytes) -> _Eocd | None:
    position = data.rfind(struct.pack("<I", _EOCD_SIGNATURE))
    if position < 0 or position + _EOCD.size > len(data):
        return None
    _, disk, directory_disk, _, entries, size, offset, _ = _EOCD.unpack_from(data, position)
    if 0xFFFF in (disk, directory_disk, entries) or 0xFFFFFFFF in (size, offset):
        return None  # ZIP64
    return _Eocd(disk, directory_disk, entries, size, offset)


def volume_count(last_volume: bytes) -> int | None:
    """Disco del EOCD más uno: cuántos volúmenes tiene el juego."""
    eocd = _find_eocd(last_volume)
    return None if eocd is None else eocd.disk + 1


def central_directory(last_volume: bytes, base: int = 0) -> tuple[ZipMemberKey, ...] | None:
    """Miembros del directorio central, o `None` si no se puede leer. `base` es el desplazamiento
    de `last_volume` dentro del volumen (si solo se pasa el final del fichero)."""
    eocd = _find_eocd(last_volume)
    if eocd is None or eocd.disk != eocd.directory_disk:
        return None
    start = eocd.directory_offset - base
    if start < 0 or start + eocd.directory_size > len(last_volume):
        return None
    members: list[ZipMemberKey] = []
    position = start
    end = start + eocd.directory_size
    for _ in range(eocd.entries):
        if position + _CENTRAL.size > end:
            return None
        fields = _CENTRAL.unpack_from(last_volume, position)
        if fields[0] != _CENTRAL_SIGNATURE:
            return None
        crc, compressed, size = fields[7], fields[8], fields[9]
        name_length, extra_length, comment_length = fields[10], fields[11], fields[12]
        if 0xFFFFFFFF in (compressed, size):
            return None  # ZIP64
        name_start = position + _CENTRAL.size
        raw_name = last_volume[name_start : name_start + name_length]
        flags = fields[3]
        name = raw_name.decode("utf-8" if flags & 0x800 else "cp437", errors="replace")
        if not name.endswith("/"):
            members.append(ZipMemberKey(name, crc, size))
        position = name_start + name_length + extra_length + comment_length
    return tuple(members)


def last_volume_members(path: Path) -> tuple[tuple[ZipMemberKey, ...], int] | None:
    """`(miembros, volúmenes)` del último volumen en disco, leyendo solo su final."""
    try:
        total = path.stat().st_size
        with path.open("rb") as handle:
            read = min(total, _TAIL)
            handle.seek(total - read)
            tail = handle.read()
            eocd = _find_eocd(tail)
            if eocd is None:
                return None
            needed = total - eocd.directory_offset
            if needed > len(tail):
                read = min(total, needed)
                handle.seek(total - read)
                tail = handle.read()
            volumes = volume_count(tail)
            members = central_directory(tail, base=total - len(tail))
    except OSError:
        return None
    if members is None or volumes is None:
        return None
    return members, volumes


def members_of(path: Path) -> tuple[ZipMemberKey, ...] | None:
    """Miembros de un ZIP normal (nombre, CRC-32, tamaño), o `None` si no se abre."""
    try:
        with zipfile.ZipFile(path) as archive:
            return tuple(
                ZipMemberKey(info.filename, info.CRC, info.file_size)
                for info in archive.infolist()
                if not info.is_dir()
            )
    except (zipfile.BadZipFile, OSError):
        return None
