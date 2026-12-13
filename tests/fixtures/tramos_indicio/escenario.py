"""Escenario de la historia #458 con geometría REAL de la IDEM (Vereda de la Mesa, `2804303`).

Productor → consumidor (lección de #160): las 7 respuestas reales de la IDEM y el límite del
IGN de las fixtures llenan la caché cruda (`prepare_cache`), `vias-pecuarias-municipios
--sin-red` escribe la capa de Colmenar, un `camino_actual` SINTÉTICO sigue el eje de la Vereda
de la Mesa en una parte de su recorrido por Colmenar (el resto de vías quedan sin camino) y
`discrepancias` escribe el informe interno que lee `tramos-indicio`.

Solo el camino es inventado: es una línea trazada sobre el eje calculado por el código de
producción, entre las fracciones `CAMINO_DESDE` y `CAMINO_HASTA` del recorrido de la pieza
de Colmenar. La red asfaltada es una capa vacía y no hay capa de Catastro.
"""

import dataclasses
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from parcel_intel.adapters.discrepancy_files import (
    GeoJsonDiscrepancyReportReader,
    GeoJsonDiscrepancyWriter,
)
from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.cli import main
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.discrepancy import Discrepancy, Measurement, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_detection import record_id
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, TrailEvidence
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_stretches import AxisProjector
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_axis import AXIS_DENSIFY_STEP_M, StripAxis, strip_axis
from tests.municipal_layer_fixtures import prepare_cache

INE = "28043"
MESA = "2804303"  # Vereda de la Mesa: dos partes en la IDEM (REGISTRY.md, hallazgo 3)
TODAY = date(2026, 12, 1)
CAMINO_DESDE = 0.35
CAMINO_HASTA = 0.6
# Las dos piezas REALES del escenario que son astilla del límite (#792, ADR 0083): la `2801309`
# (5,06 m frente a 18,89 m, relativa; era el «sin eje no ordenable») y la `2817001` (0,02 m,
# absoluta). `discrepancias` ya no las toma como sujeto.
ASTILLAS_REALES = ("2801309", "2817001")
SINTETICO_SIN_EJE_ID = "SINTETICO-IGN-SIN-EJE"
_CRS = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}}


@dataclass(frozen=True)
class Escenario:
    raw: Path
    derived: Path
    interno: Path
    axis: StripAxis
    colmenar_km: tuple[float, float]  # km del eje que recorre la pieza de Colmenar
    camino_km: tuple[float, float]  # km del eje que cubre el camino sintético


def element_axis(source: LivestockTrail) -> StripAxis:
    skeleton = ShapelyStripSkeleton()
    parts = [(ring, skeleton.skeleton(ring, AXIS_DENSIFY_STEP_M)) for ring in source.geometry.rings]
    axis = strip_axis(route_id(source.trail_code), source.length_m, parts)
    assert isinstance(axis, StripAxis)
    return axis


def _layer(features: list[dict[str, object]], surface: str) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "crs": _CRS,
        "properties": {
            "fuente": "ign_red_transporte",
            "municipio": INE,
            "superficie": surface,
            "procedencia": {
                "fuente": "SINTÉTICO capa de camino (historia #458)",
                "url": "https://example.invalid/camino",
                "fecha_descarga": TODAY.isoformat(),
                "licencia": "SINTÉTICA, solo para pruebas",
            },
            "aviso": "SINTÉTICO: capa inventada para pruebas, no es cartografía real.",
        },
        "features": features,
    }


