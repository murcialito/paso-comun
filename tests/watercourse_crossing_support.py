"""Capa publicada sintética de servidumbre de cauces y ayudas para los tests de #1009.

Todo es inventado: ningún id, coordenada ni nombre de cauce reales. Las cajas están en el
entorno de las líneas de `tests/fixtures/backoffice_indicios/generar.py` (lon -3.38, lat 40.10).
"""

import json
from collections.abc import Mapping
from pathlib import Path

from tests.fixtures.backoffice_indicios.generar import INE

FICHA = "Zona de servidumbre aproximada de la margen de un cauce; es una aproximación."


def rect(lon0: float, lat0: float, lon1: float, lat1: float) -> list[list[float]]:
    return [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]


def layer_feature(
    position: int,
    ring: list[list[float]] | None,
    name: str | None,
    ine: str = INE,
    geometry: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "type": "Feature",
        "id": f"{ine}-{position}",
        "geometry": geometry
        if geometry is not None
        else {"type": "Polygon", "coordinates": [ring]},
        "properties": {
            "nombre": name,
            "anchura_usada": "ancho_max",
            "ancho_m": 20.0,
            "ficha": FICHA,
        },
    }


def layer_document(
    features: list[dict[str, object]],
    ine: str = INE,
    redistribucion: str = "publicable",
) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "properties": {
            "atribucion": "Obra derivada de datos sintéticos",
            "aviso": "zona de servidumbre aproximada; no es deslinde",
            "capa": "servidumbre_cauces",
            "metodo": "aproximación eje + semianchura + 5 m, no es deslinde",
            "municipio": ine,
            "nombre_municipio": "Municipio de ejemplo",
            "procedencia": {
                "fecha_descarga": "2026-11-29",
                "fuente": "idee-watercourse",
                "licencia": "CC BY 4.0",
                "redistribucion": redistribucion,
                "url": "https://example.invalid/watercourse",
            },
        },
        "features": features,
    }


def write_layer(root: Path, document: dict[str, object], ine: str = INE) -> Path:
    directory = root / "servidumbre_cauces"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{ine}.geojson"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# Tramo A del fixture: de (-3.3800, 40.1000) a (-3.3780, 40.1010), unos 200 m.
FULL_A = rect(-3.3810, 40.0995, -3.3770, 40.1015)
"""Cubre entero el eje de A (fracción 1)."""
FIRST_HALF_A = rect(-3.3810, 40.0995, -3.3790, 40.1015)
"""Cubre la primera mitad de A (y nada de B, C ni D)."""


def standard_layer() -> dict[str, object]:
    """Tramo A entero en «Río Ejemplo»; el resto de los tramos queda fuera."""
    return layer_document([layer_feature(1, FULL_A, "Río Ejemplo")])
