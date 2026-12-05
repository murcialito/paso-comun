"""Asociar el estado jurídico curado con los tramos de vías pecuarias de la IDEM, por
municipio — historia #390, ADR 0082.

Recibe las capas de #36 ya construidas y el dato curado por dos ports (estado jurídico y
anchuras de #283, que da las órdenes de clasificación). Sin red, sin LLM y sin escribir
nada. Un municipio que falla no frena el lote."""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.application.associate_legal_widths import REASON_NO_LAYER, REASON_OUT_OF_SCOPE
from parcel_intel.domain.legal_status import (
    InvalidLegalStatusError,
    MunicipalLegalStatusReport,
    TrailLegalStatus,
    associate_legal_statuses,
    needs_width_orders,
    resolve_legal_statuses,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.errors import LegalStatusCatalogFileError, LegalWidthCatalogFileError
from parcel_intel.ports.legal_status_catalog import LegalStatusCatalogPort
from parcel_intel.ports.legal_width_catalog import LegalWidthCatalogPort

__all__ = [
    "REASON_NO_LAYER",
    "REASON_OUT_OF_SCOPE",
    "AssociateLegalStatusesUseCase",
    "MunicipalLegalStatusFailure",
]


@dataclass(frozen=True)
class MunicipalLegalStatusFailure:
    """Fallo de un municipio. `municipality_code` es `None` si el código pedido no es
    del ámbito (no se repite). `reason` no lleva valores del fichero curado."""

    municipality_code: str | None
    reason: str


class AssociateLegalStatusesUseCase:
    def __init__(self, statuses: LegalStatusCatalogPort, widths: LegalWidthCatalogPort) -> None:
        self._statuses = statuses
        self._widths = widths

    def execute(
        self,
        layers: Sequence[MunicipalLivestockTrailLayer],
        municipality_codes: Sequence[str],
    ) -> tuple[MunicipalLegalStatusReport | MunicipalLegalStatusFailure, ...]:
        by_code = {layer.municipality.ine_code: layer for layer in layers}
        return tuple(self._one(code, by_code) for code in municipality_codes)

    def load_statuses(
        self, code: str
    ) -> tuple[TrailLegalStatus, ...] | None | MunicipalLegalStatusFailure:
        """Dato curado resuelto del municipio `code` (None sin fichero), o su fallo. Lee
        `anchuras.json` solo si alguna clasificación cita una orden del BOE (CA13 de #390;
        una clasificación de inventario no la necesita, ADR 0113). Lo reutiliza
        `BuildIndicioLegalStatusesUseCase` (#399) por el municipio de cada tramo."""
        try:
            catalog = self._statuses.get_catalog(code)
        except LegalStatusCatalogFileError as error:
            return MunicipalLegalStatusFailure(code, str(error))
        if catalog is None:
            return None
        widths = None
        if needs_width_orders(catalog):
            try:
                widths = self._widths.get_catalog(code)
            except LegalWidthCatalogFileError as error:
                return MunicipalLegalStatusFailure(code, str(error))
        try:
            return resolve_legal_statuses(catalog, widths)
        except InvalidLegalStatusError as error:
            location = self._statuses.location(code)
            return MunicipalLegalStatusFailure(code, f"{location}: {error}")

    def _one(
        self, code: str, by_code: dict[str, MunicipalLivestockTrailLayer]
    ) -> MunicipalLegalStatusReport | MunicipalLegalStatusFailure:
        if code not in HITO_MUNICIPALITY_CODES:
            return MunicipalLegalStatusFailure(None, REASON_OUT_OF_SCOPE)
        layer = by_code.get(code)
        if layer is None:
            return MunicipalLegalStatusFailure(code, REASON_NO_LAYER)
        loaded = self.load_statuses(code)
        if isinstance(loaded, MunicipalLegalStatusFailure):
            return loaded
        statuses = loaded
        sources = [piece.source for piece in layer.trails]
        others = {s.trail_code for s in sources if s.municipality_code != code}
        try:
            matches, orphans = associate_legal_statuses(code, sources, statuses)
        except UnknownLivestockTrailTypeError as error:
            return MunicipalLegalStatusFailure(code, str(error))
        return MunicipalLegalStatusReport(
            municipality_code=code,
            municipality_name=layer.municipality.name,
            has_file=statuses is not None,
            matches=matches,
            orphans=orphans,
            other_municipality_trails=len(others),
        )
