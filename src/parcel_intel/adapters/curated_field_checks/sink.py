"""Escritura de `curated/campo/<ine>/<revisora>.json` — historia #658, ADR 0123 §6 (patrón del
ADR 0094 y de `curated_indicios/review_sink.py`).

Formato `campo@1` de #655 (el que lee `files.py`, que no cambia), serializado de forma
determinista: comprobaciones por (colección, id), claves en el orden `coleccion, id, indicio,
resultado, mes, huella_sha256, registrado_por, registrado_en, registro_id` (`indicio` solo en
indicios), `indent=2`, `ensure_ascii=False` y salto de línea final. Nunca `nota`, `fotos` ni
`comprobado_en`.

Escritura todo o nada por municipio: se prepara el directorio `<ine>/` entero en la zona
hermana `<root>/.campo-importando/<ine>/` (copiando byte a byte los ficheros que no se
reescriben) y se sustituye con dos `os.replace` (el anterior pasa a `<root>/.campo-anterior/
<ine>/`), con vuelta atrás si falla el segundo. Las zonas temporales se borran siempre. Se niega
si `<root>` es un directorio `candidatos` o `indicios`, o está dentro de uno, y si queda un
`.campo-anterior/` sin su destino (un corte entre los dos renombrados).
"""

import json
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.domain.field_check import FieldCheck
from parcel_intel.domain.field_check_import import FieldCheckReviewerFile
from parcel_intel.ports.errors import FieldCheckSinkError

FORMAT = "campo@1"
STAGING_DIRECTORY = ".campo-importando"
PREVIOUS_DIRECTORY = ".campo-anterior"
PROTECTED_DIRECTORIES = ("candidatos", "indicios")

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


def is_protected_directory(path: Path) -> bool:
    """`path` es un directorio `candidatos` o `indicios`, o está dentro de uno (CA5 de #658)."""
    parts = Path(os.path.abspath(path)).parts
    return any(name in parts for name in PROTECTED_DIRECTORIES)


def check_entry(check: FieldCheck) -> dict[str, object]:
    entry: dict[str, object] = {"coleccion": check.collection, "id": check.element_id}
    if check.indicio is not None:
        entry["indicio"] = check.indicio
    entry.update(
        {
            "resultado": check.result,
            "mes": check.month,
            "huella_sha256": check.fingerprint,
            "registrado_por": check.checked_by,
            "registrado_en": check.registered_at.isoformat(),
            "registro_id": check.record_id,
        }
    )
    return entry


def serialize_reviewer_file(municipality_code: str, file: FieldCheckReviewerFile) -> str:
    """Texto de `campo/<ine>/<file.reviewer>.json`."""
    document = {
        "formato": FORMAT,
        "municipio": municipality_code,
        "comprobaciones": [check_entry(c) for c in sorted(file.checks, key=lambda c: c.key)],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class CuratedFieldCheckFilesWriter:
    """Implementa `FieldCheckSink` sobre `<root>/<ine>/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _check_leftover(self) -> None:
        previous = self._root / PREVIOUS_DIRECTORY
        if not previous.is_dir():
            return
        try:
            orphaned = [e for e in previous.iterdir() if not (self._root / e.name).exists()]
        except OSError as error:
            raise FieldCheckSinkError(f"no se puede leer {PREVIOUS_DIRECTORY}/") from error
        if orphaned:
            # Un corte entre los dos `os.replace` de una ejecución anterior: lo de antes está ahí.
            raise FieldCheckSinkError(
                f"queda {PREVIOUS_DIRECTORY}/ de una ejecución cortada y falta el directorio "
                "de un municipio; devuélvelo a mano a su sitio"
            )

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[FieldCheckReviewerFile]
    ) -> None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise FieldCheckSinkError("código INE de 5 dígitos esperado")
        if is_protected_directory(self._root):
            raise FieldCheckSinkError("no se escribe nunca bajo curated/candidatos/ ni indicios/")
        names = {f"{f.reviewer}.json" for f in files}
        if len(names) != len(files):
            raise FieldCheckSinkError("dos ficheros para la misma revisora")
        texts = {f"{f.reviewer}.json": serialize_reviewer_file(municipality_code, f) for f in files}
        target = self._root / municipality_code
        staging_root = self._root / STAGING_DIRECTORY
        staging = staging_root / municipality_code
        previous_root = self._root / PREVIOUS_DIRECTORY
        previous = previous_root / municipality_code
        self._check_leftover()
        try:
            existing = sorted(target.iterdir(), key=lambda p: p.name) if target.is_dir() else []
        except OSError as error:
            raise FieldCheckSinkError(f"no se puede leer {municipality_code}/") from error
        keys = {f.reviewer.lower(): f.reviewer for f in files}
        for entry in existing:
            if not entry.is_file():
                raise FieldCheckSinkError(
                    f"{municipality_code}/ contiene algo que no es un fichero"
                )
            reviewer = keys.get(entry.stem.lower())
            if reviewer is not None and entry.stem != reviewer:
                raise FieldCheckSinkError(
                    f"un fichero de {municipality_code}/ coincide sin distinguir mayúsculas con "
                    "una revisora de la exportación"
                )
        try:
            for leftover in (staging_root, previous_root):
                if leftover.exists():
                    shutil.rmtree(leftover)
            staging.mkdir(parents=True)
            for entry in existing:
                if entry.name not in texts:
                    (staging / entry.name).write_bytes(entry.read_bytes())
            for name in sorted(texts):
                (staging / name).write_bytes(texts[name].encode("utf-8"))
            if target.exists():
                previous_root.mkdir(parents=True)
                os.replace(target, previous)
            os.replace(staging, target)
        except OSError as error:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise FieldCheckSinkError(
                f"no se pudo escribir {municipality_code}/ ({type(error).__name__})"
            ) from error
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
            if target.exists():
                shutil.rmtree(previous_root, ignore_errors=True)
