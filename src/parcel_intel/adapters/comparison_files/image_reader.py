"""Lector de solo lectura de los bytes de las imágenes de comparación (historia #193).

Implementa `ComparisonImageBytesSource` sobre la caché cruda de #34 (`data/raw`): clave =
sha256 de la URL canónica (`image.provenance.url`), cuerpo `<clave>.body` y sidecar
`<clave>.json`. Nunca descarga ni escribe: es el mismo formato que `CachedRawFetcher`, leído
sin red. Comprueba la cabecera (JPEG o PNG: la IDEM sirve PNG en las franjas de 1975 y 1991,
historia #419), el sidecar y el sha256 y el tamaño del manifiesto.
"""

import hashlib
import json
from pathlib import Path

from parcel_intel.domain.comparison_image import ComparisonImage
from parcel_intel.ports.errors import ComparisonImageUnavailableError

_IMAGE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")  # JPEG, PNG
_RERUN = "ejecuta imagenes-comparacion"


class CachedComparisonImageReader:
    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir

    def get_bytes(self, image: ComparisonImage) -> bytes:
        slot = image.slot
        key = hashlib.sha256(image.provenance.url.encode("utf-8")).hexdigest()
        directory = self._cache_dir / key[:2]
        body_path = directory / f"{key}.body"
        sidecar_path = directory / f"{key}.json"
        if not sidecar_path.is_file():
            raise ComparisonImageUnavailableError(slot, f"no está en la caché; {_RERUN}")
        try:
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            cached_sha256 = sidecar["sha256"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ComparisonImageUnavailableError(
                slot, "su registro de la caché no es legible"
            ) from error
        try:
            content = body_path.read_bytes()
        except OSError as error:
            raise ComparisonImageUnavailableError(
                slot, f"falta el cuerpo en la caché; {_RERUN}"
            ) from error
        digest = hashlib.sha256(content).hexdigest()
        if digest != cached_sha256:
            raise ComparisonImageUnavailableError(slot, "la caché está corrupta (sha256 distinto)")
        if digest != image.sha256:
            raise ComparisonImageUnavailableError(
                slot, f"el sha256 no coincide con el del manifiesto; {_RERUN}"
            )
        if len(content) != image.byte_size:
            raise ComparisonImageUnavailableError(
                slot, f"el tamaño no coincide con el del manifiesto; {_RERUN}"
            )
        if not content.startswith(_IMAGE_SIGNATURES):
            raise ComparisonImageUnavailableError(slot, "no es una imagen JPEG ni PNG")
        return content
