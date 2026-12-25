"""Historia #1021: señal `cruce_cauce@2` con el cruce transversal de un cauce (hija A de #1017,
ADR 0170). Sintético y sin red; el CA6 lee la caché real en solo lectura. Los docstrings copian
los criterios (con la longitud máxima de 1 km añadida por el fundador el 2026-12-25)."""

import json
import os
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyLineAreaTraversal
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.line_area_traversal import LineAreaTraversal
from parcel_intel.domain.watercourse_crossing import (
    WatercourseZone,
    WatercourseZones,
    classify_stretch,
)
from parcel_intel.domain.watercourse_crossing_document import build_watercourse_crossings
from tests.fixtures.backoffice_indicios.generar import ID_A, INE, write_published
from tests.watercourse_crossing_support import layer_document, layer_feature, rect, write_layer

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SQUARE = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
ZONES = WatercourseZones(
    INE, (WatercourseZone("Río", (SQUARE,)),), "a" * 64, "f", date(2026, 1, 1), "l"
)
CROSSING_A = rect(-3.3791, 40.0995, -3.3789, 40.1015)
"""Franja estrecha que corta el tramo A de lado a lado (A mide unos 200 m)."""


def _classify(length: float, inside: float, band: float, crosses: bool) -> tuple[str, str | None]:
    result = classify_stretch(
        "t", length, LineAreaLengths((inside,), inside), ZONES, LineAreaTraversal(band, crosses)
    )
    return result.status, result.kind


