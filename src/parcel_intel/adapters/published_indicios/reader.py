"""Lector de `site/datos/discrepancias/<ine>.geojson` (historia #563, ADR de #513 §1 y §10).

Solo stdlib (`json`): sin pydantic, para que ningún error repita el valor leído. Devuelve la
colección tal como está publicada (con su `formato`, `nombre_municipio`, `aviso`, `atribucion` y
`procedencia`) y sus features sin tocar: la comprobación del formato y el parseo de cada
elemento los hace el caso de uso y el dominio. Los motivos de fallo son fijos."""

import json
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.indicio_package import PublishedIndicioFeature, PublishedIndicioFile
from parcel_intel.ports.errors import PublishedIndicioFileError

LAYER_DIRECTORY = "discrepancias"


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _object(value: object, reason: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise PublishedIndicioFileError(reason)
    return value


class PublishedIndicioFileReader:
    """Lee `<raíz>/discrepancias/<ine>.geojson`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        path = self._root / LAYER_DIRECTORY / f"{municipality_code}.geojson"
        if not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PublishedIndicioFileError("el fichero publicado no es un JSON legible") from error
        return parse_published_indicio_document(document, municipality_code)


def parse_published_indicio_document(
    document: object, municipality_code: str
) -> PublishedIndicioFile:
    """Parsea un documento `indicios_por_tramo@1` ya cargado (lo comparten el lector de
    `site/datos/` y `render` del sink de #735). Mismos motivos fijos que `read`."""
    root = _object(document, "el fichero publicado no es un objeto JSON")
    raw_features = root.get("features")
    if root.get("type") != "FeatureCollection" or not isinstance(raw_features, list):
        raise PublishedIndicioFileError("el fichero publicado no es una FeatureCollection")
    collection = _object(root.get("properties"), "la colección publicada no tiene propiedades")
    if collection.get("municipio") != municipality_code:
        raise PublishedIndicioFileError("el fichero publicado es de otro municipio")
    attribution = collection.get("atribucion")
    provenance = collection.get("procedencia")
    features: list[PublishedIndicioFeature] = []
    for raw in raw_features:
        feature = _object(raw, "un elemento publicado no es un objeto")
        geometry = feature.get("geometry")
        identifier = feature.get("id")
        features.append(
            PublishedIndicioFeature(
                identifier=identifier if isinstance(identifier, str) else None,
                geometry=geometry if isinstance(geometry, dict) else None,
                properties=_object(
                    feature.get("properties"), "un elemento publicado no tiene propiedades"
                ),
            )
        )
    formato = collection.get("formato")
    return PublishedIndicioFile(
        municipality_code=municipality_code,
        municipality_name=_text(collection.get("nombre_municipio")),
        format=formato if isinstance(formato, str) else None,
        notice=_text(collection.get("aviso")),
        attribution=(
            tuple(a for a in attribution if isinstance(a, str))
            if isinstance(attribution, list)
            else ()
        ),
        provenance=provenance if isinstance(provenance, dict) else {},
        features=tuple(features),
    )
