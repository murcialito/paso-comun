"""Comprobación de coherencia del fichero interno de trozos retirados (historia #783, ADR 0138;
extraída de `publicar-franja`, ADR 0136 §2).

El fichero `trozos_retirados@1` de un municipio solo vale si es del método vigente
(`WITHDRAWAL_METHOD`) y su huella es la de la colección `discrepancias` publicada de ese
municipio. Los motivos son fijos (nunca llevan rutas ni valores) y piden volver a ejecutar
`publicar-discrepancias`. La usan `publicar-franja` y `paquete-franjas`.
"""

from parcel_intel.domain.indicio_package import InvalidIndicioError, reviewable_indicios
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces
from parcel_intel.ports.errors import PublishedIndicioFileError, WithdrawnPiecesFileError
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.withdrawn_pieces_store import WithdrawnPiecesSource

_RERUN = "vuelve a ejecutar publicar-discrepancias"
REASON_WITHDRAWN_MISSING = f"sin fichero de trozos retirados; {_RERUN}"
REASON_WITHDRAWN_INVALID = f"fichero de trozos retirados no válido; {_RERUN}"
REASON_WITHDRAWN_OTHER_METHOD = f"fichero de trozos retirados de otro método; {_RERUN}"
REASON_WITHDRAWN_STALE = f"el fichero de trozos retirados no corresponde a lo publicado; {_RERUN}"
REASON_DISCREPANCIES_MISSING = "sin discrepancias publicadas; ejecuta publicar-discrepancias"
REASON_DISCREPANCIES_INVALID = f"discrepancias publicadas no legibles; {_RERUN}"


class WithdrawnCheckError(Exception):
    """El fichero de trozos retirados no es coherente con lo publicado. `reason` es fijo."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def checked_withdrawn_pieces(
    municipality_code: str, withdrawn: WithdrawnPiecesSource, published: PublishedIndicioSource
) -> StoredWithdrawnPieces | None:
    """El fichero de trozos retirados, comprobado contra lo publicado.

    Devuelve `None` solo si **no existe ninguno de los dos** ficheros (el de trozos y las
    discrepancias publicadas del municipio). Si existe uno sin el otro, un fichero ilegible, de
    otro método o de otra publicación, lanza `WithdrawnCheckError` con un motivo fijo."""
    try:
        stored = withdrawn.read(municipality_code)
    except WithdrawnPiecesFileError as error:
        raise WithdrawnCheckError(REASON_WITHDRAWN_INVALID) from error
    if stored is None:
        try:
            file = published.read(municipality_code)
        except (PublishedIndicioFileError, InvalidIndicioError) as error:
            raise WithdrawnCheckError(REASON_WITHDRAWN_MISSING) from error
        if file is None:
            return None
        raise WithdrawnCheckError(REASON_WITHDRAWN_MISSING)
    if stored.method != WITHDRAWAL_METHOD:
        raise WithdrawnCheckError(REASON_WITHDRAWN_OTHER_METHOD)
    try:
        file = published.read(municipality_code)
        if file is None:
            raise WithdrawnCheckError(REASON_DISCREPANCIES_MISSING)
        fingerprint = publication_fingerprint(reviewable_indicios(file))
    except (PublishedIndicioFileError, InvalidIndicioError) as error:
        raise WithdrawnCheckError(REASON_DISCREPANCIES_INVALID) from error
    if fingerprint != stored.publication_fingerprint:
        raise WithdrawnCheckError(REASON_WITHDRAWN_STALE)
    return stored
