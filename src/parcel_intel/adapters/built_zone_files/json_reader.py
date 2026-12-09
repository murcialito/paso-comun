"""Lector del informe INTERNO de zona edificada de un municipio (historia #416, ADR 0128).

Lee `<directorio>/<ine>.json`, el fichero que escribe `JsonBuiltZoneWriter` (#414, ADR 0084
§7), lo valida con pydantic en el borde (`extra="forbid"`: lista blanca = la del escritor) y
construye las entidades de `domain/built_zone.py`. `umbrales`, `resumen`, `teselas`, `uso` y
`aviso` solo se validan; el método lo compara el dominio. Sin red. Un fichero ilegible o fuera
de forma lanza `BuiltZoneFileUnreadableError` con la ruta y sin ningún valor: nunca `None`.
"""

import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, ValidationError

from parcel_intel.domain.built_zone import (
    BuiltZoneAssessment,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import BuiltZoneFileUnreadableError

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ThresholdsModel(_Model):
    distancia_m: _Number
    longitud_minima_m: _Number
    paso_m: _Number
    nota: str


class _ReportModel(_Model):
    criterio: str = Field(min_length=1)
    indicios: StrictInt = Field(ge=0)


class _ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Redistribution
    completitud: str


class _TilesModel(_Model):
    pedidas: StrictInt = Field(ge=0)
    sin_datos: StrictInt = Field(ge=0)


class _SummaryModel(_Model):
    si: StrictInt
    no: StrictInt
    sin_datos: StrictInt


class _StretchModel(_Model):
    indicio: str
    trozo: StrictInt = Field(ge=0)
    longitud_m: _Number
    zona_edificada: Literal["si", "no", "sin_datos"]
    metros_continuos_max_m: _Number | None
    distancia_m: _Number
    longitud_minima_m: _Number
    motivo: str | None


class _FileModel(_Model):
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    metodo: str
    uso: str
    aviso: str
    umbrales: _ThresholdsModel
    informe_discrepancias: _ReportModel
    procedencia_construcciones: list[_ProvenanceModel]
    teselas: _TilesModel
    resumen: _SummaryModel
    trozos: list[_StretchModel]


def _report(model: _FileModel) -> MunicipalBuiltZoneReport:
    return MunicipalBuiltZoneReport(
        municipality_code=model.municipio,
        method=model.metodo,
        discrepancy_criterion_id=model.informe_discrepancias.criterio,
        indicio_count=model.informe_discrepancias.indicios,
        construction_provenance=tuple(
            Provenance(
                source=p.fuente,
                url=p.url,
                retrieved_at=p.fecha_descarga,
                license=p.licencia,
                redistribution=p.redistribucion,
            )
            for p in model.procedencia_construcciones
        ),
        tiles_requested=model.teselas.pedidas,
        tiles_failed=model.teselas.sin_datos,
        stretches=tuple(
            StretchBuiltZone(
                record_id=s.indicio,
                piece_index=s.trozo,
                assessment=BuiltZoneAssessment(
                    mark=s.zona_edificada,
                    length_m=float(s.longitud_m),
                    longest_run_m=(
                        float(s.metros_continuos_max_m)
                        if s.metros_continuos_max_m is not None
                        else None
                    ),
                    reason=s.motivo,
                ),
            )
            for s in model.trozos
        ),
    )


def parse_built_zone_file(text: str, path: str) -> MunicipalBuiltZoneReport:
    """`BuiltZoneFileUnreadableError` si no es JSON, no cumple el formato o las entidades lo
    rechazan."""
    try:
        return _report(_FileModel.model_validate(json.loads(text)))
    except (ValueError, ValidationError) as error:
        raise BuiltZoneFileUnreadableError(path) from error


class JsonBuiltZoneReader:
    """Implementa `BuiltZoneSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalBuiltZoneReport | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            text = path.read_text("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise BuiltZoneFileUnreadableError(str(path)) from error
        return parse_built_zone_file(text, str(path))


__all__ = ["JsonBuiltZoneReader", "parse_built_zone_file"]
