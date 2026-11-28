"""`CachedComparisonImageReader` (historia #193): solo lectura de la caché cruda."""

import dataclasses
import hashlib
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import CachedComparisonImageReader
from parcel_intel.domain.comparison_image import ComparisonImage
from parcel_intel.ports.errors import ComparisonImageUnavailableError
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion

CANDIDATE = generar.candidates()["aprobado"]


def _setup(tmp_path: Path) -> tuple[ComparisonImage, Path]:
    comparison, contents = comparacion.comparison_for(CANDIDATE)
    comparacion.write_cache(tmp_path, contents)
    return comparison.windows[0].images[0], tmp_path


def _files(image: ComparisonImage, cache: Path) -> tuple[Path, Path]:
    key = hashlib.sha256(image.provenance.url.encode()).hexdigest()
    return cache / key[:2] / f"{key}.body", cache / key[:2] / f"{key}.json"


def test_devuelve_los_bytes_si_todo_coincide(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    content = CachedComparisonImageReader(cache).get_bytes(image)
    assert hashlib.sha256(content).hexdigest() == image.sha256


@pytest.mark.parametrize("missing", [0, 1])
def test_falta_cuerpo_o_sidecar(tmp_path: Path, missing: int) -> None:
    image, cache = _setup(tmp_path)
    _files(image, cache)[missing].unlink()
    with pytest.raises(ComparisonImageUnavailableError, match=image.slot):
        CachedComparisonImageReader(cache).get_bytes(image)


def test_sha256_del_manifiesto_distinto(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    other = dataclasses.replace(image, sha256="0" * 64)
    with pytest.raises(ComparisonImageUnavailableError, match="sha256"):
        CachedComparisonImageReader(cache).get_bytes(other)


def test_cuerpo_corrupto_respecto_al_sidecar(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    _files(image, cache)[0].write_bytes(b"\xff\xd8\xff otro")
    with pytest.raises(ComparisonImageUnavailableError, match="corrupta"):
        CachedComparisonImageReader(cache).get_bytes(image)


def test_sidecar_ilegible(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    _files(image, cache)[1].write_text("no es json", encoding="utf-8")
    with pytest.raises(ComparisonImageUnavailableError, match="legible"):
        CachedComparisonImageReader(cache).get_bytes(image)


def test_tamano_distinto(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    other = dataclasses.replace(image, byte_size=image.byte_size + 1)
    with pytest.raises(ComparisonImageUnavailableError, match="tamaño"):
        CachedComparisonImageReader(cache).get_bytes(other)


def test_no_jpeg(tmp_path: Path) -> None:
    image, cache = _setup(tmp_path)
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 20
    body, sidecar = _files(image, cache)
    body.write_bytes(png)
    sidecar.write_text(f'{{"sha256": "{hashlib.sha256(png).hexdigest()}"}}', encoding="utf-8")
    other = dataclasses.replace(image, sha256=hashlib.sha256(png).hexdigest(), byte_size=len(png))
    with pytest.raises(ComparisonImageUnavailableError, match="JPEG"):
        CachedComparisonImageReader(cache).get_bytes(other)