def _run(tmp_path: Path, layer: dict[str, object]) -> dict[str, object]:
    published = tmp_path / "pub"
    write_published(published)
    write_layer(published, layer)
    out = tmp_path / "out"
    argv = ["cruces-cauce", "--municipio", INE, "--publicado", str(published)]
    argv += ["--revisables", str(published / "sin-revisables"), "--salida", str(out)]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    return json.loads((out / f"{INE}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_ca1_transversal_con_umbrales_inclusivos() -> None:
    """CA1. Dado un tramo de longitud >= 100 m (y <= 1000 m) cuyo eje tiene metros dentro de la
    unión de las zonas, empieza y acaba fuera de ella, tiene al menos dos trozos fuera, y su
    fracción dentro de la banda de 150 m es >= 0,9, cuando se calcula la señal, entonces su
    estado es `cruce_cauce` con `tipo` `transversal`, `cauce` es el de la zona con más metros
    dentro y lleva `metros_banda`. Los umbrales son inclusivos (100 m, 1000 m y 0,9 exactos
    marcan)."""
    assert _classify(260.0, 30.0, 260.0, True) == ("cruce_cauce", "transversal")
    assert _classify(100.0, 10.0, 100.0, True) == ("cruce_cauce", "transversal")
    assert _classify(1000.0, 30.0, 900.0, True) == ("cruce_cauce", "transversal")
    result = classify_stretch(
        "t", 260.0, LineAreaLengths((30.0,), 30.0), ZONES, LineAreaTraversal(250.0, True)
    )
    assert (result.watercourse, result.band_m) == ("Río", 250.0)


def test_ca2_no_es_transversal() -> None:
    """CA2. Dado un tramo que termina dentro de la zona o en su borde, que la toca solo en un
    punto, que queda por debajo de 0,9 en la banda, que mide menos de 100 m o más de 1000 m,
    entonces no es `transversal` (es `no` salvo que cumpla «a lo largo»)."""
    assert _classify(260.0, 30.0, 260.0, False) == ("no", None)  # acaba dentro, borde o roce
    assert _classify(260.0, 30.0, 230.0, True) == ("no", None)  # 0,88 en la banda
    assert _classify(99.9, 10.0, 99.9, True) == ("no", None)
    assert _classify(1000.1, 30.0, 1000.1, True) == ("no", None)


def test_ca3_gana_a_lo_largo() -> None:
    """CA3. Dado un tramo que cumple la regla de «a lo largo» (>= 0,5 y >= 50 m), entonces su
    tipo es `a_lo_largo` aunque también cumpla la transversal, y su fracción, metros y cauce son
    los de `cruce_cauce@1`."""
    result = classify_stretch(
        "t", 100.0, LineAreaLengths((60.0,), 60.0), ZONES, LineAreaTraversal(100.0, True)
    )
    assert (result.kind, result.inside_m, result.fraction, result.watercourse) == (
        "a_lo_largo",
        60.0,
        0.6,
        "Río",
    )


def test_ca4_fichero_interno_v2(tmp_path: Path) -> None:
    """CA4. Dado `cruces-cauce` (y `revision-tanda`, que escribe el mismo fichero), entonces el
    fichero interno es `cruce_cauce@2` (`formato` y `metodo`), `umbrales` añade `banda_m`,
    `fraccion_banda_minima`, `longitud_minima_m` y `longitud_maxima_m`, y cada registro añade
    `tipo` (null salvo en `cruce_cauce`) y `metros_banda` (null con `sin_datos`). Sin
    geometría, ids `ti-…` ni ids de franja. Todo o nada, como antes."""
    document = _run(tmp_path, layer_document([layer_feature(1, CROSSING_A, "Río Ejemplo")]))
    assert document["formato"] == document["metodo"] == "cruce_cauce@2"
    thresholds = document["umbrales"]
    assert isinstance(thresholds, dict)
    assert {k: thresholds[k] for k in thresholds if k != "nota"} == {
        "fraccion_minima": 0.5,
        "metros_minimos": 50.0,
        "banda_m": 150.0,
        "fraccion_banda_minima": 0.9,
        "longitud_minima_m": 100.0,
        "longitud_maxima_m": 1000.0,
        "validados": True,
    }
    by_id = {t["tramo_id"]: t for t in document["tramos"]}  # type: ignore[attr-defined]
    crossing = by_id[ID_A]
    assert (crossing["estado"], crossing["tipo"], crossing["cauce"]) == (
        "cruce_cauce",
        "transversal",
        "Río Ejemplo",
    )
    assert crossing["metros_dentro"] < 0.5 * crossing["longitud_m"]
    assert crossing["metros_dentro"] <= crossing["metros_banda"] <= crossing["longitud_m"]
    assert all(t["tipo"] is None for t in by_id.values() if t["estado"] != "cruce_cauce")
    text = json.dumps(document)
    assert "coordinates" not in text and "ti-" not in text
    without = _run(
        tmp_path / "otra",
        layer_document([layer_feature(1, rect(-3.3810, 40.0995, -3.3770, 40.1015), "R")]),
    )
    assert {t["tipo"] for t in without["tramos"] if t["estado"] == "cruce_cauce"} == {"a_lo_largo"}  # type: ignore[attr-defined]


class _Index:
    def __init__(self, tramo_id: str) -> None:
        self.tramo_id = tramo_id


def test_ca4_documento_filtra_los_a_lo_largo(tmp_path: Path) -> None:
    """CA4 (documento). Hasta #1023 `build_watercourse_crossings` filtraba los `a_lo_largo`;
    desde #1023 un tramo transversal da el documento `@2` (ver `test_historia_1023.py`)."""
    from parcel_intel.domain.watercourse_crossing import WatercourseCrossingAssessment

    transversal = classify_stretch(
        "0123456789abcdef",
        260.0,
        LineAreaLengths((30.0,), 30.0),
        ZONES,
        LineAreaTraversal(260.0, True),
    )
    assert transversal.kind == "transversal"
    assessment = WatercourseCrossingAssessment(INE, ZONES, "b" * 64, (transversal,))
    document = build_watercourse_crossings(assessment, [_Index("0123456789abcdef")])  # type: ignore[list-item]
    assert document is not None and document["esquema"] == "cruces_cauce_backoffice@2"


def test_ca5_adapter_geometrias() -> None:
    """CA5. Las líneas que no son EPSG:25830 dan `ValueError` en el adapter; los tests del
    adapter (`tests/adapters/shapely_geometry/test_line_area_traversal.py`) cubren cruce
    perpendicular, tramo que acaba dentro, en el borde, contacto en un punto, roce de esquina y
    multilínea con una parte que acaba dentro."""
    from parcel_intel.domain.geometry import MultiLineGeometry

    with pytest.raises(ValueError):
        ShapelyLineAreaTraversal().traversals(
            [MultiLineGeometry((((0.0, 0.0), (1.0, 1.0)),), 4326)],
            [(SQUARE,)],
            150.0,
            25830,
        )


@pytest.mark.integration
def test_ca6_jarama_en_la_cache_real(tmp_path: Path) -> None:
    """CA6. [integración] Sobre la caché real del lote 1 (capa en
    `data/derived/revision/datos/servidumbre_cauces/`), al menos dos tramos de 28040 con `cauce`
    «Río Jarama» salen `transversal` con fracción dentro de la zona <= 0,15. La PR anota los
    recuentos por municipio, sin ids."""
    data = Path(os.environ.get("PASO_COMUN_DATA", ROOT / "data"))
    base = data / "derived" / "revision"
    if not (base / "datos" / "servidumbre_cauces" / "28040.geojson").is_file():
        pytest.skip("sin la caché del lote 1 en este equipo (PASO_COMUN_DATA)")
    out = tmp_path / "out"
    argv = ["cruces-cauce", "--municipio", "28040", "--publicado", str(base / "datos")]
    argv += ["--revisables", str(base / "revisables"), "--salida", str(out)]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    document = json.loads((out / "28040.json").read_text(encoding="utf-8"))
    jarama = [
        t for t in document["tramos"] if t["tipo"] == "transversal" and t["cauce"] == "Río Jarama"
    ]
    assert len(jarama) >= 2
    assert all(t["fraccion"] <= 0.15 for t in jarama)
    assert all(
        100.0 <= t["longitud_m"] <= 1000.0 for t in document["tramos"] if t["tipo"] == "transversal"
    )
