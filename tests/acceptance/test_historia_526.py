"""Historia #526: página «Qué es una vía pecuaria» (ADR 0106, ADR 0060).

Sin red salvo CA6 (integración, solo en local). Las comprobaciones de la página salen de
`tests/site/divulgacion.py` (#525) y el catálogo, de `CuratedNormativeCatalogFile`.
"""

from __future__ import annotations

import re
import shutil
import urllib.request
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_normative.files import CuratedNormativeCatalogFile
from parcel_intel.domain.normative_citation import (
    NormativeCatalog,
    catalog_fingerprint,
    text_fingerprint,
)
from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DIVULGACION = SITE / "divulgacion"
PAGINA = DIVULGACION / "que-es-una-via-pecuaria.html"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
COMENTARIO_APROBACION = (
    "https://github.com/murcialito/paso-comun/issues/526#issuecomment-7441430080"
)
URL_LEY = "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241"
SLUG = "que-es-una-via-pecuaria"


def _catalogo() -> NormativeCatalog:
    return CuratedNormativeCatalogFile(RAIZ / "curated" / "normativa").catalog()


def _texto() -> str:
    """Texto del artículo (lo que se publica y se huella), una línea por bloque."""
    return "\n".join(
        e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("T|")
    )


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _citas_literales(texto: str) -> list[str]:
    return re.findall(r"«([^»]+)»", texto)


def test_ca1_definicion_tipos_y_anchuras_en_metros() -> None:
    """CA1. Dado un visitante cuando abre la página entonces encuentra la definición legal de
    vía pecuaria (art. 1.2 de la Ley 3/1995, literal), su naturaleza de dominio público (art. 2)
    y sus tipos con la anchura máxima legal en metros citada del art. 4: cañada ≤ 75 m, cordel
    ≤ 37,5 m, vereda ≤ 20 m; aclara que son máximos, que la anchura real la fija el acto de
    clasificación (art. 7), que coladas y lugares asociados no tienen cifra general (art. 4.3) y
    que azagadores, cabañeras, etc. son denominaciones consuetudinarias (art. 4.2). No aparece
    ninguna vara."""
    pagina = dv.leer_pagina(PAGINA)
    assert pagina.estado == "contenido" and pagina.slug == SLUG
    texto = _plano(_texto())
    assert (
        "artículo 1.2: «Se entiende por vías pecuarias las rutas o itinerarios por donde "
        "discurre o ha venido discurriendo tradicionalmente el tránsito ganadero»"
    ) in texto
    assert "bienes de dominio público de las Comunidades Autónomas" in texto and "art. 2" in texto
    assert "aquellas vías cuya anchura no exceda de los 75 metros" in texto
    assert "cuando su anchura no sobrepase los 37,5 metros" in texto
    assert "las vías que tienen una anchura no superior a los 20 metros" in texto
    assert "Son anchuras máximas" in texto
    assert "su acto de clasificación (art. 7)" in texto
    assert "no tienen una cifra general" in texto and "(art. 4.3)" in texto
    assert "denominaciones consuetudinarias" in texto and "(art. 4.2)" in texto
    assert "vara" not in texto.lower() and "vara" not in pagina.descripcion.lower()


def test_ca2_cifras_y_citas_coinciden_con_el_catalogo() -> None:
    """CA2. Dado un dato numérico o una cita literal cuando aparece en la página entonces
    coincide con el catálogo normativo curado, y un test lo compara; las citas de los arts. 1,
    16 y 17 se añaden al catálogo (versión 4, huellas recalculadas, ADR 0060); no se admiten
    cifras sin cita."""
    catalogo = _catalogo()
    por_id = {c.citation_id: c for c in catalogo.citations}
    for art in ("01", "16", "17"):
        cita = por_id[f"ley-3-1995-art-{art}"]
        assert cita.text_sha256 == text_fingerprint(cita.text)
        assert cita.catalog_version == 6  # #528: versión 5; #767: versión 6
        assert cita.url == f"{URL_LEY}#a{int(art)}"
    corpus = _plano(
        " ".join(c.text for c in catalogo.citations if c.identifier == "BOE-A-1995-7241")
    )
    texto = _texto()
    citas = _citas_literales(texto)
    assert len(citas) == 6
    for literal in citas:
        assert _plano(literal) in corpus, "cita que no está literal en el catálogo"
    # Toda cifra con unidad de la página sale de una cita literal del catálogo.
    cifras = re.findall(r"\d+(?:,\d+)? metros", texto)
    assert sorted(cifras) == ["20 metros", "37,5 metros", "75 metros"]
    for cifra in cifras:
        assert cifra in corpus
    # Los números sueltos (artículos y leyes) tienen su cita en el catálogo.
    for art in ("1", "2", "4", "7", "16", "17"):
        assert f"ley-3-1995-art-{int(art):02d}" in por_id
    assert "ley-8-1998-art-03" in por_id


