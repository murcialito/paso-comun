"""Lector de las piezas de la capa derivada de vías pecuarias (historia #399, ADR 0086).

Lee `<directorio>/<ine>.geojson` (la capa de #36/#83, la misma que leyó `discrepancias`) y
devuelve, por feature, su `id` y su tramo de la IDEM: `codigo_via`, `nombre`, `tipo` y
`municipio_tramo`. Ignora la geometría y el resto de propiedades. Sin fichero:
`TrailLayerUnavailableError`. Alguna pieza sin `codigo_via` o sin `municipio_tramo` (capa
anterior a #399): `LivestockTrailLayerOutdatedError`. Cualquier otra desviación:
`TrailLayerFormatError`. Sin red.
"""

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from parcel_intel.adapters.trail_layers.geojson_reader import TrailLayerFormatError
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.ports.errors import LivestockTrailLayerOutdatedError, TrailLayerUnavailableError

SOURCE_KIND = "via_pecuaria_oficial"
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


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

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_pieces(self, municipality_code: str) -> tuple[LivestockTrailPiece, ...]:
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise TrailLayerUnavailableError(SOURCE_KIND, municipality_code, f"sin fichero {path}")
        try:
            collection = _Collection.model_validate(json.loads(path.read_text(encoding="utf-8")))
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
