"""Caso de uso de `publicar-franja` (historia #538). Mundo sintético."""

from pathlib import Path
from typing import Any

from parcel_intel.adapters.trail_layers.geojson_reader import TrailLayerFormatError
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.cli.main import build_publish_strip_use_case
from tests.strip_publication_support import (
    INE,
    OCCUPATION,
    WIDTH,
    World,
    approve,
    make_publication_world,
    site_of,
)


class _Spy:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, Any]] = []

    def publish(self, publications: Any, retire: Any) -> Any:
        self.calls.append((list(publications), list(retire)))
        return (), ()


def _execute(world: World, codes: list[str]) -> tuple[Any, _Spy]:
    spy = _Spy()
    use_case = build_publish_strip_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
        site_of(world),
    )
    use_case._sink = spy
    return use_case.execute(codes), spy


def test_sin_fichero_de_la_senal_con_revisiones_falla(tmp_path: Path) -> None:
    world = make_publication_world(tmp_path)
    world.write_reviews("revisora-a", [approve(world, "revisora-a", WIDTH, "2804301")])
    (world.width / f"{INE}.geojson").unlink()
    result, spy = _execute(world, [INE])
    [item] = result.municipalities
    assert item.error == (
        "sin fichero de estrechamiento_via_pecuaria; regenera con estrechamiento-via-pecuaria"
    )
    assert spy.calls == []


def test_sin_fichero_de_la_senal_y_sin_revisiones_no_publica(tmp_path: Path) -> None:
    world = make_publication_world(tmp_path)
    (world.width / f"{INE}.geojson").unlink()
    result, spy = _execute(world, [INE])
    assert not result.failed
    assert spy.calls == [([], [INE])]


def test_revisiones_de_sigpac_solas_se_cuentan_y_no_publican(tmp_path: Path) -> None:
    world = make_publication_world(tmp_path)
    world.write_reviews("revisora-a", [approve(world, "revisora-a", OCCUPATION, "2804302-1")])
    result, spy = _execute(world, [INE])
    assert not result.failed
    assert result.closed_signals["ocupacion_franja_sigpac"] == 1
    assert "parcela_en_franja" not in result.closed_signals  # desde #446 es publicable
    assert spy.calls == [([], [INE])]


def test_aprobados_por_senal(tmp_path: Path) -> None:
    world = make_publication_world(tmp_path)
    world.write_reviews(
        "revisora-a",
        [approve(world, "revisora-a", WIDTH, p) for p in ("2804301", "2804303")],
    )
    result, spy = _execute(world, [INE])
    [item] = result.municipalities
    assert dict(item.counts) == {WIDTH: 2}
    [(publications, retire)] = spy.calls
    assert retire == [] and len(publications[0].items) == 2


def test_lector_estricto_rechaza_claves_y_referencias(tmp_path: Path) -> None:
    world = make_publication_world(tmp_path)
    path = world.derived / "vias_pecuarias" / f"{INE}.geojson"
    text = path.read_text("utf-8")
    strict = GeoJsonLivestockTrailPiecesReader(path.parent, strict=True)
    lenient = GeoJsonLivestockTrailPiecesReader(path.parent)
    assert strict.get_pieces(INE) == lenient.get_pieces(INE)
    for changed in (
        text.replace('"papel"', '"otra_clave"', 1),
        text.replace("Vereda de la Sierra", "Vereda 28043A00100012", 1),
    ):
        path.write_text(changed, encoding="utf-8")
        lenient.get_pieces(INE)
        try:
            strict.get_pieces(INE)
        except TrailLayerFormatError as error:
            assert "28043A00100012" not in error.detail and "otra_clave" not in error.detail
        else:
            raise AssertionError("el lector estricto debía fallar")
