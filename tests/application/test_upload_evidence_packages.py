"""Tests del caso de uso `UploadEvidencePackagesUseCase` (historia #652) con dobles."""

from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.adapters.private_data.package_archive import ReproducibleTarArchiver
from parcel_intel.application.assemble_backoffice_deployment import candidate_package_problems
from parcel_intel.application.upload_evidence_packages import UploadEvidencePackagesUseCase
from parcel_intel.ports.errors import PrivateDataUnavailable
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.subir import COMMIT, TODAY, ready

REPO_URL = "https://github.com/murcialito/paso-comun"


def _use_case(
    packages: Path, work: Path, publisher: FakePrivateDataPublisher
) -> UploadEvidencePackagesUseCase:
    return UploadEvidencePackagesUseCase(
        directory=FileBackofficeDeploymentDirectory(packages, work / "w", work / "o"),
        archiver=ReproducibleTarArchiver(),
        publisher=publisher,
        packages_root=packages,
        work_dir=work,
    )


def _run(use_case: UploadEvidencePackagesUseCase, *codes: str, day: date = TODAY):  # type: ignore[no-untyped-def]
    return use_case.execute(codes, day=day, commit=COMMIT, repository_url=REPO_URL)


def test_directorio_ausente_falla_sin_llamar_al_publicador(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    publisher = FakePrivateDataPublisher()
    (result,) = _run(_use_case(tmp_path / "nada", tmp_path / "work", publisher), INE)
    assert result.status == "fallo" and result.reason == "no hay directorio de paquetes"
    assert publisher.calls == []


def test_subido_y_despues_sin_cambios_aunque_cambie_la_fecha(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    packages = ready(capsys, tmp_path)
    publisher = FakePrivateDataPublisher()
    (first,) = _run(_use_case(packages, tmp_path / "w1", publisher), INE)
    assert first.status == "subido" and first.packages > 0
    (again,) = _run(_use_case(packages, tmp_path / "w2", publisher), INE, day=date(2027, 1, 1))
    assert again.status == "sin_cambios" and again.entry_id == first.entry_id
    assert publisher.calls.count("release") == 1


def test_sin_acceso_corta_el_lote(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    packages = ready(capsys, tmp_path)
    publisher = FakePrivateDataPublisher(unavailable=True)
    with pytest.raises(PrivateDataUnavailable):
        _run(_use_case(packages, tmp_path / "w", publisher), INE)


def test_catalogo_ilegible_es_fallo_de_texto_fijo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    packages = ready(capsys, tmp_path)
    publisher = FakePrivateDataPublisher(catalog=b"{SECRETO")
    (result,) = _run(_use_case(packages, tmp_path / "w", publisher), INE)
    assert result.status == "fallo" and "SECRETO" not in result.reason
    assert publisher.calls == ["catalog_blob"]


def test_la_barrera_es_la_misma_que_la_del_armado(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """`candidate_package_problems` conserva los mensajes del armado (lección de #566)."""
    packages = ready(capsys, tmp_path)
    directory = FileBackofficeDeploymentDirectory(packages, tmp_path / "w", tmp_path / "o")
    files = directory.read_packages(INE)
    assert files is not None and candidate_package_problems(INE, files) == []
    (packages / INE / "indice.json").unlink()
    broken = directory.read_packages(INE)
    assert broken is not None
    assert candidate_package_problems(INE, broken) == [
        f"{INE}/indice.json: falta o no es un JSON legible"
    ]
