"""Tests del caso de uso `UploadInfrastructureCrossingsUseCase` (historia #748) con dobles."""

from pathlib import Path

import pytest

from parcel_intel.adapters.infrastructure_crossing_files.json_reader import (
    JsonInfrastructureCrossingReader,
)
from parcel_intel.application.upload_infrastructure_crossings import (
    UploadInfrastructureCrossingsUseCase,
)
from parcel_intel.ports.errors import PrivateDataUnavailable
from tests.acceptance.test_historia_748 import _write
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.subir import COMMIT, TODAY

REPO_URL = "https://github.com/murcialito/paso-comun"


def _use_case(root: Path, work: Path, publisher: FakePrivateDataPublisher):  # type: ignore[no-untyped-def]
    return UploadInfrastructureCrossingsUseCase(
        JsonInfrastructureCrossingReader(root), publisher, root, work
    )


def _run(use_case, *codes: str):  # type: ignore[no-untyped-def]
    return use_case.execute(codes, day=TODAY, commit=COMMIT, repository_url=REPO_URL)


def test_cambio_de_contenido_sustituye_la_entrada_vigente(tmp_path: Path) -> None:
    publisher = FakePrivateDataPublisher()
    root = tmp_path / "c"
    _write(root)
    use_case = _use_case(root, tmp_path / "w", publisher)
    assert _run(use_case, INE)[0].status == "subido"
    _write(root, length=55.0)
    result = _run(use_case, INE)[0]
    assert result.status == "subido"
    assert publisher.catalog is not None
    assert publisher.catalog.count(b"sustituido_por") == 1


def test_catalogo_ilegible_es_fallo_de_texto_fijo(tmp_path: Path) -> None:
    publisher = FakePrivateDataPublisher(catalog=b"no es json")
    root = tmp_path / "c"
    _write(root)
    result = _run(_use_case(root, tmp_path / "w", publisher), INE)[0]
    assert (result.status, result.reason) == ("fallo", "el catálogo del repo privado no es válido")
    assert publisher.calls == ["catalog_blob"]


def test_sin_acceso_corta_el_lote(tmp_path: Path) -> None:
    root = tmp_path / "c"
    _write(root)
    use_case = _use_case(root, tmp_path / "w", FakePrivateDataPublisher(unavailable=True))
    with pytest.raises(PrivateDataUnavailable):
        _run(use_case, INE)
