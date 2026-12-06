"""Capas que se publican en el sitio estático y resultado de publicarlas (historia #84).

`PUBLISHED_LAYERS` es la única lista de capas publicables: identificador (nombre del
directorio en `site/datos/` y en `data/derived/`), fuente, atribución literal de
`NOTICE` (ADR 0035: lo que ve el público es `NOTICE`) y aviso de carácter del dato.
Catastro no está, ni puede añadirse sin ADR. El dominio no conoce EPSG:4326: la
reproyección es del adapter de salida.
"""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, TypeGuard

from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_CHARACTER
from parcel_intel.domain.municipal_road_layer import ROAD_LAYER_NOTICE
from parcel_intel.domain.named_place import (
    NAMED_PLACE_ATTRIBUTION,
    NAMED_PLACE_CARD,
    NAMED_PLACE_METHOD,
    NAMED_PLACE_NOTICE,
    PublishableNamedPlace,
)
from parcel_intel.domain.planning_polygon import PLANNING_LICENSE, PLANNING_NOTICE
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_utility_forest import (
    PUBLIC_UTILITY_FOREST_LICENSE,
    PUBLIC_UTILITY_FOREST_NOTICE,
    PublicUtilityForestPiece,
)
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.domain.watercourse_easement import (
    EASEMENT_METHOD,
    EASEMENT_NOTICE,
    WATERCOURSE_EASEMENT_ATTRIBUTION,
    WATERCOURSE_EASEMENT_CARD,
    WatercourseEasementPiece,
)

PublishedLayerId = Literal["vias_pecuarias", "camino_actual"]
"""Capas de trazados: nombre del directorio en `site/datos/` y en `data/derived/`."""

AreaLayerId = Literal["montes_utilidad_publica", "servidumbre_cauces", "planeamiento"]
"""Capas de superficies que no son trazados (historias #224, #251 y #401, ADR 0067, 0072 y
0118)."""

PointLayerId = Literal["nomenclator_ngbe"]
"""Capas de puntos de contexto (historia #632, hija B de #619)."""

PublishableLayerId = PublishedLayerId | AreaLayerId | PointLayerId
"""Lo que acepta `publicar-capas --capa`."""

IndexedLayerId = Literal[
    "vias_pecuarias",
    "camino_actual",
    "discrepancias",
    "candidatos",
    "montes_utilidad_publica",
    "servidumbre_cauces",
    "franjas",
    "nomenclator_ngbe",
    "planeamiento",
]
"""Directorios de `site/datos/` que entran en el índice (historias #94, #170, #224, #251 y
#538, ADR 0044, 0048, 0067, 0072 y 0104)."""

INDEXED_LAYER_IDS: tuple[IndexedLayerId, ...] = (
    "camino_actual",
    "candidatos",
    "discrepancias",
    "franjas",
    "montes_utilidad_publica",
    "nomenclator_ngbe",
    "planeamiento",
    "servidumbre_cauces",
    "vias_pecuarias",
)
"""Única lista de capas del índice: las de trazados de `PUBLISHED_LAYERS`, las de
superficies de `PUBLISHED_AREA_LAYERS`, la de indicios (`discrepancias`), la de tramos
a verificar (`candidatos`) y la de indicios de franja (`franjas`, #538).
Los sinks reconstruyen el índice con ella, así ningún comando borra la capa de otro."""


@dataclass(frozen=True)
class PublishedLayerSpec:
    layer_id: PublishedLayerId
    source: SourceKind
    attribution: str  # literal de NOTICE
    notice: str  # aviso de carácter del dato


PUBLISHED_LAYERS: MappingProxyType[PublishedLayerId, PublishedLayerSpec] = MappingProxyType(
    {
        "vias_pecuarias": PublishedLayerSpec(
            layer_id="vias_pecuarias",
            source="via_pecuaria_oficial",
            attribution="CC BY 4.0 Comunidad de Madrid",
            notice=LIVESTOCK_TRAIL_CHARACTER,
        ),
        "camino_actual": PublishedLayerSpec(
            layer_id="camino_actual",
            source="ign_red_transporte",
            attribution="Obra derivada de IGR-RT 2026 CC-BY 4.0 Instituto Geográfico Nacional",
            notice=ROAD_LAYER_NOTICE,
        ),
    }
)
"""Única lista de capas publicables. Catastro no está, ni puede añadirse sin ADR."""


@dataclass(frozen=True)
class AreaLayerSpec:
    """Capa de superficies publicable (historia #224, ADR 0067)."""

    layer_id: AreaLayerId
    attribution: str  # literal de NOTICE
    notice: str  # aviso de carácter del dato
    method: str | None = None  # solo la servidumbre (#251): método de la aproximación
    card: str | None = None  # solo la servidumbre (#251): texto de la ficha de cada feature


