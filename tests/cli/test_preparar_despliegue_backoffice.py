"""Tests del adapter de estado y del directorio de despliegue de `preparar-despliegue-backoffice`
(historia #651). El comando entero lo cubre `tests/acceptance/test_historia_651.py`."""

from pathlib import Path

import pytest

from parcel_intel.adapters.backoffice_release import JsonReleaseStateFile
from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.backoffice_release import ReleaseStateError
from tests.fixtures.backoffice.preparar import WORKER, clear_env


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def test_estado_inexistente_es_none_y_json_roto_falla(tmp_path: Path) -> None:
    assert JsonReleaseStateFile(tmp_path / "no.json").read() is None
    broken = tmp_path / "roto.json"
    broken.write_text("{SECRETO", encoding="utf-8")
    with pytest.raises(ReleaseStateError) as error:
        JsonReleaseStateFile(broken).read()
    assert "SECRETO" not in str(error.value)
    broken.write_text("[1]", encoding="utf-8")
    with pytest.raises(ReleaseStateError):
        JsonReleaseStateFile(broken).read()
    broken.write_text('{"a": 1}', encoding="utf-8")
    assert JsonReleaseStateFile(broken).read() == {"a": 1}


def test_municipios_con_indice_ordenados_y_directorio_ausente(tmp_path: Path) -> None:
    packages = tmp_path / "paquetes"
    directory = FileBackofficeDeploymentDirectory(packages, WORKER, tmp_path / "out")
    assert directory.package_municipalities() == ()
    for code in ("28052", "28043"):
        (packages / code).mkdir(parents=True)
        (packages / code / "indice.json").write_text("{}", encoding="utf-8")
    (packages / "28001").mkdir()  # sin índice
    (packages / "otro").mkdir()
    (packages / "otro" / "indice.json").write_text("{}", encoding="utf-8")
    assert directory.package_municipalities() == ("28043", "28052")
    assert directory.assembled_file_digests() == ()


def test_el_comando_no_tiene_guarda_de_entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    """Con `CI` definida el comando no se niega por la guarda: la negativa es de uso."""
    monkeypatch.setenv("CI", "true")
    args = cli._build_parser().parse_args(["preparar-despliegue-backoffice"])
    assert args.func(args) == 1
