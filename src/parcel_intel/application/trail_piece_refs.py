"""Las piezas `via` de la capa de vías pecuarias con su geometría, para asociar trozos retirados
(historia #783, ADR 0138; extraído de `BuildStripPackagesUseCase` en #785 para que lo compartan
`paquete-franjas` y las huellas locales de `importar-decisiones-franja`)."""

from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError, livestock_trail_role
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.withdrawn_strip_review import TrailPieceRef
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

_LIVESTOCK_SOURCE: SourceKind = "via_pecuaria_oficial"


def trail_piece_refs(
    pieces: LivestockTrailPiecesPort, layers: MunicipalTrailLayerPort, code: str
) -> list[TrailPieceRef]:
    """Las piezas `via` de la capa con su geometría (EPSG:25830)."""
    trails = {t.identifier: t for t in layers.get_layer(_LIVESTOCK_SOURCE, code).trails}
    refs: list[TrailPieceRef] = []
    for piece in pieces.get_pieces(code):
        try:
            role = livestock_trail_role(piece.trail_type, piece.trail_code)
        except UnknownLivestockTrailTypeError:  # el listado ya lo habría rechazado
            continue
        trail = trails.get(piece.piece_id)
        if role == "via" and trail is not None:
            refs.append(
                TrailPieceRef(
                    piece.piece_id,
                    piece.trail_code,
                    piece.name,
                    piece.trail_type,
                    trail.geometry,
                )
            )
    return refs
