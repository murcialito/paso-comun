"""Extracción de la imagen de una página de un PDF multipágina (historia #537)."""

import zlib
from collections.abc import Callable

import pytest

from parcel_intel.adapters.cartografia_historica.pdf_page import extract_page_jpeg
from parcel_intel.ports.errors import SheetPdfFormatError
from tests.fixtures.cartografia_historica.generar import (
    PageSpec,
    build_multipage_pdf,
    three_page_pdf,
    tiny_jpeg,
)
from tests.fixtures.catastro_historico_cuadricula.generar import ImageSpec


def test_cada_pagina_da_su_jpeg_tal_cual() -> None:
    pdf, jpegs = three_page_pdf()
    for page, jpeg in enumerate(jpegs, start=1):
        result = extract_page_jpeg(pdf, page)
        assert result.data == jpeg
        assert result.page_rotate == (90 * (page - 1)) % 360


@pytest.mark.parametrize("page", [0, -1, 4, True, 1.5, "2"])
def test_pagina_invalida_o_fuera_de_rango(page: object) -> None:
    pdf, _ = three_page_pdf()
    with pytest.raises(SheetPdfFormatError) as error:
        extract_page_jpeg(pdf, page)  # type: ignore[arg-type]
    assert "página" in str(error.value)


def test_no_es_pdf_o_cifrado() -> None:
    with pytest.raises(SheetPdfFormatError, match="no es un PDF"):
        extract_page_jpeg(b"hola", 1)
    pdf = build_multipage_pdf([PageSpec((ImageSpec(tiny_jpeg(1), 24, 16),))], encrypt=True)
    with pytest.raises(SheetPdfFormatError, match="cifrado"):
        extract_page_jpeg(pdf, 1)


def test_sin_arbol_de_paginas() -> None:
    with pytest.raises(SheetPdfFormatError, match="árbol de páginas"):
        extract_page_jpeg(b"%PDF-1.4\n1 0 obj\n<< /Foo 1 >>\nendobj\n", 1)


def test_pagina_sin_imagen_o_con_varias() -> None:
    jpeg = tiny_jpeg(1)
    image = ImageSpec(jpeg, 24, 16)
    pdf = build_multipage_pdf([PageSpec(()), PageSpec((image, ImageSpec(tiny_jpeg(2), 24, 16)))])
    with pytest.raises(SheetPdfFormatError, match="ninguna imagen"):
        extract_page_jpeg(pdf, 1)
    with pytest.raises(SheetPdfFormatError, match="2 imágenes"):
        extract_page_jpeg(pdf, 2)


@pytest.mark.parametrize(
    ("spec", "motive"),
    [
        (ImageSpec(tiny_jpeg(1), 24, 16, filter="/JPXDecode"), "JPXDecode"),
        (ImageSpec(tiny_jpeg(1), 24, 16, filter="[/FlateDecode /DCTDecode]"), "encadena"),
        (ImageSpec(tiny_jpeg(1), 24, 16, extra="/Decode [1 0]"), "/Decode"),
        (ImageSpec(tiny_jpeg(1), 24, 16, filter="/FlateDecode"), "DCTDecode"),
    ],
)
def test_imagen_no_admitida(spec: ImageSpec, motive: str) -> None:
    with pytest.raises(SheetPdfFormatError, match=motive):
        extract_page_jpeg(build_multipage_pdf([PageSpec((spec,))]), 1)


def test_recursos_heredados_del_nodo_de_paginas() -> None:
    jpeg = tiny_jpeg(3)
    pdf = build_multipage_pdf([PageSpec((ImageSpec(jpeg, 24, 16),), inherit_resources=True)])
    assert extract_page_jpeg(pdf, 1).data == jpeg


def test_xobject_de_formulario_se_rechaza() -> None:
    pdf = build_multipage_pdf([PageSpec((ImageSpec(tiny_jpeg(1), 24, 16),), form_xobject=True)])
    with pytest.raises(SheetPdfFormatError, match="formulario"):
        extract_page_jpeg(pdf, 1)


