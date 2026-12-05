"""Historia #369: formulario de aviso con foto en el visor (foto sin metadatos, ubicación
declarada, interruptor apagado). ADR 0058, ADR 0077 y el ADR de #369 (0081).

Un test por criterio. Los de comportamiento lanzan `tests/site/visor.test.mjs` con `node --test`
(casos `H369 CA<n>:`, ver `tests/site/nodo.py`); los estáticos leen `site/` con la stdlib. Las
fotos de prueba son sintéticas (`tests/fixtures/avisos/LEEME.md`).
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path

import pytest
from PIL import Image

from parcel_intel.domain.notice import MONTH_NAMES, PUBLIC_TEMPLATES
from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_worker import dump_constants
from tests.site.nodo import (
    AVISOS_FIXTURES,
    SITE,
    assert_node_tests_pass,
    clean_jpegs,
    dump_notice_config,
    dump_viewer_contract,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CONFIG_JS = SITE / "config.js"
APP_JS = SITE / "app.js"
AVISOS_JS = SITE / "avisos.js"
VISTA_AVISOS_JS = SITE / "vista-avisos.js"
ESTILO = SITE / "estilo.css"
INDEX = SITE / "index.html"
RUNBOOK = ROOT / "docs" / "runbook-avisos.md"
NAVEGADORES = AVISOS_FIXTURES / "navegadores"

SCRIPT_TURNSTILE = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
RECEPTOR_RE = re.compile(r"^https://paso-comun-avisos\.[a-z0-9-]+\.workers\.dev/avisos$")
FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COMENTARIO_RE = re.compile(
    r"^https://github\.com/murcialito/paso-comun/issues/\d+#issuecomment-\d+$"
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


# --- utilidades -----------------------------------------------------------------------------


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _sin_comentarios(codigo: str) -> str:
    return re.sub(r"^\s*//.*$", "", codigo, flags=re.MULTILINE)


def _sin_modo_recorrer(codigo: str) -> str:
    """Quita de app.js el montaje del modo recorrer (historia #408), que sí usa la geolocalización
    del navegador (solo para mostrar la posición de quien lo activa); el formulario de avisos no."""
    return re.sub(
        r"const recorrido = crearRecorrido\(.*?"
        r'document\.getElementById\("recorrer-aviso"\)\.addEventListener\([^\n]*\n',
        "",
        codigo,
        flags=re.DOTALL,
    )


def _funcion(codigo: str, nombre: str) -> str:
    """Cuerpo de `function <nombre>(...) {...}` de nivel superior, por llaves equilibradas."""
    m = re.search(rf"^(?:async )?function {nombre}\(", codigo, re.MULTILINE)
    assert m is not None, f"no hay función {nombre}"
    # Salta la lista de parámetros (puede llevar llaves de desestructuración, historia #541).
    parentesis = 1
    fin_parametros = m.end()
    while parentesis:
        parentesis += {"(": 1, ")": -1}.get(codigo[fin_parametros], 0)
        fin_parametros += 1
    inicio = codigo.index("{", fin_parametros)
    nivel = 0
    for i in range(inicio, len(codigo)):
        if codigo[i] == "{":
            nivel += 1
        elif codigo[i] == "}":
            nivel -= 1
            if nivel == 0:
                return codigo[m.start() : i + 1]
    raise AssertionError(f"llaves sin cerrar en {nombre}")


def _sin_aviso_de_uso(montar: str) -> str:
    """`montarAvisos` sin el envío del aviso de uso (historia #499): sus comprobaciones son las del
    envío del aviso con foto y el de uso tiene las suyas en `test_historia_499.py`."""
    uso = re.search(r"^  async function enviarUso\(", montar, re.MULTILINE)
    assert uso is not None
    fin = montar.index("\n  }\n", uso.start()) + len("\n  }\n")
    return montar[: uso.start()] + montar[fin:]


def _textos(valor: object) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return []


def _normalizar(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")


def huella_textos(textos: object) -> str:
    """sha256 de la forma canónica de `CONFIG.avisos.textos` (la que valida el fundador)."""
    canonica = json.dumps(textos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonica.encode("utf-8")).hexdigest()


def problemas_para_encender(config: dict[str, object], sitio: Path = SITE) -> list[str]:
    """Lo que falta para encender el interruptor (CA10). Vacío si está apagado o todo está."""
    if config["abiertos"] is not True:
        assert config["abiertos"] is False, "AVISOS_ABIERTOS debe ser true o false"
        return []
    avisos = config["avisos"]
    assert isinstance(avisos, dict)
    problemas: list[str] = []
    receptor = avisos.get("receptor")
    if not isinstance(receptor, str) or not RECEPTOR_RE.fullmatch(receptor):
        problemas.append("receptor")
    sitekey = avisos.get("sitekey")
    if not isinstance(sitekey, str) or not sitekey.strip():
        problemas.append("sitekey")
    responsable = avisos.get("responsable")
    if not isinstance(responsable, str) or not responsable.strip():
        problemas.append("responsable")
    info = avisos.get("informacionCompleta")
    if (
        not isinstance(info, str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9/_.-]*", info)
        or ".." in info.split("/")
        or not (sitio / info).is_file()
    ):
        problemas.append("informacionCompleta")
    validacion = config["validacion"]
    if not isinstance(validacion, dict):
        problemas.append("AVISOS_TEXTOS_VALIDACION")
    else:
        if not isinstance(validacion.get("fecha"), str) or not FECHA_RE.fullmatch(
            validacion["fecha"]
        ):
            problemas.append("AVISOS_TEXTOS_VALIDACION.fecha")
        if not isinstance(validacion.get("comentario"), str) or not COMENTARIO_RE.fullmatch(
            validacion["comentario"]
        ):
            problemas.append("AVISOS_TEXTOS_VALIDACION.comentario")
        if validacion.get("sha256") != huella_textos(avisos.get("textos")):
            problemas.append("AVISOS_TEXTOS_VALIDACION.sha256")
    if avisos.get("scriptTurnstile") != SCRIPT_TURNSTILE:
        problemas.append("scriptTurnstile")
    return problemas


def _encendido(tmp_path: Path, **cambios: str) -> Path:
    """Copia de `config.js` con el interruptor encendido y todo lo que CA10 exige."""
    texto = _leer(CONFIG_JS)
    textos = dump_notice_config(tmp_path / "base")["avisos"]
    assert isinstance(textos, dict)
    huella = huella_textos(textos["textos"])
    valores = {
        "abiertos": "true",
        "receptor": '"https://paso-comun-avisos.ejemplo.workers.dev/avisos"',
        "sitekey": '"0x4AAAAAAAprueba"',
        "responsable": '"Asociación de prueba"',
        "informacionCompleta": '"index.html"',
        "validacion": (
            'Object.freeze({ fecha: "2026-12-01", comentario: '
            '"https://github.com/murcialito/paso-comun/issues/369#issuecomment-1", '
            f'sha256: "{huella}" }})'
        ),
        **cambios,
    }
    sustituciones = [
        (
            "export const AVISOS_ABIERTOS = false;",
            f"export const AVISOS_ABIERTOS = {valores['abiertos']};",
        ),
        (
            "export const AVISOS_TEXTOS_VALIDACION = null;",
            f"export const AVISOS_TEXTOS_VALIDACION = {valores['validacion']};",
        ),
        ("    receptor: null,", f"    receptor: {valores['receptor']},"),
        ("    sitekey: null,", f"    sitekey: {valores['sitekey']},"),
        ("    responsable: null,", f"    responsable: {valores['responsable']},"),
        (
            "    informacionCompleta: null,",
            f"    informacionCompleta: {valores['informacionCompleta']},",
        ),
    ]
    for antes, despues in sustituciones:
        assert texto.count(antes) == 1, antes
        texto = texto.replace(antes, despues)
    destino = tmp_path / "config-encendido.js"
    destino.write_text(texto, encoding="utf-8")
    return destino


# --- criterios -------------------------------------------------------------------------------


def test_ca1_enviar_un_aviso_abre_el_formulario_del_tramo_publicado(tmp_path: Path) -> None:
    """CA1. Dada la ficha de un indicio o tramo publicado, cuando se pulsa «Enviar un aviso»,
    entonces se abre el formulario con el id público del tramo prellenado; no se puede enviar
    sobre algo que no esté publicado."""
    assert_node_tests_pass("^H369 CA1:", tmp_path, minimum=4)
    montar = _funcion(_leer(APP_JS), "montarAvisos")
    # El destino del aviso sale SOLO de `controlador.abrirAviso()` (lo publicado del municipio).
    assert "const elegido = controlador.abrirAviso();" in montar
    assert "if (elegido === null) return;" in montar
    assert "trailId: abierto.trailId" in montar and "capa: abierto.capa" in montar


def test_ca2_la_foto_se_recodifica_y_sale_sin_metadatos(tmp_path: Path) -> None:
    """CA2. Dada una foto elegida (con EXIF, GPS y orientación), cuando se prepara el envío,
    entonces el navegador la decodifica, aplica la orientación, la reduce a 1600 px y la vuelve a
    codificar como JPEG sin metadatos; el GPS de la foto no se lee en ningún momento. Se prueba con
    fixtures y el JPEG resultante no contiene segmentos EXIF/XMP/IPTC."""
    assert_node_tests_pass("^H369 CA2:", tmp_path, minimum=8)
    fotos = [AVISOS_FIXTURES / "camara.jpg", AVISOS_FIXTURES / "camara-progresiva.jpg"]
    originales = [f.read_bytes() for f in fotos]
    for original in originales:
        con = Image.open(io.BytesIO(original))
        assert con.getexif().get(0x0112) == 6, "la fixture trae orientación"
        assert con.getexif().get_ifd(0x8825), "la fixture trae GPS"
    limpias = clean_jpegs(tmp_path, originales)
    for original, limpia in zip(originales, limpias, strict=True):
        assert limpia is not None
        imagen = Image.open(io.BytesIO(limpia.data))
        assert not imagen.getexif(), "sin EXIF"
        assert "icc_profile" not in imagen.info and "comment" not in imagen.info
        assert not any(str(k).startswith(("xmp", "XML", "photoshop")) for k in imagen.info)
        for huella in (b"Exif\x00", b"http://ns.adobe.com/xap", b"ICC_PROFILE", b"Photoshop 3.0"):
            assert huella not in limpia.data, huella
        # Quitar segmentos no toca la imagen: decodifica a los mismos píxeles.
        assert imagen.tobytes() == Image.open(io.BytesIO(original)).tobytes()
    # El entorno real decodifica con un HTMLImageElement (orientación aplicada) y un lienzo.
    app = _leer(APP_JS)
    entorno = app[app.index("const entornoFoto") : app.index("function montarAvisos")]
    for fragmento in (
        "new Image()",
        "await imagen.decode()",
        "naturalWidth",
        "naturalHeight",
        "lienzo.toBlob(",
        '"image/jpeg"',
        "URL.revokeObjectURL(enlace)",
        "drawImage(imagen, 0, 0, ancho, alto)",
        "fillRect",
    ):
        assert fragmento in entorno, fragmento
    assert "createImageBitmap" not in app
    # El GPS nunca se lee: nada lee bytes del original (los detalles, en CA9).
    for modulo in (APP_JS, AVISOS_JS, VISTA_AVISOS_JS):
        codigo = _sin_comentarios(_leer(modulo))
        assert "FileReader" not in codigo and "exif" not in codigo.lower(), modulo.name
        assert "geolocation" not in _sin_modo_recorrer(codigo), modulo.name


def test_ca3_el_formulario_pide_lo_justo_y_no_hay_texto_libre(tmp_path: Path) -> None:
    """CA3. Dado el formulario, cuando se rellena, entonces pide: sentido (confirma, desmiente,
    no concluyente, con la plantilla pública visible), mes de la visita (sin día), 1–2 fotos,
    punto opcional sobre el tramo, correo opcional y casilla de mayoría de 14 años; no hay campo
    de texto libre."""
    assert_node_tests_pass("^H369 CA3:", tmp_path, minimum=7)
    codigo = _sin_comentarios(_leer(VISTA_AVISOS_JS))
    assert '"textarea"' not in codigo
    assert '"text"' not in codigo
    assert "contenteditable" not in codigo.lower()
    # El punto sale del clic en el mapa, nunca del GPS del dispositivo.
    assert "geolocation" not in _sin_modo_recorrer(_leer(APP_JS)) + _leer(SITE / "mapa.js")


def test_ca4_informacion_por_capas_plazos_y_cesion_junto_al_formulario(tmp_path: Path) -> None:
    """CA4. Dado el formulario, cuando se muestra, entonces lleva junto a él la información por
    capas (responsable, finalidad, derechos de los art. 15–22 y enlace a la información completa),
    el plazo de conservación del ADR 0058, el aviso de que no es un dictamen ni una acusación
    (dicho sin la palabra «denuncia», que CA8 prohíbe en la interfaz) y la cesión de la foto en
    CC0 sin nombrar a quien la envía."""
    assert_node_tests_pass("^H369 CA4:", tmp_path, minimum=1)
    textos = dump_notice_config(tmp_path)["avisos"]
    assert isinstance(textos, dict)
    t = textos["textos"]
    assert isinstance(t, dict)
    resumen = t["capasResumen"]
    for parte in ("Responsable: {responsable}", "Finalidad:", "art. 15 a 22 del RGPD", "{enlace}"):
        assert parte in resumen, parte
    # Plazos de «Conservación y borrado» del ADR 0058.
    detalle = t["capasDetalle"]
    for plazo in (
        "3 meses",
        "7 días",
        "mientras el tramo esté publicado",
        "al decidir el aviso",
        "30 días después de la decisión",
        "120 días",
    ):
        assert plazo in detalle, plazo
    assert "no es un dictamen ni una acusación" in t["introduccion"]
    assert "CC0" in t["cesion"] and "no lleva tu nombre" in t["cesion"]


def test_ca5_el_envio_correcto_muestra_el_codigo_y_no_lo_guarda(tmp_path: Path) -> None:
    """CA5. Dado un envío correcto, cuando el receptor responde, entonces se muestra el código de
    aviso, cómo pedir el borrado con él y que nada se publica sin moderación; el código no se
    guarda en el navegador más allá de la pantalla."""
    assert_node_tests_pass("^H369 CA5:", tmp_path, minimum=1)
    montar = _sin_aviso_de_uso(_funcion(_leer(APP_JS), "montarAvisos"))
    # El código pasa directo de la respuesta a la pantalla de éxito; no se asigna a nada más.
    # Historia #541: también la lista de avisos guardados lo pasa directo a su pantalla de éxito.
    assert montar.count("respuesta.codigo") == montar.count("mostrarExito(respuesta.codigo);")
    assert "formulario.mostrarExito(respuesta.codigo);" in montar


def test_ca6_un_fallo_dice_no_disponible_sin_otro_canal_y_conserva_el_formulario(
    tmp_path: Path,
) -> None:
    """CA6. Dado que el receptor no responde o rechaza el envío, cuando se intenta enviar,
    entonces se muestra «el envío no está disponible» sin ofrecer el correo como alternativa (R1,
    R5) y sin perder el formulario."""
    assert_node_tests_pass("^H369 CA6:", tmp_path, minimum=2)
    montar = _funcion(_leer(APP_JS), "montarAvisos")
    # Historia #541: el envío vive en la rutina compartida `enviarAlReceptor` y el fallo se dice
    # con su texto (`noDisponible` o, sin conexión, `noDisponibleRed`), nunca con otro canal.
    rutina = _funcion(
        montar.replace("  async function enviarAlReceptor", "async function enviarAlReceptor"),
        "enviarAlReceptor",
    )
    enviar = _funcion(
        montar.replace("  async function enviar(", "async function enviar("), "enviar"
    )
    # Tiempo de espera de 30 s, todo error a un fallo y el formulario no se cierra.
    assert "ESPERA_MS = 30_000" in montar
    assert "new AbortController()" in rutina and "signal: control.signal" in rutina
    assert "formulario.mostrarFallo(" in enviar
    assert "mailto" not in _leer(APP_JS) + _leer(VISTA_AVISOS_JS)


def test_ca7_con_el_interruptor_apagado_no_hay_boton_ni_formulario(tmp_path: Path) -> None:
    """CA7. Dado el interruptor `AVISOS_ABIERTOS` en `site/config.js` apagado (valor por defecto),
    cuando se carga el visor, entonces no aparece ningún botón ni formulario de avisos; se
    enciende solo con una PR, tras existir la asociación."""
    assert "export const AVISOS_ABIERTOS = false;" in _leer(CONFIG_JS)
    assert dump_notice_config(tmp_path)["abiertos"] is False
    assert_node_tests_pass("^H369 CA7:", tmp_path, minimum=1)
    app = _sin_comentarios(_leer(APP_JS))
    # El formulario y el <script> solo se crean dentro de `montarAvisos`, y a esta solo se la
    # llama con el interruptor encendido.
    montar = _funcion(app, "montarAvisos")
    fuera = app.replace(montar, "")
    for llamada in ("crearFormularioAviso(", 'createElement("script")', "turnstile"):
        assert llamada in montar, llamada
        assert llamada not in fuera, llamada
    assert re.findall(r".*montarAvisos\(\)", fuera) == [
        "if (AVISOS_ABIERTOS) avisos = montarAvisos()"
    ]
    # El controlador recibe el interruptor (no marca avisable nada con él apagado).
    assert "abiertos: AVISOS_ABIERTOS," in app
    # index.html no trae formulario ni nada de los avisos.
    html = _leer(INDEX)
    assert not re.search(r'id="aviso-(sentido|mes|fotos|punto|correo|mayor14)', html)
    assert "turnstile" not in html.lower()
    assert "Enviar un aviso" not in html


def test_ca8_sin_palabras_vetadas_y_accesible(tmp_path: Path) -> None:
    """CA8. Dado el texto de la interfaz, cuando se revisa, entonces no hay palabras de
    `public_card.BANNED_WORDS` ni «denuncia», y la accesibilidad cumple el sistema de diseño
    (teclado, etiquetas, contraste)."""
    config = dump_notice_config(tmp_path)["avisos"]
    assert isinstance(config, dict)
    textos = _textos(config["textos"])
    assert len(textos) >= 40
    for texto in [*textos, _leer(AVISOS_JS), _leer(VISTA_AVISOS_JS)]:
        assert banned_words_in(texto) == (), texto[:80]
        assert "denuncia" not in _normalizar(texto), texto[:80]
    assert_node_tests_pass("^H369 CA8:", tmp_path, minimum=2)
    # Estilo: controles con objetivo táctil, borde de 3:1 (`--color-muted`, lección de #114),
    # el foco del sistema y ningún color literal.
    css = _leer(ESTILO)
    regla = re.search(r"^\.pc-campo__control \{([^}]*)\}", css, re.MULTILINE)
    assert regla is not None
    assert "min-height: var(--tap)" in regla.group(1)
    assert "border: 1px solid var(--color-muted)" in regla.group(1)
    opcion = re.search(r"^\.pc-opciones__opcion \{([^}]*)\}", css, re.MULTILINE)
    assert opcion is not None and "min-height: var(--tap)" in opcion.group(1)
    assert ":focus-visible { outline: 3px solid var(--color-focus)" in css
    bloque = re.sub(
        r"/\*.*?\*/",
        "",
        css[css.index("/* --- Formulario de aviso") : css.index("#mapa.pc-mapa--punto")],
        flags=re.DOTALL,
    )
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|line-strong|outline: none", bloque)
    # Documentado en el sistema de diseño.
    readme = _leer(ROOT / "docs" / "design-system" / "README.md")
    assert "## Formulario" in readme
    for clase in ("pc-campo", "pc-opciones", "pc-foto", "pc-codigo", "pc-capas-info"):
        assert clase in readme, clase


def test_ca9_multipart_minimo_y_nada_guardado_en_el_navegador(tmp_path: Path) -> None:
    """CA9. Dado un envío, cuando se construye la petición, entonces es `multipart/form-data` con
    exactamente una parte `aviso` (JSON sin nombre de fichero, solo las claves de `aviso@1`;
    `correo` y `punto` se omiten si no se dan, nunca `null`) y una o dos partes `foto` con los
    JPEG ya preparados y un nombre de fichero genérico (`foto-1.jpg`, `foto-2.jpg`). Ni el nombre
    original del fichero, ni su tamaño, ni su fecha (`lastModified`), ni su tipo original salen
    del navegador. Ningún módulo usa `localStorage`, `sessionStorage`, `indexedDB`, cookies ni la
    URL para guardar el código, el correo o el punto."""
    assert_node_tests_pass("^H369 CA9:", tmp_path, minimum=2)
    for modulo in sorted(SITE.glob("*.js")):
        # Historia #410: el único uso permitido es el indicador booleano «visto» del aviso del modo
        # recorrer (`globalThis.localStorage` en app.js, que lo inyecta); nada del formulario.
        # Historia #541 (CA11): y la base del borrador (`globalThis.indexedDB` en app.js), que
        # nunca guarda el código ni el correo (test_historia_541.py).
        codigo = (
            _leer(modulo).replace("globalThis.localStorage", "").replace("globalThis.indexedDB", "")
        )
        for prohibido in (
            "localStorage",
            "sessionStorage",
            "indexedDB",
            "document.cookie",
            "FileReader",
            "lastModified",
        ):
            assert prohibido not in codigo, (modulo.name, prohibido)
    app = _leer(APP_JS)
    lectora = _funcion(app, "leerSalidaCanvas")
    assert "blob.arrayBuffer()" in lectora
    for nombre, codigo in (
        ("app.js", app.replace(lectora, "")),
        ("avisos.js", _leer(AVISOS_JS)),
        ("vista-avisos.js", _leer(VISTA_AVISOS_JS)),
    ):
        for lectura in (".arrayBuffer(", ".slice(", ".stream(", ".text("):
            assert lectura not in codigo, (nombre, lectura)
    # `leerSalidaCanvas` solo se llama con la salida del lienzo.
    assert re.findall(r"leerSalidaCanvas\((\w+)\)", app.replace(lectora, "")) == ["blob"]
    montar = _sin_aviso_de_uso(_funcion(app, "montarAvisos"))
    anadidos = re.findall(r"datos\.append\((.*?)\);?\n", montar, re.DOTALL)
    assert len(anadidos) == 2, anadidos
    # Historia #541: una sola rutina de envío (`enviarAlReceptor`) para el formulario y los avisos
    # guardados; el JSON lo construye `construirAviso` (o `avisoDesdeBorrador`, que lo llama) con
    # el token de ese envío, y las partes son los JPEG ya preparados.
    assert anadidos[0].strip() == '"aviso", json'
    assert "json = construir(token);" in montar
    assert "construir: (token) =>\n        construirAviso({" in montar
    assert anadidos[1].strip() == (
        '"foto", new Blob([bytes], { type: "image/jpeg" }), `foto-${i + 1}.jpg`'
    )
    assert "partes: fotos.map((foto) => foto.bytes)," in montar
    assert "partes: registro.fotos," in montar
    for opcion in (
        'method: "POST"',
        "body: datos",
        'mode: "cors"',
        'credentials: "omit"',
        'referrerPolicy: "no-referrer"',
        'cache: "no-store"',
    ):
        assert opcion in montar, opcion
    # Ni el nombre, ni el tipo, ni el tamaño del original; nada en la URL ni en el historial.
    for lectura in (".name", ".size", ".type", "location", "history.", "searchParams"):
        assert lectura not in _sin_comentarios(montar), lectura


def test_ca10_encender_exige_receptor_sitekey_responsable_informacion_y_validacion(
    tmp_path: Path,
) -> None:
    """CA10. Dado `AVISOS_ABIERTOS = true`, cuando pasa la suite, entonces un test exige que
    `receptor` sea `https://paso-comun-avisos.<subdominio>.workers.dev/avisos`, que haya `sitekey`
    de Turnstile, `responsable` no vacío, `informacionCompleta` que exista en `site/`, y la marca de
    validación del fundador de los textos del formulario (`AVISOS_TEXTOS_VALIDACION`, con su
    huella); con el interruptor apagado esos campos pueden ser `null`. Encender sin cualquiera de
    ellos hace fallar CI."""
    # La configuración real: o apagada, o encendida con todo (si no, CI falla aquí).
    real = dump_notice_config(tmp_path / "real")
    assert problemas_para_encender(real) == []
    # Encendida con todo: pasa.
    completa = dump_notice_config(tmp_path / "completa", _encendido(tmp_path / "e0"))
    assert completa["abiertos"] is True
    assert problemas_para_encender(completa) == []
    # Encendida sin cualquiera de ellos: falla, y dice cuál.
    casos = {
        "receptor": {"receptor": "null"},
        "sitekey": {"sitekey": '""'},
        "responsable": {"responsable": '"  "'},
        "informacionCompleta": {"informacionCompleta": '"no-existe.html"'},
        "AVISOS_TEXTOS_VALIDACION": {"validacion": "null"},
    }
    casos_extra = {
        "receptor": {"receptor": '"https://otro.ejemplo.workers.dev/avisos"'},
        "AVISOS_TEXTOS_VALIDACION.sha256": {
            "validacion": 'Object.freeze({ fecha: "2026-12-01", comentario: '
            '"https://github.com/murcialito/paso-comun/issues/369#issuecomment-1", sha256: "'
            + "0" * 64
            + '" })'
        },
        "informacionCompleta": {"informacionCompleta": '"../NOTICE"'},
    }
    for k, (esperado, cambios) in enumerate([*casos.items(), *casos_extra.items()]):
        config = dump_notice_config(
            tmp_path / f"c{k}", _encendido(tmp_path / f"e{k + 1}", **cambios)
        )
        problemas = problemas_para_encender(config)
        assert esperado in problemas, (esperado, problemas)
    # La marca de validación es la de los textos de ahora: cambiar un texto la invalida.
    avisos = real["avisos"]
    assert isinstance(avisos, dict)
    assert isinstance(avisos["textos"], dict)
    otra = huella_textos({**avisos["textos"], "boton": "Otro rótulo"})
    assert otra != huella_textos(avisos["textos"])
    assert SHA256_RE.fullmatch(otra)


def test_ca11_turnstile_solo_al_abrir_el_formulario_encendido(tmp_path: Path) -> None:
    """CA11. Dado el visor, cuando se carga (con el interruptor encendido o apagado), entonces no
    se pide nada a Cloudflare; el script de Turnstile
    (`https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit`) solo se inserta al
    abrir por primera vez el formulario con el interruptor encendido, con `action = "aviso"`, y el
    widget se reinicia tras cada intento de envío (el token es de un solo uso). Si el script no
    carga, el envío muestra el mensaje de CA6."""
    config = dump_notice_config(tmp_path)
    avisos = config["avisos"]
    assert isinstance(avisos, dict)
    assert avisos["scriptTurnstile"] == SCRIPT_TURNSTILE
    assert avisos["accionTurnstile"] == "aviso"
    assert "challenges.cloudflare.com" not in _leer(INDEX)
    for modulo in sorted(SITE.glob("*.js")):
        if modulo.name != "config.js":
            assert "cloudflare" not in _sin_comentarios(_leer(modulo)).lower(), modulo.name
    app = _sin_comentarios(_leer(APP_JS))
    montar = _funcion(app, "montarAvisos")
    cargar = _funcion(
        montar.replace("  function cargarTurnstile", "function cargarTurnstile"), "cargarTurnstile"
    )
    # El <script> se crea una sola vez (la promesa se guarda) y solo en `cargarTurnstile`.
    assert 'document.createElement("script")' in cargar
    assert "if (script !== null) return script;" in cargar
    assert "etiqueta.src = cfg.scriptTurnstile;" in cargar
    assert app.count('createElement("script")') == 1
    # Solo se llama al abrir el formulario (prepararVerificacion) o al enviar sin widget.
    assert len(re.findall(r"(?<!function )cargarTurnstile\(\)", montar)) == 1
    preparar = _funcion(
        montar.replace(
            "  async function prepararVerificacion", "async function prepararVerificacion"
        ),
        "prepararVerificacion",
    )
    assert "await cargarTurnstile()" in preparar
    for opcion in (
        "action: cfg.accionTurnstile",
        'execution: "execute"',
        'appearance: "interaction-only"',
        '"response-field": false',
        'language: "es"',
    ):
        assert opcion in preparar, opcion
    abrir = _funcion(montar.replace("  function abrir()", "function abrir()"), "abrir")
    assert "prepararVerificacion()" in abrir
    # Historia #541: el envío vive en la rutina compartida `enviarAlReceptor`.
    rutina = _funcion(
        montar.replace("  async function enviarAlReceptor", "async function enviarAlReceptor"),
        "enviarAlReceptor",
    )
    enviar = _funcion(
        montar.replace("  async function enviar(", "async function enviar("), "enviar"
    )
    # Reinicio tras cada intento (en el `finally`) y, si no hay Turnstile, un fallo de red.
    final = rutina[rutina.index("} finally {") :]
    assert "verificacion?.api.reset(verificacion.widget)" in final
    assert "pedirToken()" in rutina and 'fallo: "red"' in rutina
    assert "formulario.mostrarFallo(" in enviar
    # Con el interruptor apagado no se llega a `montarAvisos` (CA7).
    assert "if (AVISOS_ABIERTOS) avisos = montarAvisos();" in app


def test_ca12_plantillas_meses_y_contrato_iguales_al_dominio_y_al_worker(tmp_path: Path) -> None:
    """CA12. Dado el texto del formulario, cuando se compara, entonces las tres plantillas y los
    nombres de mes son copia literal de `domain/notice.py` (`PUBLIC_TEMPLATES`, `MONTH_NAMES`) y las
    constantes del contrato que usa el visor (versión, claves, capas, sentidos, expresiones, topes,
    decimales del punto, 1600 px, 1.000.000 bytes) coinciden con
    `infra/avisos-worker/src/contrato.js` (`tests/infra/nodo_worker.py::dump_constants`). Toda foto
    que sale de la preparación pasa `inspeccionarJpeg` del Worker."""
    avisos = dump_notice_config(tmp_path)["avisos"]
    assert isinstance(avisos, dict)
    assert avisos["plantillas"] == {s.value: t for s, t in PUBLIC_TEMPLATES.items()}
    assert avisos["meses"] == list(MONTH_NAMES)
    contrato = dump_constants()["CONTRATO"]
    visor = dump_viewer_contract(tmp_path)
    for clave, valor in visor.items():
        assert contrato[clave] == valor, clave
    for clave in (
        "version",
        "obligatorias",
        "opcionales",
        "capas",
        "sentidos",
        "municipio_re",
        "trail_public_id_re",
        "mes_re",
        "correo_re",
        "correo_max",
        "turnstile_max",
        "punto",
        "partes",
        "tope_aviso_bytes",
        "tope_foto_bytes",
        "lado_max_px",
        "codigo_re",
    ):
        assert clave in visor, clave
    assert visor["lado_max_px"] == 1600 and visor["tope_foto_bytes"] == 1_000_000
    assert_node_tests_pass("^H369 CA12:", tmp_path, minimum=3)
    limpias = clean_jpegs(tmp_path, [f.read_bytes() for f in sorted(AVISOS_FIXTURES.glob("*.jpg"))])
    assert len(limpias) == 2
    for limpia in limpias:
        assert limpia is not None and limpia.worker["ok"] is True


def test_ca13_prueba_en_navegadores_reales(tmp_path: Path) -> None:
    """CA13. [pendiente-local] Dado el Worker de pruebas (`[env.pruebas]`,
    `docs/runbook-avisos.md`), cuando el fundador envía un aviso desde el visor servido en
    `http://localhost:8000` con Chrome y Firefox de escritorio, Safari de iOS y Chrome de Android,
    con una foto de cámara (vertical, con GPS), entonces cada envío recibe un código, la foto
    guardada en R2 sale derecha, mide como mucho 1600 px y no tiene segmentos fuera de la lista
    blanca; el resultado se anota en el registro del runbook (navegador, versión, fecha,
    resultado) y, si una foto de prueba es de una pared o del suelo sin personas, se graba en
    `tests/fixtures/avisos/navegadores/`."""
    runbook = _leer(RUNBOOK)
    cabecera = re.search(r"^## (?:\d+\. )?Prueba del formulario del visor$", runbook, re.MULTILINE)
    assert cabecera is not None, "falta la sección del runbook"
    seccion = runbook[cabecera.start() : runbook.index("## Registro de pruebas manuales")]
    for paso in (
        "python3 -m http.server 8000",
        "AVISOS_ABIERTOS = true",
        "[env.pruebas]",
        "--jurisdiction eu",
        "tests/fixtures/avisos/navegadores/",
        "| Navegador | Versión | Fecha | Resultado |",
    ):
        assert paso in seccion, paso
    fotos = sorted(p for p in NAVEGADORES.glob("*") if p.suffix.lower() in (".jpg", ".jpeg"))
    if not fotos:
        pytest.skip(
            "aplazada a #440: el fundador prueba el formulario en navegadores reales contra el "
            "Worker de pruebas (docs/runbook-avisos.md) y graba las fotos en "
            "tests/fixtures/avisos/navegadores/"
        )
    datos = [f.read_bytes() for f in fotos]
    for foto, original, limpia in zip(fotos, datos, clean_jpegs(tmp_path, datos), strict=True):
        assert limpia is not None, foto.name
        assert limpia.worker["ok"] is True, foto.name
        # Lo guardado en R2 ya estaba limpio: el filtro no le quita nada.
        assert limpia.data == original, foto.name
        ancho, alto = Image.open(io.BytesIO(original)).size
        assert max(ancho, alto) <= 1600, foto.name
