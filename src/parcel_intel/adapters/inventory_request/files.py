"""Revisión jurídica y página estática del modelo de solicitud — historia #249.

`curated/inventario/solicitud/revision_juridica.json` es una entrada humana en un repo público:
claves cerradas `revisado` (bool), `fecha` (ISO) y `huella_texto` (sha256). Se lee con stdlib y
los motivos nombran campos, nunca valores. Fichero ausente = sin revisión.
"""

import html
import json
import os
import re
import tempfile
from datetime import date
from pathlib import Path

from parcel_intel.domain.inventory_request_template import (
    BODY_PARAGRAPHS,
    LICENSE_NOTE,
    NOTICE,
    PAGE_FILENAME,
    PAGE_TITLE,
    LegalReview,
)

DEFAULT_REVIEW_PATH = Path("curated/inventario/solicitud/revision_juridica.json")
_KEYS = {"revisado", "fecha", "huella_texto"}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class LegalReviewFileError(Exception):
    pass


class CuratedLegalReviewFile:
    def __init__(self, path: Path = DEFAULT_REVIEW_PATH) -> None:
        self._path = path

    def load(self) -> LegalReview | None:
        if not self._path.exists():
            return None
        try:
            document = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise LegalReviewFileError("no es un JSON legible") from None
        if not isinstance(document, dict):
            raise LegalReviewFileError("la raíz no es un objeto")
        if set(document) != _KEYS:
            raise LegalReviewFileError("claves distintas de las admitidas")
        reviewed = document["revisado"]
        if not isinstance(reviewed, bool):
            raise LegalReviewFileError("revisado")
        try:
            review_date = date.fromisoformat(str(document["fecha"]))
        except ValueError:
            raise LegalReviewFileError("fecha") from None
        fingerprint = document["huella_texto"]
        if not isinstance(fingerprint, str) or not _SHA256_RE.match(fingerprint):
            raise LegalReviewFileError("huella_texto")
        return LegalReview(reviewed, review_date, fingerprint)


_CSS = (
    "body{font:16px/1.5 system-ui,sans-serif;max-width:42rem;margin:2rem auto;padding:0 1rem;"
    "color:#111}.aviso{border:2px solid #111;padding:.75rem 1rem;margin:1rem 0;font-weight:600}"
    "footer{margin-top:2rem;font-size:.85rem;color:#444}"
    "@media print{.aviso{border-color:#000}}"
)


def render_page() -> str:
    """HTML autosuficiente (sin red, sin formulario, imprimible) y determinista."""
    paragraphs = "\n".join(f"<p>{html.escape(text)}</p>" for text in BODY_PARAGRAPHS)
    return (
        '<!DOCTYPE html>\n<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(PAGE_TITLE)}</title>\n<style>{_CSS}</style>\n</head>\n<body>\n"
        f"<h1>{html.escape(PAGE_TITLE)}</h1>\n"
        f'<p class="aviso" role="note">{html.escape(NOTICE)}</p>\n'
        f"{paragraphs}\n"
        f"<footer>{html.escape(LICENSE_NOTE)}</footer>\n</body>\n</html>\n"
    )


class StaticRequestPage:
    def __init__(self, out_dir: Path) -> None:
        self._target = out_dir / PAGE_FILENAME

    def publish(self) -> str:
        self._target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self._target.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(render_page().encode("utf-8"))
            os.replace(tmp_name, self._target)
        finally:
            Path(tmp_name).unlink(missing_ok=True)
        return str(self._target)

    def withdraw(self) -> None:
        self._target.unlink(missing_ok=True)
