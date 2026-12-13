"""Lector de las piezas de la capa derivada de vías pecuarias (historia #399, ADR 0088).

Lee `<directorio>/<ine>.geojson` (la capa de #36/#83, la misma que leyó `discrepancias`) y
devuelve, por feature, su `id` y su tramo de la IDEM: `codigo_via`, `nombre`, `tipo` y
`municipio_tramo`. Ignora la geometría y el resto de propiedades. Sin fichero:
`TrailLayerUnavailableError`. Alguna pieza sin `codigo_via` o sin `municipio_tramo` (capa
anterior a #399): `LivestockTrailLayerOutdatedError`. Cualquier otra desviación:
`TrailLayerFormatError`. Sin red.

Modo estricto (historia #538, `strict=True`, el de `publicar-franja`): cada feature solo puede
traer las propiedades que escribe #36/#83 (`LAYER_PROPERTY_KEYS`) y el texto entero no puede
tener nada con forma de referencia catastral o de localizador; si no, `TrailLayerFormatError`
con un motivo fijo que no repite el valor.
"""

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.trail_layers.geojson_reader import TrailLayerFormatError
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.ports.errors import LivestockTrailLayerOutdatedError, TrailLayerUnavailableError

SOURCE_KIND = "via_pecuaria_oficial"
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
LAYER_PROPERTY_KEYS = frozenset(
    {
        "codigo_via",
        "nombre",
        "tipo",
        "papel",
        "municipio_tramo",
        "area_m2",
        "parte_del_tramo",
        "anchura_media_via_m",
        "fecha_dato",
        "procedencia",
    }
)
"""Propiedades de una pieza de la capa derivada (#36/#83, #399, #792); `papel` lo admite
el lector."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _PieceProperties(_Model):
    codigo_via: str | None = None
    nombre: str = Field(min_length=1)
    tipo: str = Field(min_length=1)
    municipio_tramo: str | None = None


class _PieceFeature(_Model):
    type: str
    id: str = Field(min_length=1)
    properties: _PieceProperties


class _Collection(_Model):
    type: str
    features: list[_PieceFeature]


class GeoJsonLivestockTrailPiecesReader:
    """Implementa `LivestockTrailPiecesPort` sobre `directory` (normalmente
    `data/derived/vias_pecuarias`)."""

    def __init__(self, directory: Path, strict: bool = False) -> None:
        self._directory = directory
        self._strict = strict

    def _check_strict(self, path: Path, text: str) -> None:
        if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
            raise TrailLayerFormatError(
                SOURCE_KIND, path, "texto con forma de referencia o localizador de parcela"
            )
        data = json.loads(text)
        features = data.get("features") if isinstance(data, dict) else None
        for feature in features if isinstance(features, list) else ():
            properties = feature.get("properties") if isinstance(feature, dict) else None
            if not isinstance(properties, dict) or not set(properties) <= LAYER_PROPERTY_KEYS:
                raise TrailLayerFormatError(
                    SOURCE_KIND, path, "clave de una pieza fuera de la lista blanca"
                )

    def get_pieces(self, municipality_code: str) -> tuple[LivestockTrailPiece, ...]:
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise TrailLayerUnavailableError(SOURCE_KIND, municipality_code, f"sin fichero {path}")
        try:
            text = path.read_text(encoding="utf-8")
            if self._strict:
                self._check_strict(path, text)
            collection = _Collection.model_validate(json.loads(text))
        except TrailLayerFormatError:
            raise
        except (OSError, ValueError, ValidationError) as error:
            raise TrailLayerFormatError(SOURCE_KIND, path, str(error)) from error
        if collection.type != "FeatureCollection":
            raise TrailLayerFormatError(SOURCE_KIND, path, "no es una FeatureCollection")
        pieces: list[LivestockTrailPiece] = []
        seen: set[str] = set()
        for feature in collection.features:
            properties = feature.properties
            if not properties.codigo_via or properties.municipio_tramo is None:
                raise LivestockTrailLayerOutdatedError(municipality_code)
            if not _MUNICIPALITY_RE.fullmatch(properties.municipio_tramo):
                raise TrailLayerFormatError(
                    SOURCE_KIND, path, "municipio_tramo no es un código de 5 dígitos"
                )
            if feature.id in seen:
                raise TrailLayerFormatError(SOURCE_KIND, path, "id de pieza repetido")
            seen.add(feature.id)
            pieces.append(
                LivestockTrailPiece(
                    piece_id=feature.id,
                    trail_code=properties.codigo_via,
                    name=properties.nombre,
                    trail_type=properties.tipo,
                    trail_municipality_code=properties.municipio_tramo,
                )
            )
        return tuple(pieces)
