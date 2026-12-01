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

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.cli import main
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.indicio_stretches import AxisProjector
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.strip_axis import AXIS_DENSIFY_STEP_M, StripAxis, strip_axis
from tests.municipal_layer_fixtures import prepare_cache

INE = "28043"
MESA = "2804303"  # Vereda de la Mesa: dos partes en la IDEM (REGISTRY.md, hallazgo 3)
TODAY = date(2026, 12, 1)
CAMINO_DESDE = 0.35
CAMINO_HASTA = 0.6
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
    return Escenario(raw, derived, discrepancias / "interno", axis, (start, end), camino_km)
