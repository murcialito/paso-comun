"""Esquema pydantic del fichero interno de ocupación de la franja (historia #241).

Borde de validación: `extra="forbid"` hace que cualquier propiedad fuera de la lista blanca
(titularidad, identificador de recinto, referencia catastral) invalide el fichero (CA6)."""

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


class SigpacProvenanceModel(ProvenanceModel):
    redistribucion: Literal["solo_uso_interno"]
    version: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class UseModel(_Model):
    codigo: str = Field(min_length=1)
    fraccion: float = Field(ge=0, le=1)


class PiecePropertiesModel(_Model):
    senal: Literal["ocupacion_franja_sigpac"]
    codigo_via: str
    nombre: str
    fraccion_agricola: float = Field(ge=0, le=1)
    usos: list[UseModel]
    fraccion_no_agricola: float = Field(ge=0, le=1)
    fraccion_sin_clasificar: float = Field(ge=0, le=1)
    fraccion_sin_recinto: float = Field(ge=0, le=1)
    confianza: Literal["alta", "media", "baja"]
    texto: str


class PieceModel(_Model):
    type: Literal["Feature"]
    id: str
    geometry: dict[str, object]
    properties: PiecePropertiesModel


class ThresholdsModel(_Model):
    indicio: float
    confianza_alta: float
    confianza_media: float
    area_minima_m2: float


class SummaryModel(_Model):
    piezas: int = Field(ge=0)
    indicio: int = Field(ge=0)
    sin_indicio: int = Field(ge=0)
    no_evaluable: int = Field(ge=0)
    alta: int = Field(ge=0)
    media: int = Field(ge=0)
    baja: int = Field(ge=0)
    histograma: list[int] = Field(min_length=10, max_length=10)


class CollectionPropertiesModel(_Model):
    municipio: str = Field(pattern=r"^\d{5}$")
    metodo: str
    umbrales: ThresholdsModel
    procedencia_vias: list[ProvenanceModel]
    procedencia_sigpac: SigpacProvenanceModel
    resumen: SummaryModel
    redistribucion: Literal["solo_uso_interno"]
    aviso: str


class OccupationFileModel(_Model):
    type: Literal["FeatureCollection"]
    crs: dict[str, object]
    properties: CollectionPropertiesModel
    features: list[PieceModel]


def parse_occupation_file(text: str) -> OccupationFileModel:
    """Valida el texto del fichero; `pydantic.ValidationError` si no cumple el esquema."""
    return OccupationFileModel.model_validate(json.loads(text))
