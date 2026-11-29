"""Genera las fixtures de la historia #292 (conexiones de la ficha de inventario).

- `sintetico/<capa>/28999.geojson`: capas SINTÉTICAS (inventadas, no vienen de ninguna
  fuente) en EPSG:4326, dibujadas en EPSG:25830 cerca de (460000, 4435000) y pasadas a
  grados con `to_lonlat` (seis decimales, como lo publicado). Municipio ficticio 28999.
- `extracto_real/<capa>/28043.geojson`: EXTRACTO REAL de lo ya publicado en
  `site/datos/{vias_pecuarias,camino_actual}/28043.geojson` (CC BY 4.0; sin titularidad ni
  referencias catastrales): la Cañada de la Alameda (`2804307`) y las líneas del IGN que
  tocan su rectángulo envolvente ampliado 0,002°. Las features se copian tal cual y el
  `.procedencia.json` también.

Se ejecuta a mano desde la raíz del repo (`uv run python -m
tests.fixtures.inventario_conexiones.generar`); los ficheros generados se versionan.
"""

import json
from pathlib import Path

from shapely.geometry import box, shape

from parcel_intel.adapters.published_layers.projection import to_lonlat

HERE = Path(__file__).parent
SITE = Path("site/datos")
SYNTHETIC_CODE = "28999"
REAL_CODE = "28043"
REAL_LIVESTOCK_ID = "2804307"

X0, Y0 = 460_000.0, 4_435_000.0

# Franja sintética de 20 m de ancho y 400 m de largo, y multipolígono de dos partes.
SYNTHETIC_RECTANGLE = (
    (X0, Y0),
    (X0 + 400.0, Y0),
    (X0 + 400.0, Y0 + 20.0),
    (X0, Y0 + 20.0),
    (X0, Y0),
)
SYNTHETIC_MULTI = (
    ((X0, Y0 + 500.0), (X0 + 100.0, Y0 + 500.0), (X0 + 100.0, Y0 + 520.0), (X0, Y0 + 520.0)),
    (
        (X0 + 300.0, Y0 + 500.0),
        (X0 + 600.0, Y0 + 500.0),
        (X0 + 600.0, Y0 + 520.0),
        (X0 + 300.0, Y0 + 520.0),
    ),
)
SYNTHETIC_LINE = ((X0, Y0 + 1000.0), (X0 + 250.0, Y0 + 1000.0), (X0 + 500.0, Y0 + 1000.0))
SYNTHETIC_MULTILINE = (
    ((X0, Y0 + 1500.0), (X0 + 200.0, Y0 + 1500.0)),
    ((X0 + 300.0, Y0 + 1500.0), (X0 + 500.0, Y0 + 1500.0)),
)


def _closed(ring: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    return ring if ring[0] == ring[-1] else (*ring, ring[0])


def _sidecar(layer: str, code: str, source: str, licence: str, notice: str) -> dict[str, object]:
    return {
        "atribucion": licence,
        "aviso": notice,
        "capa": layer,
        "fecha_descarga": "2026-11-26",
        "fuente": source,
        "licencia": licence,
        "municipio": code,
        "redistribucion": "publicable",
        "transformacion": {
            "crs_destino": "EPSG:4326",
            "crs_origen": "EPSG:25830",
            "decimales": 6,
            "simplificacion": None,
        },
        "url": "https://example.invalid/sintetico",
    }


def _write(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _synthetic() -> None:
    procedencia = {"fuente": "sintetico", "licencia": "sintético", "redistribucion": "publicable"}
    livestock = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "28999-01",
                "geometry": {"type": "Polygon", "coordinates": [to_lonlat(SYNTHETIC_RECTANGLE)]},
                "properties": {
                    "nombre": "Cañada sintética del Norte",
                    "tipo": "Cañada",
                    "fecha_dato": "2020-01-01",
                    "procedencia": procedencia,
                    "extra": "propiedad sintética a descartar",
                },
            },
            {
                "type": "Feature",
                "id": "28999-02",
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[to_lonlat(_closed(part))] for part in SYNTHETIC_MULTI],
                },
                "properties": {
                    "nombre": "Vereda sintética de dos partes",
                    "tipo": "Vereda",
                    "fecha_dato": "2020-01-01",
                    "procedencia": procedencia,
                },
            },
        ],
    }
    network = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "28999-L1",
                "geometry": {"type": "LineString", "coordinates": to_lonlat(SYNTHETIC_LINE)},
                "properties": {
                    "nombre": "Camino sintético con nombre",
                    "tipo": None,
                    "fecha_dato": "2020-01-01",
                    "procedencia": procedencia,
                },
            },
            {
                "type": "Feature",
                "id": "28999-L2",
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [to_lonlat(part) for part in SYNTHETIC_MULTILINE],
                },
                "properties": {
                    "nombre": None,
                    "tipo": None,
                    "fecha_dato": "2020-01-01",
                    "procedencia": procedencia,
                },
            },
        ],
    }
    base = HERE / "sintetico"
    for layer, document in (("vias_pecuarias", livestock), ("camino_actual", network)):
        path = base / layer / f"{SYNTHETIC_CODE}.geojson"
        _write(path, document)
        _write(
            path.with_name(path.name + ".procedencia.json"),
            _sidecar(layer, SYNTHETIC_CODE, "sintetico", "sintético", "fixture sintética"),
        )


def _real() -> None:
    livestock = json.loads((SITE / "vias_pecuarias" / f"{REAL_CODE}.geojson").read_text("utf-8"))
    network = json.loads((SITE / "camino_actual" / f"{REAL_CODE}.geojson").read_text("utf-8"))
    trail = next(f for f in livestock["features"] if f["id"] == REAL_LIVESTOCK_ID)
    area = box(*shape(trail["geometry"]).bounds).buffer(0.002)
    lines = [f for f in network["features"] if shape(f["geometry"]).intersects(area)]
    base = HERE / "extracto_real"
    for layer, document, features in (
        ("vias_pecuarias", livestock, [trail]),
        ("camino_actual", network, lines),
    ):
        source = SITE / layer / f"{REAL_CODE}.geojson"
        path = base / layer / f"{REAL_CODE}.geojson"
        _write(path, {**document, "features": features})
        sidecar = json.loads(source.with_name(source.name + ".procedencia.json").read_text("utf-8"))
        _write(path.with_name(path.name + ".procedencia.json"), sidecar)


def main() -> None:
    _synthetic()
    _real()


if __name__ == "__main__":
    main()
