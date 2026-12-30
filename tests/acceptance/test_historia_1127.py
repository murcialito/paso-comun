"""Historia #1127: modo Cuida, recuento y lista de tramos del municipio (épica #1136). El
comportamiento se ejercita en `tests/site/visor.test.mjs` («H1127 CAn»); aquí van además las
comprobaciones estáticas de `site/` y las capturas de `docs/diseno/capturas/cuida-1127/`."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.acceptance.test_historia_1125 import VETADO
from tests.site.nodo import assert_node_tests_pass, copiar_visor

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "cuida-1127"


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _textos_cuida(workdir: Path) -> tuple[dict[str, object], dict[str, str]]:
    copia = copiar_visor(workdir)
    guion = (
        'import { CONFIG, CUIDA_TEXTOS_VALIDACION } from "./config.js";'
        "console.log(JSON.stringify([CONFIG.textos.cuida, CUIDA_TEXTOS_VALIDACION]));"
    )
    proceso = subprocess.run(
        ["node", "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        check=True,
    )
    textos, marca = json.loads(proceso.stdout)
    return textos, marca


def _cadenas(valor: object) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    assert isinstance(valor, dict)
    return [c for v in valor.values() for c in _cadenas(v)]


def test_ca1_frase_y_enlace_a_contacto(tmp_path: Path) -> None:
    """CA1. Dada la pestaña Cuida, cuando se abre, entonces su tarjeta lleva una sola frase que
    dice qué son los tramos por comprobar y qué puede hacer la persona, con enlace a
    `contacto/`."""
    assert_node_tests_pass("^H1127 CA1:", tmp_path)
    assert 'id="cuida" aria-labelledby="cuida-titulo" hidden' in _texto("index.html")


def test_ca2_recuento_del_municipio(tmp_path: Path) -> None:
    """CA2. Dado un municipio con tramos, cuando se está en Cuida, entonces la tarjeta muestra
    «N por comprobar · M revisados por una persona» (con singular correcto), sin depender de los
    interruptores de capa. Cambiar de municipio lo actualiza."""
    assert_node_tests_pass("^H1127 CA2:", tmp_path)


def test_ca3_filas(tmp_path: Path) -> None:
    """CA3. Dado ese municipio, entonces debajo hay una lista con los N tramos. Cada fila es un
    botón con la confianza en texto, la longitud, el nombre de la vía y los km si el dato los trae
    (si no, su etiqueta publicada) y «revisado por una persona» cuando lo es."""
    assert_node_tests_pass("^H1127 CA3:", tmp_path)


def test_ca3_en_escritorio_todas_las_filas_caben_en_el_panel() -> None:
    """CA3 y CA5 (revisión de #1139): en escritorio se desplaza el dock, sin caja propia ni alto
    mínimo en la lista que la saque del panel en ventanas bajas."""
    css = _texto("estilo.css")
    escritorio = css[css.index("/* Escritorio: el dock es el que se desplaza") :]
    escritorio = escritorio[: escritorio.index("/* --- Modo Ruta")]
    assert re.search(
        r'data-modo="cuida"\] \.pc-dock \{[^}]*min-height: 0; overflow-y: auto', escritorio
    )
    assert re.search(r"\.pc-cuida__lista \{ overflow: visible; \}", escritorio)
    assert not re.search(r"\.pc-cuida__lista \{[^}]*min-height", css)
    # #1128: en ventanas bajas la leyenda ya no va detrás de la lista; va plegada tras su botón.
    assert not re.search(r"\.pc-leyenda \{ order: 1; \}", css)
    assert re.search(
        r"max-height: 799px\)[\s\S]*?"
        r'\.pc-leyenda__plegar\[aria-expanded="false"\] \+ \.pc-leyenda \{ display: none; \}',
        css,
    )


def test_ca4_orden(tmp_path: Path) -> None:
    """CA4. Dada la lista, entonces nace ordenada de más a menos confianza (sin dato, al final; a
    igualdad, el más largo primero) y un control permite invertir el orden y anuncia el vigente."""
    assert_node_tests_pass("^H1127 CA4:", tmp_path)


def test_ca5_pulsar_una_fila(tmp_path: Path) -> None:
    """CA5. Dada una fila, cuando se pulsa, entonces el mapa se acerca al tramo y se abre su ficha,
    con la capa encendida, y el enlace lleva `tramo=`. Al cerrar la ficha, la lista sigue igual y
    el foco vuelve a la fila."""
    assert_node_tests_pass("^H1127 CA5:", tmp_path)


def test_ca6_estados(tmp_path: Path) -> None:
    """CA6. Sin municipio se invita a buscar uno sin cifras; sin tramos se dice sin dar a entender
    que todo esté comprobado; mientras carga, «Cargando…»; si falla un fichero, se dice y no hay
    recuento parcial."""
    assert_node_tests_pass("^H1127 CA6:", tmp_path)


def test_ca7_kit_de_campo(tmp_path: Path) -> None:
    """CA7. Dado un municipio con kit de campo, la tarjeta ofrece «Kit de campo», que despliega la
    hoja y lleva el foco a la sección existente; sin kit, no aparece."""
    assert_node_tests_pass("^H1127 CA7:", tmp_path)
    app = _texto("app.js")
    assert "function verKit()" in app and 'getElementById("kit-titulo")' in app
    assert "abrirHojaCapas();" in app.split("function verKit()")[1][:200]


def test_ca8_puntos_en_el_mapa(tmp_path: Path) -> None:
    """CA8. Con zoom menor que 14 cada tramo lleva en su punto medio un punto claro con contorno
    grafito, sin rojo ni ámbar, que desaparece al acercar o al salir de Cuida; pulsarlo hace lo
    mismo que su fila. Capturas en claro y oscuro, sobre mapa y ortofoto."""
    assert_node_tests_pass("^H1127 CA8:", tmp_path)
    for nombre in (
        "cuida-escritorio-claro.png",
        "cuida-escritorio-oscuro.png",
        "cuida-mapa-escritorio-claro.png",
        "cuida-movil-oscuro.png",
    ):
        assert (CAPTURAS / nombre).is_file(), nombre


def test_ca9_movil(tmp_path: Path) -> None:
    """CA9. En un móvil de 375 px quedan a la vista la frase y el recuento, la lista se despliega y
    pliega con un botón con `aria-expanded`, con desplazamiento propio. En las otras pestañas la
    tarjeta no se ve."""
    assert_node_tests_pass("^H1127 CA9:", tmp_path)
    css = _texto("estilo.css")
    assert '.pc-cuida[data-lista="cerrada"] .pc-cuida__panel { display: none; }' in css
    assert re.search(r"\.pc-cuida__lista \{ max-height: \d+vh; \}", css)
    assert re.search(r"\.pc-cuida__lista \{[^}]*overflow-y: auto", css)


def test_ca10_textos(tmp_path: Path) -> None:
    """CA10. Los textos nuevos pasan las palabras vetadas y la lista de #1125, no contienen
    referencias catastrales, y el aviso global y las atribuciones siguen visibles. El estado de
    los caminos sigue apagado fuera de Cuida."""
    assert_node_tests_pass("^H1127 CA10:", tmp_path)
    textos, marca = _textos_cuida(tmp_path / "textos")
    for cadena in _cadenas(textos):
        assert banned_words_in(cadena) == (), cadena
        assert not VETADO.search(cadena), cadena
        assert not CADASTRAL_REFERENCE_RE.search(cadena), cadena
    huella = json.dumps(textos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert marca["sha256"] == hashlib.sha256(huella.encode()).hexdigest()
    assert 'class="pc-avisos"' in _texto("index.html")


def test_ca11_estilos() -> None:
    """CA11. Dado `site/estilo.css`, no queda el comentario huérfano de `.pie-aviso` y «Todos las
    entidades» dice «Todas las entidades»."""
    css = _texto("estilo.css")
    assert "aviso obligatorio de la licencia de vías pecuarias, en el pie" not in css
    assert "Todos las entidades" not in css and "Todas las entidades" in css
