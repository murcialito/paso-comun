"""`cauces.json` en los paquetes de indicios (historia #1011, ADR 0169 §4)."""

import json
from pathlib import Path

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.adapters.published_layers.watercourse_zones import PublishedWatercourseZoneReader
from parcel_intel.adapters.shapely_geometry.line_area_length import ShapelyLineAreaLength
from parcel_intel.adapters.shapely_geometry.line_area_traversal import ShapelyLineAreaTraversal
from parcel_intel.application.assess_watercourse_crossings import AssessWatercourseCrossingsUseCase
from parcel_intel.application.build_indicio_packages import (
    WATERCOURSE_INVALID_LAYER,
    BuildIndicioPackagesUseCase,
)
from parcel_intel.domain.watercourse_crossing_document import watercourse_crossings_problems
from tests.fixtures.backoffice_indicios.generar import ID_A, INE, write_published
from tests.watercourse_crossing_support import (
    layer_document,
    layer_feature,
    standard_layer,
    write_layer,
)


def _use_case(published: Path, out: Path, with_signal: bool = True) -> BuildIndicioPackagesUseCase:
    projection = PyprojMetricProjection()
    return BuildIndicioPackagesUseCase(
        PublishedIndicioFileReader(published),
        PublishedLayerFileReader(published),
        JsonIndicioPackageSink(out),
        watercourse=AssessWatercourseCrossingsUseCase(
            PublishedWatercourseZoneReader(published, projection),
            projection,
            ShapelyLineAreaLength(),
            ShapelyLineAreaTraversal(),
        )
        if with_signal
        else None,
    )


def _files(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(root.glob("*.json"))}


def test_con_un_cruce_escribe_cauces_json_junto_al_indice(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    write_layer(tmp_path / "pub", standard_layer())
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "escrito" and result.watercourse_crossings == 1
    assert result.watercourse_warning is None and not result.watercourse_without_layer
    document = json.loads((tmp_path / "out" / INE / "cauces.json").read_text(encoding="utf-8"))
    assert [t["tramo_id"] for t in document["tramos"]] == [ID_A]
    assert document["tramos"][0]["cauce"] == "Río Ejemplo"
    assert watercourse_crossings_problems(document) == []


def test_paquetes_e_indice_son_los_de_antes_con_o_sin_la_senal(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    _use_case(tmp_path / "pub", tmp_path / "antes", with_signal=False).execute([INE])
    write_layer(tmp_path / "pub", standard_layer())
    _use_case(tmp_path / "pub", tmp_path / "despues").execute([INE])
    before = _files(tmp_path / "antes" / INE)
    after = _files(tmp_path / "despues" / INE)
    assert set(after) - set(before) == {"cauces.json"}
    assert {name: after[name] for name in before} == before


def test_sin_capa_o_sin_ningun_cruce_no_hay_documento(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    (without,) = _use_case(tmp_path / "pub", tmp_path / "a").execute([INE])
    assert without.watercourse_without_layer and without.watercourse_crossings == 0
    assert not (tmp_path / "a" / INE / "cauces.json").exists()
    far = layer_document(
        [layer_feature(1, [[-3.5, 40.2], [-3.4, 40.2], [-3.4, 40.3], [-3.5, 40.2]], None)]
    )
    write_layer(tmp_path / "pub", far)
    (none,) = _use_case(tmp_path / "pub", tmp_path / "b").execute([INE])
    assert none.outcome == "escrito" and none.watercourse_crossings == 0
    assert not none.watercourse_without_layer
    assert not (tmp_path / "b" / INE / "cauces.json").exists()


def test_una_capa_que_no_vale_da_el_aviso_fijo_y_no_falla(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    write_layer(
        tmp_path / "pub", layer_document([layer_feature(1, None, None)], redistribucion="interno")
    )
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "escrito" and result.watercourse_crossings == 0
    assert result.watercourse_warning == WATERCOURSE_INVALID_LAYER
    assert WATERCOURSE_INVALID_LAYER == (
        "capa de servidumbre de cauces no válida; sin cruces de cauce en el backoffice"
    )
    assert not (tmp_path / "out" / INE / "cauces.json").exists()
    assert (tmp_path / "out" / INE / "indice.json").is_file()