PUBLISHED_AREA_LAYERS: MappingProxyType[AreaLayerId, AreaLayerSpec] = MappingProxyType(
    {
        "montes_utilidad_publica": AreaLayerSpec(
            layer_id="montes_utilidad_publica",
            attribution=PUBLIC_UTILITY_FOREST_LICENSE,
            notice=PUBLIC_UTILITY_FOREST_NOTICE,
        ),
        "servidumbre_cauces": AreaLayerSpec(
            layer_id="servidumbre_cauces",
            attribution=WATERCOURSE_EASEMENT_ATTRIBUTION,
            notice=EASEMENT_NOTICE,
            method=EASEMENT_METHOD,
            card=WATERCOURSE_EASEMENT_CARD,
        ),
        "planeamiento": AreaLayerSpec(
            layer_id="planeamiento",
            attribution=PLANNING_LICENSE,
            notice=PLANNING_NOTICE,
        ),
    }
)
"""Única lista de capas de superficies publicables. Añadir una exige ADR (ADR 0036)."""


@dataclass(frozen=True)
class PointLayerSpec:
    """Capa de puntos publicable (historia #632)."""

    layer_id: PointLayerId
    attribution: str  # literal de NOTICE
    notice: str  # aviso de carácter del dato
    method: str  # método del derivado que se acepta
    card: str  # texto de la ficha de cada feature


PUBLISHED_POINT_LAYERS: MappingProxyType[PointLayerId, PointLayerSpec] = MappingProxyType(
    {
        "nomenclator_ngbe": PointLayerSpec(
            layer_id="nomenclator_ngbe",
            attribution=NAMED_PLACE_ATTRIBUTION,
            notice=NAMED_PLACE_NOTICE,
            method=NAMED_PLACE_METHOD,
            card=NAMED_PLACE_CARD,
        ),
    }
)
"""Única lista de capas de puntos publicables. Añadir una exige ADR (ADR 0036)."""

PUBLISHABLE_LAYER_IDS: tuple[PublishableLayerId, ...] = (
    *PUBLISHED_LAYERS,
    *PUBLISHED_AREA_LAYERS,
    *PUBLISHED_POINT_LAYERS,
)
"""Lo que acepta `publicar-capas --capa`: trazados, superficies y puntos de contexto."""


def is_point_layer(layer_id: PublishableLayerId) -> TypeGuard[PointLayerId]:
    return layer_id in PUBLISHED_POINT_LAYERS


def is_area_layer(layer_id: PublishableLayerId) -> TypeGuard[AreaLayerId]:
    return layer_id in PUBLISHED_AREA_LAYERS


def is_trail_layer(layer_id: PublishableLayerId) -> TypeGuard[PublishedLayerId]:
    return layer_id in PUBLISHED_LAYERS


@dataclass(frozen=True)
class TrailLayerPublication:
    """Una capa de un municipio que ya pasó la puerta `PublishableLayer`."""

    spec: PublishedLayerSpec
    municipality_code: str
    municipality_name: str
    content: PublishableLayer[Trail]  # layer_provenance = procedencia de la capa
    boundary_provenance: Provenance | None


@dataclass(frozen=True)
class AreaLayerPublication:
    """Una capa de superficies de un municipio que ya pasó la puerta `PublishableLayer`."""

    spec: AreaLayerSpec
    municipality_code: str
    municipality_name: str
    content: PublishableLayer[PublicUtilityForestPiece]  # layer_provenance = la de la colección
    boundary_provenance: Provenance | None


@dataclass(frozen=True)
class WatercourseEasementLayerPublication:
    """La zona de servidumbre de un municipio, ya por la puerta `PublishableLayer`
    (historia #251, ADR 0072)."""

    spec: AreaLayerSpec
    municipality_code: str
    municipality_name: str
    content: PublishableLayer[WatercourseEasementPiece]
    boundary_provenance: Provenance | None


@dataclass(frozen=True)
class PlanningLayerPublication:
    """El planeamiento de un municipio, ya por la puerta `PublishableLayer` (historia #401,
    ADR 0118)."""

    spec: AreaLayerSpec
    municipality_code: str
    municipality_name: str
    content: PublishableLayer[PlanningZone]
    boundary_provenance: Provenance | None


@dataclass(frozen=True)
class NamedPlaceLayerPublication:
    """Los puntos del NGBE de un municipio, ya por la puerta `PublishableLayer`
    (historia #632)."""

    spec: PointLayerSpec
    municipality_code: str
    municipality_name: str
    content: PublishableLayer[PublishableNamedPlace]
    boundary_provenance: Provenance | None
    threshold_m: float


LayerPublication = (
    TrailLayerPublication
    | AreaLayerPublication
    | WatercourseEasementLayerPublication
    | PlanningLayerPublication
    | NamedPlaceLayerPublication
)


@dataclass(frozen=True)
class Simplification:
    tolerance_m: float
    bytes_before: int


@dataclass(frozen=True)
class PublishedFile:
    layer_id: IndexedLayerId
    municipality_code: str
    path: str  # relativo al directorio de salida, p. ej. "camino_actual/28043.geojson"
    size_bytes: int
    simplification: Simplification | None
    over_threshold: bool  # sigue por encima del umbral tras simplificar
    # Superficies (#224): ids de las piezas reparadas tras reproyectar y redondear.
    repaired_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class PublicationFailure:
    layer_id: PublishableLayerId
    municipality_code: str
    reason: str  # "sin capa: …", "no redistribuible: …"


@dataclass(frozen=True)
class PublicationResult:
    published: tuple[PublishedFile, ...]
    empty: tuple[tuple[PublishableLayerId, str], ...]  # (capa, ine) vacías, no publicadas
    failures: tuple[PublicationFailure, ...]  # si hay alguna, `published` es ()
