"""Lector del fichero de discrepancias de un municipio (historia #94, ADR 0044).

Lee `<directorio>/<ine>.geojson` (el interno o el publicable de #32), lo valida con
pydantic y reconstruye exactamente el `MunicipalDiscrepancyReport` que lo escribió:
escribir, leer y volver a escribir da los mismos bytes. Sin fichero:
`DiscrepancyReportUnavailableError`. Fichero ilegible, con otro formato (también
uno escrito antes de #94 o con un criterio distinto del actual, como los `@1` anteriores
a #542, los `@2` anteriores a #703, los `@3` anteriores a #846 o los `@4` anteriores a
#1033) o incoherente:
`DiscrepancyFileFormatError`.
"""

import json
import re
from pathlib import Path

from pydantic import ValidationError

from parcel_intel.adapters.discrepancy_files.models import (
    AppearedRowModel,
    CoverTrailModel,
    CriterionChangeModel,
    DiscrepancyFileModel,
    FeatureModel,
    GeometryModel,
    LayerModel,
    ProvenanceModel,
    TrailModel,
)
from parcel_intel.adapters.trail_layers.geojson_reader import geometry_to_shape
from parcel_intel.domain.discrepancy import (
    Discrepancy,
    Measurement,
    SourceRef,
    TrailRef,
)
from parcel_intel.domain.discrepancy_criterion import THIRD_PARTY_COVER_PAIRS, CriterionRef
from parcel_intel.domain.discrepancy_detection import criterion_label
from parcel_intel.domain.discrepancy_report import (
    CriterionAppearedRow,
    CriterionChange,
    CriterionChangeRow,
    DiscrepancyRecord,
    LayerStatus,
    LayerSummary,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import Geometry, TrailShape
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.trail import METRIC_SRID
from parcel_intel.ports.errors import DiscrepancyReportUnavailableError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
_REGENERATE = "regenéralo con `discrepancias --municipio <ine>`"


class DiscrepancyFileFormatError(Exception):
    """El fichero de discrepancias existe pero no cumple el formato de ADR 0044."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"Fichero de discrepancias no válido {path}: {detail}")
        self.path = path
        self.detail = detail


def _provenance(model: ProvenanceModel) -> Provenance:
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=Redistribution(model.redistribucion),
    )


def _shape(model: GeometryModel | None) -> TrailShape:
    if model is None:
        return Geometry(rings=(), srid=METRIC_SRID)
    return geometry_to_shape(model)


def _criterion(text: str) -> CriterionRef:
    identifier, version = text.split("@")
    return CriterionRef(identifier=identifier, version=int(version))


def _evidence(trail: TrailModel | CoverTrailModel) -> TrailEvidence:
    geometry: TrailShape | None
    if trail.geometria is None and trail.geometria_omitida == "licencia":
        geometry = None
    else:
        geometry = _shape(trail.geometria)
    return TrailEvidence(
        trail_id=trail.id,
        source=trail.fuente,
        provenance=_provenance(trail.procedencia),
        data_date=trail.fecha_dato,
        geometry=geometry,
    )


def _record(feature: FeatureModel) -> DiscrepancyRecord:
    props = feature.properties
    subject, *others = props.trazados
    if subject.lado != "A" or subject.fuente != props.fuente_a:
        raise ValueError("el primer trazado debe ser el lado A, de la fuente A")
    if any(t.lado != "B" or t.fuente != props.fuente_b for t in others):
        raise ValueError("los trazados tras el primero deben ser del lado B, de la fuente B")
    if props.trazados_cobertura and (props.fuente_a, props.fuente_b) not in THIRD_PARTY_COVER_PAIRS:
        raise ValueError("trazados_cobertura en un par sin cobertura de un tercero (ADR 0151)")
    counterpart_source = SourceRef(
        kind=props.fuente_b,
        provenance=_provenance(props.procedencia_b),
        data_date=props.fecha_dato_b,
    )
    discrepancy = Discrepancy(
        kind=props.tipo,
        zone=_shape(feature.geometry),
        subject=TrailRef(
            trail_id=subject.id,
            source=SourceRef(
                kind=props.fuente_a,
                provenance=_provenance(subject.procedencia),
                data_date=subject.fecha_dato,
            ),
        ),
        counterpart_source=counterpart_source,
        counterpart_trails=tuple(TrailRef(t.id, counterpart_source) for t in others),
        confidence=props.confianza,
        evidence=tuple(Measurement(m.medida, m.valor, m.unidad) for m in props.evidencia),
        criterion=_criterion(props.criterio),
        cover_trails=tuple(
            TrailRef(
                t.id,
                SourceRef(
                    kind=t.fuente, provenance=_provenance(t.procedencia), data_date=t.fecha_dato
                ),
            )
            for t in props.trazados_cobertura
        ),
    )
    return DiscrepancyRecord(
        record_id=feature.id,
        discrepancy=discrepancy,
        trails=tuple(_evidence(trail) for trail in props.trazados),
        zone_redacted=props.zona_omitida_por_licencia,
        predecessor_public_id=props.predecesor,
        earlier_public_ids=tuple(props.predecesores_anteriores),
        cover_trails=tuple(_evidence(trail) for trail in props.trazados_cobertura),
    )


def _appeared(row: AppearedRowModel) -> CriterionAppearedRow:
    return CriterionAppearedRow(row.fuente_a, row.fuente_b, row.tipo, row.indicios, row.metros)


def _criterion_change(model: CriterionChangeModel | None) -> CriterionChange | None:
    if model is None:
        return None
    return CriterionChange(
        previous_criterion=model.criterio_anterior,
        rows=tuple(
            CriterionChangeRow(
                source_a=row.fuente_a,
                source_b=row.fuente_b,
                previous_kind=row.tipo_anterior,
                previous_count=row.anteriores,
                unchanged=row.sin_cambios,
                kind_changed=row.cambian_tipo,
                zone_changed=row.cambian_zona,
                confidence_changed=row.cambian_confianza,
                other_changed=row.cambian_otros,
                disappeared=row.desaparecen,
                disappeared_m=row.metros_desaparecen,
                lost_m=row.metros_perdidos,
            )
            for row in model.filas
        ),
        appeared=tuple(_appeared(row) for row in model.aparecen),
        unpaved_inside=tuple(_appeared(row) for row in model.camino_sin_asfaltar_en_franja),
        road_covered=tuple(_appeared(row) for row in model.cubierto_por_red_ign),
        road_covered_previous_ids=tuple(model.ids_anteriores_cubiertos_por_red_ign),
    )


def _layer(model: LayerModel) -> LayerSummary:
    return LayerSummary(
        source=model.fuente,
        status=LayerStatus(model.estado),
        provenance=_provenance(model.procedencia) if model.procedencia is not None else None,
        trail_count=model.trazados,
        empty_geometry_ids=tuple(model.ids_sin_geometria),
        missing_reason=model.motivo_ausencia,
        sliver_subject_ids=tuple(model.ids_astilla_limite),
        without_source_width=model.sin_anchura_via,
    )


class GeoJsonDiscrepancyReportReader:
    """Implementa `DiscrepancyReportSource` sobre `<directory>/<ine>.geojson`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError(f"código INE de 5 dígitos esperado: {municipality_code!r}")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise DiscrepancyReportUnavailableError(
                municipality_code, f"no existe {path}; {_REGENERATE}"
            )
        return read_report(path)


def read_report(path: Path) -> MunicipalDiscrepancyReport:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise DiscrepancyFileFormatError(path, f"JSON ilegible: {error}") from error
    try:
        model = DiscrepancyFileModel.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise DiscrepancyFileFormatError(
            path,
            f"{location}: {first['msg']}. Si se escribió antes de la historia #94, {_REGENERATE}",
        ) from error
    if not model.crs.properties.name.endswith(("EPSG::25830", "EPSG:25830")):
        raise DiscrepancyFileFormatError(
            path, f"CRS {model.crs.properties.name!r}; solo se admite EPSG:25830"
        )
    expected = criterion_label()
    if model.properties.criterio != expected or any(
        feature.properties.criterio != expected for feature in model.features
    ):
        raise DiscrepancyFileFormatError(
            path,
            f"criterio distinto de {expected} (historias #542, #703, #846 y #1033; ADR 0102, "
            f"0126, 0147 y 0176); "
            f"{_REGENERATE}",
        )
    records: list[DiscrepancyRecord] = []
    for feature in model.features:
        try:
            records.append(_record(feature))
        except ValueError as error:
            raise DiscrepancyFileFormatError(path, f"feature {feature.id!r}: {error}") from error
    props = model.properties
    return MunicipalDiscrepancyReport(
        municipality_code=props.municipio,
        criterion_id=props.criterio,
        layers=tuple(_layer(layer) for layer in props.capas),
        records=tuple(records),
        redacted=props.publicable,
        municipality_name=props.nombre_municipio,
        criterion_change=_criterion_change(props.cambio_criterio),
    )
