"""Escritor del fichero INTERNO de trozos retirados por #416 (historia #772, ADR 0136).

`<directorio>/<ine>.json` (`trozos_retirados@1`): UTF-8, claves ordenadas, `indent=1`, sin fecha
de generación y con `\\n` final (escribir dos veces da los mismos bytes). Un elemento por trozo
con la vía, el motivo, los metros, los km sobre el eje y la línea en EPSG:25830 (2 decimales).
Ningún `record_id`, id `ti-…`, cruce de infraestructura ni referencia catastral: la lista de
claves es cerrada. Todo o nada: se serializan y validan todos los municipios en memoria, se
escriben todos a ficheros temporales y solo entonces se renombran. Se niega a escribir bajo
`site/`.
"""

import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.evidence_packages.json_sink import is_under_site
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS
from parcel_intel.domain.withdrawn_pieces import (
    WITHDRAWN_PIECES_FORMAT,
    MunicipalWithdrawnPieces,
    WithdrawnPieceRecord,
)
from parcel_intel.ports.errors import WithdrawnPiecesWriteError

WARNING = "Fichero interno de trozos retirados por #416: no se publica."
ROUTE_ID_RE = re.compile(r"^vp-[A-Za-z0-9_.-]+(?:~[1-9][0-9]*)?$")
"""Clave de eje (`axis_key`, ADR 0160 §4): la vía o, en un eje secundario, `<vía>~<n>`."""
MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")

INVALID = "fichero interno de trozos retirados: datos no válidos; no se ha escrito nada"
UNDER_SITE = "fichero interno de trozos retirados: no se escribe bajo site/; no se ha escrito nada"
DISK = "fichero interno de trozos retirados: no se ha podido escribir"


def _invalid() -> WithdrawnPiecesWriteError:
    return WithdrawnPiecesWriteError(INVALID)


def _number(value: float) -> float:
    if not math.isfinite(value):
        raise _invalid()
    return round(value, 2) + 0.0


def _piece(record: WithdrawnPieceRecord) -> dict[str, object]:
    if record.via is not None and ROUTE_ID_RE.fullmatch(record.via) is None:
        raise _invalid()
    if record.reason not in WITHDRAWAL_REASONS or not record.length_m > 0:
        raise _invalid()
    km = [[_number(a), _number(b)] for a, b in record.km]
    if any(not 0 <= a < b for a, b in km):
        raise _invalid()
    line = [[_number(x), _number(y)] for x, y in record.line]
    if len(line) < 2:
        raise _invalid()
    return {
        "via": record.via,
        "motivo": record.reason,
        "longitud_m": _number(record.length_m),
        "km": km,
        "linea": line,
    }


def withdrawn_pieces_to_json_text(pieces: MunicipalWithdrawnPieces) -> str:
    if (
        MUNICIPALITY_RE.fullmatch(pieces.municipality_code) is None
        or FINGERPRINT_RE.fullmatch(pieces.publication_fingerprint) is None
        or not pieces.method
    ):
        raise _invalid()
    document = {
        "formato": WITHDRAWN_PIECES_FORMAT,
        "municipio": pieces.municipality_code,
        "metodo": pieces.method,
        "huella_publicacion": pieces.publication_fingerprint,
        "aviso": WARNING,
        "trozos": [_piece(record) for record in pieces.pieces],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonWithdrawnPiecesSink:
    """Implementa `WithdrawnPiecesSink`: `<directory>/<ine>.json`, todo o nada."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, pieces: Sequence[MunicipalWithdrawnPieces]) -> int:
        if is_under_site(self._directory):
            raise WithdrawnPiecesWriteError(UNDER_SITE)
        rendered = [
            (item.municipality_code, withdrawn_pieces_to_json_text(item).encode("utf-8"))
            for item in pieces
        ]
        if len({code for code, _ in rendered}) != len(rendered):
            raise _invalid()
        if not rendered:
            return 0
        staged: list[tuple[str, Path]] = []
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            for code, data in rendered:
                fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
                staged.append((tmp_name, self._directory / f"{code}.json"))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(data)
            for tmp_name, path in staged:
                os.replace(tmp_name, path)
        except OSError:
            raise WithdrawnPiecesWriteError(DISK) from None
        finally:
            for tmp_name, _ in staged:
                Path(tmp_name).unlink(missing_ok=True)
        return len(rendered)
