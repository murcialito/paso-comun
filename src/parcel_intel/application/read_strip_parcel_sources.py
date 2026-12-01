"""Caso de uso: lectura por tramo de las señales de parcela en la franja (historia #467).

Recibe, por tramo, los ids de sus piezas de vías pecuarias (los `trail_id` del informe
INTERNO de discrepancias, que son los `id` de la capa derivada de #83). Lee la capa una vez,
descarta los anejos y lee los ficheros internos de #443 (Catastro) y #241 (SIGPAC) una vez.
Lectura perezosa: sin ninguna pieza `via` no lee ningún fichero de señal. Nada se degrada:
una capa ausente, antigua o que no casa, un fichero de señal que no casa o no es válido y un
`DS_TIPO` desconocido lanzan `StripParcelSourcesError` con un motivo fijo, sin ids, nombres,
rutas ni valores. Sin red, sin LLM, sin reloj y sin escribir nada.
"""

from collections.abc import Sequence

from parcel_intel.application.build_indicio_legal_statuses import (
    REASON_LAYER_INVALID,
    REASON_LAYER_MISMATCH,
    REASON_LAYER_MISSING,
    REASON_LAYER_OUTDATED,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError, livestock_trail_role
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_legal_status import REASON_UNKNOWN_TYPE, LivestockTrailPiece
from parcel_intel.domain.strip_parcel_sources import (
    PieceStripSources,
    StripSignalFile,
    StripSourcesMismatchError,
    TramoStripSources,
    reading_from_signal,
)
from parcel_intel.ports.errors import (
    LivestockTrailLayerOutdatedError,
    StripSignalFileError,
    StripSignalUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.strip_signal_source import StripSignalSource

REASON_NO_CATASTRO_FILE = "sin fichero de parcela en la franja; genera con parcela-en-franja"
REASON_NO_SIGPAC_FILE = "sin fichero de ocupación de la franja; genera con ocupacion-franja"
REASON_CATASTRO_INVALID = (
    "fichero de parcela en la franja no válido o de otro municipio o método; "
    "regenera con parcela-en-franja"
)
REASON_SIGPAC_INVALID = (
    "fichero de ocupación de la franja no válido o de otro municipio o método; "
    "regenera con ocupacion-franja"
)
REASON_CATASTRO_MISMATCH = (
    "el fichero de parcela en la franja no corresponde a la capa de vías pecuarias; "
    "regenera con parcela-en-franja"
)
REASON_SIGPAC_MISMATCH = (
    "el fichero de ocupación de la franja no corresponde a la capa de vías pecuarias; "
    "regenera con ocupacion-franja"
)


class StripParcelSourcesError(Exception):
    """La lectura no se puede hacer. `reason` es un motivo fijo, en castellano."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _sorted(items: set[Provenance]) -> tuple[Provenance, ...]:
    return tuple(sorted(items, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or "")))


class ReadStripParcelSourcesUseCase:
    def __init__(
        self,
        pieces: LivestockTrailPiecesPort,
        catastro: StripSignalSource,
        sigpac: StripSignalSource,
    ) -> None:
        self._pieces = pieces
        self._catastro = catastro
        self._sigpac = sigpac

    def execute(
        self, municipality_code: str, tramos: Sequence[tuple[str, tuple[str, ...]]]
    ) -> dict[str, TramoStripSources]:
        """(tramo_id, ids de pieza de vías pecuarias) → lectura por tramo con alguna pieza
        `via`; un tramo sin ninguna (vacío o solo anejos) no aparece."""
        if not any(ids for _, ids in tramos):
            return {}
        by_id = self._read_layer(municipality_code)
        via_by_tramo: dict[str, list[str]] = {}
        for tramo_id, ids in tramos:
            via_ids: set[str] = set()
            for piece_id in ids:
                piece = by_id.get(piece_id)
                if piece is None:
                    raise StripParcelSourcesError(REASON_LAYER_MISMATCH)
                if self._role(piece) == "via":
                    via_ids.add(piece_id)
            if via_ids:
                via_by_tramo[tramo_id] = sorted(via_ids)
        if not via_by_tramo:
            return {}
        layer_via = {pid: p for pid, p in by_id.items() if self._role(p) == "via"}
        catastro = self._read_file(self._catastro, municipality_code, REASON_CATASTRO_INVALID)
        sigpac = self._read_file(self._sigpac, municipality_code, REASON_SIGPAC_INVALID)
        if catastro is not None:
            _check_catastro(catastro, layer_via)
        if sigpac is not None:
            _check_sigpac(sigpac, layer_via)
        result: dict[str, TramoStripSources] = {}
        for tramo_id, sorted_ids in via_by_tramo.items():
            pieces = tuple(
                _piece_sources(layer_via[piece_id], catastro, sigpac) for piece_id in sorted_ids
            )
            result[tramo_id] = TramoStripSources(
                tramo_id=tramo_id,
                pieces=pieces,
                catastro_provenance=_sorted(set(catastro.provenance)) if catastro else (),
                sigpac_provenance=_sorted(set(sigpac.provenance)) if sigpac else (),
                catastro_method=catastro.method if catastro else None,
                sigpac_method=sigpac.method if sigpac else None,
            )
        return result

    def _read_layer(self, code: str) -> dict[str, LivestockTrailPiece]:
        try:
            pieces = self._pieces.get_pieces(code)
        except TrailLayerUnavailableError as error:
            raise StripParcelSourcesError(REASON_LAYER_MISSING) from error
        except LivestockTrailLayerOutdatedError as error:
            raise StripParcelSourcesError(REASON_LAYER_OUTDATED) from error
        except TrailLayerFileError as error:
            raise StripParcelSourcesError(REASON_LAYER_INVALID) from error
        return {piece.piece_id: piece for piece in pieces}

    @staticmethod
    def _role(piece: LivestockTrailPiece) -> str:
        try:
            return livestock_trail_role(piece.trail_type, piece.trail_code)
        except UnknownLivestockTrailTypeError as error:
            raise StripParcelSourcesError(REASON_UNKNOWN_TYPE) from error

    @staticmethod
    def _read_file(
        source: StripSignalSource, code: str, invalid_reason: str
    ) -> StripSignalFile | None:
        try:
            return source.read(code)
        except StripSignalUnavailableError:
            return None
        except StripSignalFileError as error:
            raise StripParcelSourcesError(invalid_reason) from error


def _check_catastro(file: StripSignalFile, layer_via: dict[str, LivestockTrailPiece]) -> None:
    """#443 lista todas las piezas `via`: mismo conjunto de ids, mismo código y nombre."""
    if {p.piece_id for p in file.pieces} != set(layer_via):
        raise StripParcelSourcesError(REASON_CATASTRO_MISMATCH)
    _check_identity(file, layer_via, REASON_CATASTRO_MISMATCH)


def _check_sigpac(file: StripSignalFile, layer_via: dict[str, LivestockTrailPiece]) -> None:
    """#241 solo lista indicios: cada id debe ser una pieza `via` de la capa."""
    if not {p.piece_id for p in file.pieces} <= set(layer_via):
        raise StripParcelSourcesError(REASON_SIGPAC_MISMATCH)
    _check_identity(file, layer_via, REASON_SIGPAC_MISMATCH)


def _check_identity(
    file: StripSignalFile, layer_via: dict[str, LivestockTrailPiece], reason: str
) -> None:
    for signal in file.pieces:
        piece = layer_via[signal.piece_id]
        if signal.trail_code != piece.trail_code or signal.name != piece.name:
            raise StripParcelSourcesError(reason)


def _piece_sources(
    piece: LivestockTrailPiece, catastro: StripSignalFile | None, sigpac: StripSignalFile | None
) -> PieceStripSources:
    try:
        return PieceStripSources(
            piece_id=piece.piece_id,
            trail_code=piece.trail_code,
            name=piece.name,
            catastro=reading_from_signal(
                catastro.piece(piece.piece_id) if catastro else None,
                catastro,
                REASON_NO_CATASTRO_FILE,
            ),
            sigpac=reading_from_signal(
                sigpac.piece(piece.piece_id) if sigpac else None, sigpac, REASON_NO_SIGPAC_FILE
            ),
        )
    except StripSourcesMismatchError as error:
        raise StripParcelSourcesError(REASON_CATASTRO_MISMATCH) from error
