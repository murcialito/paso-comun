"""Serie de imágenes y mapa estático del dossier de un tramo (historia #193, ADR 0061 §6).

Funciones puras que construyen los tipos del contrato de #190 (`DossierImageSeries`,
`DossierMap`, que viven en `domain/dossier.py`) a partir de las imágenes publicables de
#172 (`PublishedComparison`) y del trazado del tramo en EPSG:25830. El HTML y el SVG los
escribe la plantilla (`dossier_render`); aquí solo hay números y textos ya redactados por
#172. Solo stdlib.
"""

import math
from collections.abc import Callable

from parcel_intel.domain.dossier import (
    IMAGE_SIGNATURES,
    MAX_SVG_SIDE_PX,
    DossierImage,
    DossierImageOmission,
    DossierImageSeries,
    DossierImageWindow,
    DossierMap,
    ImageMime,
    InvalidDossierError,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_comparison import (
    COMPARISON_LICENSE,
    ComparisonNotes,
    PublishedComparison,
)

MAP_MAX_SIDE_PX = 480
MAP_MARGIN_PX = 24
_METRIC_SRID = 25830
_BAR_MAX_FRACTION = 0.4


def _period_start(period: str) -> int:
    digits = period[:4]
    if not digits.isdigit():
        raise InvalidDossierError("imagen: periodo", "no empieza por un año")
    return int(digits)


def image_mime_of(content: bytes) -> ImageMime:
    """MIME de una imagen según su firma (historia #419): JPEG o PNG. Nunca supone uno por
    defecto: unos bytes sin ninguna de las dos firmas son un error de la serie."""
    if content.startswith(IMAGE_SIGNATURES["image/png"]):
        return "image/png"
    if content.startswith(IMAGE_SIGNATURES["image/jpeg"]):
        return "image/jpeg"
    raise InvalidDossierError("imagen: contenido", "no empieza por la firma de JPEG ni PNG")


def build_dossier_images(
    published: PublishedComparison,
    notes: ComparisonNotes,
    bytes_of: Callable[[int, str], bytes],
) -> DossierImageSeries:
    """Serie del dossier: una vista por ventana, imágenes con sus bytes (`bytes_of(vista,
    franja)`, 0-based) y las franjas omitidas y huecos con los textos de #172. Las notas
    llevan los huecos declarados y los avisos obligatorios de las fuentes (sin repetir)."""
    windows: list[DossierImageWindow] = []
    extra: list[str] = []
    for index, window in enumerate(published.windows):
        images = []
        for image in window.images:
            content = bytes_of(index, image.slot)
            images.append(
                DossierImage(
                    content=content,
                    mime_type=image_mime_of(content),
                    alt_text=image.alt_text,
                    period=image.period,
                    period_start=_period_start(image.period),
                    resolution_m=image.resolution_m,
                    attribution=image.attribution,
                    provenance=Provenance(
                        source=image.source,
                        url=image.url,
                        retrieved_at=image.retrieved_at,
                        license=COMPARISON_LICENSE,
                        redistribution=Redistribution.PUBLIC,
                    ),
                )
            )
            if image.notice is not None and image.notice not in extra:
                extra.append(image.notice)
        windows.append(
            DossierImageWindow(
                width_px=window.width_px,
                height_px=window.height_px,
                stretch_px=window.stretch_px,
                images=tuple(images),
                omissions=tuple(DossierImageOmission(o.slot, o.text) for o in window.omitted),
            )
        )
    gaps = tuple(gap.text for gap in notes.gaps)
    return DossierImageSeries(windows=tuple(windows), notes=gaps + tuple(extra))


def _nice_length(limit_m: float) -> int:
    """Mayor longitud de la forma 1, 2 o 5 × 10^k metros que no pasa de `limit_m` (mínimo 1)."""
    if limit_m < 1:
        return 1
    exponent = math.floor(math.log10(limit_m))
    best = 1
    for k in (exponent - 1, exponent):
        for mantissa in (1, 2, 5):
            value = mantissa * 10**k
            if best < value <= limit_m:
                best = value
    return int(best)


def build_dossier_map(stretch: MultiLineGeometry) -> DossierMap:
    """Trazado proyectado a plano (EPSG:25830 → píxeles, y hacia abajo) sobre un recuadro con
    margen y barra de escala con longitud redonda en metros. Determinista; coordenadas con
    un decimal."""
    if stretch.srid != _METRIC_SRID:
        raise InvalidDossierError("mapa: trazado", "no está en EPSG:25830")
    parts = [part for part in stretch.lines if len(part) >= 2]
    if not parts:
        raise InvalidDossierError("mapa: trazado", "sin ninguna parte medible")
    xs = [x for part in parts for x, _ in part]
    ys = [y for part in parts for _, y in part]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    extent_x, extent_y = max_x - min_x, max_y - min_y
    drawable = MAP_MAX_SIDE_PX - 2 * MAP_MARGIN_PX
    scale = drawable / max(extent_x, extent_y, 1.0)  # píxeles por metro
    width = min(MAX_SVG_SIDE_PX, math.ceil(extent_x * scale) + 2 * MAP_MARGIN_PX)
    height = min(MAX_SVG_SIDE_PX, math.ceil(extent_y * scale) + 2 * MAP_MARGIN_PX)
    lines = tuple(
        tuple(
            (
                round(MAP_MARGIN_PX + (x - min_x) * scale, 1),
                round(MAP_MARGIN_PX + (max_y - y) * scale, 1),
            )
            for x, y in part
        )
        for part in parts
    )
    bar_m = _nice_length((width - 2 * MAP_MARGIN_PX) * _BAR_MAX_FRACTION / scale)
    return DossierMap(
        width_px=width,
        height_px=height,
        lines_px=lines,
        scale_bar_px=round(bar_m * scale, 1),
        scale_bar_m=bar_m,
    )
