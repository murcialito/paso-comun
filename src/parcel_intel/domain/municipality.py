from dataclasses import dataclass

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.scope import all_scope_codes, published_codes

# Municipios de las tandas publicadas del ámbito (hoy el piloto: Colmenar de Oreja y vecinos),
# códigos INE. La tabla vive en `domain/scope.py` (ADR 0166).
HITO_MUNICIPALITY_CODES = published_codes()
# Municipios de todas las tandas, también las que están en preparación (solo tubería interna).
SCOPE_MUNICIPALITY_CODES = all_scope_codes()


@dataclass(frozen=True)
class MunicipalBoundary:
    """Término municipal según el IGN (unidades administrativas INSPIRE).

    Límite administrativo de referencia, no un deslinde. `geometry` está en
    EPSG:25830 y son los anillos exteriores: los municipios del ámbito tienen un
    único anillo y ninguno tiene huecos (se comprueba en REGISTRY.md).
    """

    ine_code: str  # 5 dígitos, p. ej. "28043"
    name: str  # p. ej. "Colmenar de Oreja"
    geometry: Geometry
    provenance: Provenance
