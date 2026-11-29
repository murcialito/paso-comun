"""Imagen de trabajo de una hoja y localizador de cruces de cuadrícula (historia #307, ADR 0074).

Pillow solo se importa aquí. Se trabaja siempre en los píxeles del JPEG guardado: nunca los de
un visor de PDF que aplique `/Rotate` o EXIF. Coordenadas continuas: el píxel (0, 0) ocupa
[0, 1) × [0, 1) y su centro es (0,5; 0,5).
"""

import hashlib
import io
import math
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import numpy as np
from numpy.typing import NDArray
from PIL import Image, UnidentifiedImageError

from parcel_intel.adapters.catastro_historico.pdf import extract_jpeg
from parcel_intel.domain.renovation_sheet import (
    CrossMeasurement,
    GridAxes,
    PixelPoint,
    SheetImageInfo,
)
from parcel_intel.ports.errors import (
    RawImageMismatchError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
)

MAX_PIXELS = 200_000_000
# Respuesta mínima (0..1) del semibrazo más débil para dar por bueno un cruce.
DEFAULT_MIN_SCORE = 0.5
_ARM_START_PX = 3.0
_REFINE_START_PX = 6.0
_REFINE_HALF_WIDTH_PX = 4
_REFINE_ITERATIONS = 3
_EXIF_ORIENTATION = 0x0112

Float2D = NDArray[np.float32]

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclass(frozen=True)
class JpegHeader:
    width_px: int
    height_px: int
    dpi: tuple[float, float] | None


def read_jpeg_header(jpeg: bytes, max_pixels: int | None = None) -> JpegHeader:
    """Dimensiones, ppp y orientación del JPEG sin decodificarlo entero."""
    if max_pixels is None:
        max_pixels = MAX_PIXELS
    limit_text = f"imagen de más de {max_pixels / 1_000_000:g} Mpx"
    try:
        with Image.open(io.BytesIO(jpeg)) as image:
            if image.format != "JPEG":
                raise SheetPdfFormatError("la imagen no es un JPEG")
            width, height = image.size
            if width * height > max_pixels:
                raise SheetPdfFormatError(limit_text)
            orientation = image.getexif().get(_EXIF_ORIENTATION, 1)
            dpi_raw = image.info.get("dpi")
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise SheetPdfFormatError("el JPEG no se puede leer") from exc
    except Image.DecompressionBombError as exc:
        raise SheetPdfFormatError(limit_text) from exc
    if orientation != 1:
        raise SheetPdfFormatError("el JPEG lleva una orientación EXIF distinta de 1")
    dpi: tuple[float, float] | None = None
    if isinstance(dpi_raw, tuple) and len(dpi_raw) == 2:
        dx, dy = float(dpi_raw[0]), float(dpi_raw[1])
        if dx > 1 and dy > 1:  # JFIF sin unidades declara 1 x 1
            dpi = (dx, dy)
    return JpegHeader(width_px=width, height_px=height, dpi=dpi)


