"""Caso de uso: decidir qué trozos de cada indicio publicado se retiran (historia #416,
ADR 0128).

Lee el informe INTERNO de zona edificada (#414) y el de planeamiento por trozo (#415), y el
sha256 de la capa derivada de planeamiento de hoy; comprueba que los dos ficheros son los del
informe interno publicado (CA14) y decide, trozo a trozo, si se retira. Primero la zona
edificada, después el planeamiento por trozo y, desde #844 (ADR 0150), los cruces con la red
asfaltada del IGN (`red-ign-trozos`, con el sha256 de su capa). Sin red ni LLM. Ningún motivo
lleva un id.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from parcel_intel.domain.piece_withdrawal import (
    BUILT_ZONE_INVALID,
    PLANNING_STRETCH_INVALID,
    ROAD_CROSSING_INVALID,
    IndicioWithdrawal,
    SignalFileMismatchError,
    WithdrawalSources,
    check_built_zone_file,
    check_planning_stretch_file,
    check_road_crossing_file,
    decide_withdrawals,
    withdrawal_sources,
)
from parcel_intel.ports.built_zone_source import BuiltZoneSource
from parcel_intel.ports.errors import (
    BuiltZoneFileUnreadableError,
    PlanningStretchFileUnreadableError,
    RoadCrossingFileUnreadableError,
)
from parcel_intel.ports.paved_road_layer_source import PavedRoadLayerSource
from parcel_intel.ports.planning_layer_digest import PlanningLayerDigest
from parcel_intel.ports.planning_stretch_source import PlanningStretchSource
from parcel_intel.ports.road_crossing_store import RoadCrossingSource


class WithdrawalError(Exception):
    """Un fichero de señal ausente, ilegible o que no casa: el municipio falla entero.
    `reason` es fijo, sin ids, y manda a `zona-edificada`, a `planeamiento-trozos` o a
    `red-ign-trozos`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PieceWithdrawals:
    by_record: Mapping[str, IndicioWithdrawal]  # por record_id, en el orden de `published`
    sources: WithdrawalSources


class DecidePieceWithdrawalsUseCase:
    def __init__(
        self,
        built: BuiltZoneSource,
        planning: PlanningStretchSource,
        digest: PlanningLayerDigest,
        road: RoadCrossingSource,
        road_layer: PavedRoadLayerSource,
    ) -> None:
        self._built = built
        self._planning = planning
        self._digest = digest
        self._road = road
        self._road_layer = road_layer

    def execute(
        self,
        municipality_code: str,
        criterion_id: str,
        published: Sequence[tuple[str, tuple[float, ...]]],
    ) -> PieceWithdrawals:
        """`published` = (record_id, longitud de cada trozo de `indicio_pieces(zona
        interna)`) de cada indicio publicado, en orden canónico."""
        try:
            built_file = self._built.get_report(municipality_code)
        except BuiltZoneFileUnreadableError as error:
            raise WithdrawalError(BUILT_ZONE_INVALID) from error
        try:
            built = check_built_zone_file(built_file, municipality_code, criterion_id, published)
        except SignalFileMismatchError as error:
            raise WithdrawalError(error.reason) from error
        try:
            planning_file = self._planning.get_report(municipality_code)
        except PlanningStretchFileUnreadableError as error:
            raise WithdrawalError(PLANNING_STRETCH_INVALID) from error
        try:
            planning = check_planning_stretch_file(
                planning_file,
                self._digest.sha256(municipality_code),
                municipality_code,
                criterion_id,
                published,
            )
        except SignalFileMismatchError as error:
            raise WithdrawalError(error.reason) from error
        try:
            road_file = self._road.get_report(municipality_code)
        except RoadCrossingFileUnreadableError as error:
            raise WithdrawalError(ROAD_CROSSING_INVALID) from error
        try:
            road = check_road_crossing_file(
                road_file,
                self._road_layer.sha256(municipality_code),
                municipality_code,
                criterion_id,
                published,
            )
        except SignalFileMismatchError as error:
            raise WithdrawalError(error.reason) from error
        return PieceWithdrawals(
            by_record=decide_withdrawals(built, planning, road, published),
            sources=withdrawal_sources(built, planning, road),
        )