def _pdf_con_objstm(
    *,
    members: list[tuple[int, bytes]] | None = None,
    filter_entry: bytes = b"/Filter /FlateDecode",
    n_delta: int = 0,
    mutate: Callable[[bytes], bytes] = lambda raw: raw,
    loose_page: bytes | None = None,
) -> tuple[bytes, bytes]:
    """PDF sintético: catálogo, nodo de páginas y página dentro de un ObjStm; la imagen suelta."""
    jpeg = tiny_jpeg(5)
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Rotate 90 "
        b"/Resources << /XObject << /Im0 4 0 R >> >> >>"
    )
    members = members or [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, page),
    ]
    header = b""
    body = b""
    for number, text in members:
        header += b"%d %d " % (number, len(body))
        body += text + b"\n"
    raw = mutate(zlib.compress(header + body))
    first = len(header)
    image = (
        b"<< /Type /XObject /Subtype /Image /Width 24 /Height 16 /ColorSpace /DeviceRGB "
        b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n"
        % len(jpeg)
        + jpeg
        + b"\nendstream"
    )
    pdf = (
        b"%PDF-1.5\n4 0 obj\n"
        + image
        + b"\nendobj\n"
        + (b"3 0 obj\n" + loose_page + b"\nendobj\n" if loose_page else b"")
        + b"7 0 obj\n<< /Type /ObjStm /N %d /First %d " % (len(members) + n_delta, first)
        + filter_entry
        + b" /Length %d >>\nstream\n" % len(raw)
        + raw
        + b"\nendstream\nendobj\n"
    )
    return pdf, jpeg


def test_flujo_de_objetos_con_catalogo_y_paginas_dentro() -> None:
    pdf, jpeg = _pdf_con_objstm()
    result = extract_page_jpeg(pdf, 1)
    assert result.data == jpeg
    assert result.page_rotate == 90


def test_objeto_suelto_manda_sobre_el_del_flujo_de_objetos() -> None:
    loose = (
        b"<< /Type /Page /Parent 2 0 R /Rotate 270 /Resources << /XObject << /Im0 4 0 R >> >> >>"
    )
    pdf, _ = _pdf_con_objstm(loose_page=loose)
    assert extract_page_jpeg(pdf, 1).page_rotate == 270


@pytest.mark.parametrize(
    "filter_entry",
    [
        b"/Filter /LZWDecode",
        b"/Filter [/ASCII85Decode /FlateDecode]",
        b"/Filter /FlateDecode /DecodeParms << /Predictor 12 /Columns 4 >>",
        b"",
    ],
)
def test_flujo_de_objetos_con_filtro_no_admitido(filter_entry: bytes) -> None:
    pdf, _ = _pdf_con_objstm(filter_entry=filter_entry)
    with pytest.raises(SheetPdfFormatError, match="filtro no admitido"):
        extract_page_jpeg(pdf, 1)


def test_flujo_de_objetos_corrupto_o_truncado() -> None:
    corrupt, _ = _pdf_con_objstm(mutate=lambda raw: b"\x00" * 8 + raw[8:])
    with pytest.raises(SheetPdfFormatError, match="corrupto"):
        extract_page_jpeg(corrupt, 1)
    truncated, _ = _pdf_con_objstm(mutate=lambda raw: raw[: len(raw) // 2])
    with pytest.raises(SheetPdfFormatError, match="truncado|corrupto"):
        extract_page_jpeg(truncated, 1)


@pytest.mark.parametrize("n_delta", [1, 5, -1])
def test_flujo_de_objetos_con_n_incoherente(n_delta: int) -> None:
    pdf, _ = _pdf_con_objstm(n_delta=n_delta)
    with pytest.raises(SheetPdfFormatError) as error:
        extract_page_jpeg(pdf, 1)
    # Con /N de menos faltan objetos: se rechaza por árbol ilegible, también con motivo.
    assert ("flujo de objetos" if n_delta > 0 else "árbol de páginas") in str(error.value)
