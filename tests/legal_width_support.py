"""Ayudas de los tests de la anchura legal de vías pecuarias (historia #283).

`document()` da un `anchuras.json` **sintético** (Villarejo de Salvanés, 28180) con los
cuatro estados; las vías y cifras son las de la orden real, pero el fichero es una copia
de trabajo para mutar en los tests. `idem_trail()` fabrica tramos de la IDEM sintéticos.
`real_layers()` pasa las fixtures reales de IGN e IDEM por el pipeline de #36.
"""

import copy
import json
from datetime import date
from functools import cache
from pathlib import Path

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.legal_width import BOE_ATTRIBUTION, BOE_REUSE_LICENSE
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.provenance import Provenance

REPO = Path(__file__).resolve().parents[1]
CURATED = REPO / "curated" / "vias_pecuarias"
SENTINEL = "valor-secreto-rechazado"
IDEM = Provenance("IDEM (sintético)", "https://example.invalid/idem", date(2026, 11, 27))
_SQUARE = Geometry(rings=(((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 0.0)),), srid=25830)

_DOCUMENT: dict[str, object] = {
    "municipio": "28180",
    "ordenes": [
        {
            "id": "BOE-A-1969-49149",
            "tipo": "clasificacion",
            "fecha_orden": "1969-10-08",
            "url_ficha": "https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149",
            "url_pdf": "https://www.boe.es/boe/dias/1969/10/16/pdfs/A16179-16179.pdf",
            "fecha_descarga": "2026-11-27",
            "licencia": BOE_REUSE_LICENSE,
            "atribucion": BOE_ATTRIBUTION,
            "frase_deslinde": True,
        },
        {
            "id": "BOE-A-1974-44786",
            "tipo": "modificacion",
            "fecha_orden": "1974-05-20",
            "url_ficha": "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44786",
            "url_pdf": "https://www.boe.es/boe/dias/1974/07/25/pdfs/A15415-15415.pdf",
            "fecha_descarga": "2026-11-27",
            "licencia": BOE_REUSE_LICENSE,
            "atribucion": BOE_ATTRIBUTION,
            "frase_deslinde": False,
        },
    ],
    "vias": [
        {
            "nombre": "Vereda del Cañuelo",
            "clase": "vereda",
            "orden": "BOE-A-1969-49149",
            "anchuras": [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": 20.89}],
        },
        {
            "nombre": "Vereda de las Asperillas",
            "clase": "vereda",
            "orden": "BOE-A-1974-44786",
            "anchuras": [
                {"tramo": 1, "estado": "fijada_en_orden", "metros": 33.43},
                {"tramo": 2, "estado": "sin_anchura_en_orden"},
            ],
        },
        {
            "nombre": "Colada Toledana",
            "clase": "colada",
            "orden": "BOE-A-1974-44786",
            "anchuras": [{"tramo": 1, "estado": "variable_con_minimo", "minimo_metros": 6}],
        },
    ],
}


def document() -> dict[str, object]:
    """Copia nueva del documento sintético (los tests la mutan)."""
    return copy.deepcopy(_DOCUMENT)


def orders(doc: dict[str, object]) -> list[dict[str, object]]:
    value = doc["ordenes"]
    assert isinstance(value, list)
    return value


def trails(doc: dict[str, object]) -> list[dict[str, object]]:
    value = doc["vias"]
    assert isinstance(value, list)
    return value


def write_catalog(root: Path, doc: dict[str, object], code: str = "28180") -> Path:
    path = root / code / "anchuras.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def idem_trail(
    code: str,
    name: str,
    trail_type: str = "Vereda",
    municipality_code: str = "28180",
) -> LivestockTrail:
    return LivestockTrail(
        trail_type=trail_type,
        name=name,
        municipality_code=municipality_code,
        municipality_name="Sintético",
        trail_code=code,
        length_m=100.0,
        area_m2=1000.0,
        geometry=_SQUARE,
        provenance=IDEM,
    )


@cache
def _real_layers(cache_dir: str) -> tuple[MunicipalLivestockTrailLayer, ...]:
    from tests.municipal_layer_fixtures import prepare_cache

    return prepare_cache(Path(cache_dir), date(2026, 11, 29))


def real_layers(cache_dir: Path) -> tuple[MunicipalLivestockTrailLayer, ...]:
    """Capas de #36 sobre las fixtures reales; rellena `cache_dir` (caché cruda)."""
    return _real_layers(str(cache_dir))