def _sample(
    dark: Float2D, cols: NDArray[np.float64], rows: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Interpolación bilineal en coordenadas continuas; fuera de la imagen vale 0."""
    height, width = dark.shape
    x = cols - 0.5
    y = rows - 0.5
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = x - x0
    fy = y - y0
    out = np.zeros(x.shape, dtype=np.float64)
    for dy, wy in ((0, 1.0 - fy), (1, fy)):
        for dx, wx in ((0, 1.0 - fx), (1, fx)):
            xi = x0 + dx
            yi = y0 + dy
            inside = (xi >= 0) & (xi < width) & (yi >= 0) & (yi < height)
            values = np.zeros(x.shape, dtype=np.float64)
            values[inside] = dark[yi[inside], xi[inside]]
            out += values * wx * wy
    return out


def _unit(vector: tuple[float, float]) -> tuple[float, float]:
    norm = math.hypot(vector[0], vector[1])
    if norm == 0.0:
        raise ValueError("eje de la rejilla nulo")
    return vector[0] / norm, vector[1] / norm


class NumpySheetRaster:
    def __init__(
        self, info: SheetImageInfo, dark: Float2D, min_score: float = DEFAULT_MIN_SCORE
    ) -> None:
        self._info = info
        self._dark = dark
        self._min_score = min_score

    @property
    def info(self) -> SheetImageInfo:
        return self._info

    def locate_cross(
        self, near: PixelPoint, radius_px: float, arm_px: float, axes: GridAxes
    ) -> CrossMeasurement | None:
        east = _unit(axes.east)
        north = _unit(axes.north)
        radius = int(math.floor(radius_px))
        offsets = np.arange(-radius, radius + 1, dtype=np.float64)
        grid_dx, grid_dy = np.meshgrid(offsets, offsets)  # filas: dy; columnas: dx
        cols = near.col + grid_dx.ravel()
        rows = near.row + grid_dy.ravel()

        steps = np.arange(_ARM_START_PX, arm_px + 1e-9, 1.0)
        arm_means = []
        for direction in (east, (-east[0], -east[1]), north, (-north[0], -north[1])):
            samples = _sample(
                self._dark,
                cols[:, None] + steps[None, :] * direction[0],
                rows[:, None] + steps[None, :] * direction[1],
            )
            arm_means.append(samples.mean(axis=1))
        weakest = np.min(np.stack(arm_means), axis=0)

        background = self._window_median(near, radius)
        response = weakest - background
        best_value = float(response.max())
        # Desempate determinista: la fila más pequeña y, dentro de ella, la columna más pequeña.
        # `meshgrid` ordena por fila y luego por columna, así que `argmax` ya lo cumple.
        best = int(np.argmax(response))
        score = min(1.0, max(0.0, best_value))
        if score < self._min_score:
            return None
        centre = (float(cols[best]), float(rows[best]))
        refined = self._refine(centre, east, north, arm_px, background)
        return CrossMeasurement(position=PixelPoint(col=refined[0], row=refined[1]), score=score)

    def _window_median(self, near: PixelPoint, radius: int) -> float:
        height, width = self._dark.shape
        x0 = max(0, int(math.floor(near.col)) - radius)
        x1 = min(width, int(math.floor(near.col)) + radius + 1)
        y0 = max(0, int(math.floor(near.row)) - radius)
        y1 = min(height, int(math.floor(near.row)) + radius + 1)
        if x0 >= x1 or y0 >= y1:
            return 0.0
        return float(np.median(self._dark[y0:y1, x0:x1]))

    def _refine(
        self,
        centre: tuple[float, float],
        east: tuple[float, float],
        north: tuple[float, float],
        arm_px: float,
        background: float,
    ) -> tuple[float, float]:
        """Centroide del perfil transversal de los brazos, que da el desplazamiento del centro."""
        steps = np.arange(_REFINE_START_PX, max(arm_px, _REFINE_START_PX + 1.0) + 1e-9, 1.0)
        lateral = np.arange(-_REFINE_HALF_WIDTH_PX, _REFINE_HALF_WIDTH_PX + 1, dtype=np.float64)
        cx, cy = centre
        for _ in range(_REFINE_ITERATIONS):
            shifts: list[float] = []
            # Los brazos a lo largo de `east` dan el desplazamiento según `north`, y al revés.
            for along, across in ((east, north), (north, east)):
                profile = np.zeros(lateral.shape, dtype=np.float64)
                for sign in (1.0, -1.0):
                    for k, s in enumerate(lateral):
                        profile[k] += _sample(
                            self._dark,
                            cx + sign * steps * along[0] + s * across[0],
                            cy + sign * steps * along[1] + s * across[1],
                        ).mean()
                profile = np.clip(profile / 2.0 - background, 0.0, None)
                total = float(profile.sum())
                shifts.append(float((lateral * profile).sum() / total) if total > 0.0 else 0.0)
            cx += shifts[0] * north[0] + shifts[1] * east[0]
            cy += shifts[0] * north[1] + shifts[1] * east[1]
        return cx, cy


class PdfSheetRasterAdapter:
    """`SheetRasterPort` sobre PDF reales: `pdf` es relativo a `data_root`."""

    def __init__(self, data_root: Path, min_score: float = DEFAULT_MIN_SCORE) -> None:
        self._data_root = data_root
        self._min_score = min_score

    def open(
        self, pdf: str, pdf_sha256: str, image_sha256: str, min_score: float | None = None
    ) -> NumpySheetRaster:
        """`min_score` es el de la hoja (enmienda #308 del ADR 0074); con `None`, el del
        constructor."""
        path = PurePosixPath(pdf)
        if path.is_absolute() or ".." in path.parts or not pdf:
            raise SheetSourceUnavailableError("la ruta del PDF debe ser relativa y sin «..»")
        file = self._data_root.joinpath(*path.parts)
        try:
            pdf_bytes = file.read_bytes()
        except OSError as exc:
            raise SheetSourceUnavailableError("falta el PDF de la hoja") from exc
        if hashlib.sha256(pdf_bytes).hexdigest() != pdf_sha256:
            raise RawImageMismatchError(path.name, "el sha256 del PDF no es el declarado")
        extracted = extract_jpeg(pdf_bytes)
        if hashlib.sha256(extracted.data).hexdigest() != image_sha256:
            raise RawImageMismatchError(path.name, "el sha256 de la imagen no es el declarado")
        header = read_jpeg_header(extracted.data)
        try:
            with Image.open(io.BytesIO(extracted.data)) as image:
                grey = np.asarray(image.convert("L"), dtype=np.float32)
        except (OSError, SyntaxError) as exc:
            raise SheetPdfFormatError("el JPEG no se puede decodificar") from exc
        dark: Float2D = (1.0 - grey / 255.0).astype(np.float32)
        info = SheetImageInfo(
            pdf_sha256=pdf_sha256,
            image_sha256=image_sha256,
            width_px=header.width_px,
            height_px=header.height_px,
            page_rotate=extracted.page_rotate,
            jpeg_dpi=header.dpi,
        )
        return NumpySheetRaster(info, dark, self._min_score if min_score is None else min_score)
