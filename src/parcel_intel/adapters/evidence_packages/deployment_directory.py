"""Directorio de despliegue del backoffice (historia #436, ADR 0078 §6 y 0080).

Copia byte a byte `wrangler.toml`, `package.json`, `src/` y `public/` del Worker y añade
`public/paquetes/<ine>/` con el índice y los paquetes de cada municipio. Todo o nada: se arma
en una zona de preparación junto a la salida y solo si todo vale (límites de Workers Free
incluidos) se sustituye el directorio entero; si algo falla, el anterior queda intacto.
Reproducible: mismas entradas, mismos bytes (los ficheros se copian en orden y sin metadatos).
"""

import hashlib
import json
import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.domain.backoffice_release import FileDigest
from parcel_intel.domain.backoffice_scope import BACKOFFICE_SCOPE_FILE_NAME, render_backoffice_scope
from parcel_intel.domain.backoffice_transfers import BACKOFFICE_TRANSFERS_DIRECTORY
from parcel_intel.domain.evidence_package import INDEX_FILE_NAME, deployment_limit_problems
from parcel_intel.domain.indicio_crossings_document import INDICIO_CROSSINGS_FILE_NAME
from parcel_intel.domain.indicio_groups_document import INDICIO_GROUPS_FILE_NAME
from parcel_intel.domain.tanda_transfer import TANDA_TRANSFER_FILE_NAME
from parcel_intel.domain.watercourse_crossing_document import WATERCOURSE_CROSSINGS_FILE_NAME
from parcel_intel.ports.backoffice_deployment import MunicipalDeployment, MunicipalPackageFiles
from parcel_intel.ports.errors import BackofficeDeploymentRejectedError

WORKER_FILES = ("wrangler.toml", "package.json")
WORKER_DIRECTORIES = ("src", "public")
PACKAGES_DIRECTORY = "paquetes"
INDICIO_PACKAGES_DIRECTORY = "paquetes-indicios"
STRIP_PACKAGES_DIRECTORY = "paquetes-franjas"
STAGING_NAME = ".despliegue-preparacion"
WRANGLER_DIRECTORY = ".wrangler"
_MUNICIPALITY_DIR_RE = re.compile(r"[0-9]{5}")


def _under(path: Path, root: Path) -> bool:
    resolved, base = path.resolve(), root.resolve()
    return resolved == base or base in resolved.parents


def is_forbidden_output(output: Path) -> bool:
    """CA4: `site/` o algo dentro de `site/` o de `infra/`."""
    return _under(output, Path("site")) or _under(output, Path("infra"))


def is_forbidden_review_output(output: Path) -> bool:
    """`revision-tanda` (#988, ADR 0168): `site/`, `curated/` o `infra/`, o algo dentro."""
    return any(_under(output, Path(name)) for name in ("site", "curated", "infra"))


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink())


