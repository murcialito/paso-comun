"""Historia #527: página «Historia de las vías pecuarias» (ADR 0106).

Las citas literales de los PDF de 1836, 1944 y 1975 son transcripciones del fundador sobre la
imagen; este test no las coteja con el PDF (capa de texto con errores de OCR).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
DIVULGACION = RAIZ / "site" / "divulgacion"
PAGINA = DIVULGACION / "historia.html"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
SLUG = "historia"
COMENTARIO = "https://github.com/murcialito/paso-comun/issues/527#issuecomment-7443659056"
NORMAS = ("BOE-A-1995-7241", "BOE-A-1945-503", "BOE-A-1836-2064", "BOE-A-1975-18987")


def _texto() -> str:
    return "\n".join(
        e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("T|")
    )


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def test_ca1_orden_cronologico_y_sin_1273() -> None:
    """CA1. Dado un visitante cuando lee la página entonces encuentra, en orden cronológico, la
    trashumancia y las agrupaciones de ganaderos, el declive tras la Edad Moderna, el paso de la
    Mesta a la Asociación General de Ganaderos (1836), las clasificaciones del siglo XX
    (Reglamento de 1944), las vías declaradas «innecesarias» o «excesivas», el fin del
    Reglamento (1975) y la Ley 3/1995. La fecha de 1273 no figura como hecho propio."""
    pagina = dv.leer_pagina(PAGINA)
    assert pagina.estado == "contenido" and pagina.slug == SLUG
    texto = _texto()
    titulos = [
        "La trashumancia y las agrupaciones de ganaderos",
        "El declive tras la Edad Moderna",
        "El paso de la Mesta a la Asociación General de Ganaderos (1836)",
        "Las clasificaciones del siglo XX",
        "Las vías declaradas innecesarias",
        "El fin del Reglamento de 1944",
        "La ley de 1995",
        "Qué significa para este proyecto",
    ]
    posiciones = [texto.index(t) for t in titulos]
    assert posiciones == sorted(posiciones)
    assert "1273" not in texto
    plano = _plano(texto)
    assert "«innecesarias»" in plano and "«excesivas»" in plano
    assert "no podrán clasificarse como" in plano
    assert "Nota para quien consulte un caso concreto" in plano


def test_ca2_cada_apartado_lleva_cita_y_las_cuatro_normas() -> None:
    """CA2. Dada cada fecha o hecho cuando aparece entonces lleva una cita de una fuente
    primaria (norma con su identificador del BOE); un test rechaza un apartado sin cita. Las
    normas citadas: BOE-A-1995-7241, BOE-A-1945-503, BOE-A-1836-2064 y BOE-A-1975-18987."""
    html = PAGINA.read_text(encoding="utf-8")
    for norma in NORMAS:
        assert norma in html, norma
    cuerpo = html[html.index("<article") : html.index("</article>")]
    apartados = re.split(r"<h2>", cuerpo)[1:]
    assert len(apartados) == 8
    for apartado in apartados[:-1]:
        assert "Cita:" in apartado and re.search(r"BOE-A-\d{4}-\d+", apartado), apartado[:60]


def test_ca3_sin_hechos_debiles_propios() -> None:
    """CA3. Dado un hecho de documentación débil (origen de la red, cifras de cabaña ganadera,
    1273) cuando se considera para el texto entonces se omite o se formula como «según X»."""
    texto = _plano(_texto()).lower()
    assert "1273" not in texto and "alfonso x" not in texto
    assert "cabezas" not in texto and "millones de" not in texto
    assert "según el preámbulo de la ley 3/1995" in texto


def test_ca4_sin_propietarios_ni_acusaciones() -> None:
    """CA4. Dado el texto cuando se revisa entonces no nombra propietarios ni fincas, no acusa a
    nadie de pérdida alguna y usa el vocabulario del proyecto (indicios)."""
    texto = _texto().lower()
    for vetada in (
        "propietari",
        "finca",
        "parcela",
        "referencia catastral",
        "ilegal",
        "usurp",
        "invasi",
        "colmenar",
        "chinchón",
        "belmonte",
        "villaconejos",
        "valdelaguna",
        "morata",
        "perales",
    ):
        assert vetada not in texto, vetada
    assert "indicios" in texto and "no afirma pérdidas ni responsabilidades" in texto


def test_ca5_sin_imagenes() -> None:
    """CA5. Dadas imágenes, si las hay, cuando se publican entonces tienen licencia y
    procedencia; sin imágenes no hay nada que comprobar."""
    assert not [e for e in dv.leer_pagina(PAGINA).eventos if e.startswith("I|")]


def test_ca6_marca_del_fundador_y_huella() -> None:
    """CA6. Dada la página cuando se publica entonces lleva la marca de validación del fundador
    en `curated/divulgacion/validaciones.json`, con `comentario` = el enlace de aprobación
    final, y la huella coincide (CA4 de #525)."""
    marca = dv.leer_marcas(MARCAS)[SLUG]
    assert marca["comentario"] == COMENTARIO
    assert marca["sha256"] == dv.huella(dv.leer_pagina(PAGINA))
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []


def test_ca7_registry_da_el_boe_de_enero_de_1945() -> None:
    """CA7. Dado el repositorio cuando se revisa REGISTRY.md entonces la fila del Reglamento de
    1944 da el BOE de 11-01-1945 (BOE-A-1945-503), no el de 11-02-1945."""
    registry = (RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    assert "BOE núm. 11, de 11-01-1945" in registry and "BOE-A-1945-503" in registry
    assert "BOE-1945-42.pdf" not in registry
