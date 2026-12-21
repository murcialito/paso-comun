"""Historia #876: el control de peso mide gzip y la vista amplia."""

import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def _load() -> Any:
    spec = importlib.util.spec_from_file_location(
        "comprobar_peso_sitio_876", ROOT / "scripts" / "comprobar_peso_sitio.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


peso = _load()


def _rand(site: Path, rel: str, size: int) -> None:
    path = site / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))


def test_ca1_calcula_e_imprime_gzip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Calcula también el tamaño gzip (nivel 6) de cada GeoJSON y de cada pantalla."""
    _rand(tmp_path, "datos/camino_actual/28001.geojson", 5000)
    assert peso.main(str(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "datos/camino_actual/28001.geojson: disco=5000 gzip=" in out
    assert "pantalla 28001: disco=5000 gzip=" in out


def test_ca2_dos_juegos_de_umbrales(tmp_path: Path) -> None:
    """Red: 1 MB fichero, 3 MB pantalla, 15 MB sitio; disco: 3 MB y 8 MB. Nombra cuál."""
    assert (peso.MAX_GEOJSON_GZIP, peso.MAX_SCREEN_GZIP, peso.MAX_SITE_GZIP) == (
        1_000_000,
        3_000_000,
        15_000_000,
    )
    assert (peso.MAX_GEOJSON_BYTES, peso.MAX_SCREEN_BYTES) == (3_000_000, 8_000_000)
    _rand(tmp_path, "datos/camino_actual/28001.geojson", 1_100_000)
    errors = peso.comprobar(tmp_path)
    assert any("28001.geojson" in e and "(red)" in e for e in errors)
    for i in range(16):
        _rand(tmp_path, f"vendor/f{i}.bin", 1_000_000)
    assert any("en total" in e and "(red)" in e for e in peso.comprobar(tmp_path))


def test_ca3_vista_amplia(tmp_path: Path) -> None:
    """Suma camino_actual y discrepancias de los N municipios más pesados; falla >3 MB gzip."""
    for ine in ("28001", "28002", "28003"):
        _rand(tmp_path, f"datos/camino_actual/{ine}.geojson", 700_000)
        _rand(tmp_path, f"datos/discrepancias/{ine}.geojson", 400_000)
    (tmp_path / "config.js").write_text("export const C = { maxMunicipios: 3 };\n")
    assert any("vista amplia" in e for e in peso.comprobar(tmp_path))
    assert peso.comprobar(tmp_path, max_municipios=2) == []


def test_ca4_doble_de_municipios_en_verde(tmp_path: Path) -> None:
    """Con el doble de municipios que hoy, el script sigue en verde."""
    for i in range(14):
        ine = f"280{i:02d}"
        _rand(tmp_path, f"datos/camino_actual/{ine}.geojson", 60_000)
        _rand(tmp_path, f"datos/discrepancias/{ine}.geojson", 20_000)
        _rand(tmp_path, f"datos/cauces/{ine}.geojson", 150_000)
    assert peso.comprobar(tmp_path, max_municipios=7) == []


def test_ca5_aviso_nombra_los_dos_umbrales() -> None:
    """El docstring y el aviso nombran los dos umbrales."""
    doc = peso.__doc__
    assert "gzip" in doc and "disco" in doc and "pmtiles" in doc
