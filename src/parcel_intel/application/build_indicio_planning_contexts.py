"""Caso de uso: contexto de planeamiento de cada feature de los indicios de un municipio
(historia #403, ADR 0124).

Lo usa `publicar-discrepancias` después de la cita del callejero y solo si el municipio tiene
indicios publicables. Orden:

1. Sin la marca del fundador vigente (`planning_context_texts_approved`): estado `sin_marca`,
   sin leer la capa y sin bloques (CA6).
2. Lee la capa derivada de planeamiento (#398/#494) con el lector de #401. Sin fichero: estado
   `sin_capa`. De otro municipio: `PlanningContextError`, que falla el municipio. Un fichero que
   no vale lo rechaza el adapter (`PlanningLayerFormatError`) y se propaga.
3. Capa sin ninguna zona («sin planeamiento», procedencia interna del límite del IGN):
   `disponible`, sin bloques y sin procedencia de capa.
4. Procedencia no redistribuible: estado `no_redistribuible`, sin bloques (CA4).
5. Sin zonas `parcelacion_catalogada`: `disponible`, sin bloques, sin llamar al port.
6. Una sola llamada al port con todas las features; por feature, `planning_context_for_feature`
   si el indicio es de vía pecuaria; si no, con >= umbral cuenta `sin vía pecuaria` (CA7).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_planning_context import (
    PLANNING_CONTEXT_METHOD,
    PLANNING_CONTEXT_MIN_M,
    PLANNING_CONTEXT_TEXT_VALIDATION,
    PlanningContextNotes,
    PlanningContextStatus,
    PublishedPlanningContext,
    is_planning_context_zone,
    planning_context_for_feature,
    planning_context_texts_approved,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.errors import PlanningLayerUnavailableError
from parcel_intel.ports.line_area_length import LineAreaLengthPort
from parcel_intel.ports.planning_layer import MunicipalPlanningLayerPort

PLANNING_LAYER_COMMAND: Final = "planeamiento-municipios"
PLANNING_LAYER_OTHER_MUNICIPALITY: Final = (
    f"capa de planeamiento de otro municipio; regenera la capa con {PLANNING_LAYER_COMMAND} "
    "--sin-red"
)
_METRIC_SRID: Final = 25830


class PlanningContextError(Exception):
    """El municipio no puede calcular el contexto. `reason` es un texto fijo, sin valores."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class IndicioPlanningContexts:
    # Por `record_id`, una entrada por feature publicada del indicio, en su orden.
    contexts: Mapping[str, tuple[PublishedPlanningContext | None, ...]]
    notes: PlanningContextNotes


class BuildIndicioPlanningContextsUseCase:
    def __init__(
        self,
        layers: MunicipalPlanningLayerPort,
        cover: LineAreaLengthPort,
        validation: TextValidation | None = PLANNING_CONTEXT_TEXT_VALIDATION,
    ) -> None:
        self._layers = layers
        self._cover = cover
        self._validation = validation

    def execute(
        self,
        municipality_code: str,
        features: Mapping[str, tuple[MultiLineGeometry, ...]],
        livestock_record_ids: frozenset[str],
    ) -> IndicioPlanningContexts:
        """`features`: por `record_id`, la geometría de cada feature publicada del indicio, en
        el orden de sus tramos (o una sola, el pseudo-eje, si no tiene eje), en EPSG:25830.
        `livestock_record_ids`: los indicios que tocan vías pecuarias (#399)."""
        if not planning_context_texts_approved(self._validation):
            return self._empty(features, "sin_marca", None)
        try:
            layer = self._layers.get_layer(municipality_code)
        except PlanningLayerUnavailableError:
            return self._empty(features, "sin_capa", None)
        if layer.municipality_code != municipality_code:
            raise PlanningContextError(PLANNING_LAYER_OTHER_MUNICIPALITY)
        if not layer.zones:
            return self._empty(features, "disponible", None)
        if layer.provenance.redistribution is not Redistribution.PUBLIC:
            return self._empty(features, "no_redistribuible", layer.provenance)
        zones = tuple(zone for zone in layer.zones if is_planning_context_zone(zone))
        if not zones:
            return self._empty(features, "disponible", layer.provenance)
        order = [
            (record_id, index, geometry)
            for record_id, geometries in features.items()
            for index, geometry in enumerate(geometries)
        ]
        lengths = self._cover.lengths_inside(
            [geometry for _, _, geometry in order],
            [zone.parts for zone in zones],
            _METRIC_SRID,
        )
        if len(lengths) != len(order):
            raise ValueError("el port debe devolver una medida por línea")
        consulted_on: date = layer.provenance.retrieved_at
        found: dict[str, list[PublishedPlanningContext | None]] = {
            record_id: [None] * len(geometries) for record_id, geometries in features.items()
        }
        with_block = below = without_trail = 0
        for (record_id, index, _), measured in zip(order, lengths, strict=True):
            if 0.0 < measured.union < PLANNING_CONTEXT_MIN_M:
                below += 1
                continue
            if measured.union < PLANNING_CONTEXT_MIN_M:
                continue
            if record_id not in livestock_record_ids:
                without_trail += 1
                continue
            context = planning_context_for_feature(measured, zones, consulted_on)
            if context is not None:
                with_block += 1
            found[record_id][index] = context
        return IndicioPlanningContexts(
            contexts={record_id: tuple(items) for record_id, items in found.items()},
            notes=self._notes("disponible", layer.provenance, with_block, below, without_trail),
        )

    def _empty(
        self,
        features: Mapping[str, tuple[MultiLineGeometry, ...]],
        status: PlanningContextStatus,
        provenance: Provenance | None,
    ) -> IndicioPlanningContexts:
        return IndicioPlanningContexts(
            contexts={record_id: (None,) * len(items) for record_id, items in features.items()},
            notes=self._notes(status, provenance, 0, 0, 0),
        )

    def _notes(
        self,
        status: PlanningContextStatus,
        provenance: Provenance | None,
        with_block: int,
        below: int,
        without_trail: int,
    ) -> PlanningContextNotes:
        approved = planning_context_texts_approved(self._validation)
        return PlanningContextNotes(
            status=status,
            method=PLANNING_CONTEXT_METHOD,
            min_metres=PLANNING_CONTEXT_MIN_M,
            validation=self._validation if approved else None,
            layer_provenance=provenance,
            with_block=with_block,
            below_threshold=below,
            without_livestock_trail=without_trail,
        )
