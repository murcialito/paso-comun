"""Caso de uso: estado jurídico publicable de los indicios que tocan vías pecuarias
(historia #399, ADR 0086).

Recibe, por indicio publicado, los ids de sus piezas de vías pecuarias (los `trail_id` del
informe INTERNO de discrepancias, que son los `id` de la capa derivada de #83). Lee esa
capa una vez, asocia cada pieza con el dato curado del municipio de su tramo (`CD_MUNI`,
ADR 0082 §5; memorizado por municipio) y agrupa por (vía, estado). Lectura perezosa: sin
indicios sobre vías no lee nada. Nada se degrada a «sin datos»: una capa ausente, antigua o
que no casa, un fichero curado no válido, un conflicto de tramo o un `DS_TIPO` desconocido
lanzan `IndicioLegalStatusError` con un motivo fijo, sin `record_id`, `trail_id` ni
`CD_VP`. Sin red, sin LLM y sin escribir nada.
"""

from collections.abc import Sequence

from parcel_intel.application.associate_legal_statuses import (
    AssociateLegalStatusesUseCase,
    MunicipalLegalStatusFailure,
)
from parcel_intel.domain.legal_status import TrailLegalStatus
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.published_legal_status import (
    REASON_UNKNOWN_TYPE,
    LegalStatusNotPublishableError,
    LegalStatusUnit,
    LivestockTrailPiece,
    PublishedLegalStatus,
    is_in_scope,
    legal_status_unit,
    publish_legal_statuses,
)
from parcel_intel.ports.errors import (
    LivestockTrailLayerOutdatedError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort

REASON_LAYER_MISSING = (
    "capa de vías pecuarias ausente; regenera con vias-pecuarias-municipios --sin-red"
)
REASON_LAYER_OUTDATED = (
    "la capa de vías pecuarias es anterior a #399; regenera con vias-pecuarias-municipios --sin-red"
)
REASON_LAYER_INVALID = "capa de vías pecuarias no válida; regenera las capas derivadas"
REASON_LAYER_MISMATCH = (
    "la capa de vías pecuarias no corresponde al informe; vuelve a ejecutar discrepancias"
)


class IndicioLegalStatusError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BuildIndicioLegalStatusesUseCase:
    def __init__(
        self, pieces: LivestockTrailPiecesPort, statuses: AssociateLegalStatusesUseCase
    ) -> None:
        self._pieces = pieces
        self._statuses = statuses

    def execute(
        self,
        municipality_code: str,
        indicios: Sequence[tuple[str, str, tuple[str, ...]]],
    ) -> dict[str, tuple[PublishedLegalStatus, ...]]:
        """Por `record_id`, el estado jurídico de cada indicio que tiene algún elemento
        (uno con solo anejos no aparece). `indicios`: (`record_id`, `public_id`, ids de
        pieza), como `indicio_livestock_trail_ids`."""
        if not indicios:
            return {}
        by_id = self._read_pieces(municipality_code)
        loaded: dict[str, tuple[TrailLegalStatus, ...] | None] = {}
        result: dict[str, tuple[PublishedLegalStatus, ...]] = {}
        for record_id, public_id, piece_ids in indicios:
            units: list[LegalStatusUnit] = []
            for piece_id in piece_ids:
                piece = by_id.get(piece_id)
                if piece is None:
                    raise IndicioLegalStatusError(REASON_LAYER_MISMATCH)
                statuses = self._load(piece, loaded) if is_in_scope(piece) else None
                try:
                    unit = legal_status_unit(piece, statuses, is_in_scope(piece))
                except UnknownLivestockTrailTypeError as error:
                    raise IndicioLegalStatusError(
                        f"indicio {public_id}: {REASON_UNKNOWN_TYPE}"
                    ) from error
                except LegalStatusNotPublishableError as error:
                    raise IndicioLegalStatusError(f"indicio {public_id}: {error.reason}") from error
                if unit is not None:
                    units.append(unit)
            if not units:
                continue
            try:
                result[record_id] = publish_legal_statuses(units)
            except LegalStatusNotPublishableError as error:
                raise IndicioLegalStatusError(f"indicio {public_id}: {error.reason}") from error
        return result

    def _read_pieces(self, code: str) -> dict[str, LivestockTrailPiece]:
        try:
            pieces = self._pieces.get_pieces(code)
        except TrailLayerUnavailableError as error:
            raise IndicioLegalStatusError(REASON_LAYER_MISSING) from error
        except LivestockTrailLayerOutdatedError as error:
            raise IndicioLegalStatusError(REASON_LAYER_OUTDATED) from error
        except TrailLayerFileError as error:
            # Motivo fijo: ni la ruta ni el mensaje de pydantic (como en #316).
            raise IndicioLegalStatusError(REASON_LAYER_INVALID) from error
        return {piece.piece_id: piece for piece in pieces}

    def _load(
        self,
        piece: LivestockTrailPiece,
        loaded: dict[str, tuple[TrailLegalStatus, ...] | None],
    ) -> tuple[TrailLegalStatus, ...] | None:
        code = piece.trail_municipality_code
        if code not in loaded:
            statuses = self._statuses.load_statuses(code)
            if isinstance(statuses, MunicipalLegalStatusFailure):
                raise IndicioLegalStatusError(f"dato curado de {code}: {statuses.reason}")
            loaded[code] = statuses
        return loaded[code]
