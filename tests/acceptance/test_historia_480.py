"""Historia #480: analítica de visitas del visor sin cookies (GoatCounter, ADR 0095).

Un test por criterio. Los de comportamiento lanzan `tests/site/visor.test.mjs` con `node --test`
(casos `H480 CA<n>:`, ver `tests/site/nodo.py`) sobre `site/medicion.js`, que es puro y recibe por
inyección el entorno y la función que pide; los estáticos leen `site/` con la stdlib. La medición se
fusiona apagada: los criterios se prueban con una configuración sintética encendida.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.site.nodo import SITE, assert_node_tests_pass, dump_measurement_config

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CONFIG_JS = SITE / "config.js"
APP_JS = SITE / "app.js"
MEDICION_JS = SITE / "medicion.js"
INDEX = SITE / "index.html"
ESTILO = SITE / "estilo.css"
RUNBOOK = ROOT / "docs" / "runbook-medicion.md"
ADR_DIR = ROOT / "docs" / "adr"

ENDPOINT_RE = re.compile(r"^https://[a-z0-9-]+\.goatcounter\.com/count$")
FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COMENTARIO_RE = re.compile(
    r"^https://github\.com/murcialito/paso-comun/issues/\d+#issuecomment-\d+$"
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
OPCIONES_FETCH = (
    'method: "GET"',
    'mode: "no-cors"',
    'credentials: "omit"',
    'cache: "no-store"',
    'referrerPolicy: "strict-origin"',
    "keepalive: true",
)


# --- utilidades -----------------------------------------------------------------------------


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _sin_comentarios(codigo: str) -> str:
    return re.sub(r"^\s*//.*$", "", codigo, flags=re.MULTILINE)


def _funcion(codigo: str, nombre: str) -> str:
    """Cuerpo de `function <nombre>(...) {...}` de nivel superior, por llaves equilibradas."""
    m = re.search(rf"^(?:async )?function {nombre}\(", codigo, re.MULTILINE)
    assert m is not None, f"no hay función {nombre}"
    inicio = codigo.index("{", m.end())
    nivel = 0
    for i in range(inicio, len(codigo)):
        if codigo[i] == "{":
            nivel += 1
        elif codigo[i] == "}":
            nivel -= 1
            if nivel == 0:
                return codigo[m.start() : i + 1]
    raise AssertionError(f"llaves sin cerrar en {nombre}")


def _al_cambiar_enlace(app: str) -> str:
    m = re.search(r"alCambiarEnlace: \(estado\) => \{\n(.*?)\n  \},\n", app, re.DOTALL)
    assert m is not None, "no se encuentra alCambiarEnlace"
    return m.group(1)


def huella_textos(textos: object) -> str:
    """sha256 de la forma canónica de los textos (la misma `huella_textos` de #369)."""
    canonica = json.dumps(textos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonica.encode("utf-8")).hexdigest()


def problemas_para_encender(config: dict[str, object]) -> list[str]:
    """Lo que falta para encender la medición (CA8). Vacío si está apagada o todo está."""
    if config["activa"] is not True:
        assert config["activa"] is False, "MEDICION_ACTIVA debe ser true o false"
        return []
    medicion = config["medicion"]
    assert isinstance(medicion, dict)
    problemas: list[str] = []
    endpoint = medicion.get("endpoint")
    if not isinstance(endpoint, str) or not ENDPOINT_RE.fullmatch(endpoint):
        problemas.append("endpoint")
    if medicion.get("dominio") != "pasocomun.org":
        problemas.append("dominio")
    validacion = config["validacion"]
    if not isinstance(validacion, dict):
        problemas.append("MEDICION_TEXTOS_VALIDACION")
    else:
        fecha = validacion.get("fecha")
        if not isinstance(fecha, str) or not FECHA_RE.fullmatch(fecha):
            problemas.append("MEDICION_TEXTOS_VALIDACION.fecha")
        comentario = validacion.get("comentario")
        if not isinstance(comentario, str) or not COMENTARIO_RE.fullmatch(comentario):
            problemas.append("MEDICION_TEXTOS_VALIDACION.comentario")
        if validacion.get("sha256") != huella_textos(medicion.get("textos")):
            problemas.append("MEDICION_TEXTOS_VALIDACION.sha256")
    return problemas


def _encendido(tmp_path: Path, **cambios: str) -> Path:
    """Copia de `config.js` con la medición encendida y todo lo que CA8 exige."""
    texto = _leer(CONFIG_JS)
    actual = dump_measurement_config(tmp_path / "base")["medicion"]
    assert isinstance(actual, dict)
    huella = huella_textos(actual["textos"])
    valores = {
        "activa": "true",
        "endpoint": '"https://pasocomun.goatcounter.com/count"',
        "dominio": '"pasocomun.org"',
        "validacion": (
            'Object.freeze({ fecha: "2026-12-01", comentario: '
            '"https://github.com/murcialito/paso-comun/issues/480#issuecomment-1", '
            f'sha256: "{huella}" }})'
        ),
        **cambios,
    }
    sustituciones = [
        (
            "export const MEDICION_ACTIVA = false;",
            f"export const MEDICION_ACTIVA = {valores['activa']};",
        ),
        (
            "export const MEDICION_TEXTOS_VALIDACION = null;",
            f"export const MEDICION_TEXTOS_VALIDACION = {valores['validacion']};",
        ),
        ("    endpoint: null,", f"    endpoint: {valores['endpoint']},"),
        ('    dominio: "pasocomun.org",', f"    dominio: {valores['dominio']},"),
    ]
    for antes, despues in sustituciones:
        assert texto.count(antes) == 1, antes
        texto = texto.replace(antes, despues)
    destino = tmp_path / "config-encendido.js"
    destino.write_text(texto, encoding="utf-8")
    return destino


def _adr() -> str:
    candidatos = sorted(ADR_DIR.glob("0095-*.md"))
    assert len(candidatos) == 1, candidatos
    return _leer(candidatos[0])


# --- criterios -------------------------------------------------------------------------------


def test_ca1_una_peticion_get_sin_cookies_ni_scripts(tmp_path: Path) -> None:
    """CA1. Dado el visor con la medición encendida y servido desde `pasocomun.org`, cuando se
    carga, entonces sale **una** petición `GET` a `CONFIG.medicion.endpoint` con `p=/` (nunca
    `location.search`, `href` ni el título), con `credentials: "omit"`, `mode: "no-cors"`,
    `cache: "no-store"`, `referrerPolicy: "strict-origin"` y `keepalive: true`, y no se crea ninguna
    cookie ni se escribe en `localStorage`, `sessionStorage` o IndexedDB (espías como en #408). La
    medición no añade ningún `<script>` ni `<link>` a la página (CA1 de #85: los scripts de
    `index.html` siguen siendo solo `vendor/leaflet/leaflet.js` y `app.js`)."""
    assert_node_tests_pass("^H480 CA1:", tmp_path, minimum=2)
    app = _sin_comentarios(_leer(APP_JS))
    enviar = _funcion(app, "enviarMedicion")
    assert enviar.count("fetch(") == 1
    assert "fetch(url, {" in enviar
    for opcion in OPCIONES_FETCH:
        assert opcion in enviar, opcion
    montar = _funcion(app, "montarMedicion")
    for prohibido in ("location.search", "location.href", "document.title", "innerHTML"):
        assert prohibido not in enviar + montar, prohibido
    # Ni <script> ni <link> nuevos: la medición no crea elementos de carga.
    for prohibido in ('createElement("script")', 'createElement("link")', "count.js"):
        assert prohibido not in enviar + montar, prohibido
    html = _leer(INDEX)
    assert re.findall(r'<script[^>]*src="([^"]+)"', html) == ["vendor/leaflet/leaflet.js", "app.js"]
    assert "goatcounter" not in html.lower()


def test_ca2_un_fallo_de_la_medicion_no_afecta_al_visor(tmp_path: Path) -> None:
    """CA2. Dado el visor, cuando la petición de medición falla (`fetch` rechaza, bloqueada o sin
    red) o tarda, entonces el visor funciona igual: ninguna excepción ni promesa rechazada sin
    capturar sale de la medición, la carga no la espera y una medición posterior no se reintenta.
    (La línea de red que el propio navegador escribe para una petición bloqueada no es un error de
    JS y no se puede suprimir: lo dice el ADR.)"""
    assert_node_tests_pass("^H480 CA2:", tmp_path, minimum=1)
    app = _sin_comentarios(_leer(APP_JS))
    enviar = _funcion(app, "enviarMedicion")
    assert enviar.rstrip().endswith("}).catch(() => {});\n}")
    # La carga no espera: ni `await` de la medición ni reintentos.
    assert "await" not in enviar + _funcion(app, "montarMedicion")
    final = app[app.index("if (MEDICION_ACTIVA) medicion = montarMedicion();") :]
    assert final.strip().splitlines() == [
        "if (MEDICION_ACTIVA) medicion = montarMedicion();",
        "",
        "controlador.iniciar(normalizarEnlace(leerEnlace(location.search)));",  # #1126
        "medicion?.visita(); // no espera a la carga de los datos",
    ]
    assert "línea de red" in _adr()


def test_ca3_nota_de_privacidad_en_el_pie(tmp_path: Path) -> None:
    """CA3. Dado el visor con la medición encendida, cuando se mira el pie, entonces hay un
    desplegable «Privacidad» (`<details id="privacidad">` dentro de `footer.pie`) con los textos de
    `CONFIG.medicion.textos`: qué se mide (visitas y qué municipios, indicios, tramos y vías se
    abren, en agregado), con qué proveedor y dónde, que no hay cookies, que no se mide nada en el
    modo recorrer ni en los avisos y que la posición del modo recorrer no sale del dispositivo. Los
    textos llevan la marca de validación del fundador `MEDICION_TEXTOS_VALIDACION` (fecha, enlace al
    comentario y sha256 de su forma canónica, la misma `huella_textos` de #369). Con la medición
    apagada, el desplegable sigue `hidden` y vacío."""
    html = _leer(INDEX)
    pie = re.search(r'<footer class="pie">(.*?)</footer>', html, re.DOTALL)
    assert pie is not None
    assert (
        '<details id="privacidad" class="pie-privacidad" hidden><summary>Privacidad</summary>'
        '<div id="privacidad-texto"></div></details>'
    ) in pie.group(1)
    assert html.count('id="privacidad"') == 1
    config = dump_measurement_config(tmp_path)
    medicion = config["medicion"]
    assert isinstance(medicion, dict)
    textos = medicion["textos"]
    assert isinstance(textos, dict)
    assert set(textos) == {"resumen", "parrafos"}
    assert textos["resumen"] == "Privacidad"
    parrafos = textos["parrafos"]
    assert isinstance(parrafos, list) and parrafos
    junto = " ".join(parrafos)
    for idea in (
        "visitas",
        "municipios, tramos y vías pecuarias",
        "solo en totales",
        "GoatCounter",
        "Unión Europea",
        "No usamos cookies",
        "modo recorrer",
        "avisos con foto no se cuentan",
        "nunca sale de tu dispositivo",
    ):
        assert idea in junto, idea
    for texto in [textos["resumen"], *parrafos]:
        assert banned_words_in(texto) == (), texto[:80]
    # Marca de validación: null hasta que el fundador valide; si la hay, con la huella de ahora.
    validacion = config["validacion"]
    if validacion is not None:
        assert isinstance(validacion, dict)
        assert validacion.get("sha256") == huella_textos(textos)
    # Se pinta con textContent (nunca innerHTML) y solo se muestra al montar la medición.
    app = _sin_comentarios(_leer(APP_JS))
    montar = _funcion(app, "montarMedicion")
    assert 'nota.querySelector("summary").textContent = textos.resumen;' in montar
    assert "p.textContent = parrafo;" in montar
    assert "nota.hidden = false;" in montar
    assert "innerHTML" not in montar
    fuera = app.replace(montar, "")
    assert '"privacidad' not in fuera
    assert re.findall(r".*montarMedicion\(\)", fuera) == [
        "if (MEDICION_ACTIVA) medicion = montarMedicion()"
    ]
    # Estilo con los tokens del sistema y foco visible.
    css = _leer(ESTILO)
    bloque = css[css.index(".pie-privacidad {") : css.index(".pie-privacidad p")]
    assert ":focus-visible { outline: 3px solid var(--color-focus)" in bloque
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|outline: none", bloque)


def test_ca4_el_adr_documenta_eleccion_datos_coste_cierre_y_retirada() -> None:
    """CA4. Dado el ADR, cuando se lee, entonces documenta la elección (y por qué no Cloudflare Web
    Analytics ni el proxy), los datos que recoge el proveedor, dónde se guardan, el coste (cero),
    qué pasa si el servicio cierra y cómo quitarlo."""
    adr = _adr()
    assert "- Historia: #480" in adr
    assert "- Estado: aceptado" in adr
    for tema in (
        "GoatCounter",
        "Cloudflare Web Analytics",
        "do not log query strings",
        "Proxy de Cloudflare",
        "Datos en el proveedor",
        "Finlandia y Alemania",
        "Coste: cero",
        "cerrara",
        "Cómo quitarlo",
        "MEDICION_ACTIVA = false",
    ):
        assert tema in adr, tema


def test_ca5_un_evento_por_estado_del_enlace(tmp_path: Path) -> None:
    """CA5. Dado cómo el visor guarda el estado en la URL, cuando cambia (`alCambiarEnlace`),
    entonces se envía un **evento** (`e=true`) cuyo nombre sale solo de
    `escribirEnlace`/`leerEnlace` por la función pura `eventoDeEstado` de `site/medicion.js`:
    `municipio-<ine>`, `ficha-<16 hex>` (indicio o tramo a verificar) o `via-<CD_VP>` (con «,» →
    «-»). Cada nombre se envía como mucho una vez por carga de página y nunca más de
    `CONFIG.medicion.maxEventos` (30) en total. Un estado que no tiene la forma esperada no envía
    nada."""
    assert_node_tests_pass("^H480 CA5:", tmp_path, minimum=3)
    app = _sin_comentarios(_leer(APP_JS))
    cuerpo = _al_cambiar_enlace(app)
    lineas = [linea.strip() for linea in cuerpo.splitlines()]
    assert lineas[-1].startswith("medicion?.estado(estado);"), lineas
    assert cuerpo.index("history.replaceState") < cuerpo.index("medicion?.estado(estado)")
    # El nombre no se lee de `location`: solo del objeto que recibe alCambiarEnlace.
    assert app.count("medicion?.estado(") == 1
    config = dump_measurement_config(tmp_path / "cfg")["medicion"]
    assert isinstance(config, dict)
    assert config["maxEventos"] == 30


def test_ca6_solo_app_js_pide_y_nada_de_avisos_ni_posicion_llega(tmp_path: Path) -> None:
    """CA6. Test: ningún módulo de `site/` salvo `app.js` hace la petición de medición;
    `site/medicion.js` es puro (sin `fetch`, `document`, `navigator`, `location`, `geolocation`,
    almacenamiento ni imports); `eventoDeEstado` y `urlDeMedicion` solo admiten los parámetros `p`,
    `e` y `r` (lista blanca) y ningún dato de avisos (`avisos.js`, `vista-avisos.js`) ni de posición
    (`recorrer.js`, `recorrer-aviso.js`) llega a ellos; con el modo recorrer activo
    (`recorrido.estaActivo()`), no sale ningún evento. El único origen externo nuevo es
    `https://<código>.goatcounter.com/count`, solo en `config.js` (se amplía la lista de #85 CA1,
    sin relajar el resto)."""
    assert_node_tests_pass("^H480 CA6:", tmp_path, minimum=2)
    medicion = _sin_comentarios(_leer(MEDICION_JS))
    assert not re.search(r"^\s*import\b", medicion, re.MULTILINE)
    for prohibido in ("fetch", "document", "navigator", "location", "geolocation", "Storage"):
        assert prohibido not in medicion, prohibido
    # Solo app.js importa medicion.js y solo app.js pide con `fetch`.
    for modulo in sorted(SITE.glob("*.js")):
        codigo = _sin_comentarios(_leer(modulo))
        if modulo.name != "app.js":
            assert "medicion.js" not in codigo, modulo.name
            assert "enviarMedicion" not in codigo, modulo.name
        if modulo.name != "config.js":
            assert "goatcounter.com" not in codigo, modulo.name
        if modulo.name not in ("app.js", "medicion.js"):
            assert "crearMedidor" not in codigo, modulo.name
    # Los módulos de avisos y del modo recorrer no saben nada de la medición.
    for nombre in ("avisos.js", "vista-avisos.js", "recorrer.js", "recorrer-aviso.js"):
        codigo = _leer(SITE / nombre).lower()
        assert "medici" not in codigo and "goatcounter" not in codigo, nombre
    app = _sin_comentarios(_leer(APP_JS))
    montar = _funcion(app, "montarMedicion")
    avisos = _funcion(app, "montarAvisos")
    assert "medicion" not in avisos
    # El entorno que se inyecta: solo host, preferencias, modo recorrer y referente.
    entorno = re.search(r"entorno: \(\) => \(\{(.*?)\}\),", montar, re.DOTALL)
    assert entorno is not None
    claves = re.findall(r"^\s*(\w+):", entorno.group(1), re.MULTILINE)
    assert claves == ["hostname", "webdriver", "gpc", "dnt", "recorriendo", "referrer"]
    assert "recorriendo: recorrido?.estaActivo?.() === true," in entorno.group(1)
    for prohibido in ("geolocation", "posicion", "coords", "punto", "aviso"):
        assert prohibido not in montar.lower(), prohibido


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_prueba_real_con_el_panel_de_goatcounter() -> None:
    """CA7. [integración] `[pendiente-local]` Dado el despliegue con la medición encendida, cuando
    el fundador abre el panel de GoatCounter, entonces ve la visita y los eventos de una prueba
    hecha desde el móvil y desde el ordenador (abriendo un municipio, un indicio y una vía), y
    comprueba en las herramientas del navegador que no hay cookies ni almacenamiento de
    `pasocomun.org` ni de `goatcounter.com`."""
    runbook = _leer(RUNBOOK)
    cabecera = re.search(r"^## (?:\d+\. )?Prueba real \(CA7\)$", runbook, re.MULTILINE)
    assert cabecera is not None, "falta la sección de la prueba real en el runbook"
    registro = runbook.index("## Registro de pruebas")
    seccion = runbook[cabecera.start() : registro]
    for paso in ("municipio", "indicio", "vía", "cookies", "Almacenamiento", "goatcounter.com"):
        assert paso in seccion, paso
    tabla = runbook[registro:]
    assert (
        "| Dispositivo | Navegador | Fecha | Visita | Eventos | Sin cookies ni almacenamiento |"
        in tabla
    )
    filas = [
        linea
        for linea in tabla.splitlines()
        if linea.startswith("| ") and not linea.startswith(("| Dispositivo", "|---"))
    ]
    if not filas:
        pytest.skip(
            "pendiente-local: el fundador enciende la medición (docs/runbook-medicion.md), prueba "
            "desde el móvil y el ordenador y anota el resultado en el registro del runbook"
        )
    assert len(filas) >= 2
    for fila in filas:
        celdas = [c.strip() for c in fila.strip().strip("|").split("|")]
        assert celdas[3:6] == ["sí", "sí", "sí"], fila


def test_ca8_encender_exige_endpoint_dominio_y_validacion(tmp_path: Path) -> None:
    """CA8. Dado `MEDICION_ACTIVA` en `site/config.js`, cuando pasa la suite, entonces: con `false`
    no sale ninguna petición de medición y el desplegable de CA3 queda oculto; con `true`, un test
    exige que `CONFIG.medicion.endpoint` case `^https://[a-z0-9-]+\\.goatcounter\\.com/count$`,
    `dominio` sea `"pasocomun.org"` y `MEDICION_TEXTOS_VALIDACION` lleve una huella igual a la de
    los textos de ahora (cambiar un texto la invalida). Encender sin cualquiera de ellos hace fallar
    CI y dice cuál falta (como #369 CA10)."""
    # La configuración real: o apagada, o encendida con todo (si no, CI falla aquí).
    real = dump_measurement_config(tmp_path / "real")
    assert problemas_para_encender(real) == []
    if real["activa"] is False:
        assert "export const MEDICION_ACTIVA = false;" in _leer(CONFIG_JS)
        assert 'hidden><summary>Privacidad</summary><div id="privacidad-texto"></div>' in _leer(
            INDEX
        )
    assert_node_tests_pass("^H480 CA8:", tmp_path / "nodo", minimum=1)
    # Encendida con todo: pasa.
    completa = dump_measurement_config(tmp_path / "completa", _encendido(tmp_path / "e0"))
    assert completa["activa"] is True
    assert problemas_para_encender(completa) == []
    # Encendida sin cualquiera de ellos: falla, y dice cuál.
    casos: list[tuple[str, dict[str, str]]] = [
        ("endpoint", {"endpoint": "null"}),
        ("endpoint", {"endpoint": '"https://otro.ejemplo.org/count"'}),
        ("endpoint", {"endpoint": '"http://pasocomun.goatcounter.com/count"'}),
        ("dominio", {"dominio": '"murcialito.github.io"'}),
        ("MEDICION_TEXTOS_VALIDACION", {"validacion": "null"}),
        (
            "MEDICION_TEXTOS_VALIDACION.sha256",
            {
                "validacion": 'Object.freeze({ fecha: "2026-12-01", comentario: '
                '"https://github.com/murcialito/paso-comun/issues/480#issuecomment-1", sha256: "'
                + "0" * 64
                + '" })'
            },
        ),
        (
            "MEDICION_TEXTOS_VALIDACION.comentario",
            {
                "validacion": 'Object.freeze({ fecha: "2026-12-01", comentario: "ok", sha256: "'
                + "0" * 64
                + '" })'
            },
        ),
    ]
    for k, (esperado, cambios) in enumerate(casos):
        config = dump_measurement_config(
            tmp_path / f"c{k}", _encendido(tmp_path / f"e{k + 1}", **cambios)
        )
        problemas = problemas_para_encender(config)
        assert esperado in problemas, (esperado, problemas)
    # La marca es la de los textos de ahora: cambiar un texto la invalida.
    medicion = real["medicion"]
    assert isinstance(medicion, dict)
    textos = medicion["textos"]
    assert isinstance(textos, dict)
    otra = huella_textos({**textos, "resumen": "Otra cosa"})
    assert otra != huella_textos(textos)
    assert SHA256_RE.fullmatch(otra)


def test_ca9_sin_medir_fuera_del_dominio_ni_con_gpc_dnt_o_webdriver(tmp_path: Path) -> None:
    """CA9. Dado el visor con la medición encendida, cuando `location.hostname` no es exactamente
    `CONFIG.medicion.dominio` (local, `localhost`, la URL antigua de Pages antes de redirigir),
    `navigator.webdriver` es `true`, `navigator.globalPrivacyControl` es `true` o
    `navigator.doNotTrack` es `"1"`, entonces no sale ninguna petición (ni la visita ni los
    eventos). La decisión la toma la función pura `puedeMedir`, con esos valores inyectados."""
    assert_node_tests_pass("^H480 CA9:", tmp_path, minimum=1)
    montar = _funcion(_sin_comentarios(_leer(APP_JS)), "montarMedicion")
    for lectura in (
        "hostname: location.hostname,",
        "webdriver: globalThis.navigator?.webdriver,",
        "gpc: globalThis.navigator?.globalPrivacyControl,",
        "dnt: globalThis.navigator?.doNotTrack,",
    ):
        assert lectura in montar, lectura
    assert "export function puedeMedir(" in _leer(MEDICION_JS)


def test_ca10_el_referente_solo_lleva_el_host_externo(tmp_path: Path) -> None:
    """CA10. Dado el parámetro `r`, cuando se envía la visita, entonces solo lleva el **nombre de
    host** de `document.referrer` si es de otro sitio (`https://www.ejemplo.org/a?b` →
    `www.ejemplo.org`); si está vacío, no es una URL válida o es del propio `dominio`, no se envía
    `r`. Los eventos nunca llevan `r`."""
    assert_node_tests_pass("^H480 CA10:", tmp_path, minimum=1)
    montar = _funcion(_sin_comentarios(_leer(APP_JS)), "montarMedicion")
    assert "referrer: document.referrer," in montar
