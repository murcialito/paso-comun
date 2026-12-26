"""Casos de uso de la señal de vial de OSM `vial_osm@1` (historia #1029, ADR 0171).

`AssessOsmRoadOverlapsUseCase` mide los tramos de la colección revisable de un municipio contra
los viales de OSM que `osm-viales-municipios` dejó en la caché. `RecordOsmRoadOverlapsUseCase`
lo ejecuta por municipio y escribe el fichero interno, todo o nada. Sin red, sin LLM y sin
escribir bajo `site/` ni `curated/`.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.geometry import (
    MultiLineGeometry,
    bbox_of,
    bbox_with_margin,
    expand_bbox,
    multiline_length,
)
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFile,
    ReviewableIndicio,
    indicio_fingerprint,
    indicio_lines,
    reviewable_indicios,
)
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad, OsmRoadDownload
from parcel_intel.domain.osm_road_overlap import (
    ROAD_DISTANCE_M,
    OsmRoadsSummary,
    RoadDownloadRef,
    RoadIndex,
    RoadOverlapAssessment,
    RoadOverlapNoDataReason,
    StretchRoadOverlap,
    bbox_within,
    classify_stretch,
    no_data_stretch,
)
from parcel_intel.ports.errors import (
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.line_proximity_cover import LineProximityCoverPort
from parcel_intel.ports.metric_projection import MetricProjection
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.osm_road import OsmRoadDataUnavailableError, OsmRoadPort
from parcel_intel.ports.osm_road_overlap import OsmRoadOverlapStore
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

_METRIC_SRID: Final = 25830
UNREADABLE_INDICIOS_REASON: Final = "el fichero publicado de indicios no se puede leer"
NO_CACHE_WARNING: Final = (
    "faltan descargas de viales de OSM (osm-viales-municipios): los tramos quedan sin_datos "
    "(sin_cache), nunca no"
)
NO_BOUNDARY_WARNING: Final = (
    "sin límite del IGN en la caché: los tramos quedan sin_datos (sin_limite)"
)


@dataclass(frozen=True)
class _Downloads:
    reason: RoadOverlapNoDataReason | None
    summary: OsmRoadsSummary | None = None
    downloads: tuple[OsmRoadDownload, ...] = ()


def _summary(downloads: Sequence[OsmRoadDownload]) -> OsmRoadsSummary | None:
    refs: list[RoadDownloadRef] = []
    for download in downloads:
        if download.content_sha256 is None:
            return None
        refs.append(
            RoadDownloadRef(
                download.road_class,
                download.content_sha256,
                download.provenance.url,
                download.provenance.retrieved_at,
            )
        )
    return OsmRoadsSummary(min(d.data_timestamp for d in downloads), tuple(refs))


class AssessOsmRoadOverlapsUseCase:
    def __init__(
        self,
        roads: OsmRoadPort,
        boundaries: MunicipalBoundaryPort,
        projection: MetricProjection,
        proximity: LineProximityCoverPort,
    ) -> None:
        self._roads = roads
        self._boundaries = boundaries
        self._projection = projection
        self._proximity = proximity

    def _load(self, code: str) -> _Downloads:
        """Las nueve descargas del municipio, o el motivo por el que no hay: sin límite del IGN
        en caché (`sin_limite`) o sin alguna de las descargas (`sin_cache`: nunca datos
        parciales)."""
        try:
            boundary = self._boundaries.get_municipal_boundaries([code])[0]
        except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError):
            return _Downloads("sin_limite")
        bbox = bbox_with_margin(boundary.geometry, 0.0)
        downloads: list[OsmRoadDownload] = []
        for road_class in OSM_ROAD_CLASSES:
            try:
                downloads.append(self._roads.get_roads_in_bbox(bbox, road_class))
            except OsmRoadDataUnavailableError:
                return _Downloads("sin_cache")
        summary = _summary(downloads)
        if summary is None:
            return _Downloads("sin_cache")
        return _Downloads(None, summary, tuple(downloads))

    def assess(self, file: PublishedIndicioFile) -> RoadOverlapAssessment:
        """Mide todos los tramos de `file`."""
        code = file.municipality_code
        items = reviewable_indicios(file)
        loaded = self._load(code)
        index: RoadIndex | None = None
        covered: tuple[tuple[float, float, float, float], ...] = ()
        if loaded.reason is None:
            all_roads: list[OsmRoad] = [r for d in loaded.downloads for r in d.roads]
            index = RoadIndex(all_roads)
            covered = tuple(d.bbox for d in loaded.downloads)
        stretches = tuple(self._stretch(item, loaded.reason, index, covered) for item in items)
        return RoadOverlapAssessment(
            municipality_code=code,
            collection_fingerprint=publication_fingerprint(items),
            osm=loaded.summary,
            stretches=stretches,
        )

    def _stretch(
        self,
        item: ReviewableIndicio,
        reason: RoadOverlapNoDataReason | None,
        index: RoadIndex | None,
        covered: tuple[tuple[float, float, float, float], ...],
    ) -> StretchRoadOverlap:
        fingerprint = indicio_fingerprint(item)
        high = item.confidence == "alta"
        lines = tuple(tuple(self._projection.to_metric(line)) for line in indicio_lines(item))
        geometry = MultiLineGeometry(lines=lines, srid=_METRIC_SRID)
        length = multiline_length(geometry)
        if length <= 0.0:
            return no_data_stretch(item.tramo_id, fingerprint, "sin_linea", 0.0, high)
        if reason is not None or index is None:
            return no_data_stretch(item.tramo_id, fingerprint, reason or "sin_cache", length, high)
        box = expand_bbox(bbox_of(geometry), ROAD_DISTANCE_M)
        if not all(bbox_within(box, area) for area in covered):
            return no_data_stretch(item.tramo_id, fingerprint, "fuera_de_caja", length, high)
        classes, targets = index.near(bbox_of(geometry), ROAD_DISTANCE_M)
        near = self._proximity.lengths_near(lines, targets, ROAD_DISTANCE_M)
        return classify_stretch(item.tramo_id, fingerprint, length, near, classes, high)


Outcome = Literal["evaluado", "sin_indicios", "fallo"]


@dataclass(frozen=True)
class MunicipalRoadOverlapOutcome:
    municipality_code: str
    outcome: Outcome
    assessment: RoadOverlapAssessment | None = None
    error: str | None = None  # motivo fijo, sin rutas ni valores

    @property
    def warning(self) -> str | None:
        """Aviso fijo si hay tramos sin datos por falta de caché o de límite."""
        if self.assessment is None or self.assessment.osm is not None:
            return None
        if not self.assessment.stretches:
            return None
        reasons = {s.reason for s in self.assessment.stretches if s.status == "sin_datos"}
        if "sin_limite" in reasons:
            return NO_BOUNDARY_WARNING
        if "sin_cache" in reasons:
            return NO_CACHE_WARNING
        return None


class RecordOsmRoadOverlapsUseCase:
    def __init__(
        self,
        source: PublishedIndicioSource,
        assessor: AssessOsmRoadOverlapsUseCase,
        store: OsmRoadOverlapStore,
        today: Callable[[], date],
    ) -> None:
        self._source = source
        self._assessor = assessor
        self._store = store
        self._today = today

    def execute(self, codes: Sequence[str]) -> tuple[MunicipalRoadOverlapOutcome, ...]:
        """Todo o nada: calcula todos los municipios y solo escribe si ninguno falla. Un
        municipio sin fichero publicado de indicios es `sin_indicios` (no escribe fichero)."""
        outcomes = [self._assess(code) for code in codes]
        if any(outcome.outcome == "fallo" for outcome in outcomes):
            return tuple(outcomes)
        assessments = [o.assessment for o in outcomes if o.assessment is not None]
        if assessments:
            self._store.write(assessments, self._today())
        return tuple(outcomes)

    def _assess(self, code: str) -> MunicipalRoadOverlapOutcome:
        try:
            file = self._source.read(code)
            if file is None:
                return MunicipalRoadOverlapOutcome(code, "sin_indicios")
            assessment = self._assessor.assess(file)
        except PublishedIndicioFileError:
            return MunicipalRoadOverlapOutcome(code, "fallo", error=UNREADABLE_INDICIOS_REASON)
        return MunicipalRoadOverlapOutcome(code, "evaluado", assessment=assessment)
