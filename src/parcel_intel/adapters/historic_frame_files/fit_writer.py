"""Salida interna del encaje de fotogramas y render de la evidencia (historia #627; ADR de
#621 §3 y §5).

`<directorio>/<ine>/encajes/<candidate_id>-<vuelo>.encaje.json` y, si el veredicto es
aceptable, `<candidate_id>-<vuelo>.evidencia.jpg` (recorte en gris, banda semitransparente de
± LOO, trazado de 3 px, lado máximo 1.600 px, calidad 85, sin EXIF). Uso interno: el
constructor se niega a escribir bajo `site/` o `curated/`. Topes: encaje 200.000 bytes, evidencia
2.000.000; ninguna referencia catastral. Si algo falla no se escribe nada de esa unidad.
"""

import io
import math
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, UnidentifiedImageError

from parcel_intel.adapters.historic_frame_files.manifest_writer import forbidden_root
from parcel_intel.domain.historic_frame_fit import (
    EVIDENCE_LINE_PX,
    EVIDENCE_MAX_SIDE_PX,
    EVIDENCE_QUALITY,
    MAX_EVIDENCE_BYTES,
    MAX_FIT_BYTES,
    evidence_file_name,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.errors import HistoricFrameFileError

FIT_DIRECTORY = "encajes"
FIT_SUFFIX = ".encaje.json"
_BAND_COLOR = (255, 214, 0, 90)
_LINE_COLOR = (255, 0, 80, 255)


def _write_atomic(directory: Path, filename: str, data: bytes) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
        os.replace(tmp_name, directory / filename)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


class FrameFitFiles:
    """Implementa `FrameFitSink`."""

    def __init__(self, directory: Path) -> None:
        root = forbidden_root(directory)
        if root is not None:
            raise HistoricFrameFileError(f"los encajes son internos: no se escribe bajo {root}/")
        self._directory = directory

    def write(
        self,
        municipality_code: str,
        unit_key: str,
        encaje_json: str,
        evidence_jpeg: bytes | None,
    ) -> Path:
        data = encaje_json.encode("utf-8")
        if len(data) > MAX_FIT_BYTES:
            raise HistoricFrameFileError(f"el encaje pesa {len(data)} bytes (tope {MAX_FIT_BYTES})")
        if CADASTRAL_REFERENCE_RE.search(encaje_json) or PARCEL_LOCATOR_RE.search(encaje_json):
            raise HistoricFrameFileError("el encaje lleva una forma de referencia catastral")
        if evidence_jpeg is not None and len(evidence_jpeg) > MAX_EVIDENCE_BYTES:
            raise HistoricFrameFileError(
                f"la evidencia pesa {len(evidence_jpeg)} bytes (tope {MAX_EVIDENCE_BYTES})"
            )
        target = self._directory / municipality_code / FIT_DIRECTORY
        evidence = target / evidence_file_name(unit_key)
        if evidence_jpeg is not None:
            _write_atomic(target, evidence.name, evidence_jpeg)
        else:
            evidence.unlink(missing_ok=True)
        _write_atomic(target, f"{unit_key}{FIT_SUFFIX}", data)
        return target / f"{unit_key}{FIT_SUFFIX}"


class PillowFrameEvidenceRenderer:
    """Implementa `FrameEvidenceRenderer` con Pillow."""

    def render(
        self,
        crop_png: bytes,
        stretch_px: Sequence[Sequence[tuple[float, float]]],
        halo_px: float,
    ) -> bytes:
        try:
            with Image.open(io.BytesIO(crop_png)) as source:
                gray = source.convert("L")
        except (UnidentifiedImageError, OSError) as exc:
            raise HistoricFrameFileError("el recorte no es una imagen legible") from exc
        width, height = gray.size
        scale = min(1.0, EVIDENCE_MAX_SIDE_PX / max(width, height))
        out_size = (max(1, round(width * scale)), max(1, round(height * scale)))
        base = gray.resize(out_size, Image.Resampling.LANCZOS).convert("RGBA")
        band = Image.new("RGBA", out_size, (0, 0, 0, 0))
        band_draw = ImageDraw.Draw(band)
        band_width = max(1, math.ceil(2 * halo_px * scale))
        for line in stretch_px:
            scaled = [(x * scale, y * scale) for x, y in line]
            band_draw.line(scaled, fill=_BAND_COLOR, width=band_width, joint="curve")
        composed = Image.alpha_composite(base, band)
        draw = ImageDraw.Draw(composed)
        for line in stretch_px:
            scaled = [(x * scale, y * scale) for x, y in line]
            draw.line(scaled, fill=_LINE_COLOR, width=EVIDENCE_LINE_PX, joint="curve")
        buffer = io.BytesIO()
        composed.convert("RGB").save(buffer, format="JPEG", quality=EVIDENCE_QUALITY)
        return buffer.getvalue()
