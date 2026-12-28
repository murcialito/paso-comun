# ruff: noqa: E501
"""Historia #499: formulario del aviso de uso «aquí se pasaba» en el visor (apagado).

Contrato `aviso_uso@1` de #498 (ADR 0098); patrón del formulario de #369 (ADR 0081). Un test por
criterio. Los de comportamiento lanzan `tests/site/visor.test.mjs` con `node --test` (casos
`H499 CA<n>:`, ver `tests/site/nodo.py`); los estáticos leen `site/` con la stdlib.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.site.nodo import (
    AVISOS_FIXTURES,
    ROOT,
    SITE,
    WORKER_SRC,
    assert_node_tests_pass,
    copiar_visor,
    dump_notice_config,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

CONFIG_JS = SITE / "config.js"
APP_JS = SITE / "app.js"
AVISOS_JS = SITE / "avisos.js"
VISTA_AVISOS_JS = SITE / "vista-avisos.js"
FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COMENTARIO_RE = re.compile(
    r"^https://github\.com/murcialito/paso-comun/issues/\d+#issuecomment-\d+$"
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _sin_comentarios(codigo: str) -> str:
    return re.sub(r"^\s*//.*$", "", codigo, flags=re.MULTILINE)


def _funcion(codigo: str, nombre: str) -> str:
    """Cuerpo de `function <nombre>(...) {...}` (con indentación o no), por llaves equilibradas."""
    m = re.search(rf"^\s*(?:async )?function {nombre}\(", codigo, re.MULTILINE)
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


def huella_textos_uso(textos: object) -> str:
    """sha256 de la forma canónica de `CONFIG.avisos.uso.textos` (la que valida el fundador)."""
    canonica = json.dumps(textos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonica.encode("utf-8")).hexdigest()


def _config_uso(tmp: Path, config: Path = CONFIG_JS) -> dict[str, object]:
    """`AVISOS_ABIERTOS`, `AVISOS_USO_TEXTOS_VALIDACION` y `CONFIG.avisos.uso`."""
    copia = copiar_visor(tmp)
    shutil.copyfile(config, copia / "config.js")
    guion = (
        'import { AVISOS_ABIERTOS, AVISOS_USO_TEXTOS_VALIDACION, CONFIG } from "./config.js";'
        "console.log(JSON.stringify({ abiertos: AVISOS_ABIERTOS,"
        " validacion: AVISOS_USO_TEXTOS_VALIDACION, uso: CONFIG.avisos.uso }));"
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


def problemas_uso_para_encender(config: dict[str, object]) -> list[str]:
    """Lo que falta de la marca de los textos del aviso de uso. Vacío si está apagado."""
    if config["abiertos"] is not True:
        assert config["abiertos"] is False, "AVISOS_ABIERTOS debe ser true o false"
        return []
    problemas: list[str] = []
    validacion = config["validacion"]
    if not isinstance(validacion, dict):
        return ["AVISOS_USO_TEXTOS_VALIDACION"]
    if not isinstance(validacion.get("fecha"), str) or not FECHA_RE.fullmatch(validacion["fecha"]):
        problemas.append("AVISOS_USO_TEXTOS_VALIDACION.fecha")
    if not isinstance(validacion.get("comentario"), str) or not COMENTARIO_RE.fullmatch(
        validacion["comentario"]
    ):
        problemas.append("AVISOS_USO_TEXTOS_VALIDACION.comentario")
    uso = config["uso"]
    assert isinstance(uso, dict)
    if validacion.get("sha256") != huella_textos_uso(uso.get("textos")):
        problemas.append("AVISOS_USO_TEXTOS_VALIDACION.sha256")
    return problemas


def _node(patron: str, tmp_path: Path, minimo: int) -> None:
    assert_node_tests_pass(patron, tmp_path, minimum=minimo)


# --- CA1 --------------------------------------------------------------------------------------


def test_ca1_enlace_en_la_ficha_con_id_y_municipio_prellenados(tmp_path: Path) -> None:
    """CA1. Dada la ficha de un tramo publicado (indicio o candidato aprobado) con el interruptor
    de avisos encendido, cuando se muestra, entonces lleva el enlace «contar que aquí se pasaba»
    (texto final aprobado, CA9); al pulsarlo se abre el formulario con el id público y el
    municipio del tramo prellenados. No hay enlace en tramos sin id público ni en el modo
    recorrer."""
    _node("H499 CA1:", tmp_path, 2)
    app = _sin_comentarios(_leer(APP_JS))
    assert "alContarUso: () => avisos?.abrirUso()," in app
    assert "contarPasaba: CONFIG.avisos.uso.textos.enlace," in app
    abrir = _funcion(_funcion(app, "montarAvisos"), "abrirUso")
    assert "controlador.abrirAviso()" in abrir
    # El modo recorrer no ofrece el aviso de uso: su enlace abre solo el aviso de #369.
    recorrer = re.search(r"const avisoRecorrer = crearAvisoRecorrer\(\{.*?\}\);", app, re.DOTALL)
    assert recorrer is not None
    assert "abrirUso" not in recorrer.group(0)
    assert "abrirUso" not in _sin_comentarios(_leer(SITE / "recorrer-aviso.js"))
    assert "abrirUso" not in _sin_comentarios(_leer(SITE / "recorrer.js"))


# --- CA2 --------------------------------------------------------------------------------------


def test_ca2_solo_los_campos_cerrados_del_contrato(tmp_path: Path) -> None:
    """CA2. Dado el formulario de uso, cuando se rellena, entonces pide solo los campos cerrados
    del contrato de #498: década «desde» y década «hasta» (listas, no años exactos; «hasta» no
    anterior a «desde»), modo (valores cerrados; si #498 admite varios, selección múltiple),
    estado actual (valla, cancela, cartel, cultivo, nada, no sé), 0–2 fotos rotuladas «antes» y
    «ahora» (cada una opcional por separado; mínimo y máximo, según #498), la casilla de mayoría de
    14 años y la casilla de consentimiento expreso. No hay campo de texto libre, ni correo si #498
    no lo admite, ni punto, ni dibujo de trazado."""
    _node("H499 CA2:", tmp_path, 3)
    # #498 admite el correo opcional (como `aviso@1`): el formulario lo ofrece, opcional.
    contrato = _leer(WORKER_SRC / "contrato_uso.js")
    assert 'opcionales: Object.freeze(["correo"])' in contrato
    vista = _sin_comentarios(_leer(VISTA_AVISOS_JS))
    uso = vista[vista.index("export function crearFormularioUso") :]
    for prohibido in ("textarea", '"canvas"', "punto", "dibujo", "geolocation", "coordenad"):
        assert prohibido not in uso, prohibido


# --- CA3 --------------------------------------------------------------------------------------


def test_ca3_consentimiento_separado_desmarcado_y_opcional(tmp_path: Path) -> None:
    """CA3. Dada la casilla de consentimiento («puede citarse, sin mi nombre, en un expediente»),
    cuando se muestra, entonces está separada de la de 14 años y de cualquier otra, desmarcada por
    defecto, y su estado viaja en el aviso como el campo que fije #498. Enviar sin marcarla es
    válido."""
    _node("H499 CA3:", tmp_path, 2)
    vista = _sin_comentarios(_leer(VISTA_AVISOS_JS))
    assert 'consentimiento.setAttribute("id", "uso-consentimiento")' in vista
    assert "checked" not in vista[vista.index("const consentimiento = crear") :].split("\n")[0]
    avisos = _sin_comentarios(_leer(AVISOS_JS))
    assert "consentimiento_cita: consentimientoCita," in avisos


# --- CA4 --------------------------------------------------------------------------------------


def test_ca4_fotos_recodificadas_sin_metadatos(tmp_path: Path) -> None:
    """CA4. Dada una foto con EXIF, GPS y orientación, cuando se prepara el envío, entonces pasa
    por la misma recodificación de #369 y el JPEG resultante no contiene segmentos EXIF/XMP/IPTC;
    el GPS de la foto no se lee. Se prueba con las fixtures de #369."""
    assert (AVISOS_FIXTURES / "camara.jpg").is_file()
    _node("H499 CA4:", tmp_path, 2)
    app = _sin_comentarios(_leer(APP_JS))
    elegir = _funcion(_funcion(app, "montarAvisos"), "elegirFotoUso")
    assert "prepararFoto(original, entornoFoto)" in elegir
    assert "bytes: preparada.bytes" in elegir
    # Solo se leen los bytes de la salida del lienzo, nunca el fichero original ni su nombre.
    for lectura in (".name", ".size", ".type", "arrayBuffer", "exif", "gps"):
        assert lectura not in elegir.lower(), lectura
    # El nombre del fichero que viaja no es el original.
    assert "`foto-${i + 1}.jpg`" in _funcion(_funcion(app, "montarAvisos"), "enviarUso")


# --- CA5 --------------------------------------------------------------------------------------


def test_ca5_formulario_invalido_no_se_envia(tmp_path: Path) -> None:
    """CA5. Dado un formulario con un campo fuera de su lista, una década incoherente, un id no
    publicado o la casilla de 14 años sin marcar, cuando se intenta enviar, entonces no se envía y
    se indica qué falla en lenguaje llano, sin repetir valores libres."""
    _node("H499 CA5:", tmp_path, 2)
    enviar = _funcion(_funcion(_sin_comentarios(_leer(APP_JS)), "montarAvisos"), "enviarUso")
    # La validación va antes de pedir el token y de cualquier petición.
    assert enviar.index("validarFormularioUso(") < enviar.index("pedirToken()")
    assert enviar.index("validarFormularioUso(") < enviar.index("fetch(cfg.receptor")
    assert enviar.index("if (!resultado.ok)") < enviar.index("pedirToken()")


# --- CA6 --------------------------------------------------------------------------------------


def test_ca6_exito_y_errores_del_receptor(tmp_path: Path) -> None:
    """CA6. Dado el envío correcto, cuando el receptor responde, entonces se muestra el código de
    aviso y que nada se publica en el visor; ante los errores del receptor (límite diario, por
    tramo y día, Turnstile, tamaño) se muestran los mensajes de `interpretarRespuesta` ampliados
    con el límite por tramo y día de #498."""
    _node("H499 CA6:", tmp_path, 2)
    enviar = _funcion(_funcion(_sin_comentarios(_leer(APP_JS)), "montarAvisos"), "enviarUso")
    assert "interpretarRespuestaUso(r.status, cuerpo)" in enviar
    for clave in ("errorLimite", "errorVerificacion", "errorTamano"):
        assert f"textosUso.{clave}" in enviar, clave
    # El código solo vive en la pantalla de éxito: no se guarda en ningún almacén.
    for almacen in ("localStorage", "sessionStorage", "indexedDB", "document.cookie"):
        assert almacen not in enviar


# --- CA7 --------------------------------------------------------------------------------------


def test_ca7_el_visor_no_muestra_ni_lee_nada_de_lo_enviado() -> None:
    """CA7. Dado cualquier envío de uso, cuando termina, entonces el visor no muestra, ni en la
    ficha ni en el mapa ni en `site/datos/`, nada derivado de lo enviado (ni cifras ni marcas en el
    tramo). Un test comprueba que no hay lectura de avisos en el visor y que `site/datos/` no
    cambia."""
    # El receptor solo se nombra para enviar: ningún módulo lo lee con GET ni pinta su respuesta.
    for modulo in sorted(SITE.glob("*.js")):
        codigo = _sin_comentarios(_leer(modulo))
        if modulo.name == "app.js":
            continue
        if modulo.name == "avisos.js":
            # Historia #541 (ADR 0109): la comprobación previa es un GET `no-cors` al receptor que
            # no lee nada de la respuesta (opaca): solo si llega. Se excluye y se vigila aparte.
            inicio = codigo.index("export async function comprobarReceptor(")
            fin = codigo.index("\n}\n", inicio) + 3
            comprobacion = codigo[inicio:fin]
            for lectura in (".json(", ".text(", ".status", ".body", ".headers", "=> r"):
                assert lectura not in comprobacion, lectura
            assert "() => true," in comprobacion
            codigo = codigo[:inicio] + codigo[fin:]
        # Historia #541: `receptorNoAlcanzable` es la clave de un texto (ADR 0109), no una lectura.
        codigo = codigo.replace("textos.receptorNoAlcanzable", "")
        assert "receptor" not in codigo or modulo.name == "config.js", modulo.name
        assert "aviso_uso" not in codigo or modulo.name == "avisos.js", modulo.name
    app = _sin_comentarios(_leer(APP_JS))
    peticiones = re.findall(r"fetch\(([^,)]+)", app)
    assert peticiones.count("cfg.receptor") == 2  # los dos envíos (#369 y #499), siempre POST
    assert len(re.findall(r'method: "POST"', app)) == 2
    montar = _funcion(app, "montarAvisos")
    # Tras un envío correcto solo se pinta la pantalla de éxito: ni el mapa ni la ficha se tocan.
    uso = _funcion(montar, "enviarUso")
    exito = uso[uso.index("if (respuesta.ok)") :]
    for tocar in ("mapa.", "controlador.", "vista.mostrar", "vista.abrir", "cargarJson"):
        assert tocar not in exito, tocar
    # `site/datos/` no cambia con esta historia.
    git = shutil.which("git")
    assert git is not None
    cambios = subprocess.run(
        [git, "status", "--porcelain", "--", "site/datos"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    )
    assert cambios.stdout.strip() == ""


# --- CA8 --------------------------------------------------------------------------------------


def test_ca8_apagado_no_hay_enlace_ni_turnstile_ni_peticiones(tmp_path: Path) -> None:
    """CA8. Dado el interruptor `AVISOS_ABIERTOS` en `false` (estado de esta historia), cuando se
    carga el visor, entonces no aparece el enlace, no se carga Turnstile y no se hace ninguna
    petición al receptor. Encender el de uso exige además la marca de validación de los textos
    (CA9) y los mismos requisitos que #369 (receptor, sitekey, responsable, información completa);
    un test lo comprueba como el CA10 de #369. No se enciende en esta historia."""
    config = _leer(CONFIG_JS)
    assert "export const AVISOS_ABIERTOS = false;" in config
    assert "export const AVISOS_USO_TEXTOS_VALIDACION = null;" in config
    app = _sin_comentarios(_leer(APP_JS))
    # Todo el aviso de uso vive dentro de `montarAvisos`, que solo se llama con el interruptor.
    assert app.count("= montarAvisos();") == 1
    assert "if (AVISOS_ABIERTOS) avisos = montarAvisos();" in app
    fuera = app.replace(_funcion(app, "montarAvisos"), "")
    for nombre in ("construirAvisoUso(", "crearFormularioUso(", "cargarTurnstile(", "abrirUso"):
        assert nombre not in fuera.replace("alContarUso: () => avisos?.abrirUso(),", ""), nombre
    assert "cfg.receptor" not in fuera
    assert "challenges.cloudflare.com" not in _leer(SITE / "index.html")
    # El enlace de la ficha solo existe si el controlador marca el tramo como avisable, y eso
    # exige `avisos.abiertos`; el visor sin interruptor no lo marca (tests de #369 CA7 y H499 CA1).
    real = _config_uso(tmp_path / "real")
    assert real["abiertos"] is False
    assert real["validacion"] is None
    assert problemas_uso_para_encender(real) == []
    # Encendido sin la marca (o con una huella que no es la de los textos), falla.
    texto = config.replace(
        "export const AVISOS_ABIERTOS = false;", "export const AVISOS_ABIERTOS = true;"
    )
    sin_marca = tmp_path / "sin_marca.js"
    sin_marca.write_text(texto, encoding="utf-8")
    encendido = _config_uso(tmp_path / "enc", sin_marca)
    assert problemas_uso_para_encender(encendido) == ["AVISOS_USO_TEXTOS_VALIDACION"]
    huella = huella_textos_uso(encendido["uso"]["textos"])  # type: ignore[index]
    con_marca = texto.replace(
        "export const AVISOS_USO_TEXTOS_VALIDACION = null;",
        'export const AVISOS_USO_TEXTOS_VALIDACION = Object.freeze({ fecha: "2026-12-05", '
        'comentario: "https://github.com/murcialito/paso-comun/issues/499#issuecomment-1", '
        f'sha256: "{huella}" }});',
    )
    ok = tmp_path / "ok.js"
    ok.write_text(con_marca, encoding="utf-8")
    assert problemas_uso_para_encender(_config_uso(tmp_path / "ok", ok)) == []
    mala = tmp_path / "mala.js"
    mala.write_text(con_marca.replace(huella, "0" * 64), encoding="utf-8")
    assert problemas_uso_para_encender(_config_uso(tmp_path / "mala", mala)) == [
        "AVISOS_USO_TEXTOS_VALIDACION.sha256"
    ]
    # Cambiar un texto cambia la huella.
    textos = dict(real["uso"]["textos"])  # type: ignore[index]
    assert huella_textos_uso({**textos, "enlace": "Otro rótulo"}) != huella_textos_uso(textos)
    # Y el encendido exige también lo de #369 (receptor, sitekey, responsable, información).
    avisos = dump_notice_config(tmp_path / "avisos")
    assert avisos["abiertos"] is False


# --- CA9 --------------------------------------------------------------------------------------


def test_ca9_textos_borrador_con_marca_nula_y_aviso_fijo(tmp_path: Path) -> None:
    """CA9. Dados los textos del formulario de uso (enlace, introducción, etiquetas, casilla de
    consentimiento y el **aviso fijo** «que pasara gente no hace público un camino», más la nota de
    privacidad), cuando se entregan, entonces están en `CONFIG.avisos` como BORRADOR junto a una
    marca nueva `AVISOS_USO_TEXTOS_VALIDACION = null` (fecha, enlace al comentario y sha256 de la
    forma canónica, como `AVISOS_TEXTOS_VALIDACION`). El aviso fijo es visible junto al botón de
    enviar, no en un desplegable. El desarrollador propone el redactado; el visto bueno es del
    fundador en la PR y, sin él, el interruptor no se puede encender. Los textos no nombran
    propietarios ni fincas, no dicen que un camino sea público ni que alguien haya cortado
    nada."""
    _node("H499 CA9:", tmp_path, 1)
    real = _config_uso(tmp_path / "real")
    assert real["validacion"] is None  # el visto bueno es del fundador, en la PR
    uso = real["uso"]
    assert isinstance(uso, dict)
    textos = uso["textos"]
    assert isinstance(textos, dict)
    for clave in ("enlace", "introduccion", "avisoFijo", "consentimiento", "capasResumen"):
        assert isinstance(textos[clave], str) and textos[clave].strip(), clave
    assert "que pasara gente no hace público un camino" in textos["avisoFijo"].lower()
    assert textos["consentimiento"] == "Puede citarse, sin mi nombre, en un expediente."
    todo = _textos(textos)
    for texto in todo:
        assert banned_words_in(texto) == (), texto
        plano = _normalizar(texto)
        assert not re.search(r"finca|propietari|cortad|cortar|corte|bloquead|usurp", plano), texto
        assert not re.search(r"\b(es|sea|son|ser|sean)\s+public", plano), texto
        assert "@" not in texto and "mailto" not in texto
    # `{responsable}` y `{enlace}` se sustituyen; no hay marcadores desconocidos.
    marcadores = set(re.findall(r"\{(\w+)\}", " ".join(todo)))
    assert marcadores <= {"decada", "rol", "responsable", "enlace", "codigo"}
    # El aviso fijo no va dentro de un `<details>` (la vista solo pone allí la capa de privacidad).
    vista = _sin_comentarios(_leer(VISTA_AVISOS_JS))
    uso_vista = vista[vista.index("export function crearFormularioUso") :]
    assert "textos.avisoFijo" in uso_vista
    assert uso_vista.count("textos.avisoFijo") == 1
    assert 'crear("p", "ficha-aviso pc-envio__aviso-fijo", textos.avisoFijo)' in uso_vista
    assert "details" not in uso_vista[uso_vista.index("textos.avisoFijo") - 200 :][:400]


# --- CA10 -------------------------------------------------------------------------------------


def test_ca10_teclado_lector_de_pantalla_y_movil(tmp_path: Path) -> None:
    """CA10. Dado el formulario, cuando se usa con teclado y lector de pantalla, entonces cada
    campo tiene etiqueta, el foco se gestiona al abrir y cerrar, los errores se anuncian y se ve
    bien en móvil (ancho 360 px). Capturas del navegador en la PR."""
    _node("H499 CA10:", tmp_path, 1)
    css = _leer(SITE / "estilo.css")
    assert ".pc-envio__aviso-fijo" in css
    assert "overflow-x" not in css[css.index("Aviso de uso «aquí se pasaba»") :][:600]
    app = _sin_comentarios(_leer(APP_JS))
    # El foco vuelve a la ficha al cerrar: `volver` es el mismo de #369.
    assert "alVolver: volver," in app


# --- CA11 -------------------------------------------------------------------------------------


@pytest.mark.integration
def test_ca11_un_aviso_del_visor_lo_acepta_el_receptor(tmp_path: Path) -> None:
    """CA11. [integración] Dado un receptor de pruebas con el contrato de #498, cuando se envía un
    aviso de uso desde el visor, entonces responde con un código válido. Se pasa en local junto
    con la apertura de #498; no bloquea la fusión (`pendiente-local`).

    Aquí, sin red: el aviso lo construye `construirAvisoUso` del visor y lo recibe el manejador
    real del Worker con los dobles de R2 y de Turnstile. La prueba contra el receptor desplegado
    se pasa en local con la apertura de #498."""
    node = shutil.which("node")
    assert node is not None
    copia = copiar_visor(tmp_path)
    foto = AVISOS_FIXTURES / "camara.jpg"
    worker = WORKER_SRC.parent
    guion = f"""
import {{ readFileSync }} from "node:fs";
import {{ manejar }} from {json.dumps((worker / "src" / "manejador.js").as_uri())};
import {{ crearBucketMemoria, crearTurnstileFalso }} from {json.dumps((worker / "test" / "dobles.mjs").as_uri())};
import {{ construirAvisoUso, interpretarRespuestaUso, limpiarJpeg }} from "./avisos.js";
const ahora = new Date("2026-11-29T10:00:00Z");
const limpia = limpiarJpeg(new Uint8Array(readFileSync({json.dumps(str(foto))})));
const aviso = construirAvisoUso({{ municipio: "28043", capa: "discrepancias", trailId: "0123456789abcdef",
  decadaDesde: 1970, decadaHasta: 1990, modo: ["a_pie", "bici"], estadoActual: ["valla"], fotos: ["antes", "ahora"],
  mayor14: true, consentimientoCita: false, turnstile: "token-de-prueba" }}, ahora);
const formulario = new FormData();
formulario.append("aviso", aviso);
formulario.append("foto", new Blob([limpia], {{ type: "image/jpeg" }}), "foto-1.jpg");
formulario.append("foto", new Blob([limpia], {{ type: "image/jpeg" }}), "foto-2.jpg");
const url = "https://paso-comun-avisos.example.workers.dev/avisos";
const serializada = new Request(url, {{ method: "POST", body: formulario }});
const cuerpo = new Uint8Array(await serializada.arrayBuffer());
const cabeceras = new Headers();
cabeceras.set("Origin", "https://pasocomun.org");
cabeceras.set("CF-Connecting-IP", "203.0.113.77");
cabeceras.set("Content-Type", serializada.headers.get("Content-Type"));
cabeceras.set("Content-Length", String(cuerpo.length));
const env = {{ ORIGEN_PERMITIDO: "https://pasocomun.org", HOSTNAME_TURNSTILE: "pasocomun.org",
  ACCION_TURNSTILE: "aviso", LIMITE_DIARIO_IP: "10", LIMITE_DIARIO_TOTAL: "30",
  TURNSTILE_SECRETO: "s", LIMITE_SECRETO: "secreto-de-prueba-del-limite", PENDIENTES: crearBucketMemoria() }};
globalThis.fetch = () => {{ throw new Error("sin red"); }};
const r = await manejar(new Request(url, {{ method: "POST", headers: cabeceras, body: cuerpo }}), env,
  {{ verificarTurnstile: crearTurnstileFalso("ok"), ahora: () => ahora,
    aleatorio: (n) => crypto.getRandomValues(new Uint8Array(n)) }});
const texto = await r.text();
console.log(JSON.stringify({{ texto, estado: r.status, interpretada: interpretarRespuestaUso(r.status, JSON.parse(texto)) }}));
"""
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=120,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida = json.loads(proceso.stdout)
    assert salida["estado"] == 201, salida
    assert salida["interpretada"]["ok"] is True
    codigo = salida["interpretada"]["codigo"]
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){2}", codigo)
