"""Sink de la capa `franjas` (historia #538): todo o nada, umbral de peso y retirada.
Entradas sintéticas (`tests/strip_publication_support.py`)."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.strip_sink import GeoJsonPublishedStripSink
from parcel_intel.cli.main import build_publish_strip_use_case
from tests.strip_publication_support import INE, WIDTH, approve, make_publication_world, site_of

URL = "https://example.invalid/repo"


def _publication(tmp_path: Path) -> Any:
    world = make_publication_world(tmp_path)
    world.write_reviews("revisora-a", [approve(world, "revisora-a", WIDTH, "2804301")])
    captured: list[Any] = []

    class _Capture:
        def publish(self, publications: Any, retire: Any) -> Any:
            captured.extend(publications)
            return (), ()

    use_case = build_publish_strip_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
        site_of(world),
    )
    use_case._sink = _Capture()
    assert not use_case.execute([INE]).failed
    return captured[0]


def test_todo_o_nada_si_falla_el_segundo(tmp_path: Path) -> None:
    good = _publication(tmp_path / "w")
    items = tuple(dataclasses.replace(i, municipality_code="28013") for i in good.items)
    other = dataclasses.replace(good, municipality_code="28013", items=items)
    # Sintética: el dominio ya lo rechazaría; se salta su barrera para probar la del sink.
    object.__setattr__(other, "municipality_name", "Municipio ilegal")
    sink = GeoJsonPublishedStripSink(tmp_path / "site", URL)
    with pytest.raises(PublishedLayerError) as error:
        sink.publish([good, other], [])
    assert "ilegal" not in str(error.value).replace("palabra vetada", "")
    assert not (tmp_path / "site").exists()


def test_umbral_de_peso(tmp_path: Path) -> None:
    publication = _publication(tmp_path / "w")
    sink = GeoJsonPublishedStripSink(tmp_path / "site", URL, size_threshold_bytes=100)
    with pytest.raises(PublishedLayerError, match="umbral"):
        sink.publish([publication], [])
    assert not (tmp_path / "site").exists()


def test_retirar_sin_fichero_no_toca_nada(tmp_path: Path) -> None:
    sink = GeoJsonPublishedStripSink(tmp_path / "site", URL)
    assert sink.publish([], [INE]) == ((), ())
    assert not (tmp_path / "site").exists()


def test_publicar_y_retirar_el_mismo_municipio_falla(tmp_path: Path) -> None:
    publication = _publication(tmp_path / "w")
    sink = GeoJsonPublishedStripSink(tmp_path / "site", URL)
    with pytest.raises(PublishedLayerError):
        sink.publish([publication], [INE])


def test_retirar_conserva_las_otras_capas_del_indice(tmp_path: Path) -> None:
    publication = _publication(tmp_path / "w")
    site = tmp_path / "site"
    sink = GeoJsonPublishedStripSink(site, URL)
    files, retired = sink.publish([publication], [])
    assert [f.path for f in files] == [f"franjas/{INE}.geojson"] and retired == ()
    index = json.loads((site / "indice.json").read_text("utf-8"))
    assert index["municipios"][0]["capas"] == {"franjas": f"franjas/{INE}.geojson"}
    files, retired = sink.publish([], [INE])
    assert files == () and retired == (INE,)
    assert json.loads((site / "indice.json").read_text("utf-8")) == {"municipios": []}
    assert not any((site / "franjas").iterdir())
