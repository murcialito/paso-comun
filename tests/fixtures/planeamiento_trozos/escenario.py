"""Escenario sintético de `planeamiento-trozos` (historia #415).

Todo es sintético (EPSG:25830, alrededor de X0, Y0): una capa de planeamiento escrita con el
escritor real de #398 (`GeoJsonPlanningLayerWriter`, productor → consumidor, lección de #160)
y un informe interno de discrepancias escrito con el escritor real de #94.

Capa (coordenadas relativas a X0, Y0; cada polígono es un rectángulo de un solo anillo):

- `nu-grande` no urbanizable, 0..2000 × 0..1000, con dos islas que ocupan sus «huecos» (la
  capa de #398 no los conserva): `urb-isla` urbano 400..600 × 400..600 y `par-cat`
  parcelación catalogada 800..1000 × 400..600.
- Urbanizables en fila a la derecha (0..1000 de alto): `ur-apto` «Suelo Apto Para Urbanizar»
  2000..2500 (sectorizado), `ur-noprog` «Urbanizable No Programado» 2500..3000 (no
  sectorizado), `ur-contra` general «Urbanizable Programado» y detalle «No Programado»
  3000..3500 (sin precisar), `ur-generico` «Suelo Urbanizable» 3500..4000 (sin precisar).
- `urb-grande` urbano 0..2000 × 2000..3000 con una isla `nu-isla` no urbanizable
  1500..1700 × 2400..2600 (CA7 con los papeles cambiados).
- Entre 1000 y 2000 de alto no hay polígono: `sin_clasificar`.

Indicios:

- I1 (dos trozos, a Y0+500): trozo 0 de −100 a 1000 (sin_clasificar 100, no urbanizable 600,
  urbano 200, parcelación 200) y trozo 1 de 1000 a 4100 (no urbanizable 1000, sectorizado
  500, no sectorizado 500, sin precisar 1000, sin_clasificar 100: empate 1000/1000 que gana
  `suelo_urbanizable_sin_precisar` por el orden de categorías).
- I2 (un trozo, a Y0+2500, de 0 a 2000): urbano 1800 y no urbanizable 200 (la isla).
- I3: franja (`Geometry`) de 100 × 20 m dentro de `nu-grande` (CA10).
- I4: sujeto de Catastro, no publicable: no se evalúa.
"""

