"""Asociar la anchura legal curada con los tramos de vías pecuarias de la IDEM, por
municipio — historia #283, ADR 0073.

Recibe las capas de #36 ya construidas (no duplica su tubería) y el dato curado por un
port. Sin red, sin LLM y sin escribir nada. Un municipio que falla no frena el lote."""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.legal_width import MunicipalLegalWidthReport, associate_legal_widths
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.errors import LegalWidthCatalogFileError
from parcel_intel.ports.legal_width_catalog import LegalWidthCatalogPort

REASON_OUT_OF_SCOPE = "código de municipio no válido o fuera del ámbito"
REASON_NO_LAYER = "sin capa de vías pecuarias"


@dataclass(frozen=True)
class MunicipalLegalWidthFailure:
    """Fallo de un municipio. `municipality_code` es `None` si el código pedido no es
    del ámbito: el código rechazado no se repite (lección de #168). `reason` no lleva
    valores del fichero curado."""

    municipality_code: str | None
    reason: str


class AssociateLegalWidthsUseCase:
    def __init__(self, catalog: LegalWidthCatalogPort) -> None:
        self._catalog = catalog

    def execute(
        self,
        layers: Sequence[MunicipalLivestockTrailLayer],
        municipality_codes: Sequence[str],
    ) -> tuple[MunicipalLegalWidthReport | MunicipalLegalWidthFailure, ...]:
        by_code = {layer.municipality.ine_code: layer for layer in layers}
        return tuple(self._one(code, by_code) for code in municipality_codes)

    def _one(
        self, code: str, by_code: dict[str, MunicipalLivestockTrailLayer]
    ) -> MunicipalLegalWidthReport | MunicipalLegalWidthFailure:
        if code not in HITO_MUNICIPALITY_CODES:
            return MunicipalLegalWidthFailure(None, REASON_OUT_OF_SCOPE)
        layer = by_code.get(code)
        if layer is None:
            return MunicipalLegalWidthFailure(code, REASON_NO_LAYER)
        try:
            catalog = self._catalog.get_catalog(code)
        except LegalWidthCatalogFileError as error:
            return MunicipalLegalWidthFailure(code, str(error))
        sources = [piece.source for piece in layer.trails]
        others = {s.trail_code for s in sources if s.municipality_code != code}
        try:
            matches, orphans = associate_legal_widths(code, sources, catalog)
        except UnknownLivestockTrailTypeError as error:
            return MunicipalLegalWidthFailure(code, str(error))
        return MunicipalLegalWidthReport(
            municipality_code=code,
            municipality_name=layer.municipality.name,
            has_catalog=catalog is not None,
            matches=matches,
            orphans=orphans,
            other_municipality_trails=len(others),
        )
