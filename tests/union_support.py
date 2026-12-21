"""Apoyo SINTÉTICO de la unión por fuente de contraste (historia #759, ADR 0133).

Construye publicaciones de indicios con pares que solo difieren en la contraparte (Catastro e
IGN), sin eje o con un tramo sobre el eje, y la marca de los textos de la unión para los tests.
Coordenadas e ids inventados."""

import dataclasses
import hashlib
from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.domain import indicio_union_texts
from parcel_intel.domain.discrepancy import (
    Discrepancy,
    DiscrepancyKind,
    Measurement,
    SourceRef,
    TrailRef,
)
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
    build_discrepancy_layer,
    stretch_key,
    stretch_notes,
)
from parcel_intel.domain.published_stretches import (
    STRETCH_KM_WARNING,
    PublishedStretch,
    public_stretch_id,
    stretch_label,
)
from parcel_intel.domain.trail import SourceKind
from tests.convergence_support import indicio_images, indicio_tables, no_axis_stretches
from tests.fixtures.backoffice_indicios.generar import ID_D, INDICIO_D, discrepancias_document

INE = "28170"
NAME = "Municipio sintético"
ROUTE = "vp-2817001"
LINE = MultiLineGeometry(lines=(((465000.0, 4440000.0), (465200.0, 4440000.0)),), srid=25830)
OTHER_LINE = MultiLineGeometry(lines=(((465000.0, 4441000.0), (465300.0, 4441000.0)),), srid=25830)
YEARS: dict[SourceKind, date] = {
    "via_pecuaria_oficial": date(2014, 1, 1),
    "catastro_vt": date(2025, 1, 1),
    "ign_red_transporte": date(2026, 1, 1),
}


def source(kind: SourceKind) -> SourceRef:
    return SourceRef(
        kind=kind,
        provenance=Provenance(
            source=f"SINTÉTICO {kind}",
            url=f"https://example.invalid/{kind}",
            retrieved_at=date(2026, 11, 20),
            license="SINTÉTICA",
            redistribution=Redistribution.PUBLIC,
        ),
        data_date=YEARS[kind],
    )


def record(
    counterpart: SourceKind,
    *,
    trail_id: str = "VP-1",
    zone: MultiLineGeometry = LINE,
    kind: DiscrepancyKind = "AUSENTE_EN_FUENTE",
    confidence: float = 0.6,
) -> DiscrepancyRecord:
    discrepancy = Discrepancy(
        kind=kind,
        zone=zone,
        subject=TrailRef(trail_id, source("via_pecuaria_oficial")),
        counterpart_source=source(counterpart),
        counterpart_trails=(),
        confidence=confidence,
        evidence=(Measurement("desplazamiento_mediano_m", 20.0, "m"),),
        criterion=CRITERION,
    )
    key = f"{trail_id}|{counterpart}|{kind}|{zone.lines}"
    record_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return DiscrepancyRecord(record_id, discrepancy, (), False)


def report(*records: DiscrepancyRecord) -> MunicipalDiscrepancyReport:
    return MunicipalDiscrepancyReport(
        municipality_code=INE,
        criterion_id="discrepancia_trazados@4",
        layers=(),
        records=records,
        redacted=True,
        municipality_name=NAME,
    )


def publication(*records: DiscrepancyRecord) -> DiscrepancyLayerPublication:
    """Publicación sin eje (cada indicio, una feature) con su tabla y sus imágenes."""
    built = report(*records)
    images, notes = indicio_images(built)
    result = build_discrepancy_layer(
        built,
        indicio_tables(built),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(built),
    )
    assert result.publication is not None
    return result.publication


def on_axis(
    pub: DiscrepancyLayerPublication,
    km: dict[str, tuple[int, int]] | None = None,
) -> DiscrepancyLayerPublication:
    """La misma publicación con cada feature como un tramo sobre el eje de `ROUTE` (km 100–300
    salvo que `km` diga otra cosa por `indicio_id`), con su id público de tramo (ADR 0097)."""
    items: list[PublishedDiscrepancy] = []
    for item in pub.content.items:
        start, end = (km or {}).get(item.indicio_id, (100, 300))
        placement = PublishedStretch(
            route_id=ROUTE,
            km_start_m=start,
            km_end_m=end,
            length_m=end - start,
            too_short=False,
            label=stretch_label(start, end, item.card.kind, NAME),
            warning=STRETCH_KM_WARNING,
        )
        items.append(
            dataclasses.replace(
                item,
                public_id=public_stretch_id(item.indicio_id, ROUTE, start, end),
                previous_ids=(item.indicio_id, *item.previous_ids),
                placement=placement,
            )
        )
    items.sort(key=stretch_key)
    return dataclasses.replace(
        pub,
        content=PublishableLayer[PublishedDiscrepancy](name=pub.content.name, items=tuple(items)),
        stretch_notes=stretch_notes(items),
    )


