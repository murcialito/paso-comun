"""Aceptación de la historia #1120: textos del sitio menos atados a una zona."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.site_metadata import CoveredMunicipality, build_coverage
from tests.site import descubribilidad as de
from tests.site import divulgacion as dv
from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DIVULGACION = SITE / "conoce"
CURATED = RAIZ / "curated"
ZONA = ("piloto", "comarca", "colmenar", "comunidad de madrid", "primer hito")


def _leer(ruta: str) -> str:
    return " ".join((SITE / ruta).read_text(encoding="utf-8").split())


def _municipios() -> list[str]:
    indice = json.loads((SITE / "datos/indice.json").read_text(encoding="utf-8"))
    return [m["nombre"] for m in indice["municipios"]]


def test_ca1_identidad_generica() -> None:
    """CA1. Dados `<title>`, descripciones, `og:*` y JSON-LD de `site/index.html` y `site/llms.txt`,
    entonces ni la identidad ni el nombre del `Dataset` dicen «piloto», «comarca», Colmenar
    ni «Comunidad de Madrid»; la cobertura aparece aparte, como «hoy hay datos de …
    municipios». `spatialCoverage`, fuentes y licencias no cambian; `keywords` pierde
    «Comunidad de Madrid».
    """
    cab = de.leer_cabecera(SITE / "index.html")
    nodos = {n["@type"]: n for n in de.leer_jsonld(SITE)}
    resumen = next(
        linea
        for linea in (SITE / "llms.txt").read_text(encoding="utf-8").splitlines()
        if linea[:1] == ">"
    )
    identidad = [
        *cab.descripciones,
        *cab.og_descripciones,
        nodos["WebSite"]["description"],
        nodos["Dataset"]["name"],
        nodos["Dataset"]["description"],
        resumen,
        re.search(r"<title>(.*?)</title>", _leer("index.html")).group(1),  # type: ignore[union-attr]
    ]
    for texto in identidad:
        assert not any(p in texto.lower() for p in ZONA), texto
    cobertura = build_coverage(
        [CoveredMunicipality(f"{n:05d}", nombre) for n, nombre in enumerate(_municipios())]
    ).count
    for texto in (*cab.descripciones, *cab.og_descripciones):
        assert f"Hoy hay datos de {cobertura}" in texto
    assert f"hoy hay datos de {cobertura}" in _leer("llms.txt")
    cubiertos = [p["name"] for p in nodos["Dataset"]["spatialCoverage"]]
    assert sorted(cubiertos) == sorted(_municipios())
    assert "Comunidad de Madrid" not in nodos["Dataset"]["keywords"]


def test_ca2_textos_del_visor() -> None:
    """CA2. Dados los textos del visor, entonces `etiquetaHito` y `sinCoincidencias` de `config.js`
    no dicen «primer hito» ni «sureste de Madrid» y conservan `{n}`;
    `vias.textos.competencia` dice primero que las vías pecuarias son dominio público de las
    comunidades autónomas y después el caso de Madrid.
    """
    config = (SITE / "config.js").read_text(encoding="utf-8")
    for clave in ("etiquetaHito", "sinCoincidencias"):
        valor = re.search(rf'{clave}: "([^"]*)"', config).group(1)  # type: ignore[union-attr]
        assert "{n}" in valor
        assert "primer hito" not in valor.lower() and "sureste" not in valor.lower()
    competencia = re.search(r'competencia:\s*"([^"]*)"', config).group(1)  # type: ignore[union-attr]
    assert competencia.index("comunidades autónomas") < competencia.index("Comunidad de Madrid")


def test_ca3_las_vias_una_a_una() -> None:
    """CA3. Dada `site/divulgacion/vias-de-la-comarca.html`, entonces su título visible, `<title>` y
    todos los enlaces a ella (portada, índice de divulgación, paso «Siguiente» y texto de
    `como-leer-el-mapa.html`) dicen «Las vías, una a una»; **la URL no cambia**. La
    introducción y la descripción dicen que hoy recoge vías del entorno de Colmenar de Oreja
    y que habrá más zonas; desaparecen «del piloto» y «primer hito». La lista de vías, sus
    datos y sus citas no cambian.
    """
    # #1132 (ADR 0182) sustituye esta página por «Las vías» (`/vias/`, una página por municipio,
    # generada desde los datos) y deja la URL antigua como redirección: la URL antigua sigue
    # sirviendo y lleva a la nueva. El nombre pasa a «Las vías» en el título, en el <h1> y en
    # todos los enlaces; la zona deja de ser un texto («entorno de Colmenar») y pasa a ser dato
    # (los municipios con vías, que crecen con cada tanda).
    redireccion = _leer("divulgacion/vias-de-la-comarca.html")
    assert '<meta http-equiv="refresh" content="0; url=../vias/">' in redireccion
    pagina = _leer("vias/index.html")
    assert "<title>Las vías · Conoce · Paso Común</title>" in pagina
    assert "<h1>Las vías</h1>" in pagina
    # #1131: «Cómo leer el mapa» ya no es página; la portada llama a su tarjeta «Conoce una vía».
    for ruta, enlace in (
        ("index.html", 'href="vias/">Las vías</a>'),
        ("conoce/index.html", 'href="../vias/">Conoce una vía</a>'),
        ("conoce/como-se-protegen.html", 'href="../vias/"><span'),
    ):
        texto = _leer(ruta)
        assert "Las vías de la comarca" not in texto and "Las vías, una a una" not in texto, ruta
        assert enlace in texto and "vias-de-la-comarca.html" not in texto, ruta
    descripcion = re.search(r'name="description" content="([^"]*)"', pagina).group(1)  # type: ignore[union-attr]
    for texto in (pagina, descripcion):
        bajo = texto.lower()
        assert "entorno de colmenar" not in bajo and "del piloto" not in bajo
        assert "primer hito" not in bajo
    assert "cada municipio" in descripcion


def test_ca4_ambito_general() -> None:
    """CA4. Dadas `quienes-somos/` y `colabora/`, entonces presentan el ámbito como general («Dónde
    hay datos hoy»: empezamos por una zona, con enlace al mapa desde #1133) y la
    petición de casos de caminos cerrados no se limita a la Comunidad de Madrid (dice que hoy
    solo se comprueban en las zonas con datos).
    """
    quienes = _leer("quienes-somos/index.html")
    assert "Dónde hay datos hoy" in quienes and "Empezamos por una zona" in quienes
    assert '<a href="../">mira en el mapa dónde hay datos</a>' in quienes
    assert not any(nombre in quienes for nombre in _municipios())
    colabora = _leer("colabora/index.html")
    assert "un camino cerrado en la Comunidad de Madrid" not in colabora
    assert "hoy solo podemos comprobarlo en las zonas con datos" in colabora


def test_ca5_de_lo_general_a_lo_particular() -> None:
    """CA5. Dadas `como-se-protegen.html`, `como-leer-el-mapa.html`, `que-es-una-via-pecuaria.html`
    y el fragmento de dominio público de `curated/relatos/red.json`, entonces lo legal y el
    «a quién avisar» van de lo general a lo particular (ayuntamiento y administración
    competente en vías pecuarias; en Madrid, la Comunidad). Las citas literales de artículos
    no se alteran.
    """
    protegen = _leer("conoce/como-se-protegen.html")
    assert protegen.index("Ley 3/1995") < protegen.index("Ley 8/1998")
    assert "Las comunidades autónomas pueden tener su propia norma" in protegen
    ayuntamientos = protegen.split("para los Ayuntamientos:")[1]
    assert ayuntamientos.index("Ley 3/1995") < ayuntamientos.index("Ley 8/1998")
    cuidar = _leer("cuidar/index.html")  # #1130: «A quién avisar» vive en `cuidar/`.
    aviso = cuidar.split('<h2 id="a-quien-avisar">')[1]
    assert aviso.index("ayuntamiento") < aviso.index("administración competente")
    assert aviso.index("administración competente") < aviso.index("En la Comunidad de Madrid")
    que_es = _leer("conoce/que-es-una-via-pecuaria.html")
    assert "en Madrid lo recoge también la Ley 8/1998, art. 3" in que_es
    red = json.loads((CURATED / "relatos/red.json").read_text(encoding="utf-8"))
    dominio = next(f["texto"] for f in red["fragmentos"] if "inalienables" in f["texto"])
    assert dominio.index("comunidades autónomas") < dominio.index("en Madrid")


def test_ca6_metodologia_como_cobertura() -> None:
    """CA6. Dada `site/metodologia/`, entonces «la zona en la que trabajamos» y «los diez
    municipios» se redactan como cobertura actual («los diez municipios con datos hoy»);
    fuentes, licencias y cifras de validación no cambian.
    """
    texto = _leer("metodologia/index.html")
    assert "la zona en la que trabajamos" not in texto
    limites = texto.split('<h2 id="limites">')[1].split("<h2")[0]
    assert "diez" not in limites  # #1133: el número de municipios no se escribe a mano
    assert "Tiene 6 casos, 2 de ellos en municipios con datos hoy." in texto


def test_ca7_marcas_vigentes() -> None:
    """CA7. Todas las marcas por huella afectadas (`curated/divulgacion/validaciones.json`,
    `curated/relatos/validaciones.json` y las de `config.js` si cubren el texto) se renuevan
    enlazando un comentario de la PR; `site/datos/relatos.json` se regenera con
    `publicar-relatos`; no queda ningún texto con marca caducada y el lenguaje vetado sigue
    pasando.
    """
    assert dv.problemas_validacion(DIVULGACION, CURATED / "divulgacion/validaciones.json") == []
    assert de.problemas_validacion(CURATED / "descubribilidad/validaciones.json") == []
    assert pg.problemas_validacion(SITE, CURATED / "paginas/validaciones.json") == []
    assert de.problemas_lenguaje(SITE) == []
    publicado = (SITE / "datos/relatos.json").read_text(encoding="utf-8")
    assert "son bienes de dominio público de las comunidades autónomas" in publicado


def test_ca8_tests_anteriores_al_texto_nuevo() -> None:
    """CA8. Ningún test anterior se debilita: los que fijan los literales cambiados se actualizan al
    texto nuevo.
    """
    viejos = ("Las vías de la comarca", "Primer hito · ", "no dice el ámbito del piloto")
    for ruta in (
        "acceptance/test_historia_1108.py",
        "acceptance/test_historia_1109.py",
        "site/visor.test.mjs",
        "site/descubribilidad.py",
    ):
        texto = (RAIZ / "tests" / ruta).read_text(encoding="utf-8")
        assert not any(v in texto for v in viejos), ruta
