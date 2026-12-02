"""Imagen de trabajo y recorte de evidencia de las hojas encajadas — historia #306, ADR 0074.

Pillow solo se importa aquí. `SheetImageFiles` ubica la imagen de trabajo de una hoja (la que
dejó `catastro-historico extraer`, en `<derivado>/<ine>/trabajo/<imagen_sha256>.jpg`).
`SheetEvidenceFiles` recorta esa imagen alrededor del tramo del candidato, dibuja encima el
trazado (y, en un encaje aproximado, un halo del ancho del RMSE LOO) y escribe el PNG y un
manifiesto en `<derivado>/<ine>/evidencia_anotaciones/`. Es **solo uso interno** (Resolución de
la DGC de 2011): la carpeta de salida no puede estar bajo `site/` ni `curated/`, y el manifiesto
no lleva imagen ni geometría de la hoja.
"""

import hashlib
import io
import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.historic_sheet_annotation import (
    CROP_MARGIN_M,
    SheetEvidenceRecord,
    SheetImageRef,
    is_extrapolated,
    to_pixels,
)
from parcel_intel.domain.renovation_sheet import SOURCE_NAME, FittedSheet, SheetSpec
from parcel_intel.domain.renovation_sheet_points import PointSheetSpec
from parcel_intel.ports.errors import (
    CuratedSheetFormatError,
    CuratedSheetNotFoundError,
    HistoricSheetImageError,
)
from parcel_intel.ports.renovation_sheet import RenovationSheetInputPort

EVIDENCE_DIR = "evidencia_anotaciones"
MANIFEST_NAME = "manifiesto.json"
MANIFEST_FORMAT = "evidencia_hojas@1"
MAX_SIDE_PX = 1600
MIN_MARGIN_PX = 120.0
LINE_COLOR = (230, 20, 20, 255)
HALO_COLOR = (255, 220, 0, 90)
LINE_WIDTH_PX = 2

_FORBIDDEN_PARTS = frozenset({"site", "curated"})
_INE_RE = re.compile(r"[0-9]{5}")


def _check_internal(root: Path) -> None:
    if _FORBIDDEN_PARTS & set(root.resolve().parts):
        raise ValueError(
            "la evidencia de hojas históricas es interna: no puede ir a site/ ni a curated/"
        )


class SheetImageFiles:
    """`HistoricSheetImagePort` sobre la entrada humana de `curated/catastro_historico/`."""

    def __init__(self, inputs: RenovationSheetInputPort) -> None:
        self._inputs = inputs

    def describe(self, unit_id: str) -> SheetImageRef:
        try:
            method = self._inputs.read_method(unit_id)
            spec: SheetSpec | PointSheetSpec = (
                self._inputs.read_sheet(unit_id)
                if method == "cuadricula"
                else self._inputs.read_point_sheet(unit_id)
            )
        except (CuratedSheetNotFoundError, CuratedSheetFormatError):
            raise HistoricSheetImageError(unit_id, "no se puede leer hoja.json") from None
        return SheetImageRef(
            unit_id=unit_id,
            image_sha256=spec.image_sha256,
            width_px=spec.image_width_px,
            height_px=spec.image_height_px,
            scale_denominator=spec.scale_denominator,
            access_date=spec.accessed_at,
        )


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


