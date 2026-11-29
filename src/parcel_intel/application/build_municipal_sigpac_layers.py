import re
from collections.abc import Sequence

from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.sigpac_enclosure import (
    SIGPAC_SRID,
    MunicipalSigpacEnclosures,
    SigpacLayerBatch,
    SigpacLayerFailure,
)
from parcel_intel.ports.sigpac_enclosure import SigpacEnclosurePort

_INE_RE = re.compile(r"^\d{5}$")


class BuildMunicipalSigpacLayersUseCase:
    """Una capa interna de recintos SIGPAC por municipio (historia #239, ADR 0069).

    Un municipio que falla no frena el lote: queda en `failures` con su motivo. Salvaguarda:
    la capa nunca nace publicable en esta historia (la procedencia debe ser
    `INTERNAL_ONLY`). Sin LLM ni red propia: todo entra por el port."""

    def __init__(self, enclosures: SigpacEnclosurePort) -> None:
        self._enclosures = enclosures

    def execute(self, ine_codes: Sequence[str]) -> SigpacLayerBatch:
        layers: list[MunicipalSigpacEnclosures] = []
        failures: list[SigpacLayerFailure] = []
        for ine_code in ine_codes:
            try:
                layers.append(self._layer(ine_code))
            except Exception as error:  # aislamiento por municipio: se informa, no se traga
                failures.append(SigpacLayerFailure(ine_code, f"{type(error).__name__}: {error}"))
        return SigpacLayerBatch(layers=tuple(layers), failures=tuple(failures))

    def _layer(self, ine_code: str) -> MunicipalSigpacEnclosures:
        if not _INE_RE.match(ine_code):
            raise ValueError("el código INE debe tener 5 dígitos")
        layer = self._enclosures.get_municipal_enclosures(ine_code)
        if layer.ine_code != ine_code:
            raise ValueError(f"se pidió {ine_code} y llegaron los recintos de {layer.ine_code}")
        if layer.provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise ValueError("la capa SIGPAC debe ser solo de uso interno (licencia asumido)")
        for enclosure in layer.enclosures:
            if enclosure.srid != SIGPAC_SRID:
                raise ValueError(
                    f"el recinto {enclosure.record_number} está en EPSG:{enclosure.srid}, "
                    f"se esperaba EPSG:{SIGPAC_SRID}"
                )
        return layer
