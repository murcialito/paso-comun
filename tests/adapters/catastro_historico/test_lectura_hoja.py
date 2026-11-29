"""Pruebas unitarias de la lectura de una hoja de renovación (historia #307, ADR 0074)."""

import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.catastro_historico.pdf import extract_jpeg
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.ports.errors import (
    RawImageMismatchError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
)
from tests.fixtures.catastro_historico_cuadricula import generar

FIXTURE = Path(generar.__file__).parent
TRUTH = json.loads((FIXTURE / "verdad.json").read_text(encoding="utf-8"))
SHEET = TRUTH["hojas"]["recta"]


def _jpeg() -> bytes:
    return generar.encode_jpeg(generar.render(generar.GEOMETRIES[0])[:100, :150])


def test_pdf_cifrado_se_rechaza() -> None:
    pdf = generar.build_pdf([generar.ImageSpec(_jpeg(), 150, 100)], encrypt=True)
    with pytest.raises(SheetPdfFormatError, match="cifrado"):
        extract_jpeg(pdf)


def test_fichero_que_no_es_pdf_se_rechaza() -> None:
    with pytest.raises(SheetPdfFormatError, match="no es un PDF"):
        extract_jpeg(b"\xff\xd8\xff\xe0 no soy un pdf")


def test_longitud_indirecta_de_dos_cifras_no_se_lee_como_directa() -> None:
    """`/Length 66 0 R` no es la longitud 6."""
    jpeg = _jpeg()
    spec = generar.ImageSpec(jpeg, 150, 100, length_mode="indirect")
    pdf = generar.build_pdf([spec])
    assert b"/Length 7 0 R" in pdf or b"/Length 6 0 R" in pdf or b" 0 R >>" in pdf
    assert extract_jpeg(pdf).data == jpeg


def test_rotate_se_normaliza_a_0_90_180_270() -> None:
    jpeg = _jpeg()
    for raw, expected in ((0, 0), (90, 90), (270, 270), (-90, 270), (450, 90)):
        pdf = generar.build_pdf([generar.ImageSpec(jpeg, 150, 100)], rotate=raw)
        assert extract_jpeg(pdf).page_rotate == expected


def test_jpeg_truncado_se_rechaza() -> None:
    jpeg = _jpeg()[:-200]
    pdf = generar.build_pdf([generar.ImageSpec(jpeg, 150, 100)])
    with pytest.raises(SheetPdfFormatError, match="JPEG completo"):
        extract_jpeg(pdf)


def test_raster_falta_el_pdf(tmp_path: Path) -> None:
    adapter = PdfSheetRasterAdapter(tmp_path)
    with pytest.raises(SheetSourceUnavailableError):
        adapter.open("28043/no_existe.pdf", "0" * 64, "0" * 64)


@pytest.mark.parametrize("path", ["../fuera.pdf", "/etc/passwd", ""])
def test_raster_rechaza_rutas_fuera_de_la_raiz(tmp_path: Path, path: str) -> None:
    adapter = PdfSheetRasterAdapter(tmp_path)
    with pytest.raises(SheetSourceUnavailableError) as error:
        adapter.open(path, "0" * 64, "0" * 64)
    assert path not in str(error.value) or path == ""


def test_raster_comprueba_los_sha256() -> None:
    adapter = PdfSheetRasterAdapter(FIXTURE)
    with pytest.raises(RawImageMismatchError, match="PDF"):
        adapter.open(SHEET["pdf"], "0" * 64, SHEET["imagen_sha256"])
    with pytest.raises(RawImageMismatchError, match="imagen"):
        adapter.open(SHEET["pdf"], SHEET["pdf_sha256"], "0" * 64)


def test_raster_informa_de_la_imagen() -> None:
    raster = PdfSheetRasterAdapter(FIXTURE).open(
        SHEET["pdf"], SHEET["pdf_sha256"], SHEET["imagen_sha256"]
    )
    info = raster.info
    assert (info.width_px, info.height_px) == (3200, 2400)
    assert info.jpeg_dpi == (200.0, 200.0)
    assert info.page_rotate == 0
    pdf_bytes = (FIXTURE / SHEET["pdf"]).read_bytes()
    assert hashlib.sha256(pdf_bytes).hexdigest() == info.pdf_sha256
