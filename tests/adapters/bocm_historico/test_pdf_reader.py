"""Lector `pypdf` del BOCM histórico (historia #807): PDF sintético generado en el test."""

import pytest

from parcel_intel.adapters.bocm_historico.pdf_reader import PypdfBulletinReader
from parcel_intel.ports.bocm_historic import UnreadablePdfError
from tests.bocm_historic_support import synthetic_pdf


def test_lee_el_texto_por_pagina() -> None:
    reader = PypdfBulletinReader()
    assert reader.pages(synthetic_pdf(["Primera inventada", "Segunda"])) == (
        "Primera inventada",
        "Segunda",
    )
    assert reader.name.startswith("pypdf 7.")


def test_pdf_ilegible_da_el_nombre_de_la_clase() -> None:
    with pytest.raises(UnreadablePdfError) as info:
        PypdfBulletinReader().pages(b"%PDF-1.4 sintetico roto")
    assert str(info.value).isidentifier()
