"""Entradas coherentes de la ficha de inventario del dossier (historia #381).

Una sola fuente de verdad para los tests de #192, #193, #381 y #419: dado el candidato
«aprobado» de `tests/fixtures/candidatos_revision/` (una línea de 200 m en EPSG:25830 desde
(460000, 4436000)), escribe bajo `base`:

- `publicado/vias_pecuarias/28043.geojson` y `publicado/camino_actual/28043.geojson` (con su
  `.procedencia.json`): una franja de «Cañada» de 20 m que cubre todo el tramo y una línea del
  IGN que lo cruza en su extremo final. Sintéticas, dibujadas en EPSG:25830 y pasadas a
  grados con `to_lonlat`, como lo publicado.
- `anchuras/` vacío: sin orden curada, la anchura oficial sale por el tope de la ley (art. 4)
  del catálogo normativo REAL de `curated/normativa`.
- `curated/28043/inventario.json` con `COL-001` para el candidato «aprobado» (de
  `tests/fixtures/candidatos_inventario/`).
"""

import json
import shutil
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.published_layers.projection import to_lonlat
from tests.fixtures.candidatos_inventario import generar as inventario
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
X0, Y0 = generar.X0, generar.Y0
REPO = Path(__file__).resolve().parents[3]
NORMATIVE_DIR = REPO / "curated" / "normativa"
LAYERS = ("vias_pecuarias", "camino_actual")
CODE = "COL-001"
TRAIL_NAME = "Cañada sintética del dossier"

_PROVENANCE = {"fuente": "sintetico", "licencia": "sintético", "redistribucion": "publicable"}
_STRIP = (
    (X0 - 10, Y0 - 10),
    (X0 + 210, Y0 - 10),
    (X0 + 210, Y0 + 10),
    (X0 - 10, Y0 + 10),
    (X0 - 10, Y0 - 10),
)
_CROSSING = ((X0 + 200, Y0 - 150), (X0 + 200, Y0 + 150))


def _feature(layer: str, trail_name: str) -> dict[str, object]:
    if layer == "vias_pecuarias":
        return {
            "type": "Feature",
            "id": f"{INE}-01",
            "geometry": {"type": "Polygon", "coordinates": [to_lonlat(_STRIP)]},
            "properties": {
                "nombre": trail_name,
                "tipo": "Cañada",
                "fecha_dato": "2020-01-01",
                "procedencia": _PROVENANCE,
            },
        }
    return {
        "type": "Feature",
        "id": f"{INE}-L1",
        "geometry": {"type": "LineString", "coordinates": to_lonlat(_CROSSING)},
        "properties": {
            "nombre": None,
            "tipo": None,
            "fecha_dato": "2020-01-01",
            "procedencia": _PROVENANCE,
        },
    }


def _sidecar(layer: str) -> dict[str, object]:
    return {
        "atribucion": "sintético",
        "aviso": "fixture sintética",
        "capa": layer,
        "fecha_descarga": "2026-11-26",
        "fuente": "sintetico",
        "licencia": "sintético",
        "municipio": INE,
        "redistribucion": "publicable",
        "transformacion": {
            "crs_destino": "EPSG:4326",
            "crs_origen": "EPSG:25830",
            "decimales": 6,
            "simplificacion": None,
        },
        "url": "https://example.invalid/sintetico",
    }


def write_ficha_inputs(
    base: Path,
    *,
    layers: Sequence[str] = LAYERS,
    with_code: bool = True,
    trail_name: str = TRAIL_NAME,
) -> None:
    """Escribe las capas publicadas (`layers`), el directorio de anchuras y, si `with_code`,
    el `inventario.json` de `base/curated/28043/` (que ya debe existir su carpeta o se crea)."""
    for layer in layers:
        path = base / "publicado" / layer / f"{INE}.geojson"
        path.parent.mkdir(parents=True, exist_ok=True)
        document = {"type": "FeatureCollection", "features": [_feature(layer, trail_name)]}
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        path.with_name(path.name + ".procedencia.json").write_text(
            json.dumps(_sidecar(layer), ensure_ascii=False), encoding="utf-8"
        )
    (base / "anchuras").mkdir(parents=True, exist_ok=True)
    if with_code:
        target = base / "curated" / INE
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            inventario.DIRECTORY / "curated" / INE / "inventario.json", target / "inventario.json"
        )


def ficha_args(base: Path) -> list[str]:
    """Opciones de `dossier` que apuntan a lo que escribe `write_ficha_inputs`."""
    return [
        "--publicado",
        str(base / "publicado"),
        "--curated-anchuras",
        str(base / "anchuras"),
        "--curated-normativa",
        str(NORMATIVE_DIR),
    ]
