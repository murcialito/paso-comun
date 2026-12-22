"""Modelos pydantic del fichero de discrepancias de un municipio (historias #32 y #94,
ADR 0030 y ADR 0044).

Borde de validación del lector: lo que no cumple el formato no llega al dominio.
Las claves que añadió #94 (`nombre_municipio`, `procedencia_b`, `fecha_dato_b`,
`redistribucion`) son **obligatorias**, para que un fichero escrito antes se
rechace y se regenere con `discrepancias` en vez de leerse a medias. Igual las de
#542 (ADR 0102): `predecesor` por feature y `cambio_criterio` en la colección. Y la de
#703 (ADR 0126): `predecesores_anteriores` por feature. Las de #845 (ADR 0151),
`trazados_cobertura` por feature y `cubierto_por_red_ign` e
`ids_anteriores_cubiertos_por_red_ign` en `cambio_criterio`, son opcionales: solo se escriben
si no están vacías.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from parcel_intel.adapters.trail_layers.models import (
    LineStringModel,
    MultiLineStringModel,
    MultiPolygonModel,
    PolygonModel,
)

SourceKindModel = Literal[
    "via_pecuaria_oficial",
    "catastro_vt",
    "ign_red_transporte",
    "planimetria_historica",
    "mtn50_historico",
    "minuta_mtn50_historica",
    "plano_real_sitio_historico",  # ADR 0110
    "topografia_grabada_historica",  # ADR 0110
]
KindModel = Literal["AUSENTE_EN_FUENTE", "DESPLAZAMIENTO", "SOLAPE"]

GeometryModel = Annotated[
    PolygonModel | MultiPolygonModel | LineStringModel | MultiLineStringModel,
    Field(discriminator="type"),
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Literal["publicable", "solo_uso_interno"]


class EvidenceModel(_Model):
    medida: str = Field(min_length=1)
    unidad: Literal["m", "fraccion"]
    valor: float


class TrailModel(_Model):
    id: str = Field(min_length=1)
    lado: Literal["A", "B"]
    fuente: SourceKindModel
    procedencia: ProvenanceModel
    fecha_dato: date | None
    geometria: GeometryModel | None
    geometria_omitida: Literal["licencia"] | None = None


class CoverTrailModel(_Model):
    """Tramo de la red asfaltada del IGN que cubre parte del sujeto como tercero (#845)."""

    id: str = Field(min_length=1)
    fuente: Literal["ign_red_transporte"]
    procedencia: ProvenanceModel
    fecha_dato: date | None
    geometria: GeometryModel | None
    geometria_omitida: Literal["licencia"] | None = None


class FeaturePropertiesModel(_Model):
    tipo: KindModel
    fuente_a: SourceKindModel
    fuente_b: SourceKindModel
    procedencia_b: ProvenanceModel
    fecha_dato_b: date | None
    medidas: dict[str, float]
    confianza: float = Field(ge=0.0, le=1.0)
    evidencia: list[EvidenceModel]
    criterio: str = Field(pattern=r"^[a-z_]+@\d+$")
    zona_omitida_por_licencia: bool
    trazados: list[TrailModel] = Field(min_length=1)
    predecesor: str | None = Field(pattern=r"^[0-9a-f]{16}$")
    predecesores_anteriores: list[Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]]
    trazados_cobertura: list[CoverTrailModel] = []

    @model_validator(mode="after")
    def _earlier_ids_distinct(self) -> "FeaturePropertiesModel":
        earlier = self.predecesores_anteriores
        if len(set(earlier)) != len(earlier):
            raise ValueError("predecesores_anteriores con ids repetidos")
        if self.predecesor is not None and self.predecesor in earlier:
            raise ValueError("predecesores_anteriores contiene el predecesor")
        return self


class FeatureModel(_Model):
    type: Literal["Feature"]
    id: str = Field(min_length=1)
    geometry: GeometryModel | None
    properties: FeaturePropertiesModel


class LayerModel(_Model):
    fuente: SourceKindModel
    estado: Literal["disponible", "ausente"]
    procedencia: ProvenanceModel | None
    trazados: int = Field(ge=0)
    ids_sin_geometria: list[str]
    motivo_ausencia: str | None
    ids_astilla_limite: list[str] = []  # #792; informes anteriores no lo traen
    sin_anchura_via: int = Field(default=0, ge=0)


class ChangeRowModel(_Model):
    fuente_a: SourceKindModel
    fuente_b: SourceKindModel
    tipo_anterior: KindModel
    anteriores: int = Field(ge=0)
    sin_cambios: int = Field(ge=0)
    cambian_tipo: int = Field(ge=0)
    cambian_zona: int = Field(ge=0)
    cambian_confianza: int = Field(ge=0)
    cambian_otros: int = Field(ge=0)
    desaparecen: int = Field(ge=0)
    metros_desaparecen: float = Field(ge=0.0)
    metros_perdidos: float = Field(ge=0.0)


class AppearedRowModel(_Model):
    fuente_a: SourceKindModel
    fuente_b: SourceKindModel
    tipo: KindModel
    indicios: int = Field(ge=0)
    metros: float = Field(ge=0.0)


class CriterionChangeModel(_Model):
    criterio_anterior: str = Field(pattern=r"^[a-z_]+@\d+$")
    filas: list[ChangeRowModel]
    aparecen: list[AppearedRowModel]
    camino_sin_asfaltar_en_franja: list[AppearedRowModel]
    cubierto_por_red_ign: list[AppearedRowModel] = []
    ids_anteriores_cubiertos_por_red_ign: list[
        Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
    ] = []


class CollectionPropertiesModel(_Model):
    municipio: str = Field(pattern=r"^\d{5}$")
    nombre_municipio: str | None
    criterio: str = Field(pattern=r"^[a-z_]+@\d+$")
    publicable: bool
    aviso: str
    capas: list[LayerModel]
    cambio_criterio: CriterionChangeModel | None


class CrsPropertiesModel(_Model):
    name: str


class CrsModel(_Model):
    type: Literal["name"]
    properties: CrsPropertiesModel


class DiscrepancyFileModel(_Model):
    type: Literal["FeatureCollection"]
    crs: CrsModel
    properties: CollectionPropertiesModel
    features: list[FeatureModel]
