"""Aceptación de la historia #1129: resumen del municipio y tramos en la ficha de vía."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.marcas import assert_marca
from tests.site import paginas
from tests.site.encaje import buscar_chrome, medir_botones_via
from tests.site.nodo import SITE, copiar_visor, run_node_tests

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]


def _node(workdir: Path, ca: int) -> None:
    resultado = run_node_tests(f"H1129 CA{ca}:", workdir)
    assert resultado.returncode == 0 and resultado.failed == 0, resultado.output
    assert resultado.passed >= 1, resultado.output


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _via_con_tramos_y_revisados() -> tuple[str, str]:
    """Municipio y trozo de una vía publicada con tramos en un municipio que además tiene tramos
    revisados: la ficha que lleva todos los botones nuevos."""
    for via in json.loads(_texto("datos/vias.json"))["vias"]:
        for trozo in via["trozos"]:
            ine = trozo["municipio"]
            capas = ("discrepancias", "candidatos")
            ficheros = [SITE / f"datos/{capa}/{ine}.geojson" for capa in capas]
            if trozo["astilla"] or not all(f.is_file() for f in ficheros):
                continue
            indicios, revisados = (
                json.loads(f.read_text(encoding="utf-8"))["features"] for f in ficheros
            )
            if revisados and any(
                (x["properties"].get("tramo") or {}).get("via") == via["id"] for x in indicios
            ):
                return ine, trozo["id"]
    raise AssertionError("ninguna vía publicada con tramos y revisados")


def test_ca1_resumen(tmp_path: Path) -> None:
    """CA1. Dado un municipio elegido en Conoce, la tarjeta `#conoce` muestra sin abrir «Más
    capas»: número de vías pecuarias, «unos N km», número de relatos y «N tramos por comprobar».
    Las vías son las de `vias.json` con algún trozo no astilla en el municipio; los km, la suma por
    vía de `longitud_idem_m` × `parte_del_tramo` de esos trozos; los relatos, las de esas vías con
    entrada en `relatos.json`."""
    _node(tmp_path, 1)
    html = _texto("index.html")
    assert html.index('id="conoce"') < html.index('id="conoce-resumen"') < html.index('id="ruta"')


def test_ca2_tramos_como_cuida(tmp_path: Path) -> None:
    """CA2. El número de tramos es el mismo que da la tarjeta de Cuida (`modeloCuida`, sin
    informativos) y es un enlace o botón que cambia a Cuida. Mostrarlo no enciende «Estado de los
    caminos» ni dibuja nada en el mapa."""
    _node(tmp_path, 1)  # el recuento, el botón y las capas apagadas se comprueban juntos
    assert 'botonDe("pc-boton pc-resumen__tramos"' in _texto("vista.js")


def test_ca3_vacios_y_fallos(tmp_path: Path) -> None:
    """CA3. Sin vías pecuarias, el resumen lo dice («En la cartografía que usamos no figuran vías
    pecuarias aquí») y omite km y relatos. Con 0 relatos se omite esa línea; con 0 tramos no se
    dice que todo esté comprobado; con un fichero caído no se muestra un recuento parcial."""
    _node(tmp_path, 3)


def test_ca4_tramos_de_la_via(tmp_path: Path) -> None:
    """CA4. Dada la ficha de una vía con N ≥ 1 tramos (`discrepancias` de sus municipios con
    `tramo.via` = id de la vía, sin informativos ni repetidos), aparece «Esta vía tiene N tramos
    por comprobar» (singular con 1) con «Verlos», que despliega la lista dentro de la ficha
    (accesible con teclado, `aria-expanded`); cada elemento abre la ficha de su tramo como en la
    lista de Cuida. Con N = 0 no aparece nada. Los revisados por una persona (`candidatos`) no
    llevan vía en el dato: si el municipio los tiene, la lista lo dice y remite a Cuida."""
    _node(tmp_path, 4)


def test_ca5_su_historia_arriba(tmp_path: Path) -> None:
    """CA5. Si la vía tiene relato, «Su historia» va al principio de la ficha, tras los datos
    básicos y la línea de tramos, y desaparece el botón de atajo. Sin relato, la ficha no cambia
    de orden."""
    vista = _texto("vista.js")
    ficha = vista[vista.index("function nodoFichaVia") : vista.index("function muestraConfianza")]
    orden = [
        ficha.index(marca)
        for marca in ("ficha-via__longitud", "pc-via-tramos", "pc-relato-seccion", "via.tipoVia")
    ]
    assert orden == sorted(orden)
    assert "pc-ficha__historia" not in vista + _texto("estilo.css")
    resultado = run_node_tests("H1112 CA1:", tmp_path)
    assert resultado.returncode == 0 and resultado.failed == 0, resultado.output


def test_ca6_recorre(tmp_path: Path) -> None:
    """CA6. En Recorre, el buscador de vías lleva el texto de ejemplo «Por ejemplo, Galiana». Al
    entrar en Recorre desde la vista de España sin vía ni municipio, el mapa encuadra la unión de
    los municipios con datos. No mueve el mapa si ya hay municipio o vía."""
    _node(tmp_path, 6)
    assert "ejemplo: CONFIG.textos.municipio.ejemploVia" in _texto("app.js")
    assert 'entrada.setAttribute("placeholder", textos.ejemplo)' in _texto("vista-cinta.js")


def test_ca7_inventario_en_metodologia() -> None:
    """CA7. El mensaje de inventario «sin localizar» deja el visor y pasa a una sección
    «Inventario de caminos» de `metodologia/`, redactado como resultado de una búsqueda fechada
    («no haberlo encontrado no significa que no exista»). Un test falla si `inventario.json`
    cambia de estado o de fecha y la página no. En el visor el bloque solo aparece para un
    municipio con inventario `publicado` (o con modelo de solicitud publicado)."""
    pagina = _texto("metodologia/index.html")
    seccion = pagina[pagina.index('<h2 id="inventario">Inventario de caminos</h2>') :]
    seccion = seccion[: seccion.index("<h2", 4)]
    assert "no haberlo encontrado no significa que no exista" in seccion
    publicadas = re.findall(
        r'<li data-ine="(\d{5})" data-estado="(\w+)" data-fecha="([\d-]+)">', seccion
    )
    inventario = json.loads(_texto("datos/inventario.json"))["municipios"]
    assert publicadas == [(m["ine"], m["estado"], m["fecha"]) for m in inventario]
    meses = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre"
    nombres = [*meses.split(), "diciembre"]
    for m in inventario:
        ano, mes, dia = m["fecha"].split("-")
        fila = seccion[seccion.index(f'data-ine="{m["ine"]}"') :].split("</li>")[0]
        assert f"{int(dia)} de {nombres[int(mes) - 1]} de {ano}" in fila and m["nombre"] in fila
    # La regla del visor (solo publicado o con modelo de solicitud) la cubren H238 y H249.
    assert 'entrada?.estado !== "publicado" && solicitud === null' in _texto("controlador.js")
    assert not paginas.problemas_validacion(SITE, RAIZ / "curated/paginas/validaciones.json")


def test_ca8_textos_y_movil(tmp_path: Path) -> None:
    """CA8. Los textos nuevos pasan las palabras vetadas de #1125, llevan marca de validación
    renovada y no contienen personas ni referencias catastrales. En móvil a 375 px no hay
    desplazamiento horizontal y los botones nuevos miden al menos 44 px."""
    guion = (
        'import { CONFIG, MUNICIPIO_TEXTOS_VALIDACION as m } from "./config.js";'
        "console.log(JSON.stringify([CONFIG.textos.municipio, m]));"
    )
    salida = subprocess.run(
        ["node", "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copiar_visor(tmp_path),
        check=True,
    ).stdout
    textos, marca = json.loads(salida)
    for cadena in textos.values():
        assert not any(palabra in cadena.lower() for palabra in BANNED_WORDS), cadena
        assert not CADASTRAL_REFERENCE_RE.search(cadena), cadena
    huella = json.dumps(textos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert_marca(marca, hashlib.sha256(huella.encode()).hexdigest())
    # Ancho y alto reales, medidos en Chrome a 375 px: cuenta lo que gana en la cascada.
    chrome = buscar_chrome()
    if chrome is None:
        assert not os.environ.get("CI"), "en CI hace falta Chrome para medir los botones"
        pytest.skip("sin Chrome: define CHROME para medir los botones")
    medida = medir_botones_via(chrome, *_via_con_tramos_y_revisados(), tmp_path / "perfil")
    assert medida["ancho"] == 375 and medida["desborde"] <= 0, medida
    botones = {nombre: alto for nombre, alto in medida.items() if nombre.startswith(".")}
    assert len(botones) == 4 and all(alto >= 44 for alto in botones.values()), botones


def test_ca9_medida_de_ficha_con_datos_fijos() -> None:
    """CA9. (Apunte de la revisión de #1140.) `test_ca8` de
    `tests/acceptance/test_historia_1128.py` deja de fijar ids de tramo de `site/datos`:
    `medir_ficha` sirve un GeoJSON de prueba fijo (en `tests/fixtures/historia_1128/`) con el caso
    que más ocupa (texto largo, aviso de km, «Revisado por una persona», «Ver cómo ha cambiado»),
    sigue midiendo el encaje en Chrome y sigue fallando en CI sin Chrome."""
    anterior = (RAIZ / "tests/acceptance/test_historia_1128.py").read_text(encoding="utf-8")
    assert "eaa4d27ca2e15fcf" not in anterior and "314aa78115b4370e" not in anterior
    assert "en CI hace falta Chrome" in anterior and "medir_ficha(" in anterior
    fichero = RAIZ / "tests/fixtures/historia_1128/discrepancias_28091.geojson"
    coleccion = json.loads(fichero.read_text(encoding="utf-8"))
    (tramo,) = coleccion["features"]
    propiedades = tramo["properties"]
    assert len(propiedades["texto"]) > 250 and propiedades["tramo"]["aviso"]
    assert propiedades["revision"]["estado"] == "revisado"
    assert coleccion["properties"]["recorrido"] and propiedades["recorrido"]
