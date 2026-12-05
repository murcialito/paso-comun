"""Sink de los paquetes de indicios (historia #563)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.domain.indicio_package import (
    INDICIO_PACKAGE_MAX_BYTES,
    build_indicio_index,
    build_indicio_package,
    reviewable_indicios,
)
from parcel_intel.ports.errors import IndicioPackageRejectedError
from tests.fixtures.backoffice_indicios.generar import ID_A, INE, write_published


def _documents(tmp_path: Path) -> dict[str, dict[str, object]]:
    write_published(tmp_path / "pub", with_vias=False)
    file = PublishedIndicioFileReader(tmp_path / "pub").read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    entorno = {"vias_pecuarias": block, "camino_actual": block}
    documents = {f"{i.tramo_id}.json": build_indicio_package(file, i, entorno) for i in items}
    documents["indice.json"] = build_indicio_index(file, items)
    return documents


def _tree(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_escribe_reproducible_y_sustituye_el_directorio(tmp_path: Path) -> None:
    out = tmp_path / "out"
    sink = JsonIndicioPackageSink(out)
    written = sink.write(INE, _documents(tmp_path))
    first = _tree(out / INE)
    assert written.files == 5 and written.directory == INE
    assert written.size_bytes == sum(len(v) for v in first.values())
    (out / INE / "viejo.json").write_text("{}", encoding="utf-8")
    sink.write(INE, _documents(tmp_path))
    assert _tree(out / INE) == first
    assert not (out / ".preparacion").exists()


def test_la_barrera_impide_escribir_y_deja_lo_anterior(tmp_path: Path) -> None:
    out = tmp_path / "out"
    sink = JsonIndicioPackageSink(out)
    sink.write(INE, _documents(tmp_path))
    before = _tree(out / INE)
    documents = _documents(tmp_path)
    documents[f"{ID_A}.json"]["record_id"] = "VALOR-SECRETO"
    with pytest.raises(IndicioPackageRejectedError) as error:
        sink.write(INE, documents)
    assert any("record_id" in p for p in error.value.problems)
    assert "VALOR-SECRETO" not in str(error.value)
    assert _tree(out / INE) == before


def test_tope_de_bytes(tmp_path: Path) -> None:
    documents = _documents(tmp_path)
    documents[f"{ID_A}.json"]["nombre_municipio"] = "x" * (INDICIO_PACKAGE_MAX_BYTES + 1)
    with pytest.raises(IndicioPackageRejectedError, match="por encima del tope"):
        JsonIndicioPackageSink(tmp_path / "out").write(INE, documents)
    assert not (tmp_path / "out" / INE).exists()


def test_nombre_de_fichero_no_valido(tmp_path: Path) -> None:
    documents = _documents(tmp_path)
    documents["../fuera.json"] = documents.pop(f"{ID_A}.json")
    with pytest.raises(IndicioPackageRejectedError, match="nombre de fichero no válido"):
        JsonIndicioPackageSink(tmp_path / "out").write(INE, documents)


def test_nunca_bajo_site() -> None:
    with pytest.raises(ValueError, match="site/"):
        JsonIndicioPackageSink(Path("site/datos/paquetes"))


def test_el_json_es_compacto_y_con_salto_final(tmp_path: Path) -> None:
    JsonIndicioPackageSink(tmp_path / "out").write(INE, _documents(tmp_path))
    text = (tmp_path / "out" / INE / "indice.json").read_text(encoding="utf-8")
    assert text.endswith("\n") and ": " not in text.split('"nombre_municipio"')[0]
    assert json.loads(text)["esquema"] == "indice_paquetes_indicios@1"
