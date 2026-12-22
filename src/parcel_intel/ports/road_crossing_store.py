from typing import Protocol

from parcel_intel.domain.road_crossing import MunicipalRoadCrossingReport


class RoadCrossingSink(Protocol):
    """Capacidad: guardar el informe INTERNO de cruces con la red asfaltada (historia #850).
    Lleva `record_id`: nunca se publica."""

    def write(self, report: MunicipalRoadCrossingReport) -> None: ...


class RoadCrossingSource(Protocol):
    def get_report(self, municipality_code: str) -> MunicipalRoadCrossingReport | None:
        """`None` si no hay fichero.
        Ilegible o de otro método: `RoadCrossingFileUnreadableError`."""
        ...
