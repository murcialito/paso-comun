"""Esquema pydantic del fichero interno «parcela en la franja» (historia #443, ADR 0087).

Borde de validación: `extra="forbid"` hace que cualquier propiedad fuera de la lista blanca
(titularidad, referencia o número de parcela, geometría de parcela o de núcleo) invalide el
fichero (CA6)."""

import json
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Literal["publicable", "solo_uso_interno"]


class CadastralProvenanceModel(ProvenanceModel):
    redistribucion: Literal["solo_uso_interno"]


class PiecePropertiesModel(_Model):
    senal: Literal["parcela_en_franja"]
    codigo_via: str
    nombre: str
    resultado: Literal["indicio", "sin_indicio", "no_evaluable", "sin_datos"]
    area_m2: float | None = Field(ge=0)
    fraccion_camino: float | None = Field(ge=0, le=1)
    fraccion_no_camino: float | None = Field(ge=0, le=1)
    fraccion_parcela_otra: float | None = Field(ge=0, le=1)
    fraccion_sin_parcela: float | None = Field(ge=0, le=1)
    fraccion_nucleo_no_camino: float | None = Field(ge=0, le=1)
    mayor_mancha_nucleo_m2: float | None = Field(ge=0)
    parcelas_no_camino: int | None = Field(ge=0)
    confianza: Literal["alta", "media", "baja"] | None
    motivo: str | None
    texto: str | None


class PieceModel(_Model):
    type: Literal["Feature"]
    id: str
    geometry: dict[str, object]
    properties: PiecePropertiesModel


class ThresholdsModel(_Model):
    indicio: float
    confianza_media: float
    confianza_alta: float
    tolerancia_m: float
    area_minima_m2: float


class SummaryModel(_Model):
    piezas: int = Field(ge=0)
    indicio: int = Field(ge=0)
    sin_indicio: int = Field(ge=0)
    no_evaluable: int = Field(ge=0)
    sin_datos: int = Field(ge=0)
    alta: int = Field(ge=0)
    media: int = Field(ge=0)
    baja: int = Field(ge=0)
    histograma_nucleo: list[int] = Field(min_length=10, max_length=10)
    histograma_no_camino: list[int] = Field(min_length=10, max_length=10)


class CollectionPropertiesModel(_Model):
    municipio: str = Field(pattern=r"^\d{5}$")
    metodo: Literal["parcela_en_franja@1"]
    franja: str = Field(min_length=1)
    umbrales: ThresholdsModel
    procedencia_vias: list[ProvenanceModel]
    procedencia_catastro: list[CadastralProvenanceModel]
    resumen: SummaryModel
    redistribucion: Literal["solo_uso_interno"]
    aviso: str


class ParcelStripFileModel(_Model):
    type: Literal["FeatureCollection"]
    crs: dict[str, object]
    properties: CollectionPropertiesModel
    features: list[PieceModel]


def parse_parcel_strip_file(text: str) -> ParcelStripFileModel:
    """Valida el texto del fichero; `pydantic.ValidationError` si no cumple el esquema."""
    return ParcelStripFileModel.model_validate(json.loads(text))