class SheetEvidenceFiles:
    """`HistoricSheetEvidencePort`. `root` es `data/derived/catastro_historico/`."""

    def __init__(self, root: Path) -> None:
        _check_internal(root)
        self._root = root

    def _directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code / EVIDENCE_DIR

    def render(
        self, candidate: CutCandidate, sheet: FittedSheet, image: SheetImageRef
    ) -> SheetEvidenceRecord:
        unit_id = sheet.unit_id
        jpeg_path = self._root / sheet.municipality_code / "trabajo" / f"{image.image_sha256}.jpg"
        try:
            data = jpeg_path.read_bytes()
        except OSError:
            raise HistoricSheetImageError(unit_id, "falta la imagen de trabajo (extraer)") from None
        if hashlib.sha256(data).hexdigest() != image.image_sha256:
            raise HistoricSheetImageError(unit_id, "la imagen de trabajo no es la de hoja.json")
        try:
            with Image.open(io.BytesIO(data)) as opened:
                opened.load()
                source = opened.convert("RGB")
        except (OSError, SyntaxError):
            raise HistoricSheetImageError(
                unit_id, "la imagen de trabajo no se puede leer"
            ) from None
        if source.size != (image.width_px, image.height_px):
            raise HistoricSheetImageError(unit_id, "las dimensiones no son las de hoja.json")

        transform = sheet.transform
        det = abs(transform.b * transform.f - transform.c * transform.e)
        metres_per_px = math.sqrt(det)
        lines_px = [to_pixels(sheet, line) for line in candidate.stretch.lines if len(line) >= 2]
        xs = [p[0] for line in lines_px for p in line]
        ys = [p[1] for line in lines_px for p in line]
        margin = max(MIN_MARGIN_PX, CROP_MARGIN_M / metres_per_px)
        left = max(0, math.floor(min(xs) - margin))
        top = max(0, math.floor(min(ys) - margin))
        right = min(image.width_px, math.ceil(max(xs) + margin))
        bottom = min(image.height_px, math.ceil(max(ys) + margin))
        if right <= left or bottom <= top:
            raise HistoricSheetImageError(unit_id, "el tramo queda fuera de la imagen")
        crop = source.crop((left, top, right, bottom)).convert("RGBA")
        factor = min(1.0, MAX_SIDE_PX / max(crop.size))
        if factor < 1.0:
            crop = crop.resize(
                (max(1, round(crop.width * factor)), max(1, round(crop.height * factor))),
                Image.Resampling.LANCZOS,
            )
        out_mpp = metres_per_px / factor

        def local(point: tuple[float, float]) -> tuple[float, float]:
            return ((point[0] - left) * factor, (point[1] - top) * factor)

        halo_m: float | None = None
        if sheet.accuracy == "aproximada":
            halo_m = sheet.loo_rmse_m
            halo = Image.new("RGBA", crop.size, (0, 0, 0, 0))
            draw_halo = ImageDraw.Draw(halo)
            width = max(LINE_WIDTH_PX + 2, round(2 * halo_m / out_mpp))
            for line in lines_px:
                draw_halo.line(
                    [local(p) for p in line], fill=HALO_COLOR, width=width, joint="curve"
                )
            crop = Image.alpha_composite(crop, halo)
        draw = ImageDraw.Draw(crop)
        for line in lines_px:
            draw.line([local(p) for p in line], fill=LINE_COLOR, width=LINE_WIDTH_PX)

        buffer = io.BytesIO()
        crop.convert("RGB").save(buffer, format="PNG", optimize=False)
        png = buffer.getvalue()
        name = f"{candidate.candidate_id}__{unit_id}.png"
        _write_atomic(self._directory(sheet.municipality_code) / name, png)
        return SheetEvidenceRecord(
            candidate_id=candidate.candidate_id,
            unit_id=unit_id,
            product=sheet.product,
            polygon=sheet.polygon,
            sheet_label=sheet.sheet_label,
            png_sha256=hashlib.sha256(png).hexdigest(),
            png_file=name,
            scale_denominator=image.scale_denominator,
            metres_per_pixel=round(out_mpp, 4),
            width_px=crop.width,
            height_px=crop.height,
            halo_m=None if halo_m is None else round(halo_m, 2),
            extrapolated=is_extrapolated(sheet, candidate.stretch.lines),
        )

    def write_manifest(self, municipality_code: str, records: Sequence[SheetEvidenceRecord]) -> str:
        if not _INE_RE.fullmatch(municipality_code):
            raise HistoricSheetImageError(municipality_code, "código de municipio no válido")
        document = {
            "formato": MANIFEST_FORMAT,
            "municipio": municipality_code,
            "uso": "solo uso interno (Resolución de la DGC de 23-03-2011); no se publica",
            "procedencia": SOURCE_NAME,
            "recortes": [
                {
                    "candidate_id": r.candidate_id,
                    "hoja": r.unit_id,
                    "producto": r.product,
                    "poligono": r.polygon,
                    "etiqueta_hoja": r.sheet_label,
                    "png": r.png_file,
                    "sha256": r.png_sha256,
                    "escala": f"1:{r.scale_denominator}",
                    "metros_por_pixel": r.metres_per_pixel,
                    "ancho_px": r.width_px,
                    "alto_px": r.height_px,
                    "halo_m": r.halo_m,
                    "extrapolado": r.extrapolated,
                }
                for r in sorted(records, key=lambda r: (r.candidate_id, r.unit_id))
            ],
        }
        text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        path = self._directory(municipality_code) / MANIFEST_NAME
        _write_atomic(path, text.encode("utf-8"))
        return str(path)
