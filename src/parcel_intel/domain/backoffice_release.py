"""Preparación del despliegue del backoffice (historia #651, ADR de #649).

Huella del directorio armado, estado del último despliegue y resumen de la preparación. Solo
stdlib. Ningún texto de error repite valores: los paquetes se nombran por `candidate_id`."""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

DEPLOYMENT_FINGERPRINT_METHOD = "huella_despliegue@1"
RELEASE_STATE_SCHEMA = "estado_backoffice@1"
PREPARATION_SUMMARY_SCHEMA = "preparacion_backoffice@1"

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_COMMIT_RE = re.compile(r"[0-9a-f]{40}")
_VERSION_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_PATH_SEGMENT_FORBIDDEN = ("", ".", "..")


@dataclass(frozen=True)
class FileDigest:
    path: str  # relativa al directorio armado, separador "/", sin ".." ni absoluta
    sha256: str  # 64 hex minúsculas


def _valid_path(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path or "\t" in path or "\n" in path:
        return False
    return not any(part in _PATH_SEGMENT_FORBIDDEN for part in path.split("/"))


def deployment_fingerprint(files: Iterable[FileDigest]) -> str:
    """sha256 (hex) de las líneas UTF-8 `"<ruta>\\t<sha256>\\n"` ordenadas por ruta
    (`huella_despliegue@1`). Una ruta repetida o con forma no válida, o un sha256 mal
    formado, lanza `ValueError` con texto fijo (sin la ruta)."""
    ordered = sorted(files, key=lambda item: item.path)
    seen: set[str] = set()
    lines: list[str] = []
    for item in ordered:
        if not _valid_path(item.path):
            raise ValueError("ruta no válida en la huella del despliegue")
        if not _SHA256_RE.fullmatch(item.sha256):
            raise ValueError("sha256 no válido en la huella del despliegue")
        if item.path in seen:
            raise ValueError("ruta repetida en la huella del despliegue")
        seen.add(item.path)
        lines.append(f"{item.path}\t{item.sha256}\n")
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


class ReleaseStateError(Exception):
    """El estado del último despliegue no es válido. Lleva el campo y un motivo fijo, nunca el
    valor."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class ReleaseState:
    """Lo que el workflow guarda en el repo privado tras desplegar."""

    commit_publico: str  # 40 hex
    huella_despliegue: str  # 64 hex
    version_worker: str  # id de versión de Cloudflare (uuid) o "" si se desconoce
    municipios: tuple[str, ...]  # candidatos, ordenados
    municipios_indicios: tuple[str, ...]  # indicios, ordenados
    # tandas en revisión (ADR 0168); None si el estado se escribió antes de #989
    municipios_revision: tuple[str, ...] | None = None


_STATE_KEYS = frozenset(
    {
        "esquema",
        "commit_publico",
        "huella_despliegue",
        "version_worker",
        "municipios",
        "municipios_indicios",
    }
)
# Clave opcional: la plantilla del workflow la escribe desde #989; los estados anteriores no.
_STATE_OPTIONAL_KEYS = frozenset({"municipios_revision"})


def _state_text(document: Mapping[str, object], field: str, pattern: re.Pattern[str]) -> str:
    value = document[field]
    if not isinstance(value, str):
        raise ReleaseStateError(field, "no es un texto")
    if not pattern.fullmatch(value):
        raise ReleaseStateError(field, "formato no válido")
    return value


def _state_municipalities(document: Mapping[str, object], field: str) -> tuple[str, ...]:
    value = document[field]
    if not isinstance(value, list):
        raise ReleaseStateError(field, "no es una lista")
    codes: list[str] = []
    for item in value:
        if not isinstance(item, str) or not _MUNICIPALITY_RE.fullmatch(item):
            raise ReleaseStateError(field, "código de municipio no válido")
        codes.append(item)
    if codes != sorted(set(codes)):
        raise ReleaseStateError(field, "no está ordenada y sin repetidos")
    return tuple(codes)


def parse_release_state(document: object) -> ReleaseState:
    """Formato cerrado `estado_backoffice@1` con claves exactas. Cualquier desviación lanza
    `ReleaseStateError` con campo y motivo, nunca el valor."""
    if not isinstance(document, Mapping):
        raise ReleaseStateError("estado", "no es un objeto")
    if not _STATE_KEYS <= set(document) <= _STATE_KEYS | _STATE_OPTIONAL_KEYS:
        raise ReleaseStateError("claves", "faltan o sobran claves")
    if document["esquema"] != RELEASE_STATE_SCHEMA:
        raise ReleaseStateError("esquema", "no es el esperado")
    version = document["version_worker"]
    if not isinstance(version, str):
        raise ReleaseStateError("version_worker", "no es un texto")
    if version and not _VERSION_RE.fullmatch(version):
        raise ReleaseStateError("version_worker", "formato no válido")
    return ReleaseState(
        commit_publico=_state_text(document, "commit_publico", _COMMIT_RE),
        huella_despliegue=_state_text(document, "huella_despliegue", _SHA256_RE),
        version_worker=version,
        municipios=_state_municipalities(document, "municipios"),
        municipios_indicios=_state_municipalities(document, "municipios_indicios"),
        municipios_revision=(
            _state_municipalities(document, "municipios_revision")
            if "municipios_revision" in document
            else None
        ),
    )


@dataclass(frozen=True)
class PreparationSummary:
    huella_despliegue: str
    sin_cambios: bool  # la huella coincide con la del estado anterior
    municipios: tuple[str, ...]
    municipios_indicios: tuple[str, ...]
    ficheros: int  # paquetes e índices armados
    bytes: int
    municipios_revision: tuple[str, ...] | None = None
    """INE de las tandas en revisión armadas (#988); `None` sin `--tandas-revision`: el resumen
    no lleva la clave y es el de siempre."""
    ignorados_revision: int = 0
    """Directorios de paquetes en revisión de INE que no son de una tanda en revisión."""


def render_preparation_summary(summary: PreparationSummary) -> bytes:
    """JSON canónico (claves ordenadas, indent=2, `\\n` final) `preparacion_backoffice@1`."""
    document = {
        "esquema": PREPARATION_SUMMARY_SCHEMA,
        "metodo_huella": DEPLOYMENT_FINGERPRINT_METHOD,
        "huella_despliegue": summary.huella_despliegue,
        "sin_cambios": summary.sin_cambios,
        "municipios": list(summary.municipios),
        "municipios_indicios": list(summary.municipios_indicios),
        "ficheros": summary.ficheros,
        "bytes": summary.bytes,
    }
    if summary.municipios_revision is not None:
        document["municipios_revision"] = sorted(summary.municipios_revision)
        document["ignorados_revision"] = summary.ignorados_revision
    return (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
