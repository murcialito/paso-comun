"""Historia #962: lista local de descargas manuales pendientes por municipio."""

import re
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli

pytestmark = pytest.mark.acceptance


def _run(tmp_path: Path, *extra: str) -> str:
    raw = tmp_path / "raw"
    out = tmp_path / "salida" / "descargas_pendientes.md"
    argv = ["descargas-pendientes", "--raw", str(raw), "--salida", str(out), *extra]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    return out.read_text(encoding="utf-8")


def _raw(tmp_path: Path) -> Path:
    shape = tmp_path / "raw" / "catastro_shapefile"
    shape.mkdir(parents=True)
    (shape / "a.zip").write_bytes(b"x")
    hist = tmp_path / "raw" / "catastro_historico" / "28043"
    hist.mkdir(parents=True)
    (hist / "h.pdf").write_bytes(b"x")
    return tmp_path


def test_ca1_estado_por_fuente(tmp_path: Path) -> None:
    """Para cada municipio y fuente manual, `esta`, `falta` u `opcional-falta` con la fecha."""
    text = _run(_raw(tmp_path))
    assert "`esta` (copia del " in text
    assert "`opcional-falta`" in text
    empty = _run(tmp_path / "vacio")
    assert "`falta`" in empty


def test_ca2_enlace_ruta_y_bloqueo(tmp_path: Path) -> None:
    """Cada línea trae enlace, ruta bajo data/raw/ y si bloquea."""
    text = _run(tmp_path)
    assert text.count("- Descarga: https://") == text.count("## ")
    assert text.count("- Destino: `data/raw/") == text.count("## ")
    assert text.count("- Bloquea: ") == text.count("## ")


def test_ca3_ambito_y_acotado(tmp_path: Path) -> None:
    """Ámbito: piloto + lote de #961, con INE y nombre; `--municipios` acota."""
    text = _run(tmp_path)
    for token in (
        "28040 Ciempozuelos",
        "28147 Titulcia",
        "28091 Morata de Tajuña",
        "28043 Colmenar",
    ):
        assert token in text
    narrow = _run(tmp_path, "--municipios", "28043")
    assert "28040" not in narrow and "28043 Colmenar de Oreja" in narrow


def test_ca4_fuentes_por_provincia_y_hoja_una_vez(tmp_path: Path) -> None:
    """Shapefile y MDT02 se listan una vez, con los municipios a los que sirven."""
    text = _run(tmp_path)
    assert text.count("## Shapefile provincial del Catastro") == 1
    assert text.count("## MDT02 del LiDAR (CNIG)") == 1
    block = text.split("## Shapefile provincial del Catastro")[1].split("## ")[0]
    assert "28043 Colmenar de Oreja" in block and "28180" in block


def test_ca5_solo_lee_raw_y_escribe_el_md(tmp_path: Path) -> None:
    """Solo lee data/raw y escribe el .md: no hay otros ficheros nuevos."""
    base = _raw(tmp_path)
    before = {p for p in base.rglob("*") if p.is_file()}
    _run(base)
    after = {p for p in base.rglob("*") if p.is_file()}
    assert after - before == {base / "salida" / "descargas_pendientes.md"}
    source = Path(cli.__file__).read_text(encoding="utf-8")
    block = source.split("def _descargas_pendientes")[1].split('"""')[2].split("\ndef ")[0]
    assert "requests" not in block and "site/" not in block and "curated" not in block


def test_ca6_sin_referencias_catastrales_ni_personas(tmp_path: Path) -> None:
    """Solo nombres de producto, hojas y municipios; ninguna referencia catastral."""
    text = _run(_raw(tmp_path))
    assert not re.search(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\b", text)
    assert not re.search(r"\b\d{14}[A-Z]{2}\b", text)


def test_ca7_determinista(tmp_path: Path) -> None:
    """Dos ejecuciones sobre el mismo disco dan el mismo contenido."""
    base = _raw(tmp_path)
    assert _run(base) == _run(base)


def test_ca8_documentado() -> None:
    """comandos.md documenta el comando y REGISTRY.md apunta a él."""
    root = Path(__file__).resolve().parents[2]
    assert "descargas-pendientes" in (root / "docs" / "comandos.md").read_text(encoding="utf-8")
    registry = (root / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    assert "descargas-pendientes" in registry
