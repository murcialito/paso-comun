"""Ayudas de los tests del estado jurídico de las vías pecuarias (historia #390).

`document()` da un `estado_juridico.json` **sintético** de Villarejo de Salvanés (28180)
con la forma real: las disposiciones y fechas son las del diseño de #390, pero el alcance
`[2]` de la Vereda de las Asperillas es **ilustrativo** (qué tramo de la IDEM es el
deslindado lo decide quien transcribe con el PDF y su plano). `colmenar_document()` da el
antecedente de 1913 de la Vereda de la Mesa (28043), también sintético. Las clasificaciones
citan las órdenes del `anchuras.json` sintético de `tests.legal_width_support`.
"""

import copy
import json
from pathlib import Path

from parcel_intel.domain.legal_status import BOCM_LICENSE, BOPM_LICENSE
from tests.legal_width_support import document as widths_document
from tests.legal_width_support import write_catalog as write_widths

__all__ = [
    "BOPM_URL",
    "acts",
    "colmenar_document",
    "document",
    "trails",
    "write_both",
    "write_statuses",
    "widths_document",
    "write_widths",
]

BOPM_URL = (
    "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/"
    "catalogo_imagenes/grupo.do?path=sintetico"
)


def _bocm(identifier: str) -> dict[str, object]:
    stamp = identifier.split("-")[1]
    return {
        "id": identifier,
        "boletin": "BOCM",
        "url": (
            f"https://www.bocm.es/boletin/CM_Orden_BOCM/{stamp[:4]}/{stamp[4:6]}/{stamp[6:]}/"
            f"{identifier}.PDF"
        ),
        "fecha_descarga": "2026-11-29",
        "licencia": BOCM_LICENSE,
    }


def _survey(classification: str) -> list[dict[str, object]]:
    return [
        {"tipo": "clasificacion", "disposicion": classification, "alcance": "via_completa"},
        {
            "tipo": "deslinde_inicio",
            "disposicion": "BOCM-20100826-21",
            "fecha": "2010-07-05",
            "alcance": "via_completa",
        },
        {
            "tipo": "deslinde_informacion_publica",
            "disposicion": "BOCM-20120726-25",
            "fecha": "2012-06-25",
            "alcance": "via_completa",
        },
        {
            "tipo": "deslinde_aprobado",
            "disposicion": "BOCM-20130417-22",
            "fecha": "2013-03-08",
            "alcance": "via_completa",
        },
    ]


_DOCUMENT: dict[str, object] = {
    "municipio": "28180",
    "disposiciones": [
        _bocm("BOCM-20100826-21"),
        _bocm("BOCM-20120726-25"),
        _bocm("BOCM-20130417-22"),
        _bocm("BOCM-20100420-5"),
        _bocm("BOCM-20110114-14"),
    ],
    "vias": [
        {"nombre": "Vereda del Cañuelo", "numero_tramos": 1, "actos": _survey("BOE-A-1969-49149")},
        {"nombre": "Vereda de San José", "numero_tramos": 1, "actos": _survey("BOE-A-1969-49149")},
        {
            "nombre": "Vereda de las Asperillas",
            "numero_tramos": 2,
            "actos": [
                {
                    "tipo": "clasificacion",
                    "disposicion": "BOE-A-1974-44786",
                    "alcance": "via_completa",
                },
                {
                    "tipo": "deslinde_informacion_publica",
                    "disposicion": "BOCM-20100420-5",
                    "fecha": "2010-02-08",
                    "alcance": [2],
                },
                {
                    "tipo": "deslinde_aprobado",
                    "disposicion": "BOCM-20110114-14",
                    "fecha": "2010-12-03",
                    "alcance": [2],
                    "tramo_descrito": (
                        "desde la raya jurisdiccional de Fuentidueña de Tajo hasta la zona "
                        "concentrada de Villamanrique de Tajo"
                    ),
                },
            ],
        },
    ],
}

_COLMENAR: dict[str, object] = {
    "municipio": "28043",
    "disposiciones": [
        {
            "id": "BOPM-19130531-p3",
            "boletin": "BOPM",
            "url": BOPM_URL,
            "fecha_descarga": "2026-11-29",
            "licencia": BOPM_LICENSE,
        }
    ],
    "vias": [
        {
            "nombre": "Vereda de la Mesa",
            "numero_tramos": 1,
            "actos": [
                {
                    "tipo": "antecedente_acuerdo_municipal",
                    "disposicion": "BOPM-19130531-p3",
                    "fecha": "1913-02",
                    "alcance": "via_completa",
                }
            ],
        }
    ],
}


def document() -> dict[str, object]:
    """Copia nueva del documento sintético de Villarejo (los tests la mutan)."""
    return copy.deepcopy(_DOCUMENT)


def colmenar_document() -> dict[str, object]:
    """Copia nueva del documento sintético de Colmenar de Oreja."""
    return copy.deepcopy(_COLMENAR)


def trails(doc: dict[str, object]) -> list[dict[str, object]]:
    value = doc["vias"]
    assert isinstance(value, list)
    return value


def acts(doc: dict[str, object], trail: int) -> list[dict[str, object]]:
    value = trails(doc)[trail]["actos"]
    assert isinstance(value, list)
    return value


def write_statuses(root: Path, doc: dict[str, object], code: str = "28180") -> Path:
    path = root / code / "estado_juridico.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def write_both(root: Path, doc: dict[str, object] | None = None) -> Path:
    """Escribe en `root` el estado jurídico (por defecto el sintético) y el `anchuras.json`
    sintético de Villarejo; devuelve la ruta del estado jurídico."""
    write_widths(root, widths_document())
    return write_statuses(root, document() if doc is None else doc)