def test_ca3_usos_con_su_articulo() -> None:
    """CA3. Dado el apartado de usos cuando se lee entonces recoge tránsito ganadero con
    prioridad (art. 1.3), usos compatibles (art. 16) y complementarios (art. 17, literal), con
    referencia a sus artículos."""
    texto = _plano(_texto())
    usos = texto[texto.index("Usos\n") if "Usos\n" in texto else texto.index("Usos ") :]
    assert "Tránsito ganadero, con prioridad (art. 1.3)" in usos
    assert "Usos compatibles (art. 16)" in usos
    assert "plantaciones lineales, cortavientos u ornamentales" in usos
    assert "Usos complementarios (art. 17)" in usos
    art17 = {c.citation_id: c for c in _catalogo().citations}["ley-3-1995-art-17"]
    literal = (
        "el paseo, la práctica del senderismo, la cabalgada y otras formas de desplazamiento "
        "deportivo sobre vehículos no motorizados siempre que respeten la prioridad del "
        "tránsito ganadero"
    )
    assert f"«{literal}»" in usos and literal in art17.text
    art1 = {c.citation_id: c for c in _catalogo().citations}["ley-3-1995-art-01"]
    assert "dando prioridad al tránsito ganadero" in art1.text


def test_ca4_fuente_boe_y_sin_propietarios_ni_vias_concretas() -> None:
    """CA4. Dado el texto cuando se revisa entonces enlaza a la ley en el BOE con URL canónica,
    no nombra propietarios, fincas ni vías concretas y no contiene afirmaciones sobre vías
    concretas."""
    html = PAGINA.read_text(encoding="utf-8")
    assert f'href="{URL_LEY}"' in html
    enlaces = [e for e in dv.leer_pagina(PAGINA).eventos if e.startswith("A|https://")]
    assert f"A|{URL_LEY}" in enlaces
    minusculas = _texto().lower()
    for vetada in (
        "propietari",
        "finca",
        "titular",
        "parcela",
        "referencia catastral",
        "colmenar",
        "chinchón",
        "belmonte",
        "villaconejos",
        "valdelaguna",
        "morata",
        "perales",
        "cañada real",
    ):
        assert vetada not in minusculas, vetada
    assert not re.search(r"\b(la|el) (cañada|cordel|vereda|colada) de [A-ZÁÉÍÓÚ]", _texto())


def test_ca5_marca_del_fundador_y_huella() -> None:
    """CA5. Dada la página cuando se publica entonces lleva la marca de validación del fundador
    (enlace al comentario de aprobación indicado arriba) y su huella coincide (CA4 de #525);
    sin ella, el test falla."""
    marcas = dv.leer_marcas(MARCAS)
    marca = marcas[SLUG]
    assert marca["comentario"] == COMENTARIO_APROBACION
    assert marca["sha256"] == dv.huella(dv.leer_pagina(PAGINA))
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []


def test_ca5_sin_marca_o_con_el_texto_cambiado_falla(tmp_path: Path) -> None:
    """CA5 (negativo). Sin la marca o con otra huella, la barrera de #525 falla."""
    div = tmp_path / "divulgacion"
    shutil.copytree(DIVULGACION, div)
    sin_marca = tmp_path / "vacio.json"
    problemas = dv.problemas_validacion(div, sin_marca)
    assert any(p.startswith(f"{SLUG}: falta la marca de validación") for p in problemas)
    pagina = div / f"{SLUG}.html"
    pagina.write_text(
        pagina.read_text(encoding="utf-8").replace("75 metros", "76 metros", 1), encoding="utf-8"
    )
    problemas = dv.problemas_validacion(div, MARCAS)
    assert any(p.startswith(f"{SLUG}: sha256: la huella no coincide") for p in problemas)


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.fuera_de_ci
def test_ca6_urls_citadas_responden() -> None:
    """CA6. [integración] Dadas las URL citadas cuando se comprueban entonces responden (en
    local, no en CI)."""
    urls = {
        e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("A|https://")
    }
    urls |= {c.url.split("#", 1)[0] for c in _catalogo().citations}
    assert URL_LEY in urls
    for url in sorted(urls):
        if url.startswith("https://github.com/"):
            continue  # el repositorio del pie no es una fuente citada
        pedido = urllib.request.Request(url, headers={"User-Agent": "paso-comun-test"})
        with urllib.request.urlopen(pedido, timeout=60) as respuesta:  # noqa: S310 - URL fija
            assert respuesta.status == 200, url


def test_ca7_catalogo_version_4_sin_cambiar_las_citas_existentes() -> None:
    """CA7. Dado el catálogo en versión 4 cuando se ejecutan los tests que fijaban la versión 3
    (#188, #290, #522) entonces siguen en verde con la versión y huellas actualizadas, sin
    cambiar las citas existentes."""
    catalogo = _catalogo()
    assert catalogo.version == 6  # #528 lo sube a la 5 y #767 a la 6
    assert all(c.catalog_version == 6 for c in catalogo.citations)
    assert catalogo.fingerprint == catalog_fingerprint(6, catalogo.citations)
    assert {c.citation_id for c in catalogo.citations} >= {
        "ley-3-1995-art-01",
        "ley-3-1995-art-02",
        "ley-3-1995-art-04",
        "ley-3-1995-art-07",
        "ley-3-1995-art-08",
        "ley-3-1995-art-16",
        "ley-3-1995-art-17",
        "ley-8-1998-art-03",
    }
    por_id = {c.citation_id: c for c in catalogo.citations}
    # Huellas del texto de las citas de la versión 3: no han cambiado.
    assert por_id["ley-3-1995-art-02"].text_sha256 == (
        "1f6e0e2ede4a62c7bd622d39fca9e529b2ef8c0f3e71c35e44f76eb9af6f941e"
    )
    assert por_id["ley-3-1995-art-04"].text_sha256 == (
        "ea17efe8c371a148b492e7e5ab0b69bc10f9730a180d238de0f0508e49ff314d"
    )
    assert all(c.source_kinds == ("via_pecuaria_oficial",) for c in catalogo.citations)
