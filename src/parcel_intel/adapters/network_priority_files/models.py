"""Modelos pydantic del informe interno de prioridad de red (historia #212, ADR 0064).

Borde de validación del lector: `extra="forbid"` en todos los niveles.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_NetworkSource = Literal["ign_red_transporte", "via_pecuaria_oficial"]
_Method = str


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Literal["publicable", "solo_uso_interno"]


class LayerModel(_Model):
    fuente: _NetworkSource
    trazados: int = Field(ge=0)
    procedencia: ProvenanceModel


class AppliedWeightModel(_Model):
    clave: Literal["une_partes", "fondo_de_saco"]
    peso: int
    veces: int = Field(ge=1)


class TrailRefModel(_Model):
    fuente: _NetworkSource
    id: str = Field(min_length=1)


class IsolatedPartModel(_Model):
    longitud_m: float = Field(ge=0.0)
    tiene_salida: bool
    fondo_de_saco: bool
    tramos: list[TrailRefModel] = Field(min_length=1)
    nodos: list[tuple[float, float]]


class MeasurementModel(_Model):
    medida: str = Field(min_length=1)
    valor: float
    unidad: Literal["m", "fraccion"]


class PriorityModel(_Model):
    candidate_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    estado: Literal["calculada", "sin_datos"]
    resultado: Literal["une_partes", "alternativa", "sin_conexion"] | None
    puntuacion: int | None
    pesos_aplicados: list[AppliedWeightModel]
    parte_principal_m: float | None
    partes_aisladas: list[IsolatedPartModel]
    partes_descartadas: int = Field(ge=0)
    evidencia: list[MeasurementModel]
    motivo: str | None


class NetworkPriorityFileModel(_Model):
    tipo: Literal["prioridad_red_interna"]
    crs: str
    municipio: str = Field(pattern=r"^\d{5}$")
    metodo: _Method = Field(pattern=r"^[a-z_]+/\d+$")
    metodo_candidatos: _Method = Field(pattern=r"^[a-z_]+/\d+$")
    estado: Literal["calculada", "sin_datos"]
    motivo: str | None
    pesos: dict[str, int]
    capas: list[LayerModel]
    procedencia_limite: ProvenanceModel | None
    prioridades: list[PriorityModel]
