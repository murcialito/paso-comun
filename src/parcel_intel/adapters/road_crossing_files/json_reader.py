"""Lector estricto del informe INTERNO de cruces con la red asfaltada (historia #850, ADR 0150).

Inverso de `json_writer.py`: valida con pydantic (`extra="forbid"`) y rechaza un método
distinto de `red_ign_trozo@1`. Un fichero ilegible, fuera de forma o de otro método lanza
`RoadCrossingFileUnreadableError` con la ruta y sin valores; sin fichero, `None`.
"""

import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    ValidationError,
)

from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_crossing import (
    ROAD_CROSSING_METHOD,
    ROAD_RADIUS_BUCKETS,
    MunicipalRoadCrossingReport,
    StretchRoadCrossing,
)
from parcel_intel.ports.errors import RoadCrossingFileUnreadableError

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Redistribution


class _LayerModel(_Model):
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    procedencia: _ProvenanceModel | None
    atribucion: str | None


class _SummaryModel(_Model):
    trozos: StrictInt = Field(ge=0)
    con_glorieta: StrictInt = Field(ge=0)
    cruce_corto: StrictInt = Field(ge=0)
    sin_datos: StrictInt = Field(ge=0)
    isletas: StrictInt = Field(ge=0)
    isletas_por_radio_m: dict[str, StrictInt]


class _StretchModel(_Model):
    indicio: str
    trozo: StrictInt = Field(ge=0)
    longitud_m: _Number
    estado: Literal["calculado", "sin_datos"]
    motivo: str | None
    glorieta: list[tuple[_Number, _Number]]
    cruce_corto: StrictBool


class _FileModel(_Model):
    metodo: str
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    criterio_discrepancias: str = Field(min_length=1)
    uso: str
    aviso: str
    capa: _LayerModel
    umbrales: dict[str, _Number | str]
    resumen: _SummaryModel
    trozos: list[_StretchModel]


def _report(model: _FileModel) -> MunicipalRoadCrossingReport:
    if model.metodo != ROAD_CROSSING_METHOD:
        raise ValueError("método distinto")
    labels = [label for label, _, _ in ROAD_RADIUS_BUCKETS]
    if list(model.resumen.isletas_por_radio_m) != labels:
        raise ValueError("reparto por radio fuera de forma")
    layer = model.capa
    provenance: Provenance | None = None
    if layer.procedencia is not None:
        p = layer.procedencia
        provenance = Provenance(p.fuente, p.url, p.fecha_descarga, p.licencia, p.redistribucion)
    return MunicipalRoadCrossingReport(
        method=model.metodo,
        municipality_code=model.municipio,
        discrepancy_criterion_id=model.criterio_discrepancias,
        layer_sha256=layer.sha256,
        layer_provenance=provenance,
        islands_by_radius=tuple(model.resumen.isletas_por_radio_m.items()),
        stretches=tuple(
            StretchRoadCrossing(
                record_id=s.indicio,
                piece_index=s.trozo,
                length_m=float(s.longitud_m),
                status=s.estado,
                reason=s.motivo,
                island=tuple((float(a), float(b)) for a, b in s.glorieta),
                short_crossing=s.cruce_corto,
            )
            for s in model.trozos
        ),
        layer_attribution=layer.atribucion,
    )


def parse_road_crossing_file(text: str, path: str) -> MunicipalRoadCrossingReport:
    try:
        return _report(_FileModel.model_validate(json.loads(text)))
    except (ValueError, ValidationError) as error:
        raise RoadCrossingFileUnreadableError(path) from error


class JsonRoadCrossingReader:
    """Implementa `RoadCrossingSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalRoadCrossingReport | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            text = path.read_text("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise RoadCrossingFileUnreadableError(str(path)) from error
        return parse_road_crossing_file(text, str(path))


__all__ = ["JsonRoadCrossingReader", "parse_road_crossing_file"]