def fingerprints(pub: DiscrepancyLayerPublication) -> dict[str, str]:
    """Huellas inventadas por `tramo_id` (64 hex)."""
    return {
        item.public_id: hashlib.sha256(item.public_id.encode("utf-8")).hexdigest()
        for item in pub.content.items
    }


def approve_union_texts(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    """Pone una marca vigente sobre los textos de la unión (solo en el test)."""
    validation = TextValidation(
        validated_by_founder=date(2026, 12, 10),
        validation_url="https://github.com/murcialito/paso-comun/issues/759",
        text_hash=indicio_union_texts.compute_union_text_hash(),
    )
    monkeypatch.setattr(indicio_union_texts, "UNION_TEXT_VALIDATION", validation)
    return validation


def items_by_kind(
    pub: DiscrepancyLayerPublication, kinds: Sequence[SourceKind]
) -> list[PublishedDiscrepancy]:
    return [i for i in pub.content.items if i.counterpart_kind in kinds]


# --- Fixture publicada de #563 con un tramo unido (revisión, paquete, importación) ----------
ABSORBED_TRAMO = "e5f6071829304152"  # el tramo del IGN que deja de publicarse
ABSORBED_INDICIO = "ee55ff6600771188"
KEPT_ORIGIN_SHA = "d" * 64  # huella del tramo que conserva el id, antes de unir
ABSORBED_ORIGIN_SHA = "e" * 64  # huella del tramo absorbido, antes de unir


def united_document() -> dict[str, object]:
    """La fixture publicada de #563 (`discrepancias_document`) con `ID_D` como tramo unido: su
    `union` lleva su propio origen y el del tramo absorbido, que pasa a `ids_anteriores`."""
    document = discrepancias_document()
    features = document["features"]
    assert isinstance(features, list)
    for feature in features:
        if feature["id"] != ID_D:
            continue
        properties = feature["properties"]
        properties["ids_anteriores"] = [
            *properties["ids_anteriores"],
            ABSORBED_TRAMO,
            ABSORBED_INDICIO,
        ]
        properties["union"] = {
            "metodo": "union_contraste@1",
            "fuentes": ["trazado derivado de datos del Catastro", "red de transporte del IGN"],
            "origenes": [
                {"tramo": ID_D, "indicio": INDICIO_D, "huella_sha256": KEPT_ORIGIN_SHA},
                {
                    "tramo": ABSORBED_TRAMO,
                    "indicio": ABSORBED_INDICIO,
                    "huella_sha256": ABSORBED_ORIGIN_SHA,
                },
            ],
        }
    return document


# --- Casi igualdad (historia #804, ADR 0140) ----------------------------------------------
X0, Y0 = 470000.0, 4445000.0


def straight(x_start: float, x_end: float, y: float = 0.0) -> MultiLineGeometry:
    """Línea recta SINTÉTICA de `x_start` a `x_end` (m) a la altura `y`, en EPSG:25830."""
    return MultiLineGeometry(lines=(((X0 + x_start, Y0 + y), (X0 + x_end, Y0 + y)),), srid=25830)


def polyline(*points: tuple[float, float]) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(tuple((X0 + x, Y0 + y) for x, y in points),), srid=25830)


def with_route(
    pub: DiscrepancyLayerPublication, route: str | None = ROUTE
) -> DiscrepancyLayerPublication:
    """La misma publicación sin eje con la vía conocida (`route_id`) en cada feature."""
    items = []
    for item in pub.content.items:
        assert not isinstance(item.placement, PublishedStretch)
        items.append(
            dataclasses.replace(item, placement=dataclasses.replace(item.placement, route_id=route))
        )
    return dataclasses.replace(
        pub,
        content=PublishableLayer[PublishedDiscrepancy](name=pub.content.name, items=tuple(items)),
    )


def near_pair(
    catastro_zone: MultiLineGeometry,
    ign_zone: MultiLineGeometry,
    kind: DiscrepancyKind = "AUSENTE_EN_FUENTE",
) -> DiscrepancyLayerPublication:
    """Un indicio frente al Catastro y otro frente al IGN, sin eje, de la vía `ROUTE`."""
    return with_route(
        publication(
            record("ign_red_transporte", zone=ign_zone, kind=kind),
            record("catastro_vt", zone=catastro_zone, kind=kind),
        )
    )
