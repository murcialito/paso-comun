"""Tests de los casos de uso de `cruce_cauce@1` con la capa publicada sintética (#1009)."""

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.adapters.published_layers.watercourse_zones import PublishedWatercourseZoneReader
from parcel_intel.adapters.shapely_geometry.line_area_length import ShapelyLineAreaLength
from parcel_intel.adapters.shapely_geometry.line_area_traversal import ShapelyLineAreaTraversal
from parcel_intel.adapters.watercourse_crossing_files import JsonWatercourseCrossingWriter
from parcel_intel.application.assess_watercourse_crossings import (
    INVALID_LAYER_REASON,
    AssessWatercourseCrossingsUseCase,
    RecordWatercourseCrossingsUseCase,
)
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INE,
    discrepancias_document,
    write_published,
)
from tests.watercourse_crossing_support import (
    FIRST_HALF_A,
    FULL_A,
    layer_document,
    layer_feature,
    rect,
    standard_layer,
    write_layer,
)


def _assessor(root: Path) -> AssessWatercourseCrossingsUseCase:
    projection = PyprojMetricProjection()
    return AssessWatercourseCrossingsUseCase(
        PublishedWatercourseZoneReader(root, projection),
        projection,
        ShapelyLineAreaLength(),
        ShapelyLineAreaTraversal(),
    )


def _assess(root: Path) -> dict[str, object]:
    file = PublishedIndicioFileReader(root).read(INE)
    assert file is not None
    assessment = _assessor(root).assess(file)
    return {s.tramo_id: s for s in assessment.stretches}


def test_mide_cada_tramo_contra_la_capa(tmp_path: Path) -> None:
    write_published(tmp_path)
    write_layer(tmp_path, standard_layer())
    found = _assess(tmp_path)
    assert list(found) == [ID_A, ID_B, ID_C, ID_D]
    first = found[ID_A]
    assert first.status == "cruce_cauce"  # type: ignore[attr-defined]
    assert first.watercourse == "Río Ejemplo"  # type: ignore[attr-defined]
    assert first.fraction == pytest.approx(1.0)  # type: ignore[attr-defined]
    assert 150 < first.length_m < 250  # type: ignore[attr-defined]
    assert all(found[i].status == "no" for i in (ID_B, ID_C, ID_D))  # type: ignore[attr-defined]


def test_la_huella_es_la_de_toda_la_coleccion(tmp_path: Path) -> None:
    write_published(tmp_path)
    write_layer(tmp_path, standard_layer())
    file = PublishedIndicioFileReader(tmp_path).read(INE)
    assert file is not None
    assessment = _assessor(tmp_path).assess(file)
    assert assessment.indicios_fingerprint == publication_fingerprint(reviewable_indicios(file))
    assert assessment.layer is not None and assessment.layer.sha256


def test_franjas_solapadas_del_mismo_rio_cuentan_una_vez(tmp_path: Path) -> None:
    write_published(tmp_path)
    document = layer_document(
        [
            layer_feature(1, FIRST_HALF_A, "Río Ejemplo"),
            layer_feature(2, rect(-3.3795, 40.0995, -3.3770, 40.1015), "Río Ejemplo"),
            layer_feature(3, FULL_A, "Río Ejemplo"),
        ]
    )
    write_layer(tmp_path, document)
    stretch = _assess(tmp_path)[ID_A]
    assert stretch.fraction == pytest.approx(1.0)  # type: ignore[attr-defined]
    assert stretch.inside_m == pytest.approx(stretch.length_m)  # type: ignore[attr-defined]


def test_con_dos_cauces_el_dominante_es_el_de_mas_metros(tmp_path: Path) -> None:
    write_published(tmp_path)
    document = layer_document(
        [
            layer_feature(1, rect(-3.3810, 40.0995, -3.3796, 40.1015), "Arroyo Corto"),
            layer_feature(2, rect(-3.3796, 40.0995, -3.3770, 40.1015), "Río Largo"),
        ]
    )
    write_layer(tmp_path, document)
    stretch = _assess(tmp_path)[ID_A]
    assert stretch.status == "cruce_cauce"  # type: ignore[attr-defined]
    assert stretch.watercourse == "Río Largo"  # type: ignore[attr-defined]


def test_un_tramo_de_30_m_dentro_es_no(tmp_path: Path) -> None:
    published = discrepancias_document()
    features = published["features"]
    assert isinstance(features, list)
    features[1]["geometry"]["coordinates"] = [[-3.3700, 40.1000], [-3.37035, 40.1000]]  # ~27 m
    write_published(tmp_path, published)
    write_layer(
        tmp_path, layer_document([layer_feature(1, rect(-3.372, 40.099, -3.369, 40.101), "Río")])
    )
    stretch = _assess(tmp_path)[ID_B]
    assert stretch.status == "no"  # type: ignore[attr-defined]
    assert stretch.fraction == pytest.approx(1.0)  # type: ignore[attr-defined]
    assert stretch.length_m < 50  # type: ignore[attr-defined]


def test_tramo_sin_linea_medible_es_sin_datos(tmp_path: Path) -> None:
    published = discrepancias_document()
    features = published["features"]
    assert isinstance(features, list)
    features[1]["geometry"]["coordinates"] = [[-3.37, 40.1], [-3.37, 40.1]]
    write_published(tmp_path, published)
    write_layer(tmp_path, standard_layer())
    stretch = _assess(tmp_path)[ID_B]
    assert (stretch.status, stretch.reason) == ("sin_datos", "sin_linea")  # type: ignore[attr-defined]


def test_sin_capa_todos_son_sin_datos(tmp_path: Path) -> None:
    write_published(tmp_path)
    found = _assess(tmp_path)
    assert {s.reason for s in found.values()} == {"sin_capa"}  # type: ignore[attr-defined]


def test_capa_publicada_sin_zonas_deja_todo_en_no(tmp_path: Path) -> None:
    write_published(tmp_path)
    write_layer(tmp_path, layer_document([]))
    assert {s.status for s in _assess(tmp_path).values()} == {"no"}  # type: ignore[attr-defined]


def _record(root: Path, out: Path) -> RecordWatercourseCrossingsUseCase:
    return RecordWatercourseCrossingsUseCase(
        PublishedIndicioFileReader(root),
        _assessor(root),
        JsonWatercourseCrossingWriter(out),
        lambda: date(2026, 12, 25),
    )


def test_registra_el_fichero_y_es_determinista(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    write_layer(tmp_path / "pub", standard_layer())
    (outcome,) = _record(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert outcome.outcome == "evaluado"
    first = (tmp_path / "out" / f"{INE}.json").read_bytes()
    _record(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert (tmp_path / "out" / f"{INE}.json").read_bytes() == first
    document = json.loads(first)
    assert document["recuento"] == {"cruce_cauce": 1, "no": 3, "sin_datos": 0}
    assert document["calculado_en"] == "2026-12-25"


def test_todo_o_nada_si_un_municipio_falla(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    broken = copy.deepcopy(standard_layer())
    broken["properties"]["municipio"] = "28001"  # type: ignore[index]
    write_layer(tmp_path / "pub", broken)
    outcomes = _record(tmp_path / "pub", tmp_path / "out").execute([INE, "28999"])
    assert [o.outcome for o in outcomes] == ["fallo", "sin_indicios"]
    assert outcomes[0].error == INVALID_LAYER_REASON
    assert not (tmp_path / "out").exists()
