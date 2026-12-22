"""Lector del fichero INTERNO de cruces con infraestructura (historia #745, ADR 0131).

Lee `<directorio>/<ine>.json` que escribe `JsonInfrastructureCrossingSink`, lo valida con
pydantic en el borde (`extra="forbid"`: lista blanca = la del escritor) y devuelve el punto de
cada cruce en EPSG:4326 (lon, lat; 6 decimales) con `published_layers.projection.to_lonlat`, el
único sitio que conoce ese CRS. Un fichero ilegible, de otro formato, de otro municipio o mal
formado lanza `InfrastructureCrossingFileError` con un motivo fijo: nunca la ruta ni un valor.
"""

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictFloat, StrictInt, StrictStr, ValidationError

from parcel_intel.adapters.infrastructure_crossing_files.json_writer import (
    CROSSING_ORIGINS,
    FINGERPRINT_RE,
    MUNICIPALITY_RE,
    PUBLIC_ID_RE,
    ROUTE_ID_RE,
)
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.domain.infrastructure_crossing import (
    CROSSINGS_OTHER_FORMAT,
    INFRASTRUCTURE_CROSSINGS_FORMAT,
    StoredInfrastructureCrossing,
    StoredInfrastructureCrossings,
)
from parcel_intel.ports.errors import InfrastructureCrossingFileError

UNREADABLE = "fichero interno de cruces: no se puede leer"
NOT_JSON = "fichero interno de cruces: no es JSON"
OTHER_FORMAT = CROSSINGS_OTHER_FORMAT
OTHER_MUNICIPALITY = "fichero interno de cruces: es de otro municipio"
MALFORMED = "fichero interno de cruces: estructura no válida"

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _CrossingModel(_Model):
    indicio: StrictStr
    origen: StrictStr
    ids_anteriores: list[StrictStr]
    via: StrictStr | None
    km: list[tuple[_Number, _Number]]
    metros: _Number
    punto: tuple[_Number, _Number]


class _DocumentModel(_Model):
    formato: StrictStr
    municipio: StrictStr
    metodo_retirada: StrictStr
    huella_publicacion: StrictStr
    sin_proyeccion: StrictInt
    red_ign_parciales: StrictInt
    aviso: StrictStr
    cruces: list[_CrossingModel]


class JsonInfrastructureCrossingReader:
    """Implementa `InfrastructureCrossingSource`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> StoredInfrastructureCrossings | None:
        path = self._directory / f"{municipality_code}.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError):
            raise InfrastructureCrossingFileError(UNREADABLE) from None
        try:
            raw = json.loads(text)
        except ValueError:
            raise InfrastructureCrossingFileError(NOT_JSON) from None
        if not isinstance(raw, dict) or raw.get("formato") != INFRASTRUCTURE_CROSSINGS_FORMAT:
            raise InfrastructureCrossingFileError(OTHER_FORMAT)
        if raw.get("municipio") != municipality_code:
            raise InfrastructureCrossingFileError(OTHER_MUNICIPALITY)
        try:
            document = _DocumentModel.model_validate(raw)
        except ValidationError:
            raise InfrastructureCrossingFileError(MALFORMED) from None
        return _convert(document, municipality_code)


def _convert(document: _DocumentModel, code: str) -> StoredInfrastructureCrossings:
    if (
        MUNICIPALITY_RE.fullmatch(code) is None
        or FINGERPRINT_RE.fullmatch(document.huella_publicacion) is None
        or document.sin_proyeccion < 0
        or document.red_ign_parciales < 0
    ):
        raise InfrastructureCrossingFileError(MALFORMED)
    for item in document.cruces:
        if PUBLIC_ID_RE.fullmatch(item.indicio) is None:
            raise InfrastructureCrossingFileError(MALFORMED)
        if item.origen not in CROSSING_ORIGINS or any(
            PUBLIC_ID_RE.fullmatch(value) is None for value in item.ids_anteriores
        ):
            raise InfrastructureCrossingFileError(MALFORMED)
        if item.via is not None and ROUTE_ID_RE.fullmatch(item.via) is None:
            raise InfrastructureCrossingFileError(MALFORMED)
        if any(not 0 <= a < b for a, b in item.km) or not item.metros > 0:
            raise InfrastructureCrossingFileError(MALFORMED)
    points = to_lonlat(tuple((float(i.punto[0]), float(i.punto[1])) for i in document.cruces))
    return StoredInfrastructureCrossings(
        municipality_code=code,
        withdrawal_method=document.metodo_retirada,
        publication_fingerprint=document.huella_publicacion,
        unmapped=document.sin_proyeccion,
        road_partial=document.red_ign_parciales,
        crossings=tuple(
            StoredInfrastructureCrossing(
                indicio_id=item.indicio,
                route_id=item.via,
                km=tuple((float(a), float(b)) for a, b in item.km),
                length_m=float(item.metros),
                lonlat=(point[0], point[1]),
                origin="red_ign" if item.origen == "red_ign" else "planeamiento",
                previous_ids=tuple(item.ids_anteriores),
            )
            for item, point in zip(document.cruces, points, strict=True)
        ),
    )
