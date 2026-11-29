"""Imagen de trabajo de una hoja: el flujo JPEG del PDF tal cual (historia #307, ADR 0074)."""

import hashlib
import os
import re
from pathlib import Path

from parcel_intel.adapters.catastro_historico.pdf import extract_jpeg
from parcel_intel.adapters.catastro_historico.raster import read_jpeg_header
from parcel_intel.domain.renovation_sheet import SheetImageInfo
from parcel_intel.ports.errors import SheetSourceUnavailableError

_INE_RE = re.compile(r"[0-9]{5}")


def is_valid_ine(ine: str) -> bool:
    return _INE_RE.fullmatch(ine) is not None


def extract_working_image(pdf: Path, ine: str, out_root: Path) -> tuple[SheetImageInfo, Path]:
    """Escribe `<out_root>/<ine>/trabajo/<image_sha256>.jpg` con los bytes del flujo, sin
    recodificar, con escritura atómica. Si ya existe con el mismo sha256, no lo reescribe.
    Falla sin escribir nada si el PDF no es admisible."""
    if not is_valid_ine(ine):
        raise ValueError("el código INE debe tener cinco dígitos")
    try:
        pdf_bytes = pdf.read_bytes()
    except OSError as exc:
        raise SheetSourceUnavailableError("no se puede leer el PDF indicado") from exc
    extracted = extract_jpeg(pdf_bytes)
    header = read_jpeg_header(extracted.data)
    image_sha256 = hashlib.sha256(extracted.data).hexdigest()
    info = SheetImageInfo(
        pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        image_sha256=image_sha256,
        width_px=header.width_px,
        height_px=header.height_px,
        page_rotate=extracted.page_rotate,
        jpeg_dpi=header.dpi,
    )
    target_dir = out_root / ine / "trabajo"
    target = target_dir / f"{image_sha256}.jpg"
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == image_sha256:
        return info, target
    target_dir.mkdir(parents=True, exist_ok=True)
    temporary = target_dir / f".{image_sha256}.jpg.tmp"
    temporary.write_bytes(extracted.data)
    os.replace(temporary, target)
    return info, target
