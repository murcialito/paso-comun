"""Historia #1109: las páginas del sitio cuentan conocer, recorrer y cuidar (hija B de #1107).

Sin red ni navegador: lee el HTML de `site/` y las marcas de `curated/`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.site import divulgacion as dv
from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CURATED = RAIZ / "curated"
# Desde #1132 «Las vías una a una» es una redirección (fuera de `paginas_de_texto`) y «Las vías»
# (`/vias/`, generada) entra como las demás.
TODAS = pg.paginas_de_texto(SITE)


def _texto(ruta: Path) -> str:
    return " ".join(" ".join(pg.leer(ruta).texto).split())


def _descripcion(ruta: Path) -> str:
    html = ruta.read_text(encoding="utf-8")
    return html.split('<meta name="description" content="', 1)[1].split('">', 1)[0]


def test_ca1_como_leer_el_mapa_describe_el_visor() -> None:
    """CA1. Dada «Cómo leer el mapa», entonces describe las capas por defecto, el control «Estado
    de los caminos», los colores y los nombres tal como quedan en #1108. Desde #1131 es la ayuda
    plegada de la leyenda del visor (`#ayuda-mapa`)."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    ayuda = html.split('id="ayuda-mapa"', 1)[1].split("</details>")[0]
    texto = " ".join(re.sub(r"<[^>]+>", " ", ayuda).split())
    config = (SITE / "config.js").read_text(encoding="utf-8")
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    for nombre in ("Tramos por comprobar", "Vías pecuarias", "Camino actual"):
        assert nombre in texto, nombre
    for nombre in ("Vías pecuarias", "Camino actual", "Estado de los caminos"):
        assert nombre in texto and nombre in config + modos + html, nombre
    for rasgo in ("azul", "color crema", "apagado al abrir", "en gris", "puntos", "raya y punto"):
        assert rasgo in texto, rasgo


def test_ca2_abren_por_conocer_invitan_y_no_son_dictamen() -> None:
    """CA2. Dadas metodología, colabora, quiénes somos, pie y descripción de cada página,
    entonces abren por conocer y recorrer, invitan a contar cómo está un camino (correo de
    contacto) y conservan que lo señalado no es un dictamen."""
    for slug in ("metodologia", "colabora", "quienes-somos"):
        ruta = SITE / slug / "index.html"
        html = ruta.read_text(encoding="utf-8")
        entrada = html.split("<h2", 1)[0].lower()
        assert "conoce" in entrada and ("recorr" in entrada), slug
        assert "cuéntanos cómo está" in entrada, slug
        assert f'href="mailto:{pg.CORREO}"' in entrada, slug
        assert "dictamen" in _texto(ruta) or "dictámenes" in _texto(ruta), slug
    for ruta in TODAS:
        assert pg.leer(ruta).pie[:2] == list(pg.PIE_FIJO), ruta.name
        descripcion = _descripcion(ruta).lower()
        assert any(p in descripcion for p in ("conoce", "recorr", "cuidar")), ruta
    assert "conocer, recorrer y cuidar" in pg.PIE_FIJO[1]
    assert "no es un dictamen" in pg.PIE_FIJO[1]


def test_ca3_huellas_y_lenguaje() -> None:
    """CA3. Dadas las huellas de validación, entonces coinciden con el texto nuevo y la PR lista
    los textos antes y después; ninguna `BANNED_WORDS`, ni propietarios ni referencias
    catastrales."""
    assert (
        dv.problemas_validacion(SITE / "conoce", CURATED / "divulgacion" / "validaciones.json")
        == []
    )
    assert pg.problemas_validacion(SITE, CURATED / "paginas" / "validaciones.json") == []
    assert pg.problemas_lenguaje(SITE) == []
    assert pg.problemas_navegacion(SITE) == []
    for ruta in TODAS:
        texto = _texto(ruta)
        assert not CADASTRAL_REFERENCE_RE.search(texto)
        for frase in pg.EXCEPCIONES_VETADAS.get(ruta.relative_to(SITE).as_posix(), ()):
            texto = texto.replace(frase, " ")
        assert not banned_words_in(texto), ruta.name


def test_ca3_la_revision_a_mano_no_se_atribuye_a_lo_automatico() -> None:
    """CA3. Regla (revisión de la PR): ninguna frase promete revisión humana de todos los
    tramos; donde se habla de ella se dice que los por comprobar son automáticos."""
    for ruta in TODAS:
        texto = _texto(ruta)
        for frase in re.split(r"(?<=[.:»])\s+", texto):
            minusculas = frase.lower()
            if "persona revisa" in minusculas and "tramo" in minusculas:
                assert "revisado a mano" in minusculas, (ruta.name, frase)
    for relativa in (
        "metodologia/index.html",
        "colabora/index.html",
        "index.html",
    ):
        texto = _texto(SITE / relativa)
        assert "salen de forma automática y no todos se han revisado" in texto, relativa