def _run(argv: list[str]) -> int:
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _synthetic_without_axis(interno: Path) -> None:
    """Añade al informe interno (y escribe el publicable) un registro SINTÉTICO «sin eje».

    #792: las dos astillas reales del escenario (`ASTILLAS_REALES`) dejan de ser sujeto y con
    ellas desaparece el único registro «sin eje» que no es un anejo (la `2801309`, tres trozos).
    Las pruebas de #416, #706, #730, #751 y #772 necesitan un registro sin eje de varios trozos
    que recorrer de punta a punta, así que se inventa uno: un DESPLAZAMIENTO cuyo sujeto es un
    tramo SINTÉTICO de la red del IGN (no es una vía pecuaria: sale `sin_eje_via_no_pecuaria`)
    y cuya zona son tres trozos. Solo vive en esta fixture; ninguna ruta de producción lo crea.
    """
    reader = GeoJsonDiscrepancyReportReader(interno)
    report = reader.get_report(INE)
    template = report.records[0].discrepancy
    via_ref = template.subject.source
    ign_source = SourceRef(
        "ign_red_transporte",
        Provenance(
            "SINTÉTICO red del IGN (historia #792)",
            "https://example.invalid/ign-sintetico",
            TODAY,
            "SINTÉTICA, redistribuible solo para pruebas",
            Redistribution.PUBLIC,
        ),
        None,
    )
    zone = MultiLineGeometry(
        lines=(
            ((449800.0, 4436000.0), (449900.0, 4436050.0), (450100.0, 4436100.0)),
            ((450300.0, 4436200.0), (450500.0, 4436300.0)),
            ((450700.0, 4436400.0), (450850.0, 4436420.0), (451000.0, 4436500.0)),
        ),
        srid=25830,
    )
    synthetic = Discrepancy(
        kind="DESPLAZAMIENTO",
        zone=zone,
        subject=TrailRef(SINTETICO_SIN_EJE_ID, ign_source),
        counterpart_source=via_ref,
        counterpart_trails=(TrailRef("2804303", via_ref),),
        confidence=0.5,
        evidence=(
            Measurement("desplazamiento_mediano_m", 20.0, "m"),
            Measurement("desplazamiento_min_m", 10.0, "m"),
            Measurement("desplazamiento_max_m", 30.0, "m"),
        ),
        criterion=template.criterion,
    )
    record = DiscrepancyRecord(
        record_id=record_id(synthetic),
        discrepancy=synthetic,
        trails=(
            TrailEvidence(
                SINTETICO_SIN_EJE_ID, "ign_red_transporte", ign_source.provenance, None, zone
            ),
        ),
        zone_redacted=False,
    )
    ordered = sorted(
        (*report.records, record),
        key=lambda r: (
            r.discrepancy.kind,
            r.discrepancy.subject.source.kind,
            r.discrepancy.subject.trail_id,
            r.discrepancy.counterpart_source.kind,
            tuple(t.trail_id for t in r.discrepancy.counterpart_trails),
            r.record_id,
        ),
    )
    report = dataclasses.replace(report, records=tuple(ordered))
    GeoJsonDiscrepancyWriter(interno, publishable=False).write(report)
    GeoJsonDiscrepancyWriter(interno.parent / "publicable", publishable=True).write(
        redact_for_publication(report)
    )


def build(base: Path) -> Escenario:
    raw, derived = base / "raw", base / "derived"
    layers = prepare_cache(raw, TODAY)
    vias = ["vias-pecuarias-municipios", "--sin-red", "--cache", str(raw)]
    assert _run([*vias, "--salida", str(derived / "vias_pecuarias")]) == 0

    [colmenar] = [layer for layer in layers if layer.municipality.ine_code == INE]
    [piece] = [p for p in colmenar.trails if p.source.trail_code == MESA]
    axis = element_axis(piece.source)
    projector = AxisProjector(axis)
    kms = [
        projector.project(point, 100.0)[0]
        for line in image_axis(piece.geometry).lines
        for point in line
    ]
    start, end = min(kms), max(kms)
    camino_km = (
        start + CAMINO_DESDE * (end - start),
        start + CAMINO_HASTA * (end - start),
    )
    camino = projector.sub_line(*camino_km)
    feature: dict[str, object] = {
        "type": "Feature",
        "id": "R-MESA",
        "geometry": {"type": "LineString", "coordinates": [list(p) for p in camino]},
        "properties": {"fecha_dato": "2020-05-01"},
    }
    for layer_name, features, surface in (
        ("camino_actual", [feature], "unpaved"),
        ("camino_asfaltado", [], "paved"),
    ):
        path = derived / layer_name / f"{INE}.geojson"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_layer(features, surface), indent=1), "utf-8")

    discrepancias = derived / "discrepancias"
    argv = ["discrepancias", "--municipio", INE, "--entrada", str(derived)]
    assert _run([*argv, "--salida", str(discrepancias)]) == 0
    # La regla nueva de #792 se prueba aquí con geometría real: ninguna de las dos astillas
    # reales sale como sujeto y el informe las declara.
    internal = GeoJsonDiscrepancyReportReader(discrepancias / "interno").get_report(INE)
    assert not {r.discrepancy.subject.trail_id for r in internal.records} & set(ASTILLAS_REALES)
    [via_summary] = [s for s in internal.layers if s.source == "via_pecuaria_oficial"]
    assert set(ASTILLAS_REALES) <= set(via_summary.sliver_subject_ids)
    _synthetic_without_axis(discrepancias / "interno")
    return Escenario(raw, derived, discrepancias / "interno", axis, (start, end), camino_km)
