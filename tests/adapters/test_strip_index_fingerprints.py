"""Lector de huellas del índice de paquetes de franjas (historia #775)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.strip_index_fingerprints import StripIndexFingerprints
from parcel_intel.ports.errors import StripFingerprintFileError

ID = "estrechamiento_via_pecuaria/2804301"
SECRET = "CENTINELA"


def _write(directory: Path, document: object) -> None:
    (directory / "28043").mkdir(parents=True)
    (directory / "28043" / "indice.json").write_text(json.dumps(document), encoding="utf-8")


def _entry(sha: str = "b" * 64) -> dict[str, object]:
    return {
        "franja_id": ID,
        "senal": ID.split("/")[0],
        "pieza": "2804301",
        "nombre": "Cañada",
        "confianza": "alta",
        "fraccion_afectada": 0.5,
        "franja_sha256": sha,
        "fichero": f"{ID}.json",
    }


def test_lee_las_huellas_por_franja(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {"esquema": "indice_paquetes_franjas@1", "municipio": "28043", "franjas": [_entry()]},
    )
    assert StripIndexFingerprints(tmp_path).fingerprints("28043") == {ID: "b" * 64}


def test_sin_indice_da_none(tmp_path: Path) -> None:
    assert StripIndexFingerprints(tmp_path).fingerprints("28043") is None


def test_un_indice_con_otro_esquema_falla_sin_repetir_valores(tmp_path: Path) -> None:
    _write(tmp_path, {"esquema": SECRET, "municipio": "28043", "franjas": [_entry()]})
    with pytest.raises(StripFingerprintFileError) as error:
        StripIndexFingerprints(tmp_path).fingerprints("28043")
    assert SECRET not in str(error.value)
