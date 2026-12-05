"""Listado del estado de revisión de los indicios de franja — historia #534, ADR de #534.

Por municipio: piezas `via` de la capa de vías pecuarias (#36/#83) con su geometría, los
ficheros internos de cada señal de franja (estrechamiento #243, ocupación #241) y las
revisiones humanas (`curated/franjas/`). El elemento revisable es la pieza con resultado
`indicio` en una señal. No escribe nada, no usa red, LLM ni reloj. Un municipio que falla
no frena el lote. Ningún motivo de fallo lleva ids, nombres, rutas ni valores leídos.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.application.build_indicio_legal_statuses import (
    REASON_LAYER_INVALID,
    REASON_LAYER_MISMATCH,
    REASON_LAYER_MISSING,
    REASON_LAYER_OUTDATED,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError, livestock_trail_role
from parcel_intel.domain.published_legal_status import REASON_UNKNOWN_TYPE, LivestockTrailPiece
from parcel_intel.domain.strip_parcel_sources import StripSignalFile, StripSignalName
from parcel_intel.domain.strip_review import (
    InvalidStripReviewError,
    StripIndicio,
    StripReviewState,
    reconcile_strips,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.errors import (
    LivestockTrailLayerOutdatedError,
    StripReviewFileError,
    StripSignalFileError,
    StripSignalUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.strip_review_source import StripReviewSource
from parcel_intel.ports.strip_signal_source import StripSignalSource
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_LIVESTOCK_SOURCE: SourceKind = "via_pecuaria_oficial"

ListingOutcome = Literal["listado", "sin_vias", "fallo"]


@dataclass(frozen=True)
class MunicipalStripReviewListing:
    municipality_code: str
    outcome: ListingOutcome
    state: StripReviewState | None = None  # solo con "listado"
    missing_signals: tuple[StripSignalName, ...] = ()  # sin fichero de la señal (no es fallo)
    unchecked_reviews: int = 0  # revisiones leídas con "sin_vias"
    error: str | None = None  # solo con "fallo"; motivo fijo, sin valores

    @property
    def failed(self) -> bool:
        """Fallo, o listado con aprobaciones caducadas o revisiones huérfanas."""
        if self.outcome == "fallo":
            return True
        return self.state is not None and not self.state.is_current()


class _Failure(Exception):
    """Motivo fijo de un fallo de municipio."""


def _invalid_reason(signal: StripSignalName) -> str:
    return (
        f"fichero de {signal} no válido o de otro municipio o método; "
        f"{STRIP_SIGNALS[signal].regenerate_hint}"
    )


def _mismatch_reason(signal: StripSignalName) -> str:
    return (
        f"el fichero de {signal} no corresponde a la capa de vías pecuarias; "
        f"{STRIP_SIGNALS[signal].regenerate_hint}"
    )


class ListStripReviewsUseCase:
    def __init__(
        self,
        pieces: LivestockTrailPiecesPort,
        layers: MunicipalTrailLayerPort,
        signals: Mapping[StripSignalName, StripSignalSource],
        reviews: StripReviewSource,
    ) -> None:
        self._pieces = pieces
        self._layers = layers
        self._signals = signals
        self._reviews = reviews

    def execute(self, municipality_codes: Sequence[str]) -> tuple[MunicipalStripReviewListing, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> MunicipalStripReviewListing:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalStripReviewListing(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            return self._list(code)
        except _Failure as failure:
            return MunicipalStripReviewListing(code, "fallo", error=str(failure))
        except StripReviewFileError as error:
            # `detail` nombra el fichero de la revisora y el campo; nunca la ruta ni el valor.
            return MunicipalStripReviewListing(code, "fallo", error=error.detail)
        except InvalidStripReviewError as error:
            return MunicipalStripReviewListing(code, "fallo", error=str(error))

    def _list(self, code: str) -> MunicipalStripReviewListing:
        by_id = self._read_pieces(code)
        via = {pid: p for pid, p in by_id.items() if self._role(p) == "via"}
        reviews = self._reviews.reviews(code)
        if not via:
            return MunicipalStripReviewListing(
                code, "sin_vias", unchecked_reviews=len(reviews.reviews)
            )
        trails = self._read_geometries(code)
        indicios: list[StripIndicio] = []
        missing: list[StripSignalName] = []
        for signal in sorted(self._signals):
            file = self._read_file(signal, code)
            if file is None:
                missing.append(signal)
                continue
            indicios.extend(self._indicios(code, signal, file, via, trails))
        state = reconcile_strips(code, indicios, reviews)
        return MunicipalStripReviewListing(
            code, "listado", state=state, missing_signals=tuple(missing)
        )

    def _read_pieces(self, code: str) -> dict[str, LivestockTrailPiece]:
        try:
            pieces = self._pieces.get_pieces(code)
        except TrailLayerUnavailableError as error:
            raise _Failure(REASON_LAYER_MISSING) from error
        except LivestockTrailLayerOutdatedError as error:
            raise _Failure(REASON_LAYER_OUTDATED) from error
        except TrailLayerFileError as error:
            raise _Failure(REASON_LAYER_INVALID) from error
        return {piece.piece_id: piece for piece in pieces}

    def _read_geometries(self, code: str) -> dict[str, Trail]:
        try:
            layer = self._layers.get_layer(_LIVESTOCK_SOURCE, code)
        except TrailLayerUnavailableError as error:
            raise _Failure(REASON_LAYER_MISSING) from error
        except TrailLayerFileError as error:
            raise _Failure(REASON_LAYER_INVALID) from error
        return {trail.identifier: trail for trail in layer.trails}

    @staticmethod
    def _role(piece: LivestockTrailPiece) -> str:
        try:
            return livestock_trail_role(piece.trail_type, piece.trail_code)
        except UnknownLivestockTrailTypeError as error:
            raise _Failure(REASON_UNKNOWN_TYPE) from error

    def _read_file(self, signal: StripSignalName, code: str) -> StripSignalFile | None:
        try:
            file = self._signals[signal].read(code)
        except StripSignalUnavailableError:
            return None
        except StripSignalFileError as error:
            raise _Failure(_invalid_reason(signal)) from error
        spec = STRIP_SIGNALS[signal]
        if file.signal != signal or file.method != spec.method:
            raise _Failure(_invalid_reason(signal))
        return file

    @staticmethod
    def _indicios(
        code: str,
        signal: StripSignalName,
        file: StripSignalFile,
        via: dict[str, LivestockTrailPiece],
        trails: dict[str, Trail],
    ) -> list[StripIndicio]:
        """Comprueba que el fichero corresponde a la capa (CA7) y arma los indicios."""
        spec = STRIP_SIGNALS[signal]
        ids = {p.piece_id for p in file.pieces}
        if (ids != set(via)) if spec.lists_all_pieces else not ids <= set(via):
            raise _Failure(_mismatch_reason(signal))
        result: list[StripIndicio] = []
        for piece_signal in file.pieces:
            piece = via[piece_signal.piece_id]
            if piece_signal.trail_code != piece.trail_code or piece_signal.name != piece.name:
                raise _Failure(_mismatch_reason(signal))
            if piece_signal.outcome != "indicio":
                continue
            trail = trails.get(piece.piece_id)
            if trail is None:
                raise _Failure(REASON_LAYER_MISMATCH)
            if piece_signal.confidence is None or piece_signal.fraction is None:
                raise _Failure(_invalid_reason(signal))
            result.append(
                StripIndicio(
                    municipality_code=code,
                    signal=signal,
                    method=spec.method,
                    piece_id=piece.piece_id,
                    trail_code=piece.trail_code,
                    name=piece.name,
                    trail_type=piece.trail_type,
                    confidence=piece_signal.confidence,
                    fraction=piece_signal.fraction,
                    geometry=trail.geometry,
                )
            )
        return result
