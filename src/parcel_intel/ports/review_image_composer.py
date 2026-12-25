from collections.abc import Sequence
from typing import Protocol

Polyline = Sequence[tuple[float, float]]


class ReviewImageComposer(Protocol):
    """Capacidad: dibujar el trazo del tramo en rojo sobre una ventana JPEG y devolver un JPEG
    del mismo tamaño sin metadatos (ADR 0172). Los puntos van en píxeles de la imagen."""

    def compose(self, jpeg: bytes, strokes: Sequence[Polyline]) -> bytes: ...
