"""Historia #394: ficha web del candidato con toda la evidencia (backoffice, ADR 0086).

La ficha es JavaScript en `infra/revision-worker/public/` (ADR 0078 §1 y §10): sus casos de Node
(`H394 CA<n>: …`, en `infra/revision-worker/test/`) se lanzan por nombre; aquí van además las
comprobaciones estáticas y de contrato con el dominio de Python (CA4, CA5, CA7, CA10–CA14). Sin red.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.cut_signal_parcel import PARCEL_SIGNAL
from parcel_intel.domain.cut_signal_zoning import ZONING_SIGNAL
from parcel_intel.domain.evidence_package import (
    PACKAGE_KEYS,
    PACKAGE_LAYER_KEYS,
    PACKAGE_NOTICE,
    TAX_ID_RE,
    _Obj,
    package_document_problems,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import (
    HIGH_CONFIDENCE_MIN,
    MEDIUM_CONFIDENCE_MIN,
    banned_words_in,
)
from parcel_intel.domain.strip_occupation import OCCUPATION_SIGNAL
from tests.fixtures.backoffice import generar as base
from tests.fixtures.backoffice_ficha import generar
from tests.infra import test_revision_worker as estatico
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    run_node_script,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

PUBLIC = WORKER / "public"
JS = PUBLIC / "js"
SITE = ROOT / "site"
FIXTURES = generar.DIRECTORY
CAPTURAS = ROOT / "docs" / "diseno" / "capturas" / "ficha-backoffice"
DISENO = ROOT / "docs" / "diseno" / "ficha-backoffice.md"

CABECERA = ("esquema", "aviso", "municipio", "candidate_id", "candidate_sha256", "metodo")
TEXTO = (".html", ".js", ".css", ".txt", ".md")
# Historia #567 añade los composition roots de los indicios; la aserción no cambia.
COMPOSITION_ROOTS = {
    "ficha.js",
    "inicio.js",
    "ficha-indicio.js",
    "inicio-indicios.js",
    "inicio-cruces.js",  # #747: arranque de la página de cruces
    "inicio-municipio.js",  # #760: página de un municipio
    "inicio-franjas.js",  # #774: cola de franjas
    "ficha-franja.js",  # #774: ficha de una franja
}

# #760: roots que usan el documento o `location` reales pero no piden nada a la red (la portada
# sale de una tabla estática). `/indicios` volvió a pedir a la red con la cola única (#969) y la
# portada con `/ambito.json` del propio despliegue (#987): ya no queda ninguna.
RAICES_SIN_RED: set[str] = set()

# Copias fieles del visor (CA12): destino en public/ → original en site/.
COPIAS = {
    "vendor/leaflet/leaflet.js": "vendor/leaflet/leaflet.js",
    "vendor/leaflet/leaflet.css": "vendor/leaflet/leaflet.css",
    "vendor/leaflet/LICENSE": "vendor/leaflet/LICENSE",
    "fonts/atkinson-hyperlegible-next-400.woff2": "fonts/atkinson-hyperlegible-next-400.woff2",
    "fonts/atkinson-hyperlegible-next-700.woff2": "fonts/atkinson-hyperlegible-next-700.woff2",
    "fonts/atkinson-hyperlegible-mono-400.woff2": "fonts/atkinson-hyperlegible-mono-400.woff2",
    "fonts/OFL.txt": "fonts/OFL.txt",
    "fonts/PROCEDENCIA.md": "fonts/PROCEDENCIA.md",
    "css/tokens.css": "css/tokens.css",
    "js/estilos-capas.js": "estilos-capas.js",
}

UTM_RE = re.compile(r"\b[2-7]\d{5}(?:\.\d+)?\s*[,; ]\s*4\d{6}(?:\.\d+)?\b|\b4[0-9]{6}\.[0-9]+\b")
CANDIDATE_ID_RE = re.compile(r"\b[0-9a-f]{16}\b")
GLOBAL_REAL_RE = re.compile(r"(?<![\w.])(?:window|location|document)\.")


def _casos(criterio: int) -> None:
    """Lanza los casos de Node `H394 CA<criterio>: …` escritos y exige que pasen todos."""
    escritos = written_case_names(criterio, historia=394)
    assert escritos, f"no hay casos H394 CA{criterio} escritos"
    resultado = assert_node_tests_pass(f"^H394 CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _texto_de_public() -> dict[str, str]:
    """Texto de cada fichero de texto de `public/` (también las copias de terceros)."""
    return {
        str(p.relative_to(PUBLIC)): p.read_text(encoding="utf-8")
        for p in sorted(PUBLIC.rglob("*"))
        if p.is_file() and p.suffix in TEXTO
    }


def _propios_js() -> list[Path]:
    return sorted(p for p in JS.glob("*.js") if p.name != "estilos-capas.js")


def _sin_comentarios_js(texto: str) -> str:
    return re.sub(r"^\s*//.*$", "", texto, flags=re.MULTILINE)


def _vistas() -> dict[str, str]:
    salida = run_node_script(WORKER / "test" / "volcar.mjs")
    vistas = json.loads(salida)
    assert isinstance(vistas, dict)
    return {str(k): str(v) for k, v in vistas.items()}


def _problemas_de_texto(texto: str) -> list[str]:
    problemas = []
    if banned_words_in(texto):
        problemas.append(f"palabras vetadas {banned_words_in(texto)}")
    if CADASTRAL_REFERENCE_RE.search(texto):
        problemas.append("forma de referencia catastral")
    if PARCEL_LOCATOR_RE.search(texto):
        problemas.append("localizador de parcela")
    if TAX_ID_RE.search(texto):
        problemas.append("forma de DNI/NIE/NIF")
    return problemas


def _js(expresion: str) -> Any:
    return node_eval_json(
        "import * as config from './public/js/config.js';\n"
        "import * as paquete from './public/js/paquete.js';\n"
        f"process.stdout.write(JSON.stringify({expresion}));"
    )


def _fixture(conjunto: str, fichero: str) -> dict[str, Any]:
    documento = json.loads((FIXTURES / conjunto / base.INE / fichero).read_text(encoding="utf-8"))
    assert isinstance(documento, dict)
    return documento


def _paquetes(conjunto: str) -> list[dict[str, Any]]:
    return [
        _fixture(conjunto, p.name)
        for p in sorted((FIXTURES / conjunto / base.INE).glob("*.json"))
        if p.name != "indice.json"
    ]


def _bloques(paquete: dict[str, Any]) -> dict[str, Any]:
    """Todos los `_Block` de `PACKAGE_KEYS`, con la `anchura_legal` de cada vía."""
    bloques: dict[str, Any] = {
        k: paquete[k]
        for k in (
            "discrepancias",
            "imagenes",
            "medicion",
            "convergencia",
            "prioridad",
            "desaparicion",
            "conexiones",
            "hojas_renovacion",
        )
    }
    for capa in PACKAGE_LAYER_KEYS:
        bloques[f"capas.{capa}"] = paquete["capas"][capa]
    bloques["parcelas_camino.historia"] = paquete["parcelas_camino"]["historia"]
    vias = paquete["capas"]["vias_pecuarias"]
    for i, elemento in enumerate(vias.get("elementos", [])):
        bloques[f"vias[{i}].anchura_legal"] = elemento["anchura_legal"]
    return bloques


# --- Criterios ---------------------------------------------------------------------------------


def test_ca1_mapa_con_capas_y_procedencia() -> None:
    """CA1. Dado un candidato, cuando se abre su ficha, entonces se ve el mapa del tramo con las
    capas del paquete y la cita de procedencia."""
    _casos(1)
    assert _js("config.CORTES_CONFIANZA") == {
        "media": MEDIUM_CONFIDENCE_MIN,
        "alta": HIGH_CONFIDENCE_MIN,
    }


def test_ca2_ortofotos_una_junto_a_otra() -> None:
    """CA2. Las ortofotos de la serie de años se ven una junto a otra, cada una con su año y
    atribución, cargadas de los WMS oficiales."""
    _casos(2)
    css = (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8")
    assert re.search(r"\.pc-ficha-serie\s*\{[^}]*display:\s*grid", css)
    assert "scroll-snap-type: x mandatory" in css
    assert "prefers-reduced-motion" in css


def test_ca3_senales_medicion_convergencia_prioridad_e_historicas() -> None:
    """CA3. Se muestran señales, medición, convergencia, prioridad y lo que dicen las hojas
    históricas, con «sin datos» explícito cuando falte."""
    _casos(3)
    rotulos = _js("config.ROTULOS_SENAL")
    assert isinstance(rotulos, dict)
    assert set(rotulos) == {PARCEL_SIGNAL.identifier, ZONING_SIGNAL.identifier, OCCUPATION_SIGNAL}


def test_ca4_sin_sesion_nada_y_sin_titularidad_ni_referencias() -> None:
    """CA4. Sin sesión válida no se ve nada; no hay datos de titularidad ni referencias
    catastrales en ninguna vista."""
    _casos(4)
    _casos(15)
    vistas = _vistas()
    assert {"error", "lista"} <= set(vistas)
    assert sum(1 for v in vistas if v.startswith("ficha/")) == 8
    for nombre, texto in vistas.items():
        assert not _problemas_de_texto(texto), (nombre, _problemas_de_texto(texto))
        # El `trail_id` sintético del candidato de Catastro tiene forma de referencia.
        assert base.CATASTRO_TRAIL_ID not in texto, nombre
    for nombre, texto in _texto_de_public().items():
        assert not _problemas_de_texto(texto), (nombre, _problemas_de_texto(texto))


def test_ca5_vocabulario_de_indicios() -> None:
    """CA5. La ficha no es un dictamen: usa el vocabulario de indicios a verificar."""
    _casos(5)
    assert _js("config.TEXTOS.aviso") == PACKAGE_NOTICE
    for pagina in ("index.html", "ficha.html"):
        assert PACKAGE_NOTICE in (PUBLIC / pagina).read_text(encoding="utf-8"), pagina
    for nombre, texto in [*_vistas().items(), *_texto_de_public().items()]:
        assert not banned_words_in(texto), (nombre, banned_words_in(texto))


def _capturas_del_documento() -> list[str]:
    return re.findall(r"capturas/ficha-backoffice/(ficha-backoffice-[a-z-]+\.png)", _diseno())


def _diseno() -> str:
    return DISENO.read_text(encoding="utf-8")


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_capturas_de_escritorio_y_movil() -> None:
    """CA6. Se comprueba con capturas del navegador (escritorio y móvil) de una ficha completa y
    de una con datos que faltan.

    `pendiente-local`: en las Actions del agente el navegador (y `npm install` de Playwright)
    piden aprobación; las capturas las saca el fundador en local con
    `infra/revision-worker/test/capturar-ficha.mjs` y las versiona en la PR. Va marcado
    `integration` (necesita un navegador real) y `fuera_de_ci` para que ni `uv run pytest` ni el
    job de aceptación lo recojan; en local:
    `uv run pytest -m "acceptance and fuera_de_ci" tests/acceptance/test_historia_394.py`."""
    nombres = _capturas_del_documento()
    pngs = sorted(CAPTURAS.glob("*.png"))
    assert [p.name for p in pngs] == sorted(nombres)
    for png in pngs:
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", png.name
        assert png.stat().st_size < 400_000, png.name
    errores = CAPTURAS / "errores.txt"
    assert not errores.exists() or errores.read_text(encoding="utf-8") == ""


def test_ca6_guion_y_documento_de_las_capturas() -> None:
    """CA6 (parte que no necesita navegador): el documento de diseño lista ocho capturas, de
    escritorio y móvil, de la ficha completa y de la de datos que faltan; el script las saca con
    los servicios oficiales desviados a una imagen neutra «imagen de prueba» (lección de #185)."""
    nombres = _capturas_del_documento()
    assert len(nombres) == len(set(nombres)) <= 8
    for escena in ("completa", "faltan"):
        for pantalla in ("escritorio", "movil"):
            assert any(n.startswith(f"ficha-backoffice-{escena}-{pantalla}-") for n in nombres)
    assert "imagen de prueba" in _diseno()
    guion = (WORKER / "test" / "capturar-ficha.mjs").read_text(encoding="utf-8")
    assert "imagen de prueba" in guion
    for host in ("www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"):
        assert f'"{host}"' in guion, host
    assert "ruta.fulfill(" in guion and "--reales" in guion
    # Las capturas de #394 van en su subdirectorio: #185 limita a 8 las de `capturas/*.png`.
    assert CAPTURAS.parent.name == "capturas" and CAPTURAS.name == "ficha-backoffice"


def test_ca7_cobertura_del_paquete() -> None:
    """CA7. Cobertura del paquete: la lista `SECCIONES` de `public/js/paquete.js`, unida a las
    claves de cabecera, es igual a las claves de primer nivel de `PACKAGE_KEYS`."""
    _casos(7)
    assert isinstance(PACKAGE_KEYS, _Obj)
    secciones = _js("paquete.SECCIONES")
    cabecera = _js("paquete.CABECERA")
    assert isinstance(secciones, list) and isinstance(cabecera, list)
    assert tuple(cabecera) == CABECERA
    assert len(secciones) + len(cabecera) == len(set(secciones) | set(cabecera))
    # Las claves opcionales (#840, ADR 0158) no son secciones de la ficha.
    opcionales = _js("paquete.CLAVES_OPCIONALES_PAQUETE")
    assert opcionales == ["nota_propuesta"]
    assert set(secciones) | set(cabecera) | set(opcionales) == set(PACKAGE_KEYS.fields)


def test_ca8_sin_datos_siempre_visible() -> None:
    """CA8. Con la fixture «faltan datos», cada bloque en `sin_datos` sale en el DOM con el texto
    `Sin datos: <motivo>`, con el motivo tal cual viene en el paquete. Ningún bloque se omite ni
    queda vacío (todos los `_Block` de `PACKAGE_KEYS` y la `anchura_legal` de cada vía)."""
    _casos(8)
    vistas = _vistas()
    for paquete in _paquetes("faltan"):
        texto = vistas[f"ficha/faltan/{paquete['candidate_id']}"]
        for ruta, bloque in _bloques(paquete).items():
            assert bloque["estado"] == "sin_datos", ruta
            assert f"Sin datos: {bloque['motivo']}" in texto, ruta
    # La anchura legal «sin datos» de una vía (en `faltan` no hay vías) la cubre un caso de Node
    # con el paquete completo modificado.
    assert any("anchura legal «sin datos»" in n for n in written_case_names(8, historia=394))


def test_ca9_entradas_validadas() -> None:
    """CA9. Entradas validadas: parámetros antes de pedir nada; esquema, municipio y candidato que
    casan con la URL y bloques `con_datos`/`sin_datos`; el candidato en el índice con la misma
    huella; si no, mensaje fijo sin repetir ningún valor leído."""
    _casos(9)
    errores = [t for t in (_js("config.TEXTOS.errorFicha"), _js("config.TEXTOS.errorLista")) if t]
    assert len(errores) == 2
    for texto in errores:
        assert isinstance(texto, str) and not re.search(r"\d", texto)


def test_ca10_solo_servicios_oficiales() -> None:
    """CA10. Una URL de imagen se carga solo si es `https:` y su host está en `HOSTS_IMAGEN`;
    `HOSTS_IMAGEN` es exactamente el `img-src` de la CSP sin `'self'`; todas las `<img>` llevan
    `referrerpolicy="no-referrer"`."""
    _casos(10)
    respuestas = (WORKER / "src" / "respuestas.js").read_text(encoding="utf-8")
    m = re.search(r"img-src ([^;]+);", respuestas)
    assert m
    hosts = {h.removeprefix("https://") for h in m.group(1).split() if h != "'self'"}
    assert set(_js("paquete.HOSTS_IMAGEN")) == hosts
    for fichero in _propios_js():
        texto = fichero.read_text(encoding="utf-8")
        imagenes = len(re.findall(r'createElement\("img"\)', texto))
        assert texto.count('setAttribute("referrerpolicy", "no-referrer")') >= imagenes, (
            fichero.name
        )
    registro = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    for host in hosts:
        assert f"https://{host}" in registro, host


def test_ca11_compatible_con_la_csp_y_sin_html_inyectado() -> None:
    """CA11. Ningún fichero de `public/` trae script en línea, `<style>`, `style=` ni `on…=`;
    ningún JS propio usa innerHTML, outerHTML, insertAdjacentHTML, document.write,
    setAttribute("style" ni eval/new Function; solo ficha.js e inicio.js llaman a fetch."""
    _casos(11)
    estatico.test_paginas_sin_script_en_linea_estilos_ni_urls_externas()
    for nombre, texto in _texto_de_public().items():
        if nombre.startswith("vendor/") or not nombre.endswith((".html", ".js", ".css")):
            continue
        assert "<style" not in texto, nombre
        if nombre.endswith(".html"):
            assert "style=" not in texto, nombre
            assert not re.search(r"\son[a-z]+\s*=", texto, re.IGNORECASE), nombre
    prohibidos = (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        'setAttribute("style"',
        "eval(",
        "new Function",
        "bindPopup",
        "setContent(",
    )
    for fichero in _propios_js():
        texto = _sin_comentarios_js(fichero.read_text(encoding="utf-8"))
        for prohibido in prohibidos:
            assert prohibido not in texto, (fichero.name, prohibido)
        llama = estatico.FETCH_RE.search(texto) is not None
        assert llama == (fichero.name in COMPOSITION_ROOTS - RAICES_SIN_RED), fichero.name
        if fichero.name not in COMPOSITION_ROOTS:
            assert not GLOBAL_REAL_RE.search(texto), fichero.name
    mapa = (JS / "mapa-ficha.js").read_text(encoding="utf-8")
    assert "control.addAttribution(t)" in mapa and ".map(escaparTexto)" in mapa
    assert "bindTooltip(() => tooltip(" in mapa
    css = re.sub(
        r"/\*.*?\*/", "", (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8"), flags=re.S
    )
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", css), "colores literales"


def test_ca12_copias_fieles_del_visor() -> None:
    """CA12. Lo que se reutiliza de `site/` se copia byte a byte (Leaflet, fuentes, tokens y
    estilos de capa) y los fondos del mapa de `config.js` son los de `site/config.js`."""
    _casos(12)
    for destino, origen in COPIAS.items():
        assert (PUBLIC / destino).read_bytes() == (SITE / origen).read_bytes(), destino
    tokens = (PUBLIC / "css" / "tokens.css").read_text(encoding="utf-8")
    for fuente in re.findall(r'url\("\.\./fonts/([^"]+)"\)', tokens):
        assert f"fonts/{fuente}" in COPIAS, fuente
    # `images/` no se copia: la ficha no usa marcadores ni el control de capas de Leaflet.
    assert not (PUBLIC / "vendor" / "leaflet" / "images").exists()
    assert _js("config.TEXTOS.imagenNoDisponible") == "Imagen no disponible"
    assert 'imagenNoDisponible: "Imagen no disponible"' in (SITE / "config.js").read_text(
        encoding="utf-8"
    )


def test_ca13_public_no_lleva_datos() -> None:
    """CA13. No hay ningún directorio `paquetes/` ni ningún `.json` en `public/`, y ningún texto
    de `public/` trae coordenadas UTM ni un `candidate_id`."""
    assert not any(p.name == "paquetes" for p in PUBLIC.rglob("*") if p.is_dir())
    assert not list(PUBLIC.rglob("*.json"))
    assert not list(PUBLIC.rglob("*.geojson"))
    ids = {p["candidate_id"] for c in generar.SETS for p in _paquetes(c)}
    for nombre, texto in _texto_de_public().items():
        assert not UTM_RE.search(texto), nombre
        if not nombre.startswith("vendor/"):
            assert not CANDIDATE_ID_RE.search(texto), nombre
        for candidate_id in ids:
            assert candidate_id not in texto, nombre


def test_ca14_fixtures_producidas_por_el_codigo_real() -> None:
    """CA14. Las fixtures de la ficha las genera `generar.py` con el caso de uso real de
    `paquete-evidencia`; lo versionado es lo que se regenera y cada fichero pasa
    `package_document_problems`. `completa` con todos los bloques que admiten datos `con_datos`
    (salvo `historia` y `hojas_renovacion`), un multiparte y el de zona omitida; `faltan`, todo
    `sin_datos`."""
    versionado = {
        p.relative_to(FIXTURES): p.read_bytes()
        for conjunto in generar.SETS
        for p in sorted((FIXTURES / conjunto).rglob("*.json"))
    }
    assert versionado == generar.files()
    for conjunto in generar.SETS:
        for p in sorted((FIXTURES / conjunto / base.INE).glob("*.json")):
            documento = json.loads(p.read_text(encoding="utf-8"))
            if p.name == "indice.json":
                problemas = package_document_problems(documento, "indice")
            else:
                problemas = package_document_problems(documento, "paquete")
            assert problemas == (), (conjunto, p.name)
    ids = {r: c.candidate_id for r, c in base.candidates().items()}
    completa = {p["candidate_id"]: p for p in _paquetes("completa")}
    dos_partes = completa[ids["dos_partes"]]
    assert dos_partes["tramo"]["geometria"]["type"] == "MultiLineString"
    for ruta, bloque in _bloques(dos_partes).items():
        esperado = (
            "sin_datos" if ruta in ("parcelas_camino.historia", "hojas_renovacion") else "con_datos"
        )
        assert bloque["estado"] == esperado, ruta
    assert len(dos_partes["capas"]["vias_pecuarias"]["elementos"]) >= 2
    catastro = completa[ids["catastro"]]
    assert all(
        r["zona"] is None and r["zona_omitida"] for r in catastro["discrepancias"]["registros"]
    )
    assert any(p["conexiones"].get("elementos") for p in completa.values())
    for paquete in _paquetes("faltan"):
        for ruta, bloque in _bloques(paquete).items():
            assert bloque["estado"] == "sin_datos", ruta


def test_ca15_el_acceso_de_417_no_cambia() -> None:
    """CA15. Sin JWT válido, `/`, `/ficha`, `/js/ficha.js`, `/css/ficha.css`,
    `/vendor/leaflet/leaflet.js` y `/paquetes/28043/indice.json` dan 403 vacío, sin llegar a
    `ASSETS`. Los tests de #417 siguen en verde (sus casos `H417 CA*` mantienen sus recuentos)."""
    _casos(15)
    estatico.test_suite_node_del_backoffice_completa_en_verde()
    estatico.test_casos_escritos_por_criterio()
    assert estatico.CASOS == {1: 20, 2: 12, 3: 6, 4: 1, 5: 2, 6: 2, 7: 3, 8: 17}
    worker = (WORKER / "src").glob("*.js")
    assert {p.name for p in worker} == {
        "worker.js",
        "acceso.js",
        "claves.js",
        "revisoras.js",
        "respuestas.js",
        "rutas.js",
        "decisiones.js",  # historia #463
        "api.js",  # historia #463
        "colecciones.js",  # historia #564
        "campo.js",  # historia #656
        "grupos.js",  # historia #1025
    }