def _read_json(path: Path) -> dict[str, object] | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class FileBackofficeDeploymentDirectory:
    def __init__(
        self,
        packages_dir: Path,
        worker_dir: Path,
        output_dir: Path,
        indicio_packages_dir: Path = Path("data/derived/backoffice/paquetes_indicios"),
        strip_packages_dir: Path = Path("data/derived/backoffice/paquetes_franjas"),
        review_indicio_packages_dir: Path | None = None,
    ) -> None:
        if is_forbidden_output(output_dir):
            raise ValueError("el despliegue no puede ir bajo site/ ni dentro de infra/")
        self._packages = packages_dir
        self._indicio_packages = indicio_packages_dir
        self._strip_packages = strip_packages_dir
        self._review_indicio_packages = review_indicio_packages_dir
        self._worker = worker_dir
        self._output = output_dir

    def source_problems(self) -> tuple[str, ...]:
        problems = [
            f"{name}: falta en el Worker"
            for name in WORKER_FILES
            if not (self._worker / name).is_file()
        ]
        problems += [
            f"{name}/: falta en el Worker"
            for name in WORKER_DIRECTORIES
            if not (self._worker / name).is_dir()
        ]
        if (self._worker / "public" / PACKAGES_DIRECTORY).exists():
            problems.append("public/paquetes: los activos de origen no pueden traer paquetes")
        if (self._worker / "public" / INDICIO_PACKAGES_DIRECTORY).exists():
            problems.append(
                "public/paquetes-indicios: los activos de origen no pueden traer paquetes"
            )
        if (self._worker / "public" / STRIP_PACKAGES_DIRECTORY).exists():
            problems.append(
                "public/paquetes-franjas: los activos de origen no pueden traer paquetes"
            )
        if (self._worker / "public" / BACKOFFICE_SCOPE_FILE_NAME).exists():
            problems.append("public/ambito.json: los activos de origen no pueden traer el ámbito")
        if (self._worker / "public" / BACKOFFICE_TRANSFERS_DIRECTORY).exists():
            problems.append("public/traslados: los activos de origen no pueden traer traslados")
        for name in WORKER_DIRECTORIES:
            root = self._worker / name
            if root.is_dir():
                problems += [
                    f"{name}/{p.relative_to(root).as_posix()}: enlace simbólico"
                    for p in sorted(root.rglob("*"))
                    if p.is_symlink()
                ]
        return tuple(problems)

    def read_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return self._read(self._packages / municipality_code)

    def read_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return self._read(self._indicio_packages / municipality_code, crossings=True)

    def read_review_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        if self._review_indicio_packages is None:
            return None
        return self._read(self._review_indicio_packages / municipality_code, crossings=True)

    def review_indicio_package_municipalities(self) -> tuple[str, ...]:
        if self._review_indicio_packages is None:
            return ()
        return self._municipalities_with_index(self._review_indicio_packages)

    def read_strip_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        """Paquetes de franjas (#774): `indice.json` y `<señal>/<pieza>.json`, un nivel de
        subcarpeta. Cualquier otro fichero o subcarpeta se lee igual y la casación lo rechaza."""
        directory = self._strip_packages / municipality_code
        if not directory.is_dir():
            return None
        documents: dict[str, dict[str, object] | None] = {}
        sizes: dict[str, int] = {}
        for path in _files(directory):
            name = path.relative_to(directory).as_posix()
            sizes[name] = path.stat().st_size
            if name != INDEX_FILE_NAME:
                documents[name] = _read_json(path)
        return MunicipalPackageFiles(
            index=_read_json(directory / INDEX_FILE_NAME), documents=documents, sizes=sizes
        )

    def package_municipalities(self) -> tuple[str, ...]:
        return self._municipalities_with_index(self._packages)

    def strip_package_municipalities(self) -> tuple[str, ...]:
        return self._municipalities_with_index(self._strip_packages)

    @staticmethod
    def _municipalities_with_index(root: Path) -> tuple[str, ...]:
        if not root.is_dir():
            return ()
        return tuple(
            sorted(
                entry.name
                for entry in root.iterdir()
                if _MUNICIPALITY_DIR_RE.fullmatch(entry.name)
                and entry.is_dir()
                and not entry.is_symlink()
                and (entry / INDEX_FILE_NAME).is_file()
            )
        )

    def assembled_file_digests(self) -> tuple[FileDigest, ...]:
        if not self._output.is_dir():
            return ()
        digests: list[FileDigest] = []
        for path in _files(self._output):
            relative = path.relative_to(self._output)
            if relative.parts[0] == WRANGLER_DIRECTORY:
                continue
            digests.append(
                FileDigest(relative.as_posix(), hashlib.sha256(path.read_bytes()).hexdigest())
            )
        return tuple(sorted(digests, key=lambda item: item.path))

    @staticmethod
    def _read(directory: Path, crossings: bool = False) -> MunicipalPackageFiles | None:
        if not directory.is_dir():
            return None
        documents: dict[str, dict[str, object] | None] = {}
        sizes: dict[str, int] = {}
        crossings_document: dict[str, object] | None = None
        crossings_state: Literal["ausente", "legible", "ilegible"] = "ausente"
        crossings_size = 0
        watercourse_document: dict[str, object] | None = None
        watercourse_state: Literal["ausente", "legible", "ilegible"] = "ausente"
        watercourse_size = 0
        groups_document: dict[str, object] | None = None
        groups_state: Literal["ausente", "legible", "ilegible"] = "ausente"
        groups_size = 0
        tanda_document: dict[str, object] | None = None
        tanda_state: Literal["ausente", "legible", "ilegible"] = "ausente"
        tanda_size = 0
        for entry in sorted(directory.iterdir()):
            if crossings and entry.name == TANDA_TRANSFER_FILE_NAME:
                tanda_document = _read_json(entry)
                tanda_state = "ilegible" if tanda_document is None else "legible"
                if entry.is_file() and not entry.is_symlink():
                    tanda_size = entry.stat().st_size
                continue
            if crossings and entry.name == INDICIO_GROUPS_FILE_NAME:
                groups_document = _read_json(entry)
                groups_state = "ilegible" if groups_document is None else "legible"
                if entry.is_file() and not entry.is_symlink():
                    groups_size = entry.stat().st_size
                continue
            if crossings and entry.name == WATERCOURSE_CROSSINGS_FILE_NAME:
                watercourse_document = _read_json(entry)
                watercourse_state = "ilegible" if watercourse_document is None else "legible"
                if entry.is_file() and not entry.is_symlink():
                    watercourse_size = entry.stat().st_size
                continue
            if crossings and entry.name == INDICIO_CROSSINGS_FILE_NAME:
                crossings_document = _read_json(entry)
                crossings_state = "ilegible" if crossings_document is None else "legible"
                if entry.is_file() and not entry.is_symlink():
                    crossings_size = entry.stat().st_size
                continue
            if entry.is_file() and not entry.is_symlink():
                sizes[entry.name] = entry.stat().st_size
            if entry.name != INDEX_FILE_NAME:
                documents[entry.name] = _read_json(entry)
        return MunicipalPackageFiles(
            index=_read_json(directory / INDEX_FILE_NAME),
            documents=documents,
            sizes=sizes,
            crossings=crossings_document,
            crossings_state=crossings_state,
            crossings_size=crossings_size,
            watercourse_crossings=watercourse_document,
            watercourse_crossings_state=watercourse_state,
            watercourse_crossings_size=watercourse_size,
            groups=groups_document,
            groups_state=groups_state,
            groups_size=groups_size,
            tanda_transfers=tanda_document,
            tanda_transfers_state=tanda_state,
            tanda_transfers_size=tanda_size,
        )

    def assemble(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
        transfers: Mapping[tuple[str, str], Mapping[str, object]] = {},  # noqa: B006
        *,
        scope_document: Mapping[str, object],
        review_indicio_codes: tuple[str, ...] = (),
    ) -> tuple[MunicipalDeployment, ...]:
        overlap = sorted(set(indicio_codes) & set(review_indicio_codes))
        if overlap or (review_indicio_codes and self._review_indicio_packages is None):
            raise BackofficeDeploymentRejectedError(
                ("paquetes de indicios en revisión: municipio repetido o sin directorio",)
            )
        staging = self._output.parent / STAGING_NAME
        previous = self._output.parent / f"{STAGING_NAME}.anterior"
        try:
            for leftover in (staging, previous):
                if leftover.exists():
                    shutil.rmtree(leftover)
            staging.mkdir(parents=True)
            for name in WORKER_FILES:
                shutil.copyfile(self._worker / name, staging / name)
            for name in WORKER_DIRECTORIES:
                root = self._worker / name
                for source in _files(root):
                    target = staging / name / source.relative_to(root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
            deployed: list[MunicipalDeployment] = []
            sources: list[tuple[str, str, Path, tuple[str, ...]]] = [
                ("candidatos", PACKAGES_DIRECTORY, self._packages, municipality_codes),
                ("indicios", INDICIO_PACKAGES_DIRECTORY, self._indicio_packages, indicio_codes),
            ]
            if review_indicio_codes and self._review_indicio_packages is not None:
                sources.append(
                    (
                        "indicios",
                        INDICIO_PACKAGES_DIRECTORY,
                        self._review_indicio_packages,
                        review_indicio_codes,
                    )
                )
            sources.append(("franjas", STRIP_PACKAGES_DIRECTORY, self._strip_packages, strip_codes))
            for kind, directory, base, codes in sources:
                for code in codes:
                    # El mapa de tanda (#1044) no es un paquete: va aparte, a la ruta reservada.
                    copied = [p for p in _files(base / code) if p.name != TANDA_TRANSFER_FILE_NAME]
                    for source in copied:
                        # Solo los paquetes de franjas llevan una subcarpeta por señal.
                        relative = (
                            source.relative_to(base / code)
                            if kind == "franjas"
                            else Path(source.name)
                        )
                        target = staging / "public" / directory / code / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, target)
                    deployed.append(
                        MunicipalDeployment(
                            code, len(copied), sum(p.stat().st_size for p in copied), kind
                        )
                    )
            if review_indicio_codes and self._review_indicio_packages is not None:
                for code in review_indicio_codes:
                    source = self._review_indicio_packages / code / TANDA_TRANSFER_FILE_NAME
                    if source.is_file() and not source.is_symlink():
                        target = staging / "public" / BACKOFFICE_TRANSFERS_DIRECTORY / "tanda"
                        target.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, target / f"{code}.json")
            for (collection, code), document in sorted(transfers.items()):
                target = staging / "public" / BACKOFFICE_TRANSFERS_DIRECTORY / collection
                target.mkdir(parents=True, exist_ok=True)
                (target / f"{code}.json").write_text(dump_compact(dict(document)), encoding="utf-8")
            (staging / "public" / BACKOFFICE_SCOPE_FILE_NAME).write_bytes(
                render_backoffice_scope(scope_document)
            )
            sizes = {p.relative_to(staging).as_posix(): p.stat().st_size for p in _files(staging)}
            problems = deployment_limit_problems(sizes)
            if problems:
                raise BackofficeDeploymentRejectedError(problems)
            if self._output.exists():
                os.replace(self._output, previous)
            os.replace(staging, self._output)
            if previous.exists():
                shutil.rmtree(previous)
        except OSError as error:
            if previous.exists() and not self._output.exists():
                os.replace(previous, self._output)
            raise BackofficeDeploymentRejectedError(
                (f"no se pudo escribir el despliegue: {type(error).__name__}",)
            ) from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return tuple(deployed)
