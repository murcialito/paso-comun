"""Caso de uso: anchura oficial citada de las vías pecuarias coincidentes (#290, ADR 0085).

Recibe las vías con las que el tramo coincide (`ConnectionsResult.livestock_matches` de
#292), lee por sus ports la anchura curada del municipio (#283) y el catálogo normativo
(#187) y delega el cálculo en el dominio. Sin vías coincidentes no lee nada. Sin reloj,
sin red, sin LLM. No tiene comando propio: lo conecta al comando `dossier` #381.
"""

import re

from parcel_intel.domain.inventory_connections import LivestockTrailMatch
from parcel_intel.domain.inventory_official_width import (
    OfficialWidthError,
    OfficialWidthResult,
    build_official_width,
    official_width_texts_approved,
)
from parcel_intel.ports.errors import LegalWidthCatalogFileError, NormativeCatalogFileError
from parcel_intel.ports.legal_width_catalog import LegalWidthCatalogPort
from parcel_intel.ports.normative_catalog_source import NormativeCatalogSource

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


class ComputeInventoryOfficialWidthUseCase:
    def __init__(
        self, legal_widths: LegalWidthCatalogPort, normative: NormativeCatalogSource
    ) -> None:
        self._legal_widths = legal_widths
        self._normative = normative

    def execute(
        self, municipality_code: str, matches: tuple[LivestockTrailMatch, ...]
    ) -> OfficialWidthResult:
        """1) municipio de 5 cifras; 2) sin `matches`, `width` `None` sin leer nada;
        3) textos sin el visto bueno del fundador → `OfficialWidthError` (CA11); 4) lee la
        anchura curada (un fichero no válido es un fallo, no «sin orden») y el catálogo
        normativo; 5) `build_official_width`."""
        if not isinstance(municipality_code, str) or not _MUNICIPALITY_RE.fullmatch(
            municipality_code
        ):
            raise OfficialWidthError("municipio", "no es un código INE de 5 cifras")
        if not matches:
            return OfficialWidthResult(width=None)
        if not official_width_texts_approved():
            raise OfficialWidthError(
                "textos fijos", "sin el visto bueno del fundador o con la huella cambiada"
            )
        try:
            legal_widths = self._legal_widths.get_catalog(municipality_code)
        except LegalWidthCatalogFileError as error:
            raise OfficialWidthError(f"anchura legal {municipality_code}", error.detail) from error
        try:
            normative = self._normative.catalog()
        except NormativeCatalogFileError as error:
            raise OfficialWidthError("catálogo normativo", error.detail) from error
        return build_official_width(municipality_code, matches, legal_widths, normative)
