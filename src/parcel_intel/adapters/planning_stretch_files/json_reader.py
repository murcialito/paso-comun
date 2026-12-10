"""Lector del informe INTERNO de planeamiento por trozo de un municipio (historia #416,
ADR 0128).

Lee `<directorio>/<ine>.json`, el fichero que escribe `JsonPlanningStretchWriter` (#415, ADR
0096), lo valida con pydantic en el borde (`extra="forbid"`: lista blanca = la del escritor)
y construye las entidades de `domain/planning_stretch.py`. Los campos de #706 (`@2`) tienen
valor por defecto: un fichero `@1` se lee y lo rechaza el dominio por su método (CA9 de #706,
lección de #729), no como ilegible; uno `@2` sin la señal de infraestructura (reglas o
intervalos de un trozo calculado) es ilegible (CA9 de #706). `categorias`, `reglas`, `resumen`,
`indicios`, `uso` y `aviso` solo se validan; el método lo compara el dominio. Sin red. Un
fichero ilegible o fuera de forma lanza `PlanningStretchFileUnreadableError` con la ruta y sin
ningún valor: nunca `None`.
"""

import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, ValidationError

from parcel_intel.domain.planning_stretch import (
    CATEGORY_ORDER,
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    StretchPlanning,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import PlanningStretchFileUnreadableError

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _InfrastructureRulesModel(_Model):
    clases: list[str]
    comparacion: str
    categoria: str
    nota: str


class _RulesModel(_Model):
    solape: str
    fundamento_categorias: str
    fundamento_url: str
    tolerancia_suma_m: _Number
    infraestructura: _InfrastructureRulesModel | None = None


class _ReportModel(_Model):
    criterio: str = Field(min_length=1)
    indicios: StrictInt = Field(ge=0)


class _ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Redistribution


class _LayerModel(_Model):
    estado: Literal["disponible", "sin_datos"]
    motivo: str | None
    poligonos: StrictInt = Field(ge=0)
    poligonos_infraestructura: StrictInt = Field(default=0, ge=0)
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    procedencia: _ProvenanceModel | None


class _SummaryModel(_Model):
    trozos: StrictInt
    sin_datos: StrictInt
    predominante: dict[str, StrictInt]
    trozos_con_infraestructura: StrictInt = 0
    metros_infraestructura: _Number = 0


class _IndicioModel(_Model):
    indicio: str
    trozos: StrictInt
    longitud_m: _Number
    metros: dict[str, _Number] | None
    metros_infraestructura: _Number | None = None


class _StretchModel(_Model):
    indicio: str
    trozo: StrictInt = Field(ge=0)
    longitud_m: _Number
    planeamiento: Literal["calculado", "sin_datos"]
    metros: dict[str, _Number] | None
    predominante: str | None
    motivo: str | None
    infraestructura: list[tuple[_Number, _Number]] | None = None


class _FileModel(_Model):
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    metodo: str
    uso: str
    aviso: str
    categorias: list[str]
    reglas: _RulesModel
    informe_discrepancias: _ReportModel
    capa_planeamiento: _LayerModel
    resumen: _SummaryModel
    indicios: list[_IndicioModel]
    trozos: list[_StretchModel]


def _metres(
    values: dict[str, int | float] | None,
) -> tuple[tuple[PlanningContextCategory, float], ...] | None:
    if values is None:
        return None
    if set(values) != {category.value for category in CATEGORY_ORDER}:
        raise ValueError("metros sin las 7 categorías")
    return tuple((category, float(values[category.value])) for category in CATEGORY_ORDER)


def _provenance(model: _ProvenanceModel | None) -> Provenance | None:
    if model is None:
        return None
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=model.redistribucion,
    )


def _report(model: _FileModel) -> MunicipalPlanningStretchReport:
    layer = model.capa_planeamiento
    if model.metodo == PLANNING_STRETCH_METHOD and (
        model.reglas.infraestructura is None
        or any(s.planeamiento == "calculado" and s.infraestructura is None for s in model.trozos)
    ):
        raise ValueError("fichero @2 sin la señal de infraestructura")
    return MunicipalPlanningStretchReport(
        municipality_code=model.municipio,
        method=model.metodo,
        discrepancy_criterion_id=model.informe_discrepancias.criterio,
        indicio_count=model.informe_discrepancias.indicios,
        layer_status=layer.estado,
        layer_reason=layer.motivo,
        layer_polygon_count=layer.poligonos,
        layer_sha256=layer.sha256,
        layer_provenance=_provenance(layer.procedencia),
        stretches=tuple(
            StretchPlanning(
                record_id=s.indicio,
                piece_index=s.trozo,
                length_m=float(s.longitud_m),
                status=s.planeamiento,
                metres=_metres(s.metros),
                predominant=(
                    PlanningContextCategory(s.predominante) if s.predominante is not None else None
                ),
                reason=s.motivo,
                infrastructure=tuple((float(a), float(b)) for a, b in (s.infraestructura or ())),
            )
            for s in model.trozos
        ),
        layer_infrastructure_polygon_count=layer.poligonos_infraestructura,
    )


def parse_planning_stretch_file(text: str, path: str) -> MunicipalPlanningStretchReport:
    """`PlanningStretchFileUnreadableError` si no es JSON, no cumple el formato o las entidades
    lo rechazan."""
    try:
        return _report(_FileModel.model_validate(json.loads(text)))
    except (ValueError, ValidationError) as error:
        raise PlanningStretchFileUnreadableError(path) from error


class JsonPlanningStretchReader:
    """Implementa `PlanningStretchSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalPlanningStretchReport | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            text = path.read_text("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise PlanningStretchFileUnreadableError(str(path)) from error
        return parse_planning_stretch_file(text, str(path))


__all__ = ["JsonPlanningStretchReader", "parse_planning_stretch_file"]
