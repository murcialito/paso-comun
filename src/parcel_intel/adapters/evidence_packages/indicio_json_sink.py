"""Sink de los paquetes de indicios: `<salida>/<ine>/<tramo_id>.json` e `indice.json`
(historia #563, ADR de #513 §3).

Mismo patrón que `json_sink.py` (ADR 0080): `dump_compact` (claves ordenadas, separadores
compactos, `\\n` final: mismos bytes en dos ejecuciones), última barrera
`indicio_package_problems` y tope `INDICIO_PACKAGE_MAX_BYTES` ANTES de escribir nada, y
escritura todo o nada con zona de preparación, dos `os.replace` y vuelta atrás. Nunca bajo
`site/`: el constructor se niega.
"""

import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path

from parcel_intel.adapters.evidence_packages.json_sink import STAGING_DIRECTORY, is_under_site
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_FILE_NAME,
    INDICIO_CROSSINGS_MAX_BYTES,
    indicio_crossings_problems,
)
from parcel_intel.domain.indicio_groups_document import (
    INDICIO_GROUPS_FILE_NAME,
    INDICIO_GROUPS_MAX_BYTES,
    indicio_groups_problems,
)
from parcel_intel.domain.indicio_package import (
    INDICIO_INDEX_FILE_NAME,
    INDICIO_PACKAGE_MAX_BYTES,
    TRAMO_ID_RE,
    indicio_package_problems,
)
from parcel_intel.domain.watercourse_crossing_document import (
    WATERCOURSE_CROSSINGS_FILE_NAME,
    WATERCOURSE_CROSSINGS_MAX_BYTES,
    watercourse_crossings_problems,
)
from parcel_intel.ports.errors import IndicioPackageRejectedError, IndicioPackageWriteError
from parcel_intel.ports.evidence_package_sink import WrittenPackages


def serialize(
    municipality_code: str, documents: Mapping[str, Mapping[str, object]]
) -> dict[str, str]:
    """Texto de cada fichero, por nombre, o `IndicioPackageRejectedError` con todos los
    problemas (sin valores) si alguno no pasa la barrera o el tope."""
    texts: dict[str, str] = {}
    problems: list[str] = []
    for name in sorted(documents):
        document = documents[name]
        crossings = name == INDICIO_CROSSINGS_FILE_NAME
        watercourse = name == WATERCOURSE_CROSSINGS_FILE_NAME
        groups = name == INDICIO_GROUPS_FILE_NAME
        if name not in (
            INDICIO_INDEX_FILE_NAME,
            INDICIO_CROSSINGS_FILE_NAME,
            WATERCOURSE_CROSSINGS_FILE_NAME,
            INDICIO_GROUPS_FILE_NAME,
        ) and not (name.endswith(".json") and TRAMO_ID_RE.fullmatch(name.removesuffix(".json"))):
            problems.append(f"{name}: nombre de fichero no válido")
            continue
        if crossings:
            found: Sequence[str] = indicio_crossings_problems(document)
        elif watercourse:
            found = watercourse_crossings_problems(document)
        elif groups:
            found = indicio_groups_problems(document)
        else:
            found = indicio_package_problems(
                document, "indice" if name == INDICIO_INDEX_FILE_NAME else "paquete"
            )
        problems += [f"{name}: {p}" for p in found]
        text = dump_compact(dict(document))
        size = len(text.encode("utf-8"))
        limit = (
            INDICIO_CROSSINGS_MAX_BYTES
            if crossings
            else WATERCOURSE_CROSSINGS_MAX_BYTES
            if watercourse
            else INDICIO_GROUPS_MAX_BYTES
            if groups
            else INDICIO_PACKAGE_MAX_BYTES
        )
        if size > limit:
            problems.append(f"{name}: pesa {size} bytes, por encima del tope de {limit}")
        texts[name] = text
    if problems:
        raise IndicioPackageRejectedError(municipality_code, tuple(problems))
    return texts


class JsonIndicioPackageSink:
    """Implementa `IndicioPackageSink` sobre `output_dir` (por defecto
    `data/derived/backoffice/paquetes_indicios`). Nunca bajo `site/`."""

    def __init__(self, output_dir: Path) -> None:
        if is_under_site(output_dir):
            raise ValueError("los paquetes de indicios son internos; nunca bajo site/")
        self._output = output_dir

    def write(
        self, municipality_code: str, documents: Mapping[str, Mapping[str, object]]
    ) -> WrittenPackages:
        code = municipality_code
        texts = serialize(code, documents)
        staging_root = self._output / STAGING_DIRECTORY
        staging = staging_root / code
        previous = staging_root / f"{code}.anterior"
        target = self._output / code
        try:
            for leftover in (staging, previous):
                if leftover.exists():
                    shutil.rmtree(leftover)
            staging.mkdir(parents=True)
            for name in sorted(texts):
                (staging / name).write_bytes(texts[name].encode("utf-8"))
            if target.exists():
                os.replace(target, previous)
            os.replace(staging, target)
            if previous.exists():
                shutil.rmtree(previous)
        except OSError as error:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise IndicioPackageWriteError(code, type(error).__name__) from error
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
        return WrittenPackages(
            directory=code,
            files=len(texts),
            size_bytes=sum(len(text.encode("utf-8")) for text in texts.values()),
        )
