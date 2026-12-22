"""Lector del informe INTERNO de tramos de indicio de un municipio (historia #459, ADR 0097).

Lee `<directorio>/<ine>.json`, el fichero que escribe `JsonIndicioStretchWriter` (#458), lo
valida con pydantic en el borde (`extra="forbid"`: lista blanca = la del escritor; motivos y
detalles con los `Literal` del dominio) y construye las entidades de
`domain/indicio_stretches.py` tal cual. `ejes`, `resumen`, `procedencia_vias` y `aviso` solo
se validan; los umbrales se pasan al dominio, que decide si el fichero es de otro método. Sin
red. Un fichero ilegible o fuera de forma lanza `IndicioStretchFileUnreadableError`, sin la
ruta ni ningún valor (lección de #128): nunca `None`.
"""

import json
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

from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    IndicioStretchFile,
    NoAxisReason,
    PieceMapping,
    PieceReason,
)
from parcel_intel.domain.strip_axis import AXIS_METHOD, AxisDetail
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import IndicioStretchFileUnreadableError

_Number = StrictInt | StrictFloat


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ThresholdsModel(_Model):
    paso_densificado_m: _Number
    factor_espolon: _Number
    espolon_minimo_m: _Number
    simplificacion_m: _Number
    hueco_max_partes_m: _Number
    paso_trozo_m: _Number
    factor_distancia_eje: _Number
    distancia_eje_minima_m: _Number
    salto_max_m: _Number
    hueco_fusion_m: _Number
    longitud_minima_m: _Number
    longitud_descarte_m: _Number | None = None  # ausente en @3: lo rechaza el dominio por el método
    nota: str


class _ReportModel(_Model):
    criterio: str = Field(min_length=1)
    indicios_evaluados: StrictInt = Field(ge=0)


class _ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: str
    licencia: str | None


class _AxisModel(_Model):
    via: str = Field(min_length=1)
    eje: Literal["si", "no"]
    longitud_eje_m: _Number | None
    longitud_idem_m: _Number | None
    partes: StrictInt | None
    partes_descartadas: StrictInt | None
    huecos_m: list[_Number]
    detalle: AxisDetail | None


class _SummaryModel(_Model):
    indicios: StrictInt
    con_eje: StrictInt
    sin_eje: dict[NoAxisReason, StrictInt]
    tramos: StrictInt
    muy_cortos: StrictInt
    trozos: StrictInt
    trozos_sin_tramo: dict[PieceReason, StrictInt]
    tramos_descartados: StrictInt | None = None  # ausente en @3: lo rechaza el dominio


class _StretchModel(_Model):
    id: str = Field(min_length=1)
    km_inicio: _Number
    km_fin: _Number
    longitud_m: _Number
    muy_corto: StrictBool
    parte_en_municipio: _Number = 1.0  # ausente en @2: lo rechaza el dominio por el método
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    municipios_via: list[str]
    geometria: list[tuple[_Number, _Number]]


class _PieceModel(_Model):
    trozo: StrictInt = Field(ge=0)
    longitud_m: _Number
    tramo: str | None
    otros_tramos: list[str]
    motivo: PieceReason | None
    intervalos_km: list[tuple[_Number, _Number]] = []  # ausente en @1: lo rechaza el dominio


class _IndicioModel(_Model):
    indicio: str = Field(min_length=1)
    tipo: DiscrepancyKind
    fuente_contraparte: SourceKind
    via: str | None
    motivo: NoAxisReason | None
    detalle: AxisDetail | None
    tramos: list[_StretchModel]
    trozos: list[_PieceModel]
    tramos_descartados_km: list[tuple[_Number, _Number]] = []  # ausente en @3: lo rechaza el método


class _FileModel(_Model):
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    metodo: str
    metodo_eje: str
    uso: str
    aviso: str
    umbrales: _ThresholdsModel
    informe_discrepancias: _ReportModel
    procedencia_vias: list[_ProvenanceModel]
    ejes: list[_AxisModel]
    resumen: _SummaryModel
    indicios: list[_IndicioModel]


