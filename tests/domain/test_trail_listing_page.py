"""Páginas de «Las vías» (historia #1132, ADR 0182)."""

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.trail_listing import (
    FEATURED_TRAIL_IDS,
    ListedTrail,
    MunicipalityListing,
    TrailListing,
)
from parcel_intel.domain.trail_listing_page import (
    CSP,
    TEXTS,
    TRAIL_LISTING_TEXT_VALIDATION_HASH,
    compute_text_hash,
    count_text,
    join_names,
    render_trail_listing_pages,
    text_fingerprint,
)


def _trail(trail_id: str, name: str, relato: bool = False) -> ListedTrail:
    return ListedTrail(
        trail_id, name, "Vereda", ("Valle", "Ábrego"), "1,5", relato, "28001", "2800001"
    )


def _listing() -> TrailListing:
    hostil = _trail("vp-2800001", "Vereda <b>\"x\"</b> & 'y'")
    featured = tuple(_trail(i, f"Destacada {i}", True) for i in FEATURED_TRAIL_IDS)
    return TrailListing(
        municipalities=(MunicipalityListing("28001", "Valle", (featured[0], hostil)),),
        featured=featured,
    )


def test_huella_vigente_y_solo_de_los_textos_fijos() -> None:
    assert compute_text_hash() == TRAIL_LISTING_TEXT_VALIDATION_HASH
    assert text_fingerprint().splitlines()[0].startswith("coma|")
    for trail_id in FEATURED_TRAIL_IDS:
        assert f"destacada.{trail_id}" in TEXTS


def test_textos_fijos_sin_vetadas_ni_zona_en_el_cuerpo() -> None:
    for clave, texto in TEXTS.items():
        assert not banned_words_in(texto), clave
        assert not CADASTRAL_REFERENCE_RE.search(texto), clave
        assert "Colmenar" not in texto, clave
        if not clave.startswith("recuadro."):
            assert "Comunidad de Madrid" not in texto, clave


def test_paginas_deterministas_con_datos_escapados() -> None:
    pages = render_trail_listing_pages(_listing())
    assert list(pages) == ["index.html", "28001/index.html"]
    assert render_trail_listing_pages(_listing()) == pages
    municipio = pages["28001/index.html"]
    assert "Vereda &lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; &#x27;y&#x27;" in municipio
    assert "<b>" not in municipio
    assert 'href="../../?municipio=28001&amp;tramo=2800001"' in municipio
    assert '<link rel="stylesheet" href="../../css/paginas.css">' in municipio
    assert '<link rel="canonical" href="https://pasocomun.org/vias/28001/">' in municipio
    assert "Vías pecuarias que pasan por Valle: 2 vías." in municipio
    assert municipio.count('<strong class="pc-estado">Tiene historia</strong>') == 1
    for html in pages.values():
        assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in html
        assert "<script" not in html and " style=" not in html
        assert html.endswith("</html>\n")
        assert '<article data-pc-pagina="vias" data-pc-estado="contenido">' in html
    indice = pages["index.html"]
    assert '<a href="28001/">Valle</a> · 2 vías' in indice
    assert 'rel="prev" href="../divulgacion/como-leer-el-mapa.html"' in indice
    assert 'rel="prev"' not in municipio
    assert 'href="../divulgacion/" aria-current="true">Divulgación' in indice
    assert 'href="../../divulgacion/" aria-current="true">Divulgación' in municipio


def test_recuento_y_union_de_nombres() -> None:
    assert count_text(1) == "1 vía"
    assert count_text(3) == "3 vías"
    assert join_names(("A",)) == "A"
    assert join_names(("A", "B")) == "A y B"
    assert join_names(("A", "B", "C")) == "A, B y C"