from datetime import date
from pathlib import Path

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyWriter
from parcel_intel.adapters.road_layer_files.planning_writer import GeoJsonPlanningLayerWriter
from parcel_intel.domain.discrepancy import Discrepancy, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION, SourceKind
from parcel_intel.domain.discrepancy_detection import criterion_label
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, PolygonPart, TrailShape
from parcel_intel.domain.municipal_planning import ClippedPlanningPolygon, MunicipalPlanningLayer
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.planning_polygon import (
    PLANNING_LICENSE,
    PlanningPolygon,
    classify_planning,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

INE = "28043"
X0, Y0 = 450000.0, 4435000.0
I1 = "a1a1a1a1a1a1a1a1"
I2 = "b2b2b2b2b2b2b2b2"
I3 = "c3c3c3c3c3c3c3c3"
I4 = "d4d4d4d4d4d4d4d4"

INSTRUMENT = "NNSS SINTETICAS DE PRUEBA"
"""Texto del instrumento: no debe salir en el informe (CA4)."""

IDEM = Provenance(
    "idem_planeamiento",
    "https://example.invalid/idem/UsoDelSuelo",
    date(2026, 12, 2),
    PLANNING_LICENSE,
    Redistribution.PUBLIC,
)
IGN = Provenance("ign_limites", "https://example.invalid/ign", date(2026, 12, 2), "CC BY 4.0")


def rect(x0: float, y0: float, x1: float, y1: float) -> Geometry:
    """Rectángulo relativo a (X0, Y0), antihorario."""
    a, b, c, d = X0 + x0, Y0 + y0, X0 + x1, Y0 + y1
    return Geometry(rings=(((a, b), (c, b), (c, d), (a, d), (a, b)),), srid=25830)


# (id, general, detalle, rectángulo relativo)
POLYGONS: tuple[tuple[str, str, str, tuple[float, float, float, float]], ...] = (
    ("nu-grande", "Suelo No Urbanizable Común", "Suelo no urbanizable común", (0, 0, 2000, 1000)),
    ("urb-isla", "Suelo Urbano", "Suelo Urbano", (400, 400, 600, 600)),
    (
        "par-cat",
        "Suelo No Urbanizable Común",
        "No urbanizable incluido en Catalogo de parcelaciones ilegales",
        (800, 400, 1000, 600),
    ),
    ("ur-apto", "Suelo Apto Para Urbanizar", "Suelo Apto Para Urbanizar", (2000, 0, 2500, 1000)),
    ("ur-noprog", "Urbanizable No Programado", "", (2500, 0, 3000, 1000)),
    ("ur-contra", "Urbanizable Programado", "No Programado", (3000, 0, 3500, 1000)),
    ("ur-generico", "Suelo Urbanizable", "Suelo Urbanizable", (3500, 0, 4000, 1000)),
    ("urb-grande", "Suelo Urbano (APLAZADO)", "", (0, 2000, 2000, 3000)),
    ("nu-isla", "Suelo No Urbanizable Protegido", "", (1500, 2400, 1700, 2600)),
)
CLASSIFICATION_TEXTS = frozenset(
    text for _, general, detail, _ in POLYGONS for text in (general, detail) if text
)


def planning_layer(
    polygons: tuple[tuple[str, str, str, tuple[float, float, float, float]], ...] = POLYGONS,
) -> MunicipalPlanningLayer:
    boundary = MunicipalBoundary(INE, "Sintético", rect(-1000, -1000, 5000, 4000), IGN)
    clipped = []
    for record_id, general, detail, box in polygons:
        parts = (PolygonPart(exterior=rect(*box).rings[0]),)
        source = PlanningPolygon(
            record_id=record_id,
            category=classify_planning(general, detail),
            general_classification=general,
            detailed_classification=detail,
            instrument=INSTRUMENT,
            approval_date=date(1985, 3, 1),
            bocm_date=date(1985, 4, 2),
            parts=parts,
            srid=25830,
            provenance=IDEM,
        )
        width = box[2] - box[0]
        height = box[3] - box[1]
        clipped.append(ClippedPlanningPolygon(source, parts, width * height))
    return MunicipalPlanningLayer(boundary, tuple(clipped))


def write_layer(directory: Path, layer: MunicipalPlanningLayer | None = None) -> Path:
    return GeoJsonPlanningLayerWriter(directory).write(layer or planning_layer())


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(
        kind, Provenance(kind, f"https://example.invalid/{kind}", date(2026, 11, 26)), None
    )


def record(
    record_id: str, shape: TrailShape, kind: SourceKind = "via_pecuaria_oficial"
) -> DiscrepancyRecord:
    subject = TrailRef(f"T-{record_id[:4]}", _source(kind))
    discrepancy = Discrepancy(
        "AUSENTE_EN_FUENTE", shape, subject, _source("ign_red_transporte"), (), 0.5, (), CRITERION
    )
    evidence = TrailEvidence(subject.trail_id, kind, subject.source.provenance, None, shape)
    return DiscrepancyRecord(record_id, discrepancy, (evidence,), False)


def lines(*parts: tuple[tuple[float, float], ...]) -> MultiLineGeometry:
    return MultiLineGeometry(
        tuple(tuple((X0 + x, Y0 + y) for x, y in part) for part in parts), 25830
    )


def report_of(*records: DiscrepancyRecord) -> MunicipalDiscrepancyReport:
    return MunicipalDiscrepancyReport(INE, criterion_label(), (), records, False, "Sintético")


def scenario_report() -> MunicipalDiscrepancyReport:
    return report_of(
        record(I1, lines(((-100, 500), (1000, 500)), ((1000, 500), (4100, 500)))),
        record(I2, lines(((0, 2500), (2000, 2500)))),
        record(I3, rect(1200, 100, 1300, 120)),
        record(I4, lines(((0, 700), (1000, 700))), kind="catastro_vt"),
    )


def write_reports(base: Path, report: MunicipalDiscrepancyReport | None = None) -> None:
    """`base/interno` y `base/publicable` (el publicable, redactado: lección de #414)."""
    report = report or scenario_report()
    GeoJsonDiscrepancyWriter(base / "interno", publishable=False).write(report)
    GeoJsonDiscrepancyWriter(base / "publicable", publishable=True).write(
        redact_for_publication(report)
    )
