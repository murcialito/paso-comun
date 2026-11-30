from typing import Protocol

from parcel_intel.domain.published_legal_status import LivestockTrailPiece


class LivestockTrailPiecesPort(Protocol):
    """Capacidad: piezas de la capa derivada de vías pecuarias de un municipio (#36/#83),
    con su tramo de la IDEM (historia #399, ADR 0086)."""

    def get_pieces(self, municipality_code: str) -> tuple[LivestockTrailPiece, ...]:
        """Lanza `TrailLayerUnavailableError` si no hay capa; `LivestockTrailLayerOutdatedError`
        si alguna pieza no trae `codigo_via` o `municipio_tramo`; `TrailLayerFileError` si no
        es válida."""
        ...
