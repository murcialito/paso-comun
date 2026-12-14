"""Red del BOCM histórico: limitador único, reintentos y caché de HTML (historia #807)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.bocm_historico.site import (
    CRAWL_DELAY_S,
    RETRY_PAUSE_S,
    USER_AGENT,
    BocmHistoricSite,
)
from parcel_intel.domain.bocm_historic import bulletin_page_url, index_page_url
from parcel_intel.ports.bocm_historic import BulletinSiteError, PdfNotFoundError
from tests.bocm_historic_support import TODAY, FakeClock, FakeNetwork, FakeResponse, ok

PDF = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1901/01/05/00300.pdf"


def _site(network: FakeNetwork, root: Path) -> BocmHistoricSite:
    clock = network.clock
    return BocmHistoricSite(network, root, clock.monotonic, clock.sleep, lambda: TODAY)


def test_espera_diez_segundos_entre_fin_e_inicio(tmp_path: Path) -> None:
    network = FakeNetwork(FakeClock(), {PDF: ok(b"x")}, duration=3.0)
    site = _site(network, tmp_path)
    for _ in range(3):
        site.pdf(PDF)
    starts_after_end = [b[1] - a[2] for a, b in zip(network.calls, network.calls[1:], strict=False)]
    assert all(gap >= CRAWL_DELAY_S for gap in starts_after_end)
    assert network.clock.sleeps == [CRAWL_DELAY_S, CRAWL_DELAY_S]
    assert {c[3] for c in network.calls} == {USER_AGENT}


def test_reintentos_pasan_por_el_limitador_y_acaban_en_error(tmp_path: Path) -> None:
    network = FakeNetwork(FakeClock(), {PDF: FakeResponse(500, b"")})
    with pytest.raises(BulletinSiteError, match="HTTP 500"):
        _site(network, tmp_path).pdf(PDF)
    assert len(network.calls) == 3
    assert network.clock.sleeps.count(RETRY_PAUSE_S) == 2


def test_404_no_se_reintenta(tmp_path: Path) -> None:
    network = FakeNetwork(FakeClock())
    site = _site(network, tmp_path)
    with pytest.raises(PdfNotFoundError):
        site.pdf(PDF)
    with pytest.raises(BulletinSiteError):
        site.bulletin_page("bocm-19010105-3")
    assert len(network.calls) == 2


def test_indice_y_pagina_se_cachean_con_procedencia(tmp_path: Path) -> None:
    network = FakeNetwork(
        FakeClock(),
        {
            index_page_url(1901, 0): ok("<html>índice inventado</html>"),
            bulletin_page_url("bocm-19010105-3"): ok("<html>página</html>"),
        },
    )
    site = _site(network, tmp_path)
    assert "índice inventado" in site.index_page(1901, 0)
    assert site.index_page(1901, 0) == site.index_page(1901, 0)
    site.bulletin_page("bocm-19010105-3")
    site.bulletin_page("bocm-19010105-3")
    assert len(network.calls) == 2
    provenance = json.loads((tmp_path / "indice" / "1901" / "0.procedencia.json").read_text())
    assert provenance["url"] == index_page_url(1901, 0)
    assert provenance["fecha_descarga"] == TODAY.isoformat()
    assert provenance["redistribucion"] == "interna"
    assert (tmp_path / "paginas" / "1901" / "bocm-19010105-3.html").is_file()
