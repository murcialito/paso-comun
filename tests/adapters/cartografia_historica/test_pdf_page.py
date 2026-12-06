"""Extracción de la imagen de una página de un PDF multipágina (historia #537)."""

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


def test_flujo_de_objetos_se_rechaza() -> None:
    pdf = (
        b"%PDF-1.5\n7 0 obj\n<< /Type /ObjStm /N 1 /First 4 /Length 5 >>\n"
        b"stream\nhello\nendstream\nendobj\n"
    )
    with pytest.raises(SheetPdfFormatError, match="ObjStm"):
        extract_page_jpeg(pdf, 1)