def _stretch(model: _StretchModel) -> IndicioStretch:
    return IndicioStretch(
        stretch_id=model.id,
        km_start=float(model.km_inicio),
        km_end=float(model.km_fin),
        length_m=float(model.longitud_m),
        too_short=model.muy_corto,
        municipality_code=model.municipio,
        route_municipalities=tuple(model.municipios_via),
        line=tuple((float(x), float(y)) for x, y in model.geometria),
        share_in_municipality=float(model.parte_en_municipio),
    )


def _indicio(model: _IndicioModel) -> IndicioStretches:
    return IndicioStretches(
        record_id=model.indicio,
        kind=model.tipo,
        counterpart_source=model.fuente_contraparte,
        route_id=model.via,
        no_axis_reason=model.motivo,
        no_axis_detail=model.detalle,
        stretches=tuple(_stretch(s) for s in model.tramos),
        pieces=tuple(
            PieceMapping(
                piece_index=p.trozo,
                length_m=float(p.longitud_m),
                stretch_id=p.tramo,
                other_stretch_ids=tuple(p.otros_tramos),
                reason=p.motivo,
                km_intervals=tuple((float(a), float(b)) for a, b in p.intervalos_km),
            )
            for p in model.trozos
        ),
        discarded_km=tuple((float(a), float(b)) for a, b in model.tramos_descartados_km),
    )


def parse_stretch_file(text: str, municipality_code: str) -> IndicioStretchFile:
    """`IndicioStretchFileUnreadableError` si no es JSON o no cumple el formato."""
    try:
        model = _FileModel.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise IndicioStretchFileUnreadableError(municipality_code) from error
    thresholds = model.umbrales.model_dump(exclude={"nota"}, exclude_none=True)
    return IndicioStretchFile(
        municipality_code=model.municipio,
        discrepancy_criterion_id=model.informe_discrepancias.criterio,
        method=model.metodo,
        axis_method=model.metodo_eje,
        thresholds=tuple(sorted((key, float(value)) for key, value in thresholds.items())),
        indicios=tuple(_indicio(i) for i in model.indicios),
    )


class JsonIndicioStretchReader:
    """Implementa `IndicioStretchSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_stretches(self, municipality_code: str) -> IndicioStretchFile | None:
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            text = path.read_text("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise IndicioStretchFileUnreadableError(municipality_code) from error
        return parse_stretch_file(text, municipality_code)


def parse_axis_lengths(text: str, municipality_code: str) -> dict[str, float | None]:
    """{id de vía: `longitud_eje_m` o `None` si no tiene eje} del bloque `ejes` (historia #865).
    El fichero se valida entero, como en `parse_stretch_file`; el valor se toma tal cual, sin
    recalcular. `IndicioStretchFileUnreadableError` si no es JSON, no cumple el formato, su eje es
    de otro método (`AXIS_METHOD`) o repite una vía con longitudes distintas."""
    try:
        model = _FileModel.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise IndicioStretchFileUnreadableError(municipality_code) from error
    if model.metodo_eje != AXIS_METHOD:
        raise IndicioStretchFileUnreadableError(municipality_code)
    lengths: dict[str, float | None] = {}
    for axis in model.ejes:
        value = (
            None if axis.eje == "no" or axis.longitud_eje_m is None else float(axis.longitud_eje_m)
        )
        if axis.via in lengths and lengths[axis.via] != value:
            raise IndicioStretchFileUnreadableError(municipality_code)
        lengths[axis.via] = value
    return lengths


class JsonRouteAxisLengthReader:
    """Longitudes del eje por vía de los ficheros internos `<directory>/<ine>.json` (#865)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def axis_lengths(self, municipality_code: str) -> dict[str, float | None] | None:
        """`None` si el municipio no tiene fichero (no se ha ejecutado `tramos-indicio`)."""
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            text = path.read_text("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise IndicioStretchFileUnreadableError(municipality_code) from error
        return parse_axis_lengths(text, municipality_code)


__all__ = [
    "JsonIndicioStretchReader",
    "JsonRouteAxisLengthReader",
    "parse_axis_lengths",
    "parse_stretch_file",
]
