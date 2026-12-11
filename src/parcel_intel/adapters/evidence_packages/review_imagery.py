"""Plan de imágenes de revisión de un indicio (historia #760, ADR 0134 §4).

`WmsReviewImageryPlanner` implementa `ReviewImageryPlanner`: reproyecta la geometría publicada
(WGS84) a EPSG:25830, arma el tramo (sin líneas, los anillos exteriores como líneas), toma las
ventanas de `review_windows` y, por ventana y franja de `COMPARISON_SLOTS`, la URL canónica del
primer vuelo de la franja (`comparison_window_url`: los mismos hosts y la misma forma `GetMap` que
piden la caché y el manifiesto). **Sin red**: no descarga nada; la imagen la pide el navegador de
la revisora. Sin elegir vuelo por disponibilidad: lo que no cubre un vuelo sale «Imagen no
disponible» en la ficha.
"""

from collections.abc import Sequence

from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.adapters.published_layers.projection import to_metric
from parcel_intel.domain.comparison_image import (
    COMPARISON_SLOTS,
    FLIGHTS,
    DegenerateStretchError,
    attribution_for,
    stretch_pixels,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.review_imagery import (
    ReviewImage,
    ReviewImagery,
    ReviewWindow,
    review_windows,
)

_SRID = 25830


def _metric(line: Sequence[Sequence[float]]) -> tuple[tuple[float, float], ...]:
    return to_metric(tuple((float(p[0]), float(p[1])) for p in line))


class WmsReviewImageryPlanner:
    def plan(
        self,
        lines: Sequence[Sequence[tuple[float, float]]],
        polygons: Sequence[Sequence[Sequence[tuple[float, float]]]],
    ) -> ReviewImagery | None:
        sources = [line for line in lines if len(line) >= 2]
        if not sources:
            sources = [polygon[0] for polygon in polygons if polygon and len(polygon[0]) >= 2]
        stretch = MultiLineGeometry(tuple(_metric(line) for line in sources), _SRID)
        try:
            windows, truncated = review_windows(stretch)
        except DegenerateStretchError:
            return None
        planned: list[ReviewWindow] = []
        for window in windows:
            images: list[ReviewImage] = []
            for slot in COMPARISON_SLOTS:
                vintage = slot.vintages[0]
                flight = FLIGHTS[vintage]
                images.append(
                    ReviewImage(
                        slot=slot.name,
                        vintage=vintage,
                        period=flight.period,
                        resolution_m=flight.resolution_m,
                        url=comparison_window_url(window, vintage),
                        attribution=attribution_for(vintage),
                        notice=flight.notice,
                    )
                )
            planned.append(
                ReviewWindow(
                    width_px=window.width_px,
                    height_px=window.height_px,
                    stroke_px=stretch_pixels(stretch, window),
                    images=tuple(images),
                )
            )
        return ReviewImagery(windows=tuple(planned), truncated=truncated)
