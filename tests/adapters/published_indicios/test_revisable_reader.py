"""Lector de los indicios revisables: lo publicado más la colección interna (#870, ADR 0153)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.domain.indicio_revisable import REVISABLES_MISMATCH, REVISABLES_MISSING
from parcel_intel.ports.errors import PublishedIndicioFileError
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INE,
    discrepancias_document,
    mutated,
    write_published,
)


def _published_without(tmp_path: Path, tramo_id: str) -> Path:
    document = discrepancias_document()
    features = document["features"]
    assert isinstance(features, list)
    document["features"] = [f for f in features if f["id"] != tramo_id]
    return write_published(tmp_path / "pub", document, with_vias=False)


def _revisable(tmp_path: Path, document: dict[str, object] | None = None) -> Path:
    directory = tmp_path / "revisables"
    directory.mkdir(exist_ok=True)
    text = json.dumps(document if document is not None else discrepancias_document())
    (directory / f"{INE}.geojson").write_text(text, encoding="utf-8")
    return directory


def _sidecar(pub: Path, document: object) -> None:
    path = pub / "discrepancias" / f"{INE}.geojson.procedencia.json"
    path.write_text(json.dumps(document), encoding="utf-8")


def _count(value: object) -> dict[str, object]:
    return {"revision_indicios": {"recuento": {"retirados_por_revision": value}}}


def test_sin_revisable_lee_lo_publicado_como_hoy(tmp_path: Path) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    plain = PublishedIndicioFileReader(pub).read(INE)
    assert RevisableIndicioFileReader(pub, tmp_path / "no_existe").read(INE) == plain


def test_con_las_mismas_features_lee_lo_publicado(tmp_path: Path) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    file = RevisableIndicioFileReader(pub, _revisable(tmp_path)).read(INE)
    assert file == PublishedIndicioFileReader(pub).read(INE)


def test_sin_fichero_publicado_es_none(tmp_path: Path) -> None:
    assert RevisableIndicioFileReader(tmp_path / "pub", _revisable(tmp_path)).read(INE) is None


def test_una_feature_mas_en_la_revisable_va_al_final_como_retirada(tmp_path: Path) -> None:
    pub = _published_without(tmp_path, ID_A)
    _sidecar(pub, _count(1))
    file = RevisableIndicioFileReader(pub, _revisable(tmp_path)).read(INE)
    assert file is not None
    assert [f.identifier for f in file.features] == [ID_B, ID_C, ID_D, ID_A]
    assert file.retired_by_review == frozenset({ID_A})


@pytest.mark.parametrize("sidecar", [None, {}, {"revision_indicios": {}}, _count(0)])
def test_features_de_mas_con_recuento_cero_o_ausente_es_otra_publicacion(
    tmp_path: Path, sidecar: object
) -> None:
    pub = _published_without(tmp_path, ID_A)
    if sidecar is not None:
        _sidecar(pub, sidecar)
    with pytest.raises(PublishedIndicioFileError) as error:
        RevisableIndicioFileReader(pub, _revisable(tmp_path)).read(INE)
    assert str(error.value) == REVISABLES_MISMATCH


def test_una_publicada_de_huella_distinta_es_otra_publicacion(tmp_path: Path) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    other = mutated(["features", 1, "properties", "confianza"], "alta")
    with pytest.raises(PublishedIndicioFileError) as error:
        RevisableIndicioFileReader(pub, _revisable(tmp_path, other)).read(INE)
    assert str(error.value) == REVISABLES_MISMATCH


def test_recuento_positivo_sin_revisable_falla_con_el_mensaje_fijo(tmp_path: Path) -> None:
    pub = _published_without(tmp_path, ID_A)
    _sidecar(pub, _count(1))
    with pytest.raises(PublishedIndicioFileError) as error:
        RevisableIndicioFileReader(pub, tmp_path / "no_existe").read(INE)
    assert str(error.value) == REVISABLES_MISSING


@pytest.mark.parametrize("value", ["1", -1, 1.5, True, None])
def test_un_recuento_de_otro_tipo_es_un_fallo(tmp_path: Path, value: object) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    _sidecar(pub, _count(value))
    with pytest.raises(PublishedIndicioFileError):
        RevisableIndicioFileReader(pub, tmp_path / "no_existe").read(INE)


def test_una_procedencia_ilegible_es_un_fallo_fijo(tmp_path: Path) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    (pub / "discrepancias" / f"{INE}.geojson.procedencia.json").write_text("no json")
    with pytest.raises(PublishedIndicioFileError, match="procedencia"):
        RevisableIndicioFileReader(pub, tmp_path / "x").read(INE)


def test_una_revisable_ilegible_es_un_fallo_fijo(tmp_path: Path) -> None:
    pub = write_published(tmp_path / "pub", with_vias=False)
    directory = tmp_path / "revisables"
    directory.mkdir()
    (directory / f"{INE}.geojson").write_text("no json")
    with pytest.raises(PublishedIndicioFileError, match="revisable"):
        RevisableIndicioFileReader(pub, directory).read(INE)
