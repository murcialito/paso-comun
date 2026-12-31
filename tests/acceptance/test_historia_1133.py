"""Historia #1133: repaso de tono de Cómo funciona, Colabora, Quiénes somos y Contacto."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PAGINAS = ("metodologia", "colabora", "quienes-somos", "contacto")


def _html(slug: str) -> str:
    return (SITE / slug / "index.html").read_text(encoding="utf-8")


def _texto(slug: str) -> str:
    return " ".join(" ".join(pg.leer(SITE / slug / "index.html").texto).split())


def _articulo(slug: str) -> str:
    return _html(slug).split("<article", 1)[1].split("</article>")[0]


def _seccion(slug: str, ancla: str) -> str:
    return _html(slug).split(f'<h2 id="{ancla}">')[1].split("<h2")[0].split("</article>")[0]


def test_ca1_sin_vocabulario_retirado() -> None:
    """CA1. En `metodologia/`, `colabora/`, `quienes-somos/` y `contacto/` no aparecen
    «sospecha», «indicio», «corte», «denuncia» ni «Próximamente» sin fecha."""
    for slug in PAGINAS:
        texto = _texto(slug).lower()
        for palabra in ("sospecha", "indicio", "denuncia", "próximamente"):
            assert palabra not in texto, (slug, palabra)
        assert not re.search(r"\bcort(e|es|ado|ada|ados|adas)\b", texto), slug


def test_ca2_caminos_cerrados_solo_en_la_medicion() -> None:
    """CA2. «Caminos cerrados» no aparece en entradillas, resúmenes ni primeras secciones; solo
    dentro de «Cómo medimos si funciona», que se mantiene y se presenta como prueba de rigor,
    con los mismos datos."""
    medicion = _seccion("metodologia", "medicion")
    cerrado = re.compile(r"caminos? cerrados?")
    assert cerrado.search(medicion)
    assert not cerrado.search(_html("metodologia").replace(medicion, ""))
    for slug in PAGINAS[1:]:
        assert not cerrado.search(_html(slug)), slug
    assert "Tiene 6 casos, 2 de ellos en municipios con datos hoy." in medicion


def test_ca3_lo_de_cuidar_no_se_repite() -> None:
    """CA3. Lo que `/cuidar/` ya explica (confianza, revisión humana, qué hacer en el terreno) no
    se repite: queda el detalle del método y un enlace."""
    html = _html("metodologia")
    for ancla in ("confianza", "revisado", "sobre-el-terreno"):
        assert f'href="../cuidar/#{ancla}"' in html, ancla
        assert f'id="{ancla}"' in _html("cuidar"), ancla
    assert 'href="../cuidar/#revisado"' in _html("colabora")
    # La definición de «confianza» vive en `cuidar/`; aquí queda cómo se calcula.
    assert "margen de error" in _seccion("cuidar", "confianza")
    assert "evidencia" not in _seccion("cuidar", "confianza")
    assert "margen de error" in _seccion("metodologia", "confianza")
    assert "baja, media o alta" not in _seccion("metodologia", "confianza")
    assert html.count("Una persona mira cada tramo antes de publicarlo como revisado.") == 1


def test_ca4_madrid_como_dato() -> None:
    """CA4. La Comunidad de Madrid aparece como ejemplo de dónde hay datos o en la fuente y
    licencia de cada capa, no como ámbito del proyecto; Colmenar no se nombra."""
    for slug in PAGINAS[1:]:
        assert "Madrid" not in _articulo(slug) and "Colmenar" not in _articulo(slug), slug
    resto = _articulo("metodologia").replace(_seccion("metodologia", "fuentes"), "")
    assert "Madrid" not in resto
    # «Inventario de caminos» (#1129 CA7) es un dato por municipio, no el ámbito.
    assert "Colmenar" not in resto.replace(_seccion("metodologia", "inventario"), "")


def test_ca5_cobertura_sin_listas_ni_cifras() -> None:
    """CA5. «Dónde hay datos hoy» de `quienes-somos/` pasa a un enlace al mapa (cobertura), sin
    lista de municipios; «Límites» no escribe a mano cuántos municipios hay."""
    indice = json.loads((SITE / "datos/indice.json").read_text(encoding="utf-8"))
    donde = _seccion("quienes-somos", "donde-trabajamos")
    assert '<a href="../">' in donde
    assert not any(m["nombre"] in donde for m in indice["municipios"])
    limites = _seccion("metodologia", "limites")
    assert not re.search(r"(\d+|diez|siete) municipios", limites)


def test_ca6_primer_tema_de_contacto() -> None:
    """CA6. El primer tema de `contacto/` es «Cuéntanos cómo está un camino»."""
    temas = re.findall(r"<h3>([^<]+)</h3>", _seccion("contacto", "sobre-que"))
    assert temas[0] == "Cuéntanos cómo está un camino"


def test_ca7_avisos_licencias_y_marcas() -> None:
    """CA7. Se conservan los avisos obligatorios (no es deslinde ni dictamen, sin propietarios),
    licencias y atribuciones; marcas renovadas."""
    texto = _texto("metodologia")
    for queda in ("no es un dictamen", "no es un deslinde", "CC BY 4.0", "Apache 2.0"):
        assert queda in texto, queda
    assert "nunca tratamos datos sobre quién posee cada finca" in texto
    assert "no recoge ni publica quién posee cada finca" in _texto("quienes-somos")
    assert "quién posee una finca" in _texto("contacto")
    marcas = ROOT / "curated/paginas/validaciones.json"
    assert pg.problemas_validacion(SITE, marcas) == []
    assert pg.problemas_lenguaje(SITE) == []
