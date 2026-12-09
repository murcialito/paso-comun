"""Catastro: huellas de las construcciones de un bbox (WFS INSPIRE de edificios).

Historia #414, ADR 0084. Por tesela, un `GetFeature` de `bu:Building`, otro de
`bu:OtherConstruction` y otro de `bu:BuildingPart` a `wfsBU.aspx`, por la caché cruda de #37
(`CachedRawFetcher`, clave con URL y parámetros: no choca con las parcelas). De las partes
solo cuentan las que tienen plantas sobre rasante: en la primera ejecución real (2026-11-30)
28 partes con plantas sobre rasante sobresalían hasta unos 8 m de la huella de su edificio
(decisión del fundador en la PR; REGISTRY.md). Las de solo sótano (0 plantas sobre rasante)
se ignoran; una parte sin el dato cuenta (sesgo hacia `si`, como el resto del método).

`wfsBU.aspx` no devuelve `numberMatched`/`numberReturned`: una respuesta válida sin ellos se
da por completa (el límite real es de área y se detecta por su excepción; no se observó
truncado). Si vinieran, se sigue comprobando `numberReturned < numberMatched`. Capa de uso
interno (licencia INSPIRE): nunca se publica; de cada construcción solo salen su tipo y sus
anillos exteriores.
"""

import requests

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
    ("bu:BuildingPart", "parte_edificio"),
)
"""Tipos pedidos y su clase. Nombres locales comprobados contra el servicio real el
2026-11-30 (`bu-ext2d:Building`, `bu-ext2d:OtherConstruction`, `bu-ext2d:BuildingPart`)."""

CONSTRUCTION_SOURCES: dict[ConstructionKind, str] = {
    "edificio": "catastro_wfs_bu_edificios",
    "otra_construccion": "catastro_wfs_bu_otras_construcciones",
    "parte_edificio": "catastro_wfs_bu_partes_edificio",
}

# `wfsBU.aspx` responde «Area of extension out of limits» (comprobado el 2026-11-30, como las
# parcelas); los polígonos, «fuera de los límites» (lección de #217): se reconocen los dos.
_AREA_LIMIT_TEXTS = ("out of limits", "fuera de los límites", "fuera de los limites")


def _local_name(type_name: str) -> str:
    return type_name.split(":", 1)[-1]


def _counts(kind: ConstructionKind, floors_above_ground: int | None) -> bool:
    """Una parte de edificio cuenta salvo si consta sin plantas sobre rasante (solo sótano)."""
    return kind != "parte_edificio" or floors_above_ground is None or floors_above_ground > 0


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
                # Sin contadores (lo normal en `wfsBU.aspx`): se da por completa.
                if matched is not None and returned is not None and returned < matched:
                    raise TruncatedAreaQueryError(bbox, matched, returned)

            try:
                response = self._fetcher.fetch(
                    WFS_BUILDING_URL, wfs_getfeature_params(type_name, bbox), validate=validate
                )
            except requests.RequestException as error:
                # Un 5xx/4xx o un corte que sigue tras los reintentos del cliente: la tesela
                # queda «no disponible» (los trozos que dependen de ella, `sin_datos`) y no
                # se cachea nada: `CachedRawFetcher` solo guarda respuestas que llegan.
                raise CadastralServiceError(
                    f"wfsBU {type_name} falló: {type(error).__name__}: {error}"
                ) from error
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
                if _counts(kind, raw["floors_above_ground"])
            )
        return ConstructionsInArea(tuple(footprints), tuple(provenance))
