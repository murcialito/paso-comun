"""Derivados SINTÉTICOS de planeamiento para la publicación (historia #401).

Se escriben con el propio escritor de #398/#494 (`GeoJsonPlanningLayerWriter`), así el
lector de #401 lee lo mismo que leería de `planeamiento-municipios`. Todo es inventado: los
ids, los textos de clasificación (con mayúsculas y espacios raros para probar que se copian
tal cual), los instrumentos y las fechas.
"""

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from parcel_intel.adapters.road_layer_files.planning_writer import GeoJsonPlanningLayerWriter
from parcel_intel.domain.geometry import Geometry, PolygonPart, Ring, polygon_part_area
from parcel_intel.domain.municipal_planning import ClippedPlanningPolygon, MunicipalPlanningLayer
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.planning_polygon import PlanningPolygon, classify_planning
from parcel_intel.domain.provenance import Provenance, Redistribution

D1 = date(2026, 12, 6)
X0, Y0 = 455_000.0, 4_436_000.0

NAMES = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28052": "Chinchón",
    "28019": "Belmonte de Tajo",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
    "28157": "Valdelaguna",
}
WITH_ZONES = ("28043", "28013")
EMPTY = ("28052", "28019", "28170", "28180", "28157")

IDEM = Provenance(
    "idem",
    "https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?sintetico",
    D1,
    "CC BY 4.0 Comunidad de Madrid",
    Redistribution.PUBLIC,
)
LIMITE = Provenance(
    "ign_unidades_administrativas",
    "https://example.invalid/limite",
    D1,
    "CC BY 4.0 ign.es",
    Redistribution.INTERNAL_ONLY,
)

# Texto oficial de la parcelación catalogada tal como lo da IDEM (sin tilde en «Catalogo»).
CATALOGED_DETAIL = "No urbanizable incluido en Catalogo de parcelaciones ilegales"
# Detalle con mayúsculas y dobles espacios: se publica tal cual (CA7).
ODD_DETAIL = "Suelo  No Urbanizable de PROTECCIÓN  "


def rect(x: float, y: float, w: float, h: float) -> Ring:
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))


def boundary(code: str) -> MunicipalBoundary:
    return MunicipalBoundary(
        code,
        NAMES[code],
        Geometry(rings=(rect(X0 - 5000, Y0 - 5000, 20000, 20000),), srid=25830),
        LIMITE,
    )


def zone(
    record_id: str,
    parts: tuple[PolygonPart, ...],
    general: str = "Suelo No Urbanizable Común",
    detail: str = "",
    instrument: str = "NORMAS SUBSIDIARIAS SINTÉTICAS",
    approval: date | None = date(1985, 1, 30),
    provenance: Provenance = IDEM,
) -> ClippedPlanningPolygon:
    source = PlanningPolygon(
        record_id=record_id,
        category=classify_planning(general, detail),
        general_classification=general,
        detailed_classification=detail,
        instrument=instrument,
        approval_date=approval,
        bocm_date=date(1985, 2, 21),
        parts=parts,
        srid=25830,
        provenance=provenance,
    )
    return ClippedPlanningPolygon(
        source=source, parts=parts, area_m2=sum(polygon_part_area(p) for p in parts)
    )


def default_zones() -> dict[str, tuple[ClippedPlanningPolygon, ...]]:
    """Colmenar: un no urbanizable con un hueco, el urbano que lo llena, una parcelación
    catalogada y un multipolígono de dos partes (una con hueco) con detalle raro. Aranjuez:
    un urbanizable. Los demás municipios, vacíos."""
    return {
        "28043": (
            zone(
                "900001",
                (PolygonPart(rect(X0, Y0, 1000, 1000), (rect(X0 + 300, Y0 + 300, 200, 200),)),),
            ),
            zone(
                "900002",
                (PolygonPart(rect(X0 + 300, Y0 + 300, 200, 200)),),
                general="Suelo Urbano",
                instrument="PLAN GENERAL SINTÉTICO",
                approval=date(1996, 9, 4),
            ),
            zone("900003", (PolygonPart(rect(X0 + 1500, Y0, 300, 300)),), detail=CATALOGED_DETAIL),
            zone(
                "900004",
                (
                    PolygonPart(
                        rect(X0 + 2000, Y0, 500, 500), (rect(X0 + 2100, Y0 + 100, 100, 100),)
                    ),
                    PolygonPart(rect(X0 + 3000, Y0, 200, 200)),
                ),
                detail=ODD_DETAIL,
            ),
        ),
        "28013": (
            zone(
                "800001",
                (PolygonPart(rect(X0 + 4000, Y0, 400, 400)),),
                general="Suelo Urbanizable Programado",
            ),
        ),
    }


def write_planning_layers(
    directory: Path, zones: Mapping[str, tuple[ClippedPlanningPolygon, ...]] | None = None
) -> None:
    """Escribe `<directory>/<ine>.geojson` de los 7 municipios con el escritor de #398."""
    chosen = default_zones() if zones is None else zones
    writer = GeoJsonPlanningLayerWriter(directory)
    for code in NAMES:
        writer.write(
            MunicipalPlanningLayer(municipality=boundary(code), polygons=chosen.get(code, ()))
        )
