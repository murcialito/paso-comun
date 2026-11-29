"""Prioridad de red de los candidatos a corte de un municipio (historia #212, ADR 0064).

Lee el informe interno de candidatos (#128), las dos capas de red (vías pecuarias y red
del IGN) y el límite municipal, y escribe un informe INTERNO aparte: no toca el fichero
de candidatos, su `confidence` ni la huella de revisión (ADR 0047). Sin LLM ni red.
"""

from collections.abc import Mapping
from types import MappingProxyType

from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    NETWORK_SOURCES,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    build_network_graph,
    is_network_trail,
    network_priority,
    no_data_priority,
)
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.network_priority_sink import NetworkPrioritySink
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

LAYER_LABEL: Mapping[SourceKind, str] = MappingProxyType(
    {"ign_red_transporte": "camino actual", "via_pecuaria_oficial": "vías pecuarias"}
)
"""Rótulo de cada capa de red en el motivo de «sin datos»."""


class PrioritizeCandidatesUseCase:
    """Sin fichero de candidatos devuelve `None` («sin candidatos»): no escribe nada y
    no es fallo. Sin una de las dos capas o sin límite, el informe sale `sin_datos` con
    su motivo (nunca puntuación 0) y se escribe igual. Cualquier otro error se propaga:
    un fichero roto no es «sin capa» (ADR 0030 §3)."""

    def __init__(
        self,
        candidates: CutCandidateSource,
        layers: MunicipalTrailLayerPort,
        boundaries: MunicipalBoundaryPort,
        sink: NetworkPrioritySink,
    ) -> None:
        self._candidates = candidates
        self._layers = layers
        self._boundaries = boundaries
        self._sink = sink

    def execute(self, municipality_code: str) -> MunicipalNetworkPriorityReport | None:
        report = self._candidates.get_report(municipality_code)
        if report is None:
            return None
        if report.municipality_code != municipality_code:
            raise ValueError("el informe de candidatos es de otro municipio")
        candidates = sorted(report.candidates, key=lambda c: c.candidate_id)
        for candidate in candidates:
            if candidate.municipality_code != municipality_code:
                raise ValueError(f"el candidato {candidate.candidate_id} es de otro municipio")

        summaries: list[NetworkLayerSummary] = []
        trails: list[Trail] = []
        missing: str | None = None
        for source in NETWORK_SOURCES:
            try:
                layer = self._layers.get_layer(source, municipality_code)
            except TrailLayerUnavailableError as error:
                missing = missing or f"sin capa de {LAYER_LABEL[source]}: {error.reason}"
                continue
            trails.extend(layer.trails)
            count = sum(1 for trail in layer.trails if is_network_trail(trail))
            summaries.append(NetworkLayerSummary(source, count, layer.provenance))

        boundary: MunicipalBoundary | None = None
        if missing is None:
            try:
                boundary = self._boundaries.get_municipal_boundaries([municipality_code])[0]
            except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError) as error:
                missing = f"sin límite municipal: {error}"

        if missing is not None or boundary is None:
            reason = missing or "sin límite municipal"
            result = MunicipalNetworkPriorityReport(
                municipality_code=municipality_code,
                method=NETWORK_PRIORITY_METHOD,
                candidates_method=report.method,
                status="sin_datos",
                reason=reason,
                layers=tuple(summaries),
                boundary_provenance=None,
                priorities=tuple(no_data_priority(c, reason) for c in candidates),
            )
        else:
            graph = build_network_graph(trails, boundary)
            result = MunicipalNetworkPriorityReport(
                municipality_code=municipality_code,
                method=NETWORK_PRIORITY_METHOD,
                candidates_method=report.method,
                status="calculada",
                reason=None,
                layers=tuple(summaries),
                boundary_provenance=boundary.provenance,
                priorities=tuple(network_priority(graph, c) for c in candidates),
            )
        self._sink.write(result)
        return result
