"""Capas SINTÉTICAS de CA4 de la historia #542 (ADR 0102): la geometría equivalente a los dos
casos de la issue, en el formato común de las capas derivadas (EPSG:25830), con coordenadas
relativas a un origen dentro de Aranjuez. Nada es real; nada se versiona: el test las escribe en
`tmp_path` con `write_layers`.

- **Tajo** (origen `TAJO_ORIGIN`): vía de 20 m × 1000 m con un ensanche al norte y una carretera
  ASFALTADA (`camino_asfaltado`, solo contraparte, ADR 0050) por `y = 0` de `x = −50` a `1050`.
  El diseño proponía un ensanche de 70 m de alto (`(630,10) (600,70) (400,70) (370,10)`); con él,
  las secciones de las piezas altas de los bordes oblicuos miden más de 150 m (el rayo cruza el
  ensanche en diagonal) y quedan sin sección, así que quedaban 14 m sin cubrir y el `SOLAPE`
  seguía. Como manda el diseño («se corrige la geometría, no el criterio»), el ensanche es de
  50 m: `(630,10) (600,50) (400,50) (370,10)`. Con @1 sale un `SOLAPE` cuya zona es el ensanche;
  con @2 no sale. El de 70 m queda como «SOLAPE que encoge» en CA7.
- **Sur de Aranjuez** (origen `SUR_ORIGIN`): vía de 20 m × 2000 m y un camino de TIERRA
  (`camino_actual`) por `y = 0` y, en `x ∈ [10, 740]`, por `y = 12` (2 m fuera del borde, dentro
  del margen de 5 m; a 12 m del pseudo-eje, fuera de 11,18 m). Por la decisión del fundador
  (2026-12-02, comentario en #542: solo carreteras), un camino sin asfaltar no cubre la franja:
  el `SOLAPE` sigue con @2 y se cuenta aparte en `camino_sin_asfaltar_en_franja`.
"""

import json
from pathlib import Path

INE = "28013"
NAME = "Aranjuez"
TAJO_ORIGIN = (447000.0, 4430000.0)
SUR_ORIGIN = (447000.0, 4435000.0)
TAJO_ID = "VP-542-TAJO"
SUR_ID = "VP-542-SUR"
ROAD_ID = "IGN-542-CARRETERA"
DIRT_ID = "IGN-542-TIERRA"

TAJO_RING = (
    (0.0, -10.0),
    (1000.0, -10.0),
    (1000.0, 10.0),
    (630.0, 10.0),
    (600.0, 50.0),
    (400.0, 50.0),
    (370.0, 10.0),
    (0.0, 10.0),
)
TAJO_RING_DESIGN = (
    (0.0, -10.0),
    (1000.0, -10.0),
    (1000.0, 10.0),
    (630.0, 10.0),
    (600.0, 70.0),
    (400.0, 70.0),
    (370.0, 10.0),
    (0.0, 10.0),
)
"""Ensanche del diseño (70 m): sigue saliendo un `SOLAPE` más corto (CA7, «encoge»)."""
TAJO_ROAD = ((-50.0, 0.0), (1050.0, 0.0))
SUR_RING = ((-500.0, -10.0), (1500.0, -10.0), (1500.0, 10.0), (-500.0, 10.0))
SUR_DIRT = (
    (-550.0, 0.0),
    (-10.0, 0.0),
    (10.0, 12.0),
    (740.0, 12.0),
    (760.0, 0.0),
    (1550.0, 0.0),
)

_PROVENANCE = {
    "fecha_descarga": "2026-12-02",
    "licencia": "licencia sintética",
    "redistribucion": "publicable",
    "url": "https://example.invalid/historia-542",
}


def shift(
    points: tuple[tuple[float, float], ...], origin: tuple[float, float]
) -> list[list[float]]:
    return [[origin[0] + x, origin[1] + y] for x, y in points]


def _collection(
    source: str, features: list[dict[str, object]], **extra: object
) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "properties": {
            "aviso": "Capa SINTÉTICA de la historia #542.",
            "fuente": source,
            "municipio": INE,
            "nombre_municipio": NAME,
            "procedencia": {"fuente": f"{source} (sintético)", **_PROVENANCE},
            **extra,
        },
        "features": features,
    }


def _via(
    identifier: str,
    code: str,
    name: str,
    ring: tuple[tuple[float, float], ...],
    origin: tuple[float, float],
) -> dict[str, object]:
    coordinates = shift(ring, origin)
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": {"type": "Polygon", "coordinates": [[*coordinates, coordinates[0]]]},
        "properties": {
            "codigo_via": code,
            "municipio_tramo": INE,
            "nombre": name,
            "papel": "via",
            "tipo": "Vereda",
        },
    }


def _road(
    identifier: str,
    points: tuple[tuple[float, float], ...],
    origin: tuple[float, float],
    surface: str,
    kind: str,
) -> dict[str, object]:
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": {"type": "LineString", "coordinates": shift(points, origin)},
        "properties": {
            "fecha_dato": "2024-05-01",
            "papel": "via",
            "superficie": surface,
            "tipo": kind,
        },
    }


def layer_documents(
    tajo_ring: tuple[tuple[float, float], ...] = TAJO_RING,
) -> dict[str, dict[str, object]]:
    """Documento de cada capa derivada, por carpeta."""
    return {
        "vias_pecuarias": _collection(
            "via_pecuaria_oficial",
            [
                _via(TAJO_ID, "CD-542-1", "Vereda sintética del Tajo", tajo_ring, TAJO_ORIGIN),
                _via(SUR_ID, "CD-542-2", "Vereda sintética del sur", SUR_RING, SUR_ORIGIN),
            ],
        ),
        "camino_actual": _collection(
            "ign_red_transporte",
            [_road(DIRT_ID, SUR_DIRT, SUR_ORIGIN, "unpaved", "camino")],
            superficie="unpaved",
        ),
        "camino_asfaltado": _collection(
            "ign_red_transporte",
            [_road(ROAD_ID, TAJO_ROAD, TAJO_ORIGIN, "paved", "carretera")],
            superficie="paved",
        ),
    }


def write_layers(directory: Path, tajo_ring: tuple[tuple[float, float], ...] = TAJO_RING) -> Path:
    """Escribe las capas en `<directory>/<capa>/<INE>.geojson` y devuelve `directory`."""
    for folder, document in layer_documents(tajo_ring).items():
        path = directory / folder / f"{INE}.geojson"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    return directory
