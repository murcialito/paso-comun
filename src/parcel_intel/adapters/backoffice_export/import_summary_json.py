"""Lee y escribe el `resumen_importacion@1` — historia #709 (hija A2 de #707).

Determinista: `indent=2`, `ensure_ascii=False`, orden del esquema, salto de línea final. Con
stdlib `json`; los errores no repiten ningún valor del fichero.
"""

import json
from pathlib import Path
from typing import Any

from parcel_intel.domain.import_summary import (
    ImportSummary,
    InvalidImportSummaryError,
    parse_summary,
    summary_document,
)
from parcel_intel.ports.errors import ImportSummaryFileError

MAX_SUMMARY_BYTES = 5_000_000


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("clave repetida")
    return dict(pairs)


class ImportSummaryFiles:
    def write(self, summary: ImportSummary, path: Path) -> None:
        text = json.dumps(summary_document(summary), indent=2, ensure_ascii=False, sort_keys=False)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text + "\n", encoding="utf-8")
        except OSError as error:
            raise ImportSummaryFileError("no se pudo escribir el resumen") from error

    def read(self, path: Path) -> ImportSummary:
        try:
            if path.stat().st_size > MAX_SUMMARY_BYTES:
                raise ImportSummaryFileError("resumen demasiado grande")
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise ImportSummaryFileError("no se pudo leer el resumen") from error
        try:
            document = json.loads(raw, object_pairs_hook=_reject_duplicates)
        except (ValueError, RecursionError) as error:
            raise ImportSummaryFileError("el resumen no es JSON válido") from error
        try:
            return parse_summary(document)
        except InvalidImportSummaryError as error:
            raise ImportSummaryFileError(f"el resumen no es válido: {error}") from error
