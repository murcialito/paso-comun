"""Historia #460: el visor muestra los indicios por tramos ordenados con km.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H460 CAn»).
CA10 (capturas en escritorio y móvil) es comprobación manual del diseñador; aquí se comprueba lo
automatizable (lista semántica, objetivos de 44 px, foco visible, tope de altura). CA8 se comprueba
también en Python: la huella de los textos aprobados.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass, copiar_visor

pytestmark = pytest.mark.acceptance


def _volcar_textos(workdir: Path) -> dict[str, object]:
    copia = copiar_visor(workdir)
    guion = (
        'import { TRAMOS_TEXTOS_VALIDACION, CONFIG } from "./config.js";'
        "console.log(JSON.stringify({ validacion: TRAMOS_TEXTOS_VALIDACION,"
        " textos: CONFIG.tramos.textos }));"
    )
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida: dict[str, object] = json.loads(proceso.stdout)
    return salida


def test_ca1_titulo_via_y_aviso_de_km(tmp_path: Path) -> None:
    """CA1. Dado un fichero `indicios_por_tramo@1` con un tramo `con_eje`, cuando se abre su
    ficha, entonces el título es `tramo.rotulo` tal cual, bajo él una línea «Vía <nombre de la
    vía>» solo si `vias.json` la conoce por el id `vp-…` (si no, sin esa línea), y el aviso de km
    de `tramo.aviso` literal y visible sin desplegar nada."""
    assert_node_tests_pass("H460 CA1:", tmp_path)


def test_ca2_lista_de_tramos(tmp_path: Path) -> None:
    """CA2. Dado un tramo con hermanos (misma propiedad `indicio` en el fichero del municipio
    abierto), cuando se abre su ficha, entonces aparece «Tramos de este indicio» con una fila por
    tramo en el orden del fichero (vía, km): rótulo corto «km a–b», longitud en m o km y, si
    `muy_corto`, la marca «muy corto». El tramo abierto lleva `aria-current` y no es enlace. Con
    un solo tramo no hay lista."""
    assert_node_tests_pass("H460 CA2:", tmp_path)


def test_ca3_elegir_otro_tramo(tmp_path: Path) -> None:
    """CA3. Dada la lista, cuando se pulsa (o se activa con teclado) otra fila, entonces el mapa
    selecciona ese tramo y se acerca a él, la ficha cambia a la suya y el enlace pasa a
    `?municipio=&tramo=<id nuevo>`, sin recargar ni cambiar de municipio. Hay además «Tramo
    anterior» y «Tramo siguiente» (deshabilitados en los extremos). Dado un caso no trivial: un
    indicio con dos tramos en vías distintas y otro con tramos de vía y km coincidentes en orden
    de fichero, cada fila abre su propio tramo."""
    assert_node_tests_pass("H460 CA3:", tmp_path)


def test_ca4_tramo_muy_corto(tmp_path: Path) -> None:
    """CA4. Dado un tramo `muy_corto`, cuando se abre su ficha o se ve la lista, entonces se marca
    con el texto (no solo con color) y su fila se atenúa; el tramo sigue siendo seleccionable y se
    dibuja igual en el mapa."""
    assert_node_tests_pass("H460 CA4:", tmp_path)


def test_ca5_herencia_explicada(tmp_path: Path) -> None:
    """CA5. Dado un tramo `con_eje`, cuando se abre su ficha, entonces la explicación aprobada de
    la herencia indica que ficha, fuentes, estado jurídico e imágenes son del indicio entero
    —con «{n}» tramos— y no específicos de ese tramo, y se ve junto a esas secciones."""
    assert_node_tests_pass("H460 CA5:", tmp_path)


def test_ca6_sin_eje(tmp_path: Path) -> None:
    """CA6. Dada una feature con `tramo.estado == "sin_eje"` (cualquier motivo cerrado de #458),
    cuando se abre, entonces la ficha es la de hoy, sin lista de tramos ni km, con el texto
    aprobado de «sin eje» (el mismo para todo motivo; el `motivo` y el `detalle` no se enseñan en
    bruto) y sin romper nada."""
    assert_node_tests_pass("H460 CA6:", tmp_path)


def test_ca7_formato_anterior_o_malformado(tmp_path: Path) -> None:
    """CA7. Dado un fichero del formato anterior (sin `tramo` ni `indicio`) o una feature con
    `tramo` malformado (km no numéricos, `rotulo` vacío, estado desconocido), cuando se abre,
    entonces la ficha se muestra como antes (con su aviso fijo) y el visor no lanza ni enseña
    «undefined»; una feature mala no estropea la lista de las demás."""
    assert_node_tests_pass("H460 CA7:", tmp_path)


def test_ca8_textos_con_huella_validada(tmp_path: Path) -> None:
    """CA8. Dado que los textos nuevos del visor llevan el visto bueno del fundador (constante de
    huella de los textos, comparada en un test como en #480), entonces el test pasa; si alguien
    cambia un texto sin renovar la huella, el test falla y el cambio no se fusiona."""
    assert_node_tests_pass("H460 CA8:", tmp_path)
    volcado = _volcar_textos(tmp_path / "huella")
    validacion = volcado["validacion"]
    assert isinstance(validacion, dict)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(validacion.get("fecha")))
    assert "issue #460" in str(validacion.get("comentario"))
    canonica = json.dumps(
        volcado["textos"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    calculada = hashlib.sha256(canonica.encode("utf-8")).hexdigest()
    assert validacion.get("sha256") == calculada, f"huella calculada: {calculada}"


def test_ca9_id_antiguo_abre_primer_tramo(tmp_path: Path) -> None:
    """CA9. Dado un enlace con un id antiguo de indicio (#185/#459), cuando se abre, entonces
    sigue abriendo el primer tramo y ahora con su lista y su rótulo (no se reimplementa la
    resolución; test de regresión)."""
    assert_node_tests_pass("H460 CA9:", tmp_path)
    assert_node_tests_pass("H459 CA4:", tmp_path, minimum=4)


def test_ca10_accesible_y_sin_desbordar(tmp_path: Path) -> None:
    """CA10. Dada la ficha en móvil (hoja inferior) y en escritorio (panel), cuando hay una lista
    de hasta 30 tramos, entonces se puede recorrer con teclado y lector de pantalla (lista
    semántica, foco visible, objetivos de ≥ 44 px), no desborda la hoja y la ficha ampliada y
    plegada de #185 sigue funcionando. Las capturas son del flujo del diseñador; aquí, lo
    automatizable."""
    assert_node_tests_pass("H460 CA10:", tmp_path)
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    reglas = re.findall(r"[^{}]*\.pc-tramos[^{}]*\{[^}]*\}", css)
    assert reglas and all("outline" not in regla for regla in reglas)


def test_ca11_acciones_sobre_el_tramo_elegido(tmp_path: Path) -> None:
    """CA11. Dada la ficha de un tramo, cuando se pulsa «Descargar GPX», «Enviar aviso» o
    «Copiar enlace», entonces siguen funcionando como hoy sobre el tramo elegido (regresión; el
    GPX no exporta `indicio`, `ids_anteriores` ni `tramo`)."""
    assert_node_tests_pass("H460 CA11:", tmp_path)
    assert_node_tests_pass("H459 CA13:", tmp_path)


def test_ca12_sin_identificadores_internos_ni_eventos_nuevos(tmp_path: Path) -> None:
    """CA12. Dado el visor entero, entonces no sale ningún `record_id`, `ti-…`, referencia
    catastral ni nombre de propietario, y la medición (#480) sigue contando una apertura de ficha
    como `ficha-<id>` sin eventos nuevos."""
    assert_node_tests_pass("H460 CA12:", tmp_path)
    for modulo in ("controlador.js", "vista.js", "config.js", "app.js"):
        fuente = (SITE / modulo).read_text(encoding="utf-8")
        assert re.search(r"\bti-[0-9a-f]{16}\b", fuente) is None, modulo
