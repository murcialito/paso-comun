from typing import Protocol

from parcel_intel.domain.comparison_image import ComparisonImage


class ComparisonImageBytesSource(Protocol):
    """Capacidad: leer los bytes de una imagen de comparación ya descargada por
    `imagenes-comparacion` (#122, ADR 0042 §consumidor), identificada por la URL canónica de
    `image.provenance.url`, sin descargar nada nunca (historia #193). Falta o sha256 distinto
    del manifiesto: `ComparisonImageUnavailableError`."""

    def get_bytes(self, image: ComparisonImage) -> bytes: ...
