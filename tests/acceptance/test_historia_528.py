"""Historia #528: página «Cómo se protegen las vías pecuarias» (ADR 0106, ADR 0060).

Sin red. Las comprobaciones de la página salen de `tests/site/divulgacion.py` (#525) y el
catálogo, de `CuratedNormativeCatalogFile` (versión 5 desde esta historia).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_normative.files import CuratedNormativeCatalogFile
from parcel_intel.domain.normative_citation import (
    NormativeCatalog,
    catalog_fingerprint,
    text_fingerprint,
)
from parcel_intel.domain.public_card import banned_words_in
from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
DIVULGACION = RAIZ / "site" / "divulgacion"
PAGINA = DIVULGACION / "como-se-protegen.html"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
SLUG = "como-se-protegen"
URL_LEY_3 = "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241"
URL_LEY_8 = "https://www.boe.es/buscar/act.php?id=BOE-A-1998-20648"
LEYES = {"3/1995": "ley-3-1995-art-{:02d}", "8/1998": "ley-8-1998-art-{:02d}"}
TITULOS = (
    "Quién es competente",
    "Clasificación",
    "Deslinde",
    "Amojonamiento",
    "Desafectación",
    "Modificación del trazado",
    "Qué significa para este proyecto",
    "Fuentes",
)


def _catalogo() -> NormativeCatalog:
    return CuratedNormativeCatalogFile(RAIZ / "curated" / "normativa").catalog()


def _texto() -> str:
    return "\n".join(
        e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("T|")
    )


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _seccion(titulo: str) -> str:
    """Texto de la sección `h2` con ese título, hasta la siguiente."""
    lineas = _texto().split("\n")
    dentro: list[str] = []
    en_seccion = False
    for linea in lineas:
        if linea in TITULOS:
            en_seccion = linea == titulo
            continue
        if en_seccion:
            dentro.append(linea)
    assert dentro, f"sin sección «{titulo}»"
    return _plano(" ".join(dentro))


def test_ca1_los_cinco_actos_con_su_articulo() -> None:
    """CA1. Dado un visitante cuando lee la página entonces encuentra explicados clasificación,
    deslinde, amojonamiento, desafectación y modificación de trazado, cada uno con su artículo
    de la Ley 3/1995 o de la Ley 8/1998."""
    pagina = dv.leer_pagina(PAGINA)
    assert pagina.estado == "contenido" and pagina.slug == SLUG
    esperado = {
        "Clasificación": ("Ley 3/1995, art. 7", "Ley 8/1998, art. 13"),
        "Deslinde": ("Ley 3/1995, art. 8.1", "Ley 8/1998, art. 15.1", "Ley 8/1998, art. 14"),
        "Amojonamiento": ("Ley 3/1995, art. 9", "Ley 8/1998, art. 16.2"),
        "Desafectación": ("Ley 3/1995, art. 10", "Ley 8/1998, art. 20.1"),
        "Modificación del trazado": (
            "Ley 3/1995, art. 11.1",
            "Ley 8/1998, art. 23.2",
            "Ley 8/1998, art. 24",
        ),
    }
    for titulo, citas in esperado.items():
        seccion = _seccion(titulo)
        for cita in citas:
            assert cita in seccion, f"{titulo}: falta «{cita}»"
    assert "el acto administrativo de carácter declarativo" in _seccion("Clasificación")
    assert "El deslinde es el acto administrativo" in _seccion("Deslinde")
    assert "El amojonamiento es el procedimiento administrativo" in _seccion("Amojonamiento")
    assert "podrán desafectar del dominio público" in _seccion("Desafectación")
    modificaciones = _seccion("Modificación del trazado")
    assert "se podrá variar o desviar el trazado" in modificaciones
    assert "(art. 12)" in modificaciones and "(art. 13)" in modificaciones


def test_ca2_competencias_de_la_comunidad_y_de_los_ayuntamientos() -> None:
    """CA2. Dado el apartado de competencias cuando se lee entonces indica qué corresponde a la
    Comunidad de Madrid y qué a los ayuntamientos según las dos leyes, con cita literal de los
    artículos."""
    seccion = _seccion("Quién es competente")
    assert "«Corresponde a las Comunidades Autónomas, respecto de las vías pecuarias:»" in seccion
    assert "Ley 3/1995 (art. 5)" in seccion
    assert "«Corresponde a la Comunidad de Madrid, en uso de las potestades" in seccion
    assert "Ley 8/1998 (art. 10)" in seccion and "art. 5.1" in seccion and "art. 50.1" in seccion
    assert "corresponde a la Consejería competente en materia de vías pecuarias" in seccion
    ayuntamientos = seccion[seccion.index("para los Ayuntamientos") :]
    for art in ("art. 13.2", "art. 15.2.b", "art. 11.2", "art. 46", "art. 50.2"):
        assert art in ayuntamientos, art
    assert "«se dará audiencia a los Ayuntamientos afectados»" in ayuntamientos
    assert "«consulta previa de las Corporaciones locales»" in ayuntamientos
    assert "son, según estas dos leyes, de la Comunidad Autónoma" in ayuntamientos
    assert "no las analiza" in ayuntamientos
    assert "(art. 56)" in seccion and "no como recomendación de actuar" in seccion


def test_ca3_citas_y_articulos_coinciden_con_el_catalogo() -> None:
    """CA3. Dado un artículo citado cuando se compara entonces su texto coincide con el
    consolidado; un test lo comprueba contra el catálogo normativo
    (`curated/normativa/catalogo.json`, subiendo su `version` si se añaden citas, ADR 0060)."""
    catalogo = _catalogo()
    assert catalogo.version == 6  # #767 sube el catálogo a la versión 6
    assert all(c.catalog_version == 6 for c in catalogo.citations)
    assert catalogo.fingerprint == catalog_fingerprint(6, catalogo.citations)
    por_id = {c.citation_id: c for c in catalogo.citations}
    for cita in por_id.values():
        assert cita.text_sha256 == text_fingerprint(cita.text)
        assert cita.source_kinds == ("via_pecuaria_oficial",)
    texto = _texto()
    # Toda cita literal entre «» está, tal cual, en el texto de alguna cita del catálogo.
    corpus = _plano(" ".join(c.text for c in catalogo.citations))
    literales = re.findall(r"«([^»]+)»", texto)
    assert len(literales) >= 25
    for literal in literales:
        assert _plano(literal) in corpus, "cita que no está literal en el catálogo"
    # Todo «Ley N/AAAA, art. X» (o «Ley N/AAAA (art. X)») tiene su cita en el catálogo.
    plano = _plano(texto)
    referidas = {
        LEYES[ley].format(int(art))
        for ley, art in re.findall(r"Ley (3/1995|8/1998)(?:,| \()\s*art\. (\d+)", plano)
    }
    # Artículos citados sin repetir la ley: «art. 8.3», «(art. 12)», «art. 5.1», «art. 50.1»...
    referidas |= {"ley-3-1995-art-08", "ley-3-1995-art-12", "ley-3-1995-art-13"}
    referidas |= {"ley-8-1998-art-05", "ley-8-1998-art-50", "ley-8-1998-art-56"}
    assert len(referidas) >= 18
    assert referidas <= set(por_id), sorted(referidas - set(por_id))
    for cid in referidas:
        numero = int(cid.rsplit("-", 1)[1])
        base = URL_LEY_3 if cid.startswith("ley-3") else URL_LEY_8
        assert por_id[cid].url == f"{base}#a{numero}"


def test_ca4_procedimientos_en_abstracto_con_aviso_y_sin_consejo() -> None:
    """CA4. Dado el texto cuando se revisa entonces describe procedimientos en abstracto: no
    indica que ninguna vía concreta esté bien o mal protegida, no aconseja litigar y no ofrece
    asesoramiento jurídico; incluye un aviso de que es divulgación y no sustituye a un
    profesional."""
    texto = _plano(_texto())
    assert "Esto es divulgación, no asesoramiento." in texto
    assert "no sustituye la opinión de un profesional del derecho" in texto
    minusculas = texto.lower()
    assert "no dice si una vía concreta está bien o mal protegida" in minusculas
    assert "no recomienda ninguna actuación" in minusculas
    assert "Esta página es divulgación y no sustituye a un profesional." in texto
    for aconseja in (
        "demand",
        "litig",
        "recurr",
        "denunci",
        "le recomendamos",
        "debería",
        "debe usted",
        "reclam",
        "abogado",
    ):
        assert aconseja not in minusculas, aconseja
    for concreto in (
        "colmenar",
        "chinchón",
        "belmonte",
        "villaconejos",
        "valdelaguna",
        "morata",
        "perales",
        "aranjuez",
        "cañada real",
    ):
        assert concreto not in minusculas, concreto
    assert not re.search(r"\b(la|el) (cañada|cordel|vereda|colada) de [A-ZÁÉÍÓÚ]", _texto())


def test_ca5_sin_propietarios_ni_fincas_y_con_vocabulario_de_indicios() -> None:
    """CA5. Dado el texto cuando se revisa entonces no nombra propietarios ni fincas y usa el
    vocabulario del proyecto (indicios)."""
    pagina = dv.leer_pagina(PAGINA)
    texto = _texto()
    assert not banned_words_in(texto)
    assert not banned_words_in(pagina.titulo + " " + pagina.descripcion)
    minusculas = texto.lower()
    for vetada in ("propietari", "finca", "parcela", "referencia catastral", "titular"):
        assert vetada not in minusculas, vetada
    assert "señala indicios a verificar, nunca dictámenes" in minusculas
    enlaces = {e.split("|", 1)[1] for e in pagina.eventos if e.startswith("A|https://")}
    assert {URL_LEY_3, URL_LEY_8} <= enlaces


def test_ca6_marca_del_fundador_y_huella() -> None:
    """CA6. Dada la página cuando se publica entonces lleva la marca de validación del
    fundador con huella que coincide (CA4 de #525)."""
    huella = dv.huella(dv.leer_pagina(PAGINA))
    marcas = dv.leer_marcas(MARCAS)
    assert SLUG in marcas, f"falta la marca del fundador (huella calculada: {huella})"
    assert marcas[SLUG]["sha256"] == huella
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []


def test_ca6_cambiar_el_texto_invalida_la_marca(tmp_path: Path) -> None:
    """CA6 (negativo). Con una marca sintética, la página pasa la barrera de #525 y, con el
    texto cambiado, la huella deja de coincidir."""
    huella = dv.huella(dv.leer_pagina(PAGINA))
    marcas = tmp_path / "validaciones.json"
    marcas.write_text(
        '{"formato": "validaciones_divulgacion@1", "paginas": {"como-se-protegen": '
        '{"fecha": "2026-12-06", "comentario": '
        '"https://github.com/murcialito/paso-comun/issues/528#issuecomment-1", '
        f'"sha256": "{huella}"}}}}}}\n',
        encoding="utf-8",
    )
    div = tmp_path / "divulgacion"
    shutil.copytree(DIVULGACION, div)
    problemas = dv.problemas_validacion(div, marcas)
    assert not any(p.startswith(f"{SLUG}:") for p in problemas)
    pagina = div / f"{SLUG}.html"
    pagina.write_text(
        pagina.read_text(encoding="utf-8").replace("Clasificación", "Clasificaciones", 1),
        encoding="utf-8",
    )
    problemas = dv.problemas_validacion(div, marcas)
    assert any(p.startswith(f"{SLUG}: sha256: la huella no coincide") for p in problemas)
