"""Lee de `site/datos/` lo que necesita «Las vías» (historia #1132, ADR 0182).

Solo los campos que usa la página: de `vias.json`, id, nombre, tipo, municipios, longitud de la
IDEM y trozos; de `indice.json`, ine y nombre de cada municipio; de `relatos.json`, las claves de
`vias`. Valida tipos en el borde; cualquier fallo es `TrailListingFileError(ruta, motivo)`, sin
repetir valores.
"""

import json
from pathlib import Path
from typing import Any

from parcel_intel.domain.trail_listing import (
    PublishedTrailPiece,
    PublishedTrailSummary,
    TrailListingInput,
)
from parcel_intel.ports.trail_listing import TrailListingFileError

VIAS_METHOD = "via_por_cd_vp@1"
RELATOS_FORMAT = "relatos@1"


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise TrailListingFileError(str(path), "no se puede leer como JSON en UTF-8") from None


def _str(value: object, where: str, field: str) -> str:
    if not isinstance(value, str):
        raise TrailListingFileError(where, f"campo {field}: no es una cadena")
    return value


def _number(value: object, where: str, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TrailListingFileError(where, f"campo {field}: no es un número")
    return float(value)


def _list(value: object, where: str, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise TrailListingFileError(where, f"campo {field}: no es una lista")
    return value


def _dict(value: object, where: str, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TrailListingFileError(where, f"campo {field}: no es un objeto")
    return value


def _piece(raw: object, where: str) -> PublishedTrailPiece:
    item = _dict(raw, where, "trozos[]")
    astilla = item.get("astilla")
    if not isinstance(astilla, bool):
        raise TrailListingFileError(where, "campo trozos[].astilla: no es un booleano")
    return PublishedTrailPiece(
        piece_id=_str(item.get("id"), where, "trozos[].id"),
        municipality=_str(item.get("municipio"), where, "trozos[].municipio"),
        splinter=astilla,
        share=_number(item.get("parte_del_tramo"), where, "trozos[].parte_del_tramo"),
    )


def _trail(raw: object, path: Path, position: int) -> PublishedTrailSummary:
    where = f"{path}: vía en la posición {position}"
    item = _dict(raw, where, "vias[]")
    return PublishedTrailSummary(
        trail_id=_str(item.get("id"), where, "id"),
        name=_str(item.get("nombre"), where, "nombre"),
        kind=_str(item.get("tipo"), where, "tipo"),
        municipalities=tuple(
            _str(m, where, "municipios[]")
            for m in _list(item.get("municipios"), where, "municipios")
        ),
        idem_length_m=_number(item.get("longitud_idem_m"), where, "longitud_idem_m"),
        pieces=tuple(_piece(p, where) for p in _list(item.get("trozos"), where, "trozos")),
    )


class PublishedTrailListingFiles:
    """Implementa `TrailListingSource` sobre un directorio como `site/datos/`."""

    def __init__(self, datos: Path) -> None:
        self._datos = datos

    def load(self) -> TrailListingInput:
        vias_path = self._datos / "vias.json"
        vias = _dict(_read(vias_path), str(vias_path), "raíz")
        if vias.get("metodo") != VIAS_METHOD:
            raise TrailListingFileError(str(vias_path), f"campo metodo: no es {VIAS_METHOD}")
        trails = tuple(
            _trail(raw, vias_path, i)
            for i, raw in enumerate(_list(vias.get("vias"), str(vias_path), "vias"))
        )

        index_path = self._datos / "indice.json"
        index = _dict(_read(index_path), str(index_path), "raíz")
        names: dict[str, str] = {}
        for i, raw in enumerate(_list(index.get("municipios"), str(index_path), "municipios")):
            where = f"{index_path}: municipio en la posición {i}"
            item = _dict(raw, where, "municipios[]")
            ine = _str(item.get("ine"), where, "ine")
            if ine in names:
                raise TrailListingFileError(where, "campo ine: repetido")
            names[ine] = _str(item.get("nombre"), where, "nombre")

        relatos_path = self._datos / "relatos.json"
        relatos = _dict(_read(relatos_path), str(relatos_path), "raíz")
        if relatos.get("formato") != RELATOS_FORMAT:
            raise TrailListingFileError(str(relatos_path), f"campo formato: no es {RELATOS_FORMAT}")
        relato_ids = frozenset(_dict(relatos.get("vias"), str(relatos_path), "vias"))

        return TrailListingInput(
            trails=trails, municipality_names=names, relato_trail_ids=relato_ids
        )
