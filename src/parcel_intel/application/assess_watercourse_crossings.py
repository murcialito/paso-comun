"""Casos de uso de la señal de cruce de cauce `cruce_cauce@2` (historias #1009 y #1021,
ADR 0169 y 0170).

`AssessWatercourseCrossingsUseCase` mide los tramos de la colección revisable de un municipio
contra la capa PUBLICADA de servidumbre de cauces; lo reutiliza el armado del backoffice.
`RecordWatercourseCrossingsUseCase` lo ejecuta por municipio y escribe el fichero interno, todo o
nada. Sin red, sin LLM y sin escribir bajo `site/`.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.geometry import MultiLineGeometry, multiline_length
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFile,
    indicio_lines,
    reviewable_indicios,
)
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.watercourse_crossing import (
    TRANSVERSAL_BAND_M,
    StretchWatercourseCrossing,
    WatercourseCrossingAssessment,
    classify_stretch,
)
from parcel_intel.ports.errors import PublishedIndicioFileError, WatercourseZonesInvalidError
from parcel_intel.ports.line_area_length import LineAreaLengthPort
from parcel_intel.ports.line_area_traversal import LineAreaTraversalPort
from parcel_intel.ports.metric_projection import MetricProjection
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.watercourse_crossing import WatercourseCrossingStore, WatercourseZoneSource

_METRIC_SRID: Final = 25830
REGENERATE_HINT: Final = (
    "regenera la capa con servidumbre-cauces-municipios --sin-red y publícala con "
    "publicar-capas --capa servidumbre_cauces"
)
INVALID_LAYER_REASON: Final = (
    "la capa publicada de servidumbre de cauces no vale; " + REGENERATE_HINT
)
UNREADABLE_INDICIOS_REASON: Final = "el fichero publicado de indicios no se puede leer"
NO_LAYER_WARNING: Final = (
    "sin capa publicada de servidumbre de cauces: todos los tramos quedan sin_datos (sin_capa)"
)


class AssessWatercourseCrossingsUseCase:
    def __init__(
        self,
        zones: WatercourseZoneSource,
        projection: MetricProjection,
        cover: LineAreaLengthPort,
        traversal: LineAreaTraversalPort,
    ) -> None:
        self._zones = zones
        self._projection = projection
        self._cover = cover
        self._traversal = traversal

    def assess(self, file: PublishedIndicioFile) -> WatercourseCrossingAssessment:
        """Mide todos los tramos de `file`. `WatercourseZonesInvalidError` si la capa no vale."""
        code = file.municipality_code
        items = reviewable_indicios(file)
        layer = self._zones.read(code)
        geometries = [
            MultiLineGeometry(
                lines=tuple(
                    tuple(self._projection.to_metric(line)) for line in indicio_lines(item)
                ),
                srid=_METRIC_SRID,
            )
            for item in items
        ]
        measured = (
            self._cover.lengths_inside(
                geometries, [zone.parts for zone in layer.zones], _METRIC_SRID
            )
            if layer is not None
            else None
        )
        crossed = (
            self._traversal.traversals(
                geometries,
                [zone.parts for zone in layer.zones],
                TRANSVERSAL_BAND_M,
                _METRIC_SRID,
            )
            if layer is not None
            else None
        )
        if (measured is not None and len(measured) != len(items)) or (
            crossed is not None and len(crossed) != len(items)
        ):
            raise ValueError("el port debe devolver una medida por línea")
        stretches: list[StretchWatercourseCrossing] = []
        for index, item in enumerate(items):
            stretches.append(
                classify_stretch(
                    item.tramo_id,
                    multiline_length(geometries[index]),
                    measured[index] if measured is not None else None,
                    layer,
                    crossed[index] if crossed is not None else None,
                )
            )
        return WatercourseCrossingAssessment(
            municipality_code=code,
            layer=layer,
            indicios_fingerprint=publication_fingerprint(items),
            stretches=tuple(stretches),
        )


Outcome = Literal["evaluado", "sin_indicios", "fallo"]


@dataclass(frozen=True)
class MunicipalWatercourseCrossingOutcome:
    municipality_code: str
    outcome: Outcome
    assessment: WatercourseCrossingAssessment | None = None
    error: str | None = None  # motivo fijo, sin rutas ni valores

    @property
    def without_layer(self) -> bool:
        return (
            self.assessment is not None
            and self.assessment.layer is None
            and bool(self.assessment.stretches)
        )


class RecordWatercourseCrossingsUseCase:
    def __init__(
        self,
        source: PublishedIndicioSource,
        assessor: AssessWatercourseCrossingsUseCase,
        store: WatercourseCrossingStore,
        today: Callable[[], date],
    ) -> None:
        self._source = source
        self._assessor = assessor
        self._store = store
        self._today = today

    def execute(self, codes: Sequence[str]) -> tuple[MunicipalWatercourseCrossingOutcome, ...]:
        """Todo o nada: calcula todos los municipios y solo escribe si ninguno falla. Un
        municipio sin fichero publicado de indicios es `sin_indicios` (no escribe fichero)."""
        outcomes: list[MunicipalWatercourseCrossingOutcome] = []
        for code in codes:
            outcomes.append(self._assess(code))
        if any(outcome.outcome == "fallo" for outcome in outcomes):
            return tuple(outcomes)
        assessments = [o.assessment for o in outcomes if o.assessment is not None]
        if assessments:
            self._store.write(assessments, self._today())
        return tuple(outcomes)

    def _assess(self, code: str) -> MunicipalWatercourseCrossingOutcome:
        try:
            file = self._source.read(code)
        except PublishedIndicioFileError:
            return MunicipalWatercourseCrossingOutcome(
                code, "fallo", error=UNREADABLE_INDICIOS_REASON
            )
        if file is None:
            return MunicipalWatercourseCrossingOutcome(code, "sin_indicios")
        try:
            assessment = self._assessor.assess(file)
        except WatercourseZonesInvalidError:
            return MunicipalWatercourseCrossingOutcome(code, "fallo", error=INVALID_LAYER_REASON)
        except PublishedIndicioFileError:
            return MunicipalWatercourseCrossingOutcome(
                code, "fallo", error=UNREADABLE_INDICIOS_REASON
            )
        return MunicipalWatercourseCrossingOutcome(code, "evaluado", assessment=assessment)
