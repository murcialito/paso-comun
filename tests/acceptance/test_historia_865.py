"""Historia #865: modo Ruta del visor (la vía pecuaria como camino con nombre y su cinta de tramos).

Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H865 CAn» o «unidad: H865»
(controlador con la tabla `MODOS` real y dobles de mapa y vista, `cinta.js` puro y
`vista-cinta.js` con un documento falso), más comprobaciones estáticas de `site/`. Datos: el
campo `longitud_eje_m` de `vias.json` que añade `publicar-vias` desde el fichero interno de
tramos-indicio (ADR 0091), sin recalcular. ADR 0159.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_writer import JsonIndicioStretchWriter
from parcel_intel.adapters.published_layers.route_sink import ROUTE_KEYS
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.published_stretches import STRETCH_KM_WARNING
from tests.acceptance.test_historia_404 import Ambito, _load, _run
from tests.acceptance.test_historia_856 import _movil
from tests.adapters.indicio_stretch_files.test_json_writer import report
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
ESTILO = SITE / "estilo.css"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "ruta-865"
NUEVOS = ("cinta.js", "vista-cinta.js")
# Literales del comentario de la issue (#865), tal cual.
LITERALES = (
    "Recorre",  # #1126 (ADR 0181): el modo Ruta es la pestaña Recorre
    "Elige una vía pecuaria",
    "Tramo por comprobar",
    "Sin marcas automáticas en las fuentes consultadas",
    "Esto no dice si se puede o no pasar: señala qué partes conviene comprobar",
    "Esta vía no tiene eje calculado: no podemos dibujar su cinta",
)
# Textos que no venían en la issue, aprobados por el fundador el 2026-12-22 (`RUTA_PENDIENTES`).
PENDIENTES = (
    "{n} tramos por comprobar de esta vía no se pueden situar en la cinta",
    "1 tramo por comprobar de esta vía no se puede situar en la cinta",
    "Ninguna vía pecuaria con ese nombre",
)
VETADAS_RUTA = ("libre", "transitable", "cortado", "cortada", "usurpación", "ilegal", "invasión")


def _bloque_modo(ident: str) -> str:
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    inicio = modos.index(f'id: "{ident}"')
    fin = modos.find("\n  }),", inicio)
    return modos[inicio:fin]


def _config() -> str:
    return (SITE / "config.js").read_text(encoding="utf-8")


def test_ca1_boton_ruta_y_enlace_modo_ruta(tmp_path: Path) -> None:
    """CA1. Dada la barra de modos, cuando carga, entonces hay un botón «Ruta» (tras Caminos,
    44 px, `aria-pressed`) y `?modo=ruta` abre el modo; Caminos sigue por defecto."""
    assert_node_tests_pass("H865 CA1:", tmp_path)
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    # #1126 (ADR 0181): Caminos, Ruta e Historia son hoy Conoce, Recorre y Cuida; Recorre va tras
    # Conoce, que es la de por defecto, y `?modo=ruta` la abre por `normalizarEnlace`.
    assert re.findall(r'^    id: "([a-z]+)"', modos, re.MULTILINE) == ["conoce", "recorre", "cuida"]
    assert 'nombre: "Recorre"' in _bloque_modo("recorre")
    assert 'MODO_POR_DEFECTO = "conoce"' in modos
    enlace = (SITE / "enlace.js").read_text(encoding="utf-8")
    assert 'const MODO_RUTA = "ruta";' in enlace
    assert "modo === MODO_RUTA || modo === MODO_RECORRE" in enlace
    assert re.search(
        r"\.pc-modos__boton \{[^}]*min-height: var\(--tap\);", ESTILO.read_text("utf-8")
    )


def test_ca2_selector_de_vias_con_eje_ordenadas_y_sin_cinta(tmp_path: Path) -> None:
    """CA2. Dado el modo Ruta sin vía, entonces la tarjeta «Elige una vía pecuaria» ofrece un
    buscador con las vías con eje, por nombre, con municipio y tipo, y no hay cinta."""
    assert_node_tests_pass("H865 CA2:", tmp_path)
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert '<section class="pc-ruta" id="ruta" aria-labelledby="ruta-titulo" hidden>' in html
    assert 'titulo: "Elige una vía pecuaria"' in _config()


def test_ca3_elegir_via_carga_sus_municipios_y_escribe_el_enlace(tmp_path: Path) -> None:
    """CA3. Dado el selector o un clic en una vía del mapa, cuando se elige, entonces se cargan sus
    municipios (como mucho 2 en el piloto), se encuadra, se atenúa el resto, aparece la cinta y el
    enlace es `?modo=ruta&via=vp-…`; una vía desconocida o sin eje se ignora."""
    assert_node_tests_pass("H865 CA3:", tmp_path, minimum=2)
    enlace = (SITE / "enlace.js").read_text(encoding="utf-8")
    assert "const VIA = /^vp-[0-9A-Z]{7}(?:-\\d{1,2})?$/;" in enlace
    # Ninguna vía con eje cruza más de 2 municipios del piloto (tope de zona: 4).
    vias = json.loads((SITE / "datos" / "vias.json").read_text(encoding="utf-8"))["vias"]
    con_eje = [v for v in vias if v["longitud_eje_m"] is not None]
    assert con_eje and max(len(v["municipios"]) for v in con_eje) <= 2
    # Los ids publicados casan con el patrón del enlace.
    patron = re.compile(r"^vp-[0-9A-Z]{7}(?:-\d{1,2})?$")
    assert all(patron.match(v["id"]) for v in vias)


def test_ca4_una_cinta_con_los_indicios_en_su_km(tmp_path: Path) -> None:
    """CA4. Dada una vía con eje, entonces la cinta va de 0 a la longitud del eje, con nombre y
    tipo encima, marcas de km, ámbar en los tramos con indicio, gris el resto, mínimo de 8 px
    para los de menos de 4 px y marca de «muy corto»."""
    assert_node_tests_pass("H865 CA4:|unidad: H865", tmp_path, minimum=3)
    cinta = (SITE / "cinta.js").read_text(encoding="utf-8")
    assert "minimo = 8" in cinta and "umbral = 4" in cinta
    css = ESTILO.read_text(encoding="utf-8")
    assert "background: var(--capa-indicio)" in css
    assert re.search(r"\.pc-cinta__pista::before \{[^}]*background: var\(--color-muted\)", css)


def test_ca5_tramo_ambar_abre_la_ficha_de_siempre(tmp_path: Path) -> None:
    """CA5. Dado un tramo ámbar, cuando se pulsa (o Intro o Espacio), entonces el mapa lo centra y
    abre la ficha de siempre, y el tramo queda marcado mientras está abierta; el gris no hace
    nada."""
    assert_node_tests_pass("H865 CA5:", tmp_path)
    css = ESTILO.read_text(encoding="utf-8")
    assert ".pc-cinta__tramo--sin { pointer-events: none; }" in css
    assert re.search(r"\.pc-cinta__boton:focus-visible \{[^}]*outline: 3px", css)


def test_ca6_lista_accesible_textos_y_sin_desborde(tmp_path: Path) -> None:
    """CA6. Dado un lector de pantalla, entonces la cinta es `role="list"` con un texto por tramo
    («km 2,1–2,8: indicio a verificar»), lleva el aviso de los km y no desborda a 375 px."""
    assert_node_tests_pass("H865 CA6:", tmp_path)
    # El aviso de los km es copia literal del ya aprobado (#459).
    assert json.dumps(STRETCH_KM_WARNING, ensure_ascii=False) in _config()
    css = ESTILO.read_text(encoding="utf-8")
    assert re.search(r"\.pc-cinta__pista \{[^}]*position: relative;", css)
    assert re.search(r"\.pc-cinta__marca \{[^}]*white-space: nowrap;", css)
    assert ".pc-ruta__opciones" in _movil(css)


def test_ca7_paleta_ajustes_y_atribuciones(tmp_path: Path) -> None:
    """CA7. Dado el modo Ruta, entonces usa la paleta «hilo roto», los ajustes «Indicios a
    verificar» (desde #1108, «Estado de los caminos») y Mapa/Ortofoto,
    el «+N» y las atribuciones de siempre."""
    assert_node_tests_pass("H865 CA7:", tmp_path)
    bloque = _bloque_modo("recorre")
    assert 'paleta: "hiloRoto"' in bloque and 'fondo: "mapa"' in bloque
    assert "ESTADO_CAMINOS" in bloque  # #1108: el control común


def test_ca8_sin_eje_sin_situar_y_sin_indicios(tmp_path: Path) -> None:
    """CA8. Dada una vía sin eje, entonces se dice «Esta vía no tiene eje calculado: no podemos
    dibujar su cinta»; los indicios sin km se avisan con su lista; sin indicios, toda gris. Los
    textos que no venían en la issue (`RUTA_PENDIENTES`) solo se entregan con la marca de
    validación del fundador (aprobados el 2026-12-22), cuya huella debe cuadrar con ellos."""
    assert_node_tests_pass("H865 CA8:", tmp_path)
    guion = (
        'import { RUTA_PENDIENTES, RUTA_PENDIENTES_VALIDACION } from "./config.js";'
        "console.log(JSON.stringify("
        "{ textos: RUTA_PENDIENTES, marca: RUTA_PENDIENTES_VALIDACION }));"
    )
    datos: Any = _node_json(tmp_path, guion)
    assert sorted(datos["textos"].values()) == sorted(PENDIENTES)
    huella = hashlib.sha256(
        json.dumps(
            datos["textos"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    marca = datos["marca"]
    assert marca is not None, "textos aprobados el 2026-12-22: falta la marca"
    assert marca["sha256"] == huella, "textos cambiados sin renovar la marca"
    assert marca["fecha"] == "2026-12-29"  # textos renovados en #1108
    assert "github.com" not in marca["comentario"]
    # Sin marca, app.js no los entrega (la cinta con indicios sin situar no se dibuja).
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert app.count("RUTA_PENDIENTES_VALIDACION === null ? null") == 3


def test_ca9_candidatos_fuera_y_capas_del_modo(tmp_path: Path) -> None:
    """CA9. Dados los candidatos, entonces no entran en la cinta; Ruta enciende `vias_pecuarias`,
    `camino_actual` y `discrepancias`, no `candidatos`."""
    assert_node_tests_pass("H865 CA9:", tmp_path)
    # #1108: el modo ofrece los dos, apagados hasta encender el control.
    bloque = _bloque_modo("recorre")
    assert (
        'capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"])'
        in bloque
    )
    assert 'apagadas: Object.freeze(["discrepancias", "candidatos"])' in bloque


def _ambito_con_tramos(base: Path) -> tuple[Ambito, Path, str]:
    ambito = Ambito(base / "a")
    via = sorted(ambito.routes)[0]
    tramos = base / "tramos"
    JsonIndicioStretchWriter(tramos).write(report())
    fichero = tramos / "28043.json"
    doc: dict[str, Any] = json.loads(fichero.read_text(encoding="utf-8"))
    doc["ejes"][0]["via"] = via
    doc["ejes"][0]["longitud_eje_m"] = 4321.987
    fichero.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return ambito, tramos, via


def test_ca10_publicar_vias_anade_la_longitud_del_eje(tmp_path: Path) -> None:
    """CA10. Dado `publicar-vias` con el fichero interno de tramos-indicio, entonces cada vía lleva
    `longitud_eje_m` (2 decimales, o `null` si no tiene eje), sacada de ese fichero sin recalcular;
    la lista blanca y la procedencia lo recogen.

    Actualizado por #1148 (ADR 0184): `publicar-vias` calcula el eje con el mismo cálculo que
    `tramos-indicio` y el fichero interno solo se compara. Uno que da otra longitud (aquí,
    falseada) hace salir con 1 sin escribir nada; sin fichero, la longitud sale del cálculo
    (con el esqueleto doble de los tests)."""
    ambito, tramos, via = _ambito_con_tramos(tmp_path)
    pub = tmp_path / "pub"
    shutil.copytree(ambito.pub, pub)
    antes = (pub / "vias.json").read_bytes()
    code, out, err = _run(
        ["publicar-vias", "--cache", str(ambito.raw), "--publicado", str(pub)]
        + ["--salida", str(pub), "--tramos-indicio", str(tramos)]
    )
    assert code == 1
    assert "el eje calculado no coincide con el de tramos-indicio" in err
    assert (pub / "vias.json").read_bytes() == antes
    code, out, err = _run(
        ["publicar-vias", "--cache", str(ambito.raw), "--publicado", str(pub)]
        + ["--salida", str(pub), "--tramos-indicio", str(tmp_path / "no-existe")]
    )
    assert code == 0, err
    assert "eje publicado: " in out
    rutas = {v["id"]: v for v in _load(pub / "vias.json")["vias"]}
    assert all(set(v) - {"ejes_secundarios"} == ROUTE_KEYS for v in rutas.values())
    assert "longitud_eje_m" in ROUTE_KEYS
    assert any(v["longitud_eje_m"] is not None for v in rutas.values())
    sidecar = _load(pub / "vias.json.procedencia.json")
    assert sidecar["longitud_eje"]["metodo"].startswith("eje_franja")
    assert sidecar["longitud_eje"]["fichero"] == "ejes.json"
    # Lo publicado en el sitio tiene la misma forma.
    vias = json.loads((SITE / "datos" / "vias.json").read_text(encoding="utf-8"))["vias"]
    for v in vias:
        largo = v["longitud_eje_m"]
        assert largo is None or (isinstance(largo, float) and round(largo, 2) == largo > 0)


def test_ca11_peso_del_sitio_en_verde() -> None:
    """CA11. El script de peso del sitio sigue en verde sin tocar umbrales."""
    spec = importlib.util.spec_from_file_location(
        "peso_865", RAIZ / "scripts" / "comprobar_peso_sitio.py"
    )
    assert spec is not None and spec.loader is not None
    peso = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(peso)
    assert (peso.MAX_GEOJSON_BYTES, peso.MAX_SITE_BYTES, peso.MAX_SITE_GZIP) == (
        3_000_000,
        40_000_000,
        15_000_000,
    )
    assert peso.comprobar(SITE) == []
    for nombre in NUEVOS:
        assert "fetch" not in (SITE / nombre).read_text(encoding="utf-8"), nombre


def test_ca12_validar_modos_anuncio_y_textos_limpios(tmp_path: Path) -> None:
    """CA12. `validarModos` acepta el modo; el cambio se anuncia en `aria-live`; la lógica de la
    cinta se prueba pura (sin DOM). Invariantes: sin palabras vetadas ni referencias catastrales en
    los textos nuevos; ningún nombre de titular (la cinta solo lee `tramo` y la etiqueta)."""
    assert_node_tests_pass("H865 CA12:", tmp_path)
    cinta = (SITE / "cinta.js").read_text(encoding="utf-8")
    assert "document" not in cinta and "import " not in cinta
    for literal in (*LITERALES, *PENDIENTES):
        assert any(
            literal in (SITE / n).read_text(encoding="utf-8") for n in ("modos.js", "config.js")
        )
        bajo = literal.lower()
        for palabra in (*BANNED_WORDS, *VETADAS_RUTA):
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", bajo), palabra
        assert not CADASTRAL_REFERENCE_RE.search(literal)
    for nombre in NUEVOS:
        codigo = (SITE / nombre).read_text(encoding="utf-8")
        assert "titular" not in codigo and "propietari" not in codigo, nombre


@pytest.mark.integration
def test_ca12_capturas_adjuntas() -> None:
    """CA12. [integración] Capturas a 375 px y escritorio: vía con eje e indicios, sin indicios y
    sin eje, en claro y oscuro."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert 4 <= len(capturas) <= 8, nombres
    for esperado in (
        "ruta-escritorio-claro.png",
        "ruta-escritorio-oscuro.png",
        "ruta-movil-claro.png",
        "ruta-movil-oscuro.png",
        "sin-indicios-movil-claro.png",
        "sin-eje-movil-claro.png",
    ):
        assert esperado in nombres
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
