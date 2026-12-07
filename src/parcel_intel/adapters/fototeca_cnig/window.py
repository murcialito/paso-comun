"""Recorte de un fotograma de la Fototeca del CNIG por `GetMap` (historia #626, ADR de #621 §3).

`GetMap` 1.3.0 del WMS de imágenes: `LAYERS=<image_layer>`, EPSG:25830, `FORMAT=image/png`,
`TRANSPARENT=TRUE` e `IMAGEN=<ruta del servidor>` (parámetro propio del servicio que usa el
visor oficial; REGISTRY.md, #626 CA2). Ningún fotograma entero se descarga. Una respuesta que
no es PNG (un `ServiceException` XML con 200) no entra en la caché; un recorte de más de
25.000.000 bytes tampoco y falla el municipio; un píxel con alfa 0 (fuera de la imagen) deja el
recorte en la caché y sale `FrameOutsideImageError`.
"""

import hashlib
import io

from PIL import Image

from parcel_intel.adapters.evidence.png import PNG_SIGNATURE
from parcel_intel.adapters.raw_cache.cache import CachedRawFetcher
from parcel_intel.domain.historic_frame import (
    FRAME_LICENSE,
    MAX_CROP_BYTES,
    FrameCrop,
    FrameFlight,
    FrameFootprint,
    frame_server_path,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import (
    FrameNotServedError,
    FrameOutsideImageError,
    HistoricFrameFileError,
)

from .client import WMS_URL

SOURCE = "fototeca-cnig"


def window_params(
    flight: FrameFlight, frame: FrameFootprint, window: OrthophotoWindow
) -> dict[str, str]:
    """Parámetros del `GetMap` de una ventana de un fotograma."""
    return {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": flight.image_layer,
        "STYLES": "",
        "CRS": f"EPSG:{window.srid}",
        "BBOX": f"{window.min_x},{window.min_y},{window.max_x},{window.max_y}",
        "WIDTH": str(window.width_px),
        "HEIGHT": str(window.height_px),
        "FORMAT": "image/png",
        "TRANSPARENT": "TRUE",
        "IMAGEN": frame_server_path(flight, frame.download_url),
    }


def _require_png(content: bytes) -> None:
    if not content.startswith(PNG_SIGNATURE):
        raise FrameNotServedError()
    if len(content) > MAX_CROP_BYTES:
        raise HistoricFrameFileError(f"un recorte pasa del tope de {MAX_CROP_BYTES} bytes")


def has_transparent_pixel(png: bytes) -> bool:
    """¿Algún píxel con alfa 0? Un PNG sin canal alfa no tiene transparencia."""
    with Image.open(io.BytesIO(png)) as image:
        image.load()
        if "A" not in image.getbands():
            return False
        low, _high = image.getchannel("A").getextrema()
        return bool(low == 0)


class FototecaFrameWindowAdapter:
    """Implementa `FrameImagePort`."""

    def __init__(self, fetcher: CachedRawFetcher) -> None:
        self._fetcher = fetcher

    def frame_window(
        self, flight: FrameFlight, frame: FrameFootprint, window: OrthophotoWindow
    ) -> FrameCrop:
        response = self._fetcher.fetch(
            WMS_URL, window_params(flight, frame, window), validate=_require_png
        )
        if has_transparent_pixel(response.content):
            raise FrameOutsideImageError()
        return FrameCrop(
            content=response.content,
            sha256=hashlib.sha256(response.content).hexdigest(),
            provenance=Provenance(
                source=SOURCE,
                url=response.url,
                retrieved_at=response.retrieved_at,
                license=FRAME_LICENSE,
                redistribution=Redistribution.INTERNAL_ONLY,
            ),
        )
