"""Empaquetado reproducible de los paquetes de un municipio (historia #652, diseño de #649 §2).

Miembros ordenados por ruta relativa (las franjas llevan una subcarpeta por señal, #776),
sin fecha, sin propietario, modo 0o644 y solo ficheros
regulares; gzip sin nombre ni fecha. El mismo directorio da siempre los mismos bytes."""

import gzip
import hashlib
import tarfile
from pathlib import Path

TAR_MODE = 0o644
COMPRESSION_LEVEL = 9
CHUNK_BYTES = 1 << 20


class ReproducibleTarArchiver:
    def __init__(self, recursive: bool = False) -> None:
        """`recursive` recorre subcarpetas (paquetes de franjas, #776); por defecto solo la
        raíz, como los paquetes de candidatos."""
        self._recursive = recursive

    def archive(self, directory: Path, target: Path) -> tuple[str, int]:
        entries = directory.rglob("*") if self._recursive else directory.iterdir()
        files = sorted(
            (p for p in entries if p.is_file() and not p.is_symlink()),
            key=lambda p: p.relative_to(directory).as_posix(),
        )
        with target.open("xb") as raw:
            with gzip.GzipFile(
                filename="", mode="wb", compresslevel=COMPRESSION_LEVEL, fileobj=raw, mtime=0
            ) as zipped:
                with tarfile.open(fileobj=zipped, mode="w", format=tarfile.GNU_FORMAT) as archive:
                    for path in files:
                        data = path.read_bytes()
                        info = tarfile.TarInfo(name=path.relative_to(directory).as_posix())
                        info.size = len(data)
                        info.mtime = 0
                        info.mode = TAR_MODE
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.type = tarfile.REGTYPE
                        with path.open("rb") as handle:
                            archive.addfile(info, handle)
        digest = hashlib.sha256()
        with target.open("rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
                digest.update(chunk)
        return digest.hexdigest(), target.stat().st_size
