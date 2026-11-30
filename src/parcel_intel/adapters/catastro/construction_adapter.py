"""Catastro: huellas de las construcciones de un bbox (WFS INSPIRE de edificios).

Historia #414, ADR 0084. Por tesela, un `GetFeature` de `bu:Building` y otro de
`bu:OtherConstruction` a `wfsBU.aspx`, por la caché cruda de #37 (`CachedRawFetcher`, clave
con URL y parámetros: no choca con las parcelas). `bu:BuildingPart` se omite: las partes
subdividen el edificio y su huella está dentro de la del `Building` (se comprueba en la
primera ejecución real, REGISTRY.md). Capa de uso interno (licencia INSPIRE): nunca se
publica; de cada construcción solo salen su tipo y sus anillos exteriores.
"""

from parcel_intel.adapters.catastro.area_adapter import CATASTRO_INSPIRE_LICENSE
from parcel_intel.adapters.catastro.client import WFS_BUILDING_URL, wfs_getfeature_params
from parcel_intel.adapters.catastro.parsing import (
    geometry_from_rings,
    parse_wfs_construction_collection,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.domain.built_zone import (
    ConstructionFootprint,
    ConstructionKind,
    ConstructionsInArea,
)
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import (
    AreaQueryLimitExceededError,
    CadastralServiceError,
    TruncatedAreaQueryError,
)

CONSTRUCTION_TYPENAMES: tuple[tuple[str, ConstructionKind], ...] = (
    ("bu:Building", "edificio"),
    ("bu:OtherConstruction", "otra_construccion"),
)
"""Tipos pedidos y su clase. Si el nombre real de las otras construcciones difiere (CA8 de
#414, en local), se cambia aquí."""

CONSTRUCTION_SOURCES: dict[ConstructionKind, str] = {
    "edificio": "catastro_wfs_bu_edificios",
    "otra_construccion": "catastro_wfs_bu_otras_construcciones",
}

# Parcelas responden «out of limits»; polígonos, «fuera de los límites» (lección de #217). El
# texto real de `wfsBU.aspx` está por comprobar en local (CA8): se reconocen los dos.
_AREA_LIMIT_TEXTS = ("out of limits", "fuera de los límites", "fuera de los limites")


def _local_name(type_name: str) -> str:
    return type_name.split(":", 1)[-1]


class CatastroConstructionAdapter:
    """Implementa `ConstructionsInAreaPort` contra el WFS INSPIRE de edificios de Catastro."""

    def __init__(self, fetcher: CachedRawFetcher) -> None:
        self._fetcher = fetcher

    def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
        footprints: list[ConstructionFootprint] = []
        provenance: list[Provenance] = []
        for type_name, kind in CONSTRUCTION_TYPENAMES:
            local_name = _local_name(type_name)

            def validate(content: bytes, local_name: str = local_name) -> None:
                collection = parse_wfs_construction_collection(content, local_name)
                text = collection["exception_text"]
                if text is not None:
                    if any(limit in text.lower() for limit in _AREA_LIMIT_TEXTS):
                        raise AreaQueryLimitExceededError(bbox)
                    raise CadastralServiceError(text)
                matched, returned = collection["number_matched"], collection["number_returned"]
                if matched is None or returned is None:
                    raise CadastralServiceError("respuesta sin numberMatched/numberReturned")
                if returned < matched:
                    raise TruncatedAreaQueryError(bbox, matched, returned)

            response = self._fetcher.fetch(
                WFS_BUILDING_URL, wfs_getfeature_params(type_name, bbox), validate=validate
            )
            provenance.append(
                Provenance(
                    source=CONSTRUCTION_SOURCES[kind],
                    url=response.url,
                    retrieved_at=response.retrieved_at,
                    license=CATASTRO_INSPIRE_LICENSE,
                    redistribution=Redistribution.INTERNAL_ONLY,
                )
            )
            footprints.extend(
                ConstructionFootprint(kind, geometry_from_rings(raw["rings"]))
                for raw in parse_wfs_construction_collection(response.content, local_name)[
                    "constructions"
                ]
            )
        return ConstructionsInArea(tuple(footprints), tuple(provenance))
