"""Puerto del tapado de fotos de avisos (historia #427, ADR de #370).

Solo puede importar `domain`. La comprobación del resultado no la hace quien pinta: la hace el
caso de uso con `inspect_jpeg` (dominio) y `max_channel` (decodificación aparte).
"""

from typing import Protocol

from parcel_intel.domain.notice_moderation import RedactionZone


class PhotoRedactionError(Exception):
    """Foto o zonas que no se pueden tapar; el mensaje nunca lleva bytes de la foto."""


class PhotoRedactor(Protocol):
    def redact(
        self, jpeg: bytes, zones: tuple[RedactionZone, ...], size: tuple[int, int]
    ) -> bytes:
        """Pinta `REDACTION_FILL` sobre cada zona a la escala recibida, reduce a `size`
        (LANCZOS) y codifica JPEG baseline con `PUBLISHED_JPEG_QUALITY` y 4:2:0, desde una
        imagen nueva sin `info` (ni EXIF, ni ICC, ni comentario)."""
        ...

    def max_channel(self, jpeg: bytes, boxes: tuple[RedactionZone, ...]) -> tuple[int, ...]:
        """Decodifica y devuelve, por caja, el máximo de R, G y B."""
        ...

    def grid_preview(self, jpeg: bytes, step_px: int = 100) -> bytes:
        """PNG con líneas y rótulos de coordenadas cada `step_px`, para leer las zonas."""
        ...
