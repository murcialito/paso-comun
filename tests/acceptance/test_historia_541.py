"""Historia #541: el formulario de avisos resiste a un receptor inalcanzable (mensaje claro y
borrador en el dispositivo). ADR 0109 (política del borrador) y ADR 0111 (diseño).

Un test por criterio. Los de comportamiento lanzan `tests/site/visor.test.mjs` con `node --test`
(casos `H541 CA<n>:`, con dobles del almacén, del reloj, de `fetch` y del temporizador); los
estáticos leen `site/` con la stdlib, porque `app.js` (composition root) no se ejecuta en Node.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.acceptance.test_historia_369 import (
    _encendido,
    _funcion,
    huella_textos,
    problemas_para_encender,
)
from tests.site.nodo import SITE, assert_node_tests_pass, dump_notice_config

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
APP_JS = SITE / "app.js"
AVISOS_JS = SITE / "avisos.js"
BORRADORES_JS = SITE / "borradores-avisos.js"
VISTA_AVISOS_JS = SITE / "vista-avisos.js"
CONTROLADOR_JS = SITE / "controlador.js"
CONFIG_JS = SITE / "config.js"
INDEX = SITE / "index.html"
RUNBOOK = ROOT / "docs" / "runbook-avisos.md"
ADR_DIR = ROOT / "docs" / "adr"

# Textos del ADR 0109 («Textos propuestos»), literales.
TEXTOS_ADR_0109 = {
    "noDisponibleRed": (
        "Ahora no se puede enviar el aviso: no hay conexión con el servicio que lo recibe. Puede "
        "ser un fallo de la red o una interrupción temporal del servicio. Tu aviso no se ha "
        "enviado."
    ),
    "receptorNoAlcanzable": (
        "Ahora mismo no hay conexión con el servicio que recibe los avisos. Puedes preparar el "
        "aviso y guardarlo en este dispositivo para enviarlo más tarde."
    ),
    "guardarOfrecer": (
        "Puedes guardarlo en este dispositivo y enviarlo tú más tarde. Se guardan las fotos ya "
        "preparadas (sin ubicación ni datos del dispositivo) y lo que has elegido, pero no tu "
        "correo. Se borra al enviarlo, si lo borras o a los 7 días."
    ),
    "guardar": "Guardar en este dispositivo",
    "guardado": (
        "Aviso guardado en este dispositivo. Todavía no se ha enviado: pulsa «Enviar» cuando haya "
        "conexión."
    ),
    "borradoresTitulo": "Avisos guardados sin enviar ({n})",
    "enviarBorrador": "Enviar",
    "borrarBorrador": "Borrar",
    "borradorBorrado": "Aviso guardado borrado de este dispositivo.",
    "borradoresCaducados": (
        "Se han borrado {n} avisos guardados que tenían más de 7 días sin enviar."
    ),
    "limiteBorradores": (
        "Ya hay 5 avisos guardados en este dispositivo. Envía o borra alguno para guardar otro."
    ),
    "noSePuedeGuardar": (
        "Este navegador no permite guardar el aviso en el dispositivo. No cierres esta página si "
        "quieres volver a intentarlo."
    ),
}
# Los dos que añade el diseño de #541 (mismo bloque pendiente de validación).
TEXTOS_DISENO = {
    "borradoresCerrar": "Cerrar",
    "borradorResumen": "{municipio} · {sentido} · {mes} · guardado el {fecha}",
}
FRASE_CAPAS = (
    "Si guardas un aviso para enviarlo más tarde, se guarda solo en este dispositivo, sin tu "
    "correo, y se borra al enviarlo, si lo borras o a los 7 días."
)


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _sin_comentarios(codigo: str) -> str:
    return re.sub(r"^\s*//.*$", "", codigo, flags=re.MULTILINE)


def _interna(montar: str, nombre: str) -> str:
    """Cuerpo de una función anidada (dos espacios) de `montarAvisos`."""
    return _funcion(
        re.sub(rf"^  (async )?function {nombre}\(", rf"\1function {nombre}(", montar, flags=re.M),
        nombre,
    )


def _montar() -> str:
    return _funcion(_sin_comentarios(_leer(APP_JS)), "montarAvisos")


# --- criterios -------------------------------------------------------------------------------


def test_ca1_fallo_de_red_texto_propio_y_guardar(tmp_path: Path) -> None:
    """CA1. Dado un envío que falla por red (rechazo de `fetch`, tiempo agotado) o porque
    Turnstile no carga, cuando termina, entonces sale el texto `noDisponibleRed` (no el genérico),
    el formulario se conserva y se ofrece «Guardar en este dispositivo»; con un `503`,
    `429`/`limite_diario` u otra respuesta 5xx también se ofrece guardar; con `foto_no_valida`,
    `fuera_de_contrato` y el resto de 4xx, no (sale `noDisponible`)."""
    assert_node_tests_pass("^H541 CA1:", tmp_path, minimum=4)
    montar = _montar()
    rutina = _interna(montar, "enviarAlReceptor")
    # Sin respuesta (pedirToken o fetch que rechazan, tiempo agotado): fallo de red.
    assert "pedirToken()" in rutina and "await fetch(cfg.receptor" in rutina
    assert re.search(r"\} catch \{\s*respuesta = \{ ok: false, fallo: \"red\" \};", rutina)
    assert "respuesta = interpretarEnvio(r.status, cuerpo);" in rutina
    assert "new AbortController()" in rutina and "signal: control.signal" in rutina
    # El texto depende del fallo y guardar solo se ofrece si reenviar puede servir.
    assert (
        'const textoFallo = (fallo) => (fallo === "red" ? textos.noDisponibleRed : '
        "textos.noDisponible);" in montar
    )
    enviar = _interna(montar, "enviar")
    assert "ofreceGuardar(respuesta.fallo)" in enviar
    assert "formulario.mostrarFallo({ texto: textoFallo(respuesta.fallo), guardar });" in enviar
    # Turnstile que no carga: `pedirToken` rechaza dentro del `try` de la rutina → red.
    assert rutina.index("pedirToken()") > rutina.index("try {")


def test_ca2_comprobacion_previa_del_receptor(tmp_path: Path) -> None:
    """CA2. Dado el formulario abierto con el interruptor encendido, cuando la comprobación previa
    del receptor (petición `GET` sin credenciales ni referer, modo `no-cors`, tope 10 s, valor
    inicial no validado) falla, entonces se avisa antes de rellenar con `receptorNoAlcanzable` y el
    formulario sigue usable (se pueden preparar las fotos y guardar). La comprobación no lleva
    datos del aviso."""
    assert_node_tests_pass("^H541 CA2:", tmp_path, minimum=3)
    montar = _montar()
    abrir = _interna(montar, "abrir")
    assert "comprobar().then(" in abrir
    assert "formulario.mostrarReceptorNoAlcanzable(guardar);" in abrir
    # Turnstile que no carga también avisa al abrir.
    assert re.search(
        r"prepararVerificacion\(\)\.catch\(\(\) => \{[^}]*avisarNoAlcanzable\(\)", abrir
    )
    # La comprobación solo se lanza al abrir el formulario o la lista: nunca al cargar el visor.
    assert len(re.findall(r"(?<![\w.])comprobar\(\)", montar)) == 2
    assert "comprobar().then(" in _interna(montar, "abrirLista")
    app = _sin_comentarios(_leer(APP_JS))
    assert app.count("comprobarReceptor(") == 1 and "comprobarReceptor(" in montar
    # Sin datos del aviso: solo la URL y las opciones fijas (con la señal).
    llamada = montar[montar.index("comprobarReceptor({") :]
    llamada = llamada[: llamada.index("});")]
    assert "receptor: cfg.receptor," in llamada
    assert "pedir: (url, opciones) => fetch(url, opciones)," in llamada
    for prohibido in ("destino", "fotos", "punto", "valores", "correo", "token"):
        assert prohibido not in llamada, prohibido


def test_ca3_registro_con_las_claves_exactas_de_la_politica(tmp_path: Path) -> None:
    """CA3. Dado «Guardar en este dispositivo», cuando se guarda, entonces el registro guardado
    contiene exactamente las claves de la política (ni correo, ni token, ni nombre/tamaño/fecha
    del fichero original) y las fotos son byte a byte las que pasan el filtro del visor. Un test
    con dobles de almacenamiento lo comprueba."""
    assert_node_tests_pass("^H541 CA3:", tmp_path, minimum=3)
    guardar = _interna(_montar(), "guardarBorrador")
    llamada = guardar[guardar.index("borradores.guardar({") :]
    llamada = llamada[: llamada.index("});")]
    # Lo que se pasa al gestor: el destino, lo elegido, el punto y los bytes ya preparados.
    assert "fotos: fotos.map((foto) => foto.bytes)," in llamada
    for prohibido in ("correo", "token", "turnstile", "codigo", ".name", ".size", "lastModified"):
        assert prohibido not in llamada, prohibido
    # Guardar no exige el correo (no se guarda).
    assert '{ ...valores, correo: "", fotos: fotos.length, punto }' in guardar


def test_ca4_solo_se_envia_al_pulsar_enviar_con_token_nuevo(tmp_path: Path) -> None:
    """CA4. Dado un borrador, cuando la persona pulsa «Enviar», entonces se envía `aviso@1` con
    un token nuevo; con `201` el borrador se borra y se muestra el código como hoy; con otro fallo
    el borrador sigue y se muestra el texto que toque. Nada se envía sin esa pulsación (test: con
    borradores guardados y red disponible, abrir el visor no hace ninguna petición al receptor)."""
    assert_node_tests_pass("^H541 CA4:", tmp_path, minimum=5)
    app = _sin_comentarios(_leer(APP_JS))
    montar = _montar()
    enviar = _interna(montar, "enviarBorrador")
    # Token nuevo: la misma rutina que pide el token en cada envío; el correo se escribe ahora.
    assert "enviarAlReceptor({" in enviar
    assert "avisoDesdeBorrador(registro, { correo, turnstile: token })" in enviar
    assert enviar.index("await borradores.borrar(clave);") < enviar.index(
        "lista.mostrarExito(respuesta.codigo);"
    )
    assert "lista.ponerEstado(textoFallo(respuesta.fallo));" in enviar
    # Solo se llama desde la acción «Enviar» de la lista.
    assert re.findall(r"(?<!function )enviarBorrador\b", montar) == ["enviarBorrador"]
    assert "alEnviar: enviarBorrador," in montar
    # Al cargar el visor solo se barre; el barrido no tiene `fetch`.
    barrer = _funcion(app, "barrerBorradores")
    assert "fetch" not in barrer and "enviar" not in barrer.lower()
    assert re.search(r"^barrerBorradores\(\);$", app, re.MULTILINE)
    # Una sola rutina de envío del aviso con foto (la de uso de #499 va aparte).
    assert app.count("enviarAlReceptor({") == 3  # definición + formulario + borrador


def test_ca5_caducados_borrados_antes_de_pintar_y_tope(tmp_path: Path) -> None:
    """CA5. Dado un borrador de más de 7 días, cuando se abre el visor, entonces se borra antes de
    pintar nada de los borradores (control, lista o formulario) y se muestra `borradoresCaducados`
    con el número; con 5 borradores, «Guardar» se desactiva con `limiteBorradores`."""
    assert_node_tests_pass("^H541 CA5:", tmp_path, minimum=3)
    app = _sin_comentarios(_leer(APP_JS))
    barrer = _funcion(app, "barrerBorradores")
    i_barrido = barrer.index("await borradores.barrer()")
    assert barrer.index("borradoresCaducados") > i_barrido
    assert barrer.index("avisos?.ponerBorradores(vigentes.length)") > i_barrido
    # El control solo se pinta con ponerBorradores (tras barrer) y la lista barre antes de pintar.
    montar = _montar()
    lista = _interna(montar, "abrirLista")
    assert lista.index("await borradores.barrer()") < lista.index("lista.mostrar(")
    assert "lista.ponerControl(" in _interna(montar, "ponerBorradores")
    assert montar.count("lista.ponerControl(") == 1
    # El botón de guardar se desactiva con el tope antes de mostrarse.
    assert '(await borradores.lleno()) ? "lleno" : "activo"' in montar
    assert 'formulario.ponerGuardar("lleno");' in _interna(montar, "guardarBorrador")
    # index.html: el control nace oculto y con texto de reserva.
    html = _leer(INDEX)
    control = re.search(r"<button[^>]*id=\"borradores-control\"[^>]*>([^<]+)</button>", html)
    assert control is not None and "hidden" in control.group(0)
    assert control.group(1).strip() == "Avisos guardados sin enviar"


def test_ca6_sin_almacenamiento_no_se_pierde_el_formulario(tmp_path: Path) -> None:
    """CA6. Dado un navegador sin almacenamiento disponible (modo privado, cuota, IndexedDB que
    falla), cuando se intenta guardar, entonces sale `noSePuedeGuardar` y no se pierde el
    formulario abierto."""
    assert_node_tests_pass("^H541 CA6:", tmp_path, minimum=2)
    guardar = _interna(_montar(), "guardarBorrador")
    assert "formulario.mostrarNoSePuedeGuardar();" in guardar
    # Solo tras guardar bien se cierra el formulario.
    assert guardar.index("if (guardado.ok) {") < guardar.index("volver();")
    app = _sin_comentarios(_leer(APP_JS))
    almacen = _funcion(app, "almacenBorradores")
    for fallo in ("onerror", "onblocked", "onabort", 'rechazar(new Error("sin almacenamiento"))'):
        assert fallo in almacen, fallo


def test_ca7_textos_nuevos_cambian_la_huella_y_el_interruptor_sigue_apagado(
    tmp_path: Path,
) -> None:
    """CA7. Dados los textos nuevos (los del ADR de #533), cuando se añaden a
    `CONFIG.avisos.textos`, entonces cambia la huella que exige `AVISOS_TEXTOS_VALIDACION` (CA10
    de #369) y el interruptor sigue sin poder encenderse sin el visto bueno del fundador;
    `capasDetalle` dice que el borrador se guarda solo en el dispositivo, sin correo, y cuándo se
    borra."""
    real = dump_notice_config(tmp_path / "real")
    assert real["abiertos"] is False and real["validacion"] is None
    avisos = real["avisos"]
    assert isinstance(avisos, dict)
    textos = avisos["textos"]
    assert isinstance(textos, dict)
    for clave, texto in {**TEXTOS_ADR_0109, **TEXTOS_DISENO}.items():
        assert textos.get(clave) == texto, clave
    assert textos["capasDetalle"].endswith(FRASE_CAPAS)
    # La huella con los textos nuevos no es la de antes: una marca anterior ya no vale.
    anteriores = {
        k: (v.replace(" " + FRASE_CAPAS, "") if k == "capasDetalle" else v)
        for k, v in textos.items()
        if k not in TEXTOS_ADR_0109 and k not in TEXTOS_DISENO
    }
    assert huella_textos(anteriores) != huella_textos(textos)
    marca_vieja = (
        'Object.freeze({ fecha: "2026-12-01", comentario: '
        '"https://github.com/murcialito/paso-comun/issues/369#issuecomment-1", '
        f'sha256: "{huella_textos(anteriores)}" }})'
    )
    config = dump_notice_config(
        tmp_path / "vieja", _encendido(tmp_path / "e-vieja", validacion=marca_vieja)
    )
    assert "AVISOS_TEXTOS_VALIDACION.sha256" in problemas_para_encender(config)
    # Sin marca tampoco se enciende.
    sin_marca = dump_notice_config(
        tmp_path / "sin", _encendido(tmp_path / "e-sin", validacion="null")
    )
    assert "AVISOS_TEXTOS_VALIDACION" in problemas_para_encender(sin_marca)
    # Con la huella de los textos de ahora, sí.
    buena = dump_notice_config(tmp_path / "buena", _encendido(tmp_path / "e-buena"))
    assert problemas_para_encender(buena) == []


def test_ca8_logica_del_borrador_en_un_modulo_puro(tmp_path: Path) -> None:
    """CA8. Dados los módulos, cuando se revisan, entonces la lógica del borrador (claves,
    caducidad, tope, cuándo ofrecer guardar) vive en un módulo puro con el almacenamiento y el
    reloj inyectados, y `app.js` solo aporta IndexedDB, `fetch` y la fecha (lección de #480); el
    controlador sigue sin imports."""
    assert_node_tests_pass("^H541 CA8:", tmp_path, minimum=1)
    puro = _leer(BORRADORES_JS)
    codigo = _sin_comentarios(puro)
    for prohibido in (
        "fetch",
        "document",
        "window",
        "globalThis",
        "navigator",
        "indexedDB",
        "localStorage",
        "Date(",
        "setTimeout",
        "XMLHttpRequest",
    ):
        assert prohibido not in codigo, prohibido
    assert re.findall(r"""from\s+["']([^"']+)["']""", puro) == ["./avisos.js"]
    for exportado in (
        "export const ESQUEMA_BORRADOR",
        "export const CADUCIDAD_BORRADOR_MS",
        "export const TOPE_BORRADORES",
        "export function construirBorrador(",
        "export function estadoBorrador(",
        "export function crearBorradores({ almacen, ahora })",
    ):
        assert exportado in puro, exportado
    # Cuándo ofrecer guardar: en avisos.js (puro), no en app.js.
    avisos = _leer(AVISOS_JS)
    assert "export const ofreceGuardar" in avisos and "export function interpretarEnvio(" in avisos
    app = _sin_comentarios(_leer(APP_JS))
    assert re.search(
        r"crearBorradores\(\{\s*almacen: almacenBorradores\(fabricaBorradores\),\s*"
        r"ahora: \(\) => new Date\(\),\s*\}\)",
        app,
    )
    assert app.count("crearBorradores(") == 1
    # app.js no decide nada del borrador: ni caducidad ni tope ni claves.
    for logica in ("7 * 24", "CADUCIDAD", "TOPE_BORRADORES", "ESQUEMA_BORRADOR", "guardado_en"):
        assert logica not in app, logica
    controlador = _leer(CONTROLADOR_JS)
    assert not re.search(r"^\s*import\b", controlador, re.MULTILINE)
    assert "borrador" not in controlador.lower()


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_prueba_en_navegadores_reales() -> None:
    """CA9. [pendiente-local] Dado #440, cuando se prueba en los cuatro navegadores, entonces se
    anota en `docs/runbook-avisos.md` §8 que guardar, cerrar la pestaña, volver y enviar funciona
    (Safari de iOS incluido: su borrado de almacenamiento tras 7 días sin visita no está
    verificado). Como #369 CA13, no lleva la etiqueta `pendiente-local` en la PR: el test se
    salta mientras el registro esté vacío."""
    runbook = _leer(RUNBOOK)
    cabecera = re.search(r"^## (?:\d+\. )?Prueba del formulario del visor$", runbook, re.MULTILINE)
    assert cabecera is not None
    fin = runbook.index("\n## ", cabecera.end())
    seccion = runbook[cabecera.start() : fin]
    for paso in (
        "Guardar en este dispositivo",
        "cerrar la pestaña",
        "| Navegador | Versión | Fecha | Guardar, cerrar, volver y enviar | Borrador caducado |",
        "Safari de iOS",
    ):
        assert paso in seccion, paso
    tabla = seccion[seccion.index("| Navegador | Versión | Fecha | Guardar") :]
    filas = [f for f in tabla.splitlines()[2:] if f.startswith("|")]
    assert len(filas) == 4
    if all("pendiente" in f for f in filas):
        pytest.skip(
            "aplazada a #440: el fundador prueba el borrador en los cuatro navegadores y anota "
            "el resultado en docs/runbook-avisos.md §8"
        )
    for fila in filas:
        celdas = [c.strip() for c in fila.strip("|").split("|")]
        assert len(celdas) == 5 and all(c and c != "pendiente" for c in celdas), fila


def test_ca10_registro_con_otra_forma_se_borra_y_no_se_muestra(tmp_path: Path) -> None:
    """CA10. Dado un registro guardado que no cumple la forma del borrador (clave de más o de
    menos, tipo distinto, foto que no pasa el filtro o pasa del tope, `guardado_en` no válido o
    más de 1 día en el futuro), cuando se abre el visor, entonces se borra en el mismo barrido, no
    cuenta en `borradoresCaducados`, no se muestra ni se envía nunca. Test con dobles: un reloj
    adelantado no alarga la vida de un borrador."""
    assert_node_tests_pass("^H541 CA10:", tmp_path, minimum=2)
    # Antes de enviar, el borrador se vuelve a leer y a comprobar.
    enviar = _interna(_montar(), "enviarBorrador")
    assert enviar.index("await borradores.obtener(clave)") < enviar.index("enviarAlReceptor({")


def test_ca11_interruptor_apagado_sin_base_nueva_y_un_solo_acceso(tmp_path: Path) -> None:
    """CA11. Dado el visor con `AVISOS_ABIERTOS = false`, cuando se abre, entonces no se crea
    ninguna base IndexedDB ni se hace la comprobación previa; si la base `paso-comun-borradores` ya
    existía (el interruptor estuvo encendido) y el navegador tiene `indexedDB.databases()`, se
    barren sus caducados igualmente y no se pinta nada de los borradores. El test de #369 CA9 se
    ajusta: el único acceso a `indexedDB` de `site/` es la cadena exacta `globalThis.indexedDB` de
    `app.js`, y ni el código de aviso ni el correo llegan al almacén."""
    # Un único acceso, en app.js, como `globalThis.indexedDB`.
    apariciones = {
        m.name: _leer(m).count("indexedDB")
        for m in sorted(SITE.glob("*.js"))
        if "indexedDB" in _leer(m)
    }
    assert apariciones == {"app.js": 1}, apariciones
    app = _leer(APP_JS)
    assert "const fabricaBorradores = () => globalThis.indexedDB;" in app
    sin = _sin_comentarios(app)
    # Con el interruptor apagado: solo se mira si la base existe (nunca `open`) y no se pinta nada.
    barrer = _funcion(sin, "barrerBorradores")
    assert (
        "if (!AVISOS_ABIERTOS && !(await existeBaseBorradores(fabricaBorradores))) return;"
        in barrer
    )
    assert "if (AVISOS_ABIERTOS) avisos?.ponerBorradores(vigentes.length);" in barrer
    existe = _funcion(sin, "existeBaseBorradores")
    assert ".databases()" in existe and ".open(" not in existe
    assert "b?.name === BASE_BORRADORES" in existe
    assert 'const BASE_BORRADORES = "paso-comun-borradores";' in sin
    # `open` solo dentro del almacén, que solo se usa desde el gestor (barrer, guardar...).
    assert sin.count("bases.open(") == 1 and "bases.open(" in _funcion(sin, "almacenBorradores")
    # La comprobación previa vive dentro de montarAvisos (que no existe con el interruptor apagado).
    fuera = sin.replace(_funcion(sin, "montarAvisos"), "")
    assert "comprobar" not in fuera.replace("comprobarReceptor,", "")
    # Ni el código ni el correo llegan al almacén: el gestor solo recibe lo de `guardarBorrador`.
    montar = _montar()
    assert montar.count("borradores.guardar(") == 1
    assert_node_tests_pass("^H541 CA3:", tmp_path, minimum=3)


def test_ca12_201_sin_codigo_reintentable_y_borrado_que_falla(tmp_path: Path) -> None:
    """CA12. Dado un `201` sin `codigo` válido, cuando termina el envío de un borrador, entonces
    el borrador **no** se borra y se ofrece reenviar (fallo `reintentable`; un posible duplicado se
    acepta, política 8 del ADR 0109). Dado un `201` válido cuyo borrado local falla, entonces se
    muestra el código igual (el éxito manda) y el borrador sigue hasta que la persona lo borre o
    caduque."""
    assert_node_tests_pass("^H541 CA12:", tmp_path, minimum=2)
    enviar = _interna(_montar(), "enviarBorrador")
    # Con 201 el borrador se borra siempre, antes incluso de mirar si la lista sigue abierta
    # (revisión de la PR #613: cerrar la lista en pleno envío no deja un borrador ya recibido).
    borrado = "if (respuesta.ok) await borradores.borrar(clave);"
    assert borrado in enviar
    tras_envio = enviar.index("await enviarAlReceptor(")
    assert enviar.index(borrado) < enviar.index("if (activo !== lista) return;", tras_envio)
    exito = enviar[enviar.index("if (respuesta.ok) {") :]
    exito = exito[: exito.index("return;")]
    # El borrado no se comprueba antes de mostrar el código: el éxito manda.
    assert "lista.mostrarExito(respuesta.codigo);" in exito
    assert ".ok" not in exito.replace("if (respuesta.ok) {", "")
    assert "borrar(" not in exito
    # Solo un éxito borra el borrador; un fallo deja el texto y nada más.
    assert enviar.count("borradores.borrar(") == 1


def test_adr_0111_y_enmienda_del_0081() -> None:
    """El ADR de #541 y la enmienda del ADR 0081 §4 y §7."""
    adrs = sorted(ADR_DIR.glob("0111-*.md"))
    assert len(adrs) == 1, adrs
    texto = _leer(adrs[0])
    for parte in ("#541", "ADR 0109", "paso-comun-borradores", "fuera de línea", "0081"):
        assert parte in texto, parte
    adr_0081 = _leer(next(ADR_DIR.glob("0081-*.md")))
    assert "Enmienda (ADR 0111, #541)" in adr_0081
