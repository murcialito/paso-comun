"""Historia #850: señal por trozo de isletas y cruces cortos con la red asfaltada del IGN
(ADR 0150, método `red_ign_trozo@1`).

Geometrías sintéticas en EPSG:25830 con los adapters reales (caras de shapely, intervalos,
escritor y lector de JSON). Nada toca el `data/` real ni la red. CA7 mide el piloto: es
`integration` y `fuera_de_ci`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import math
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.road_crossing_files.json_reader import (
    JsonRoadCrossingReader,
    parse_road_crossing_file,
)
from parcel_intel.adapters.road_layer_files.paved_road_reader import GeoJsonPavedRoadReader
from parcel_intel.adapters.shapely_geometry.enclosed_faces import ShapelyEnclosedFaces
from parcel_intel.adapters.shapely_geometry.line_zone_cover import ShapelyLineZoneIntervals
from parcel_intel.application.assess_road_crossings import AssessRoadCrossingsUseCase
from parcel_intel.cli.main import build_road_crossing_use_case
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.geometry import Line
from parcel_intel.domain.road_crossing import MunicipalRoadCrossingReport
from parcel_intel.ports.errors import InternalReportRequiredError, RoadCrossingFileUnreadableError
from tests.cut_signal_support import ReportSource, base_record, line, report_of

pytestmark = pytest.mark.acceptance

CODE = "28043"
CX, CY = 440000.0, 4430000.0
PROVENANCE = {
    "fuente": "ign_red_transporte",
    "url": "https://example.invalid/ign",
    "fecha_descarga": "2026-12-01",
    "licencia": "CC BY 4.0",
    "redistribucion": "publicable",
}


def _circle(radius: float, n: int = 64, cx: float = CX, cy: float = CY) -> Line:
    points = [
        (cx + radius * math.cos(2 * math.pi * i / n), cy + radius * math.sin(2 * math.pi * i / n))
        for i in range(n)
    ]
    return (*points, points[0])


def _write_layer(directory: Path, tramos: list[tuple[Line, bool]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    document = {
        "type": "FeatureCollection",
        "properties": {
            "fuente": "ign_red_transporte",
            "municipio": CODE,
            "procedencia": PROVENANCE,
            "atribucion": "© Instituto Geográfico Nacional de España",
        },
        "features": [
            {
                "type": "Feature",
                "id": str(i),
                "geometry": {"type": "LineString", "coordinates": [list(p) for p in tramo]},
                "properties": {"fictitious": fictitious},
            }
            for i, (tramo, fictitious) in enumerate(tramos)
        ],
    }
    (directory / f"{CODE}.geojson").write_text(json.dumps(document), encoding="utf-8")


def _ids(count: int) -> list[str]:
    return [f"{i + 1:016x}" for i in range(count)]


def _run(
    tmp_path: Path, layer: list[tuple[Line, bool]] | None, pieces: list[Line]
) -> MunicipalRoadCrossingReport:
    capa = tmp_path / "capa"
    if layer is not None:
        _write_layer(capa, layer)
    records = [base_record(i, line(*p)) for i, p in zip(_ids(len(pieces)), pieces, strict=True)]
    use_case = AssessRoadCrossingsUseCase(
        ReportSource(report_of(*records)),
        GeoJsonPavedRoadReader(capa),
        ShapelyEnclosedFaces(),
        ShapelyLineZoneIntervals(),
        _Sink(tmp_path / "salida"),
    )
    result = use_case.execute(CODE)
    assert result is not None
    return result


class _Sink:
    def __init__(self, directory: Path) -> None:
        from parcel_intel.adapters.road_crossing_files.json_writer import JsonRoadCrossingWriter

        self._writer = JsonRoadCrossingWriter(directory)

    def write(self, report: MunicipalRoadCrossingReport) -> None:
        self._writer.write(report)


def _through(cx: float = CX, cy: float = CY, half: float = 30.0) -> Line:
    return ((cx - half, cy), (cx + half, cy))


def test_ca1_trozo_dentro_de_la_isleta() -> None:
    """CA1. Dada una red asfaltada sintética que cierra un anillo de radio 24 m (y otra de 46 m) y un trozo que atraviesa la isleta, cuando se corre `red-ign-trozos`, entonces el trozo lleva en `glorieta` el intervalo de la parte dentro del anillo (a 0,05 m) y `estado: calculado`. Con un anillo de radio 70 m, o con una cara de 200 × 20 m (compacidad < 0,6), `glorieta` va vacío."""
    for radius in (24.0, 46.0):
        piece = _through(half=radius + 10.0)
        result = _run(_tmp(), [(_circle(radius), False)], [piece])
        [stretch] = result.stretches
        assert stretch.status == "calculado"
        [(a, b)] = stretch.island
        assert a == pytest.approx(10.0, abs=0.05)
        assert b == pytest.approx(10.0 + 2 * radius, abs=0.05)
    layers: list[list[tuple[Line, bool]]] = [
        [(_circle(70.0), False)],
        [
            (
                (
                    (CX - 100, CY - 10),
                    (CX + 100, CY - 10),
                    (CX + 100, CY + 10),
                    (CX - 100, CY + 10),
                    (CX - 100, CY - 10),
                ),
                False,
            )
        ],
    ]
    for layer in layers:
        [stretch] = _run(_tmp(), layer, [_through(half=120.0)]).stretches
        assert stretch.status == "calculado"
        assert stretch.island == ()


def _tmp() -> Path:
    import tempfile

    return Path(tempfile.mkdtemp(prefix="h850-"))


def test_ca2_anillo_cerrado_con_un_tramo_ficticio() -> None:
    """CA2. Dado un anillo que solo se cierra con un tramo `fictitious`, entonces se detecta igual que en el CA1."""
    ring = _circle(24.0)
    layer = [(ring[:40], False), (ring[39:], True)]
    [stretch] = _run(_tmp(), layer, [_through(half=34.0)]).stretches
    [(a, b)] = stretch.island
    assert a == pytest.approx(10.0, abs=0.05)
    assert b == pytest.approx(58.0, abs=0.05)


def test_ca3_cruce_corto() -> None:
    """CA3. Dados (a) un trozo de 20 m perpendicular a un tramo asfaltado y con todos sus puntos a ≤ 10 m, (b) uno de 300 m paralelo a 5 m, (c) uno de 30 m paralelo a 5 m (menos de 45°) y (d) uno de 20 m perpendicular con un extremo a más de 10 m, cuando se corre el comando, entonces solo (a) lleva `cruce_corto: true`."""
    road: Line = ((CX - 500.0, CY), (CX + 500.0, CY))
    pieces: list[Line] = [
        ((CX, CY - 9.99), (CX, CY + 9.99)),
        ((CX - 150.0, CY + 5.0), (CX + 150.0, CY + 5.0)),
        ((CX + 100.0 - 15.0, CY + 5.0), (CX + 100.0 + 15.0, CY + 5.0)),
        ((CX + 200.0, CY - 5.0), (CX + 200.0, CY + 15.0)),
    ]
    result = _run(_tmp(), [(road, False)], pieces)
    assert [s.short_crossing for s in result.stretches] == [True, False, False, False]
    assert all(s.island == () for s in result.stretches)


def test_ca4_sin_red_cerca_y_sin_capa() -> None:
    """CA4. Dado un municipio sin ningún tramo asfaltado cerca de sus trozos, entonces todos salen `calculado` con `glorieta` vacío y `cruce_corto: false`. Sin capa `camino_asfaltado`, todos salen `sin_datos` con un motivo fijo y el fichero se escribe."""
    far: Line = ((CX + 5000.0, CY), (CX + 6000.0, CY))
    result = _run(_tmp(), [(far, False)], [_through(), _through(cy=CY + 100.0)])
    assert all(
        s.status == "calculado" and s.island == () and not s.short_crossing
        for s in result.stretches
    )
    tmp = _tmp()
    missing = _run(tmp, None, [_through(), _through(cy=CY + 100.0)])
    assert {s.status for s in missing.stretches} == {"sin_datos"}
    assert len({s.reason for s in missing.stretches}) == 1 and missing.stretches[0].reason
    assert (tmp / "salida" / f"{CODE}.json").is_file()


def test_ca5_fichero_resumen_y_lector_estricto() -> None:
    """CA5. El fichero lleva `metodo: red_ign_trozo@1`, el municipio, el criterio del informe de discrepancias, el sha256 y la procedencia de la capa (fuente, URL, fecha, licencia CC BY 4.0 y atribución del IGN) y los umbrales con la nota «valores iniciales no validados». El `resumen` da los trozos, los que tienen glorieta, los `cruce_corto`, los `sin_datos`, las isletas y su reparto por radio (0–20, 20–40 y 40–60 m), sin ids ni coordenadas. El lector es estricto y rechaza un método distinto."""
    tmp = _tmp()
    layer = [
        (_circle(10.0, cx=CX - 300.0), False),
        (_circle(30.0), False),
        (_circle(50.0, cx=CX + 300.0), False),
    ]
    _run(tmp, layer, [_through(), ((CX, CY + 200.0), (CX, CY + 220.0))])
    text = (tmp / "salida" / f"{CODE}.json").read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(text)
    assert data["metodo"] == "red_ign_trozo@1"
    assert data["municipio"] == CODE
    assert data["criterio_discrepancias"]
    assert len(data["capa"]["sha256"]) == 64
    assert data["capa"]["procedencia"]["licencia"] == "CC BY 4.0"
    assert data["capa"]["procedencia"]["fuente"] and data["capa"]["procedencia"]["url"]
    assert "Instituto Geográfico Nacional" in data["capa"]["atribucion"]
    assert data["umbrales"]["nota"] == "valores iniciales no validados"
    assert data["resumen"] == {
        "trozos": 2,
        "con_glorieta": 1,
        "cruce_corto": 0,
        "sin_datos": 0,
        "isletas": 3,
        "isletas_por_radio_m": {"0-20": 1, "20-40": 1, "40-60": 1},
    }
    assert JsonRoadCrossingReader(tmp / "salida").get_report(CODE) is not None
    data["metodo"] = "red_ign_trozo@2"
    with pytest.raises(RoadCrossingFileUnreadableError):
        parse_road_crossing_file(json.dumps(data), "x")


def test_ca6_informe_publicable_es_error() -> None:
    """CA6. Dado un informe de discrepancias publicable (redactado), cuando se corre el comando, entonces falla con `InternalReportRequiredError`, como `planeamiento-trozos`."""
    tmp = _tmp()
    _write_layer(tmp / "capa", [])
    report = redact_for_publication(report_of(base_record("1" * 16, line(*_through()))))
    use_case = AssessRoadCrossingsUseCase(
        ReportSource(report),
        GeoJsonPavedRoadReader(tmp / "capa"),
        ShapelyEnclosedFaces(),
        ShapelyLineZoneIntervals(),
        _Sink(tmp / "salida"),
    )
    with pytest.raises(InternalReportRequiredError):
        use_case.execute(CODE)
    assert callable(build_road_crossing_use_case)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_datos_del_piloto() -> None:
    """CA7. [integración, datos locales] Con el piloto regenerado (#846 y #843 en `main`), el informe del desarrollador da por municipio los trozos con `glorieta` y con `cruce_corto`, las isletas por radio y el tiempo de ejecución, sin identificadores. Los tres casos del fundador salen."""
    import time

    root = Path(__file__).resolve().parents[2] / "data" / "derived"
    entrada = root / "discrepancias" / "interno"
    capa = root / "camino_asfaltado"
    if not entrada.is_dir() or not capa.is_dir():
        pytest.skip("sin datos locales del piloto (pendiente-local)")
    salida = _tmp()
    use_case = build_road_crossing_use_case(entrada, capa, salida)
    for code in sorted(p.stem for p in entrada.glob("*.geojson")):
        start = time.monotonic()
        report = use_case.execute(code)
        if report is None:
            continue
        s = report.stretches
        print(  # informe sin ids ni coordenadas
            f"{code}: trozos={len(s)} glorieta={sum(1 for t in s if t.island)} "
            f"cruce_corto={sum(1 for t in s if t.short_crossing)} "
            f"isletas={dict(report.islands_by_radius)} t={time.monotonic() - start:.1f}s"
        )
