"""`FrameFitFiles` y `PillowFrameEvidenceRenderer` (historia #627)."""

import io
from pathlib import Path

import pytest
from PIL import Image

from parcel_intel.adapters.historic_frame_files.fit_writer import (
    FrameFitFiles,
    PillowFrameEvidenceRenderer,
)
from parcel_intel.ports.errors import HistoricFrameFileError


def _png(width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", (width, height), (90, 120, 150, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


def _rgb(image: Image.Image, x: int, y: int) -> tuple[int, int, int]:
    pixel = image.getpixel((x, y))
    assert isinstance(pixel, tuple)
    return int(pixel[0]), int(pixel[1]), int(pixel[2])


def test_render_reduce_a_1600_px_en_gris_sin_exif_y_dibuja_el_trazado() -> None:
    renderer = PillowFrameEvidenceRenderer()
    jpeg = renderer.render(_png(3000, 2000), [[(300.0, 1000.0), (2700.0, 1000.0)]], 20.0)
    image = Image.open(io.BytesIO(jpeg))
    assert image.format == "JPEG" and image.size == (1600, 1067)
    assert image.getexif() == {}
    rgb = image.convert("RGB")
    red, green, _blue = _rgb(rgb, 800, 533)
    assert red > 200 and green < 90  # trazado
    r, g, b = _rgb(rgb, 100, 50)
    assert abs(r - g) < 3 and abs(g - b) < 3  # el recorte va en gris
    assert renderer.render(_png(3000, 2000), [[(300.0, 1000.0), (2700.0, 1000.0)]], 20.0) == jpeg


def test_render_no_amplia_un_recorte_pequeno_y_rechaza_lo_que_no_es_imagen() -> None:
    jpeg = PillowFrameEvidenceRenderer().render(_png(100, 80), [[(10.0, 10.0), (90.0, 60.0)]], 2.0)
    assert Image.open(io.BytesIO(jpeg)).size == (100, 80)
    with pytest.raises(HistoricFrameFileError):
        PillowFrameEvidenceRenderer().render(b"no es un png", [], 1.0)


def test_el_escritor_deja_encaje_y_evidencia_y_retira_la_evidencia_vieja(tmp_path: Path) -> None:
    sink = FrameFitFiles(tmp_path / "derivado")
    path = sink.write("28043", "abc-nacional", '{"a": 1}\n', b"jpeg")
    assert path == tmp_path / "derivado" / "28043" / "encajes" / "abc-nacional.encaje.json"
    assert (path.parent / "abc-nacional.evidencia.jpg").read_bytes() == b"jpeg"
    sink.write("28043", "abc-nacional", '{"a": 2}\n', None)
    assert not (path.parent / "abc-nacional.evidencia.jpg").exists()
    assert not list(path.parent.glob("*.tmp"))


def test_el_escritor_rechaza_referencias_catastrales_y_destinos_prohibidos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = FrameFitFiles(tmp_path / "derivado")
    with pytest.raises(HistoricFrameFileError, match="referencia catastral"):
        sink.write("28043", "k", '{"r": "0000000AB0000A0001XX"}', None)
    monkeypatch.chdir(tmp_path)
    for bad in ("site", "curated/x"):
        with pytest.raises(HistoricFrameFileError, match="internos"):
            FrameFitFiles(Path(bad))
