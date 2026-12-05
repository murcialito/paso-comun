"""Colocación en la caché de la imagen de una página de PDF (historia #537, ADR 0110).

Deja `<cache>/<unit_id>.jpg` (el flujo JPEG tal cual) y `<cache>/<unit_id>.provenance.json`
con las claves exactas de la decisión 3 del ADR 0110. El cuerpo se escribe antes que el sidecar
y nunca se sobrescribe. Todo se comprueba antes de escribir; si algo falla no queda nada. La
salida no lleva texto del PDF ni rutas.
"""

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from parcel_intel.adapters.cartografia_historica.pdf_page import extract_page_jpeg
from parcel_intel.adapters.catastro_historico.raster import read_jpeg_header
from parcel_intel.domain.historic_trail import PAGED_DOCUMENTS, PagedDocumentKind, paged_document_id
from parcel_intel.ports.errors import (
    RawImageMismatchError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
)

DOCUMENT_OPTIONS: dict[str, PagedDocumentKind] = {
    "loup": "plano_real_sitio",
    "aguirre": "topografia_grabada",
}
"""`--documento` del comando -> tipo de documento paginado."""

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SIDECAR_KEYS = frozenset(
    {
        "fuente",
        "url",
        "fecha_descarga",
        "licencia",
        "atribucion",
        "sha256",
        "formato",
        "ancho_px",
        "alto_px",
        "pdf_sha256",
        "pagina",
    }
)


@dataclass(frozen=True)
class PlacedPageImage:
    status: Literal["colocada", "ya_estaba"]
    unit_id: str
    pdf_sha256: str
    image_sha256: str
    width_px: int
    height_px: int
    page: int
    body: Path


def parse_page(text: str) -> int:
    """Página (base 1) de un texto de la línea de órdenes; el mensaje no repite el valor."""
    if re.fullmatch(r"[0-9]{1,4}", text.strip()) is None:
        raise SheetPdfFormatError("la página debe ser un entero a partir de 1")
    return int(text)


def place_page_image(
    pdf: Path, kind: PagedDocumentKind, page: int, sheet: int, cache: Path
) -> PlacedPageImage:
    """Extrae la página `page` de `pdf` y la coloca en `cache` como imagen de la unidad
    `<slug>-p<NN>-h<sheet>`. Falla sin escribir nada si algo no cuadra."""
    document = PAGED_DOCUMENTS[kind]
    if isinstance(sheet, bool) or not 1 <= sheet <= 99:
        raise SheetPdfFormatError("la hoja de la unidad debe estar entre 1 y 99")
    try:
        document_id = paged_document_id(kind, page)
    except ValueError as exc:
        raise SheetPdfFormatError(
            f"la página pedida está fuera del documento, que tiene {document.pages}"
        ) from exc
    unit_id = f"{document_id}-h{sheet}"
    try:
        pdf_bytes = pdf.read_bytes()
    except OSError as exc:
        raise SheetSourceUnavailableError("no se puede leer el PDF indicado") from exc
    pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    retrieved_at = _read_pdf_provenance(pdf, pdf_sha256)
    extracted = extract_page_jpeg(pdf_bytes, page)
    header = read_jpeg_header(extracted.data)
    image_sha256 = hashlib.sha256(extracted.data).hexdigest()

    body_path = cache / f"{unit_id}.jpg"
    sidecar_path = cache / f"{unit_id}.provenance.json"
    placed = PlacedPageImage(
        status="colocada",
        unit_id=unit_id,
        pdf_sha256=pdf_sha256,
        image_sha256=image_sha256,
        width_px=header.width_px,
        height_px=header.height_px,
        page=page,
        body=body_path,
    )
    sidecar = {
        "fuente": document.provenance_source.format(page=page),
        "url": document.catalog_url,
        "fecha_descarga": retrieved_at.isoformat(),
        "licencia": document.license,
        "atribucion": document.layer_attribution,
        "sha256": image_sha256,
        "formato": "image/jpeg",
        "ancho_px": header.width_px,
        "alto_px": header.height_px,
        "pdf_sha256": pdf_sha256,
        "pagina": page,
    }
    if sidecar_path.exists():
        _check_existing(unit_id, body_path, sidecar_path, image_sha256)
        return _with_status(placed, "ya_estaba")
    if body_path.exists():  # cuerpo huérfano: solo vale si es esta misma imagen
        if hashlib.sha256(body_path.read_bytes()).hexdigest() != image_sha256:
            raise RawImageMismatchError(
                unit_id, "la caché ya tiene otra imagen y no se sobrescribe"
            )
    else:
        cache.mkdir(parents=True, exist_ok=True)
        _write_atomic(body_path, extracted.data)
    _write_atomic(sidecar_path, json.dumps(sidecar, sort_keys=True, indent=2).encode("utf-8"))
    return placed


def _with_status(
    placed: PlacedPageImage, status: Literal["colocada", "ya_estaba"]
) -> PlacedPageImage:
    return PlacedPageImage(
        status=status,
        unit_id=placed.unit_id,
        pdf_sha256=placed.pdf_sha256,
        image_sha256=placed.image_sha256,
        width_px=placed.width_px,
        height_px=placed.height_px,
        page=placed.page,
        body=placed.body,
    )


def _check_existing(unit_id: str, body_path: Path, sidecar_path: Path, image_sha256: str) -> None:
    try:
        loaded = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RawImageMismatchError(unit_id, "el sidecar de la caché es ilegible") from exc
    if not isinstance(loaded, dict) or set(loaded) != _SIDECAR_KEYS:
        raise RawImageMismatchError(unit_id, "el sidecar de la caché no tiene las claves esperadas")
    if loaded["sha256"] != image_sha256:
        raise RawImageMismatchError(
            unit_id, "la caché ya tiene otra imagen para la unidad y no se sobrescribe"
        )
    try:
        body_sha = hashlib.sha256(body_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise RawImageMismatchError(unit_id, "falta el cuerpo de la imagen en la caché") from exc
    if body_sha != image_sha256:
        raise RawImageMismatchError(unit_id, "el cuerpo de la caché no coincide con su sidecar")


def _read_pdf_provenance(pdf: Path, pdf_sha256: str) -> date:
    """Fecha de descarga del `<pdf>.procedencia.json`, tras comprobar que su sha256 es el del
    PDF. Los mensajes no repiten valores."""
    path = pdf.with_name(pdf.name + ".procedencia.json")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SheetSourceUnavailableError(
            "falta el .procedencia.json del PDF o no se puede leer"
        ) from exc
    if not isinstance(loaded, dict):
        raise SheetSourceUnavailableError("el .procedencia.json del PDF no es un objeto")
    declared = loaded.get("sha256")
    if not isinstance(declared, str) or _SHA256_RE.fullmatch(declared) is None:
        raise SheetSourceUnavailableError("el .procedencia.json del PDF no declara un sha256")
    if declared != pdf_sha256:
        raise SheetPdfFormatError("el sha256 del PDF no coincide con el de su .procedencia.json")
    raw_date = loaded.get("fecha_descarga")
    try:
        return date.fromisoformat(str(raw_date))
    except ValueError as exc:
        raise SheetSourceUnavailableError(
            "el .procedencia.json del PDF no trae una fecha_descarga válida"
        ) from exc


def _write_atomic(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
