"""Historia #997: la tubería interna aguanta los datos de municipios nuevos (lote 1).

Todo sintético: ningún id, coordenada ni nombre de vía reales. Los docstrings copian los
criterios.
"""

import argparse
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.callejero_madrid.shapefile import read_callejero_zip
from parcel_intel.adapters.shapely_geometry import (
    ShapelyHolePartitioningClipper,
    ShapelyPolygonClipper,
)
from parcel_intel.cli import main
from parcel_intel.domain.geometry import Geometry, polygon_area
from parcel_intel.domain.scope import batch_codes
from tests.fixtures.callejero_madrid import generar_zip_sintetico as gen

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
DOC_COMANDOS = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
LESSONS = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")


def _rect(x0: float, y0: float, x1: float, y1: float) -> Geometry:
    return Geometry(rings=(((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)),), srid=25830)


def _donut() -> Geometry:
    return Geometry(
        rings=(
            ((0, 0), (10, 0), (10, 10), (0, 10), (0, 0)),
            ((3, 3), (3, 7), (7, 7), (7, 3), (3, 3)),
        ),
        srid=25830,
    )  # dos anillos solapados: make_valid deja un hueco


def _parse(argv: list[str]) -> argparse.Namespace:
    return main._build_parser().parse_args(argv)


def test_ca1_recorte_con_hueco_se_parte_sin_perder_la_via() -> None:
    """Un recorte de vía pecuaria por el término municipal que produce huecos se trata sin
    perder la vía (modelar el hueco o partir el polígono, lo que diga el diseño sin cambiar la
    geometría publicada del piloto), con fixture sintética que reproduce el caso."""
    boundary = _rect(-5, -5, 20, 20)
    with pytest.raises(Exception, match="hueco"):
        ShapelyPolygonClipper().clip(_donut(), boundary)

    clipped = ShapelyHolePartitioningClipper().clip(_donut(), boundary)

    assert polygon_area(clipped) == pytest.approx(84.0)  # 100 - 16: no se pierde ni se inventa
    assert clipped.rings


def test_ca1_las_capas_de_vias_pecuarias_usan_el_recorte_que_parte() -> None:
    """Un recorte de vía pecuaria por el término municipal que produce huecos se trata sin
    perder la vía (modelar el hueco o partir el polígono, lo que diga el diseño sin cambiar la
    geometría publicada del piloto), con fixture sintética que reproduce el caso."""
    source = (ROOT / "src" / "parcel_intel" / "cli" / "main.py").read_text(encoding="utf-8")
    assert source.count("clipper=ShapelyHolePartitioningClipper()") == 5


def test_ca2_con_tanda_un_municipio_que_falla_no_impide_escribir_los_demas(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Con `--tanda`, un municipio que falla no impide escribir los demás: se anota
    `FALLO <ine>: <motivo>` y el comando sale con 1 al final (mismo patrón que los comandos
    por municipio que ya lo hacen)."""
    from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
    from parcel_intel.ports.errors import ClippedGeometryHasHolesError
    from tests.municipal_layer_fixtures import municipal_boundaries

    layers = [
        MunicipalLivestockTrailLayer(municipality=boundary, trails=())
        for boundary in municipal_boundaries()
    ]
    codes = [layer.municipality.ine_code for layer in layers[:2]]
    monkeypatch.setattr(main, "_batch_scope_codes", lambda args: codes)

    def build(cache: Path, offline: bool, ine_codes: list[str]) -> Any:
        if ine_codes[0] == codes[0]:
            raise ClippedGeometryHasHolesError(1)
        return tuple(layer for layer in layers if layer.municipality.ine_code == ine_codes[0])

    monkeypatch.setattr(
        main,
        "build_municipal_layers",
        lambda cache, offline, ine_codes: build(cache, offline, ine_codes),
    )
    args = _parse(
        [
            "vias-pecuarias-municipios",
            "--cache",
            str(tmp_path / "c"),
            "--salida",
            str(tmp_path / "s"),
        ]
    )

    code = args.func(args)

    out, err = capsys.readouterr()
    assert code == 1
    assert f"FALLO {codes[0]}: " in err
    assert not (tmp_path / "s" / f"{codes[0]}.geojson").exists()
    assert (tmp_path / "s" / f"{codes[1]}.geojson").exists()
    assert codes[1] in out


def test_ca3_cdvial_inesperado_es_registro_omitido_con_cuenta() -> None:
    """`callejero-caminos-municipios` trata un registro con `CDVIAL` de forma inesperada como
    «registro omitido» con motivo fijo y cuenta, sin abortar el municipio."""
    content = gen.build_zip(gen.with_record(0, cdvial=b"0430-001"))

    raw = read_callejero_zip(content, ["28043", "28052"])

    assert dict(raw.omitted_by_ine) == {"28043": 1}
    assert raw.streets  # el resto del municipio sigue
    assert main.OMITTED_CDVIAL_REASON == "CDVIAL sin la forma esperada"


def test_ca4_clasificacion_desconocida_es_no_clasificable_y_se_cuenta() -> None:
    """`planeamiento-trozos` trata una clasificación desconocida como «no clasificable» con
    motivo fijo (nunca la asigna a una clase existente) y lo cuenta, sin abortar."""
    from parcel_intel.domain.geometry import PolygonPart
    from parcel_intel.domain.planning_polygon import PlanningCategory
    from parcel_intel.domain.planning_stretch import (
        UNCLASSIFIABLE_REASON,
        PlanningContextCategory,
        PlanningLayerPolygon,
        planning_zones,
    )

    part = PolygonPart(((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)))
    odd = PlanningLayerPolygon(
        "a" * 16, PlanningCategory.URBANIZABLE, "Urbanizable Raro", "", (part,)
    )

    [zone] = planning_zones([odd])

    assert zone.unclassifiable
    assert zone.category is PlanningContextCategory.SIN_CLASIFICAR
    assert "Raro" not in UNCLASSIFIABLE_REASON


def test_ca5_sentinel_ndvi_indicios_acepta_tanda(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """`sentinel-ndvi-indicios` acepta `--tanda` como `sentinel-ndvi-municipios`."""
    seen: list[str] = []

    class _UseCase:
        def execute(self, code: str, campaign: Any) -> None:
            seen.append(code)

    monkeypatch.setattr(main, "build_sentinel_ndvi_signal_use_case", lambda *a, **k: _UseCase())
    args = _parse(
        [
            "sentinel-ndvi-indicios",
            "--tanda",
            "lote-1",
            "--tramos",
            str(tmp_path),
            "--salida",
            str(tmp_path / "s"),
            "--cache",
            str(tmp_path / "c"),
        ]
    )

    code = args.func(args)

    assert code == 0
    assert seen == list(batch_codes("lote-1"))


def test_ca6_sin_huecos_el_particionador_da_lo_mismo_que_el_recorte_de_siempre() -> None:
    """Sobre el piloto, las salidas de los siete municipios no cambian (test que lo compruebe
    con fixtures del piloto o sobre las formas ya cubiertas)."""
    subject, boundary = _rect(0, 0, 100, 20), _rect(-10, -10, 30, 30)

    assert ShapelyHolePartitioningClipper().clip(subject, boundary) == ShapelyPolygonClipper().clip(
        subject, boundary
    )


def test_ca7_documentacion_y_leccion() -> None:
    """`docs/comandos.md` y una lección en `docs/lessons/LESSONS.md`."""
    assert "#997" in DOC_COMANDOS
    assert "#997" in LESSONS
