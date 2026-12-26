"""Lectura y armado del mapa `traslados_tanda.json` en el directorio de despliegue (#1044)."""

from pathlib import Path

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.domain.tanda_transfer import TANDA_TRANSFER_FILE_NAME
from tests.fixtures import traslados_tanda as fx
from tests.infra.nodo_revision import WORKER


def _directory(tmp_path: Path) -> FileBackofficeDeploymentDirectory:
    return FileBackofficeDeploymentDirectory(
        tmp_path / "p",
        WORKER,
        tmp_path / "out",
        tmp_path / "i",
        review_indicio_packages_dir=tmp_path / "r",
    )


def test_el_mapa_no_cuenta_como_paquete(tmp_path: Path) -> None:
    folder = fx.write(tmp_path / "r", fx.new_tramos(), fx.NEW_CRITERION)
    (folder / TANDA_TRANSFER_FILE_NAME).write_text('{"a": 1}', encoding="utf-8")
    files = _directory(tmp_path).read_review_indicio_packages(fx.INE)
    assert files is not None
    assert TANDA_TRANSFER_FILE_NAME not in files.documents
    assert TANDA_TRANSFER_FILE_NAME not in files.sizes
    assert (files.tanda_transfers_state, files.tanda_transfers_size) == ("legible", 8)
    assert files.tanda_transfers == {"a": 1}


def test_mapa_ilegible_y_ausente(tmp_path: Path) -> None:
    folder = fx.write(tmp_path / "r", fx.new_tramos(), fx.NEW_CRITERION)
    directory = _directory(tmp_path)
    absent = directory.read_review_indicio_packages(fx.INE)
    assert absent is not None and absent.tanda_transfers_state == "ausente"
    (folder / TANDA_TRANSFER_FILE_NAME).write_text("{no", encoding="utf-8")
    broken = directory.read_review_indicio_packages(fx.INE)
    assert broken is not None
    assert (broken.tanda_transfers, broken.tanda_transfers_state) == (None, "ilegible")
