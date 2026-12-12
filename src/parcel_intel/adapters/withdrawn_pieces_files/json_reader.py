"""Lector del fichero INTERNO de trozos retirados por #416 (historia #772, ADR 0136).

Lee `<directorio>/<ine>.json` que escribe `JsonWithdrawnPiecesSink`, lo valida con pydantic en el
borde (`extra="forbid"`: lista blanca = la del escritor). Un fichero ilegible, de otro formato,
de otro municipio o mal formado lanza `WithdrawnPiecesFileError` con un motivo fijo: nunca la
ruta ni un valor.
"""

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictFloat, StrictInt, StrictStr, ValidationError

from parcel_intel.adapters.withdrawn_pieces_files.json_writer import (
    FINGERPRINT_RE,
    MUNICIPALITY_RE,
    ROUTE_ID_RE,
)
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS
from parcel_intel.domain.withdrawn_pieces import (
    WITHDRAWN_PIECES_FORMAT,
    StoredWithdrawnPieces,
    WithdrawnPieceRecord,
)
from parcel_intel.ports.errors import WithdrawnPiecesFileError

UNREADABLE = "fichero interno de trozos retirados: no se puede leer"
NOT_JSON = "fichero interno de trozos retirados: no es JSON"
OTHER_FORMAT = "fichero interno de trozos retirados: formato distinto"
OTHER_MUNICIPALITY = "fichero interno de trozos retirados: es de otro municipio"
MALFORMED = "fichero interno de trozos retirados: estructura no válida"

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PieceModel(_Model):
    via: StrictStr | None
    motivo: StrictStr
    longitud_m: _Number
    km: list[tuple[_Number, _Number]]
    linea: list[tuple[_Number, _Number]]


class _DocumentModel(_Model):
    formato: StrictStr
    municipio: StrictStr
    metodo: StrictStr
    huella_publicacion: StrictStr
    aviso: StrictStr
    trozos: list[_PieceModel]


class JsonWithdrawnPiecesReader:
    """Implementa `WithdrawnPiecesSource`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> StoredWithdrawnPieces | None:
        path = self._directory / f"{municipality_code}.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError):
            raise WithdrawnPiecesFileError(UNREADABLE) from None
        try:
            raw = json.loads(text)
        except ValueError:
            raise WithdrawnPiecesFileError(NOT_JSON) from None
        if not isinstance(raw, dict) or raw.get("formato") != WITHDRAWN_PIECES_FORMAT:
            raise WithdrawnPiecesFileError(OTHER_FORMAT)
        if raw.get("municipio") != municipality_code:
            raise WithdrawnPiecesFileError(OTHER_MUNICIPALITY)
        try:
            document = _DocumentModel.model_validate(raw)
        except ValidationError:
            raise WithdrawnPiecesFileError(MALFORMED) from None
        return _convert(document, municipality_code)


def _convert(document: _DocumentModel, code: str) -> StoredWithdrawnPieces:
    if (
        MUNICIPALITY_RE.fullmatch(code) is None
        or FINGERPRINT_RE.fullmatch(document.huella_publicacion) is None
        or not document.metodo
    ):
        raise WithdrawnPiecesFileError(MALFORMED)
    records: list[WithdrawnPieceRecord] = []
    for item in document.trozos:
        if item.via is not None and ROUTE_ID_RE.fullmatch(item.via) is None:
            raise WithdrawnPiecesFileError(MALFORMED)
        reason = next((r for r in WITHDRAWAL_REASONS if r == item.motivo), None)
        if reason is None or not item.longitud_m > 0 or len(item.linea) < 2:
            raise WithdrawnPiecesFileError(MALFORMED)
        if any(not 0 <= a < b for a, b in item.km):
            raise WithdrawnPiecesFileError(MALFORMED)
        records.append(
            WithdrawnPieceRecord(
                via=item.via,
                reason=reason,
                length_m=float(item.longitud_m),
                km=tuple((float(a), float(b)) for a, b in item.km),
                line=tuple((float(x), float(y)) for x, y in item.linea),
            )
        )
    return StoredWithdrawnPieces(
        municipality_code=code,
        method=document.metodo,
        publication_fingerprint=document.huella_publicacion,
        pieces=tuple(records),
    )
