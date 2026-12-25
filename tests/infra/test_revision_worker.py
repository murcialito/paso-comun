"""Tests del backoffice de revisión (historia #417, ADR 0078): la suite completa de Node y las
comprobaciones estáticas sobre la configuración, el código, el runbook y `site/`. Sin red."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    revision_test_files,
    written_case_names,
)

SRC = WORKER / "src"
PUBLIC = WORKER / "public"
PROPIOS = sorted(SRC.glob("*.js"))
WRANGLER = WORKER / "wrangler.toml"
README = WORKER / "README.md"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
SITE = ROOT / "site"
GITHUB = ROOT / ".github"

# Casos de la suite de Node por criterio (lección de #208: se cuenta por nombre).
CASOS = {1: 20, 2: 12, 3: 6, 4: 1, 5: 2, 6: 2, 7: 3, 8: 17}

CORREO_RE = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[A-Za-z]{2,}")
HEX_LARGO_RE = re.compile(r"[0-9a-fA-F]{32,}")
WRANGLER_VERSION_RE = re.compile(r"wrangler@(\d+\.\d+\.\d+)")
FETCH_RE = re.compile(r"(?<![.\w])fetch\s*\(")


def _sin_comentarios_js(texto: str) -> str:
    return re.sub(r"^\s*//.*$", "", texto, flags=re.MULTILINE)


def _sin_comentarios_toml(texto: str) -> str:
    return re.sub(r"#.*$", "", texto, flags=re.MULTILINE)


def wrangler_config() -> dict[str, Any]:
    return tomllib.loads(WRANGLER.read_text(encoding="utf-8"))


def runbook_sections() -> dict[int, str]:
    """Secciones `## <n>. …` del runbook, por número."""
    texto = RUNBOOK.read_text(encoding="utf-8")
    secciones: dict[int, str] = {}
    for parte in re.split(r"^## ", texto, flags=re.MULTILINE)[1:]:
        m = re.match(r"(\d+)\.", parte)
        if m:
            secciones[int(m.group(1))] = parte
    return secciones


# --- Suite de Node --------------------------------------------------------------------------


def test_suite_node_del_backoffice_completa_en_verde() -> None:
    resultado = assert_node_tests_pass("^H417 CA", sum(CASOS.values()))
    assert len(resultado.passed) == sum(CASOS.values())


def test_casos_escritos_por_criterio() -> None:
    for criterio, n in CASOS.items():
        assert len(written_case_names(criterio)) == n, criterio


def test_nombres_de_casos_no_repetidos() -> None:
    nombres = [n for c in CASOS for n in written_case_names(c)]
    assert len(nombres) == len(set(nombres))


# --- CA4: wrangler.toml ---------------------------------------------------------------------


def test_wrangler_nombre_y_urls() -> None:
    config = wrangler_config()
    assert config["name"] == "paso-comun-revision"
    assert config["main"] == "src/worker.js"
    assert config["workers_dev"] is True
    assert config["preview_urls"] is False
    for clave in ("route", "routes", "account_id", "env"):
        assert clave not in config, clave
    # Historia #463: la única variable no secreta es el régimen de revisión.
    assert config["vars"] == {"REVISION_DOBLE": "0"}


def test_wrangler_misma_fecha_de_compatibilidad_que_avisos() -> None:
    avisos = tomllib.loads(
        (ROOT / "infra" / "avisos-worker" / "wrangler.toml").read_text(encoding="utf-8")
    )
    assert wrangler_config()["compatibility_date"] == avisos["compatibility_date"]


def test_wrangler_activos_con_run_worker_first_booleano() -> None:
    activos = wrangler_config()["assets"]
    assert activos["run_worker_first"] is True  # el booleano, no una lista de patrones
    assert activos["binding"] == "ASSETS"
    assert activos["directory"] == "./public"
    assert activos["not_found_handling"] == "none"
    assert activos["html_handling"] == "auto-trailing-slash"


def test_wrangler_observabilidad_apagada_sin_logpush_ni_tail() -> None:
    config = wrangler_config()
    assert config["observability"]["enabled"] is False
    assert config["observability"]["logs"]["enabled"] is False
    assert config["observability"]["logs"]["invocation_logs"] is False
    sin_comentarios = _sin_comentarios_toml(WRANGLER.read_text(encoding="utf-8"))
    assert "logpush" not in sin_comentarios
    assert "tail_consumers" not in sin_comentarios


def test_wrangler_bucket_en_la_ue() -> None:
    assert wrangler_config()["r2_buckets"] == [
        {"binding": "DECISIONES", "bucket_name": "paso-comun-revision", "jurisdiction": "eu"}
    ]


def test_wrangler_ningun_secreto_en_vars() -> None:
    variables = wrangler_config().get("vars", {})
    for clave in variables:
        for prohibida in ("REVISORAS", "AUD", "EQUIPO", "SECRET", "TOKEN", "KEY"):
            assert prohibida not in clave.upper(), clave
    texto = _sin_comentarios_toml(WRANGLER.read_text(encoding="utf-8"))
    for secreto in ("REVISORAS", "ACCESS_AUD", "ACCESS_EQUIPO"):
        assert secreto not in texto, secreto


# --- CA5: sin dependencias, sin consola, sin LLM, sin despliegue desde GitHub ---------------


def test_package_json_sin_dependencias() -> None:
    paquete = json.loads((WORKER / "package.json").read_text(encoding="utf-8"))
    assert paquete == {"name": "paso-comun-revision", "private": True, "type": "module"}


def test_sin_node_modules_ni_lockfile() -> None:
    for nombre in ("node_modules", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"):
        assert not (WORKER / nombre).exists(), nombre


def test_hay_modulos_propios() -> None:
    assert {p.name for p in PROPIOS} == {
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


TEXTO_PUBLIC = (".html", ".js", ".css", ".txt")


def ficheros_de_texto_propios_de_public() -> list[Path]:
    """Los `.html`, `.js`, `.css` y `.txt` de `public/` salvo `vendor/` (historia #394: las
    fuentes y los binarios no se leen como texto; Leaflet es una copia fiel de terceros, que
    trae su propio `console.`)."""
    return sorted(
        p
        for p in PUBLIC.rglob("*")
        if p.is_file() and p.suffix in TEXTO_PUBLIC and "vendor" not in p.relative_to(PUBLIC).parts
    )


def test_ningun_console_en_src_ni_public() -> None:
    for fichero in [*PROPIOS, *ficheros_de_texto_propios_de_public()]:
        assert "console." not in fichero.read_text(encoding="utf-8"), fichero.name


def test_fetch_solo_en_worker() -> None:
    for fichero in PROPIOS:
        hay = FETCH_RE.search(_sin_comentarios_js(fichero.read_text(encoding="utf-8")))
        if fichero.name == "worker.js":
            assert hay, fichero.name
        else:
            assert not hay, fichero.name


def test_ningun_test_de_node_usa_el_fetch_global() -> None:
    for fichero in revision_test_files():
        assert not FETCH_RE.search(_sin_comentarios_js(fichero.read_text(encoding="utf-8"))), (
            fichero.name
        )


def test_ninguna_llamada_a_un_llm() -> None:
    for fichero in PROPIOS:
        texto = fichero.read_text(encoding="utf-8").lower()
        for proveedor in ("deepseek", "openai", "anthropic", "generativelanguage"):
            assert proveedor not in texto, (fichero.name, proveedor)


def test_ningun_workflow_lanza_wrangler_ni_usa_credenciales_de_cloudflare() -> None:
    ficheros = [
        *sorted((GITHUB / "workflows").glob("*")),
        *sorted((GITHUB / "scripts").glob("*")),
    ]
    assert ficheros
    for fichero in ficheros:
        if not fichero.is_file():
            continue
        texto = fichero.read_text(encoding="utf-8").lower()
        for termino in (
            "wrangler",
            "cloudflare",
            "cf_api",
            "cloudflare_",
            # Historia #653: el despliegue vive en el repo privado; el público no lo nombra.
            "paso-comun-datos",
            "preparar-despliegue-backoffice",
            "subir-paquetes",
        ):
            assert termino not in texto, (fichero.name, termino)


SECRETOS_DEL_PUBLICO = {"CLAUDE_CODE_OAUTH_TOKEN", "PROJECT_TOKEN"}


def test_ningun_workflow_referencia_un_secreto_distinto_de_los_de_hoy() -> None:
    """Historia #653 CA4: la lista de secretos que usa el repo público está fijada; un secreto
    nuevo (p. ej. de Cloudflare) exige tocar este test a propósito."""
    usados: set[str] = set()
    for fichero in sorted((GITHUB / "workflows").glob("*")):
        if fichero.is_file():
            usados |= set(re.findall(r"secrets\.([A-Za-z0-9_]+)", fichero.read_text("utf-8")))
    assert usados <= SECRETOS_DEL_PUBLICO, usados - SECRETOS_DEL_PUBLICO


AVISO_BACKOFFICE = (
    '<p class="pc-ficha-aviso">Indicio a verificar, no es un dictamen. Uso interno del backoffice'
    " de revisión: no se publica.</p>"
)
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.DOTALL | re.IGNORECASE)
SCRIPTS_CLASICOS = {"vendor/leaflet/leaflet.js"}


def test_paginas_sin_script_en_linea_estilos_ni_urls_externas() -> None:
    """Historia #394 reescribe el test de la página vacía de #417 con la invariante real: ningún
    HTML de `public/` lleva script en línea, `style`, manejadores `on…=` ni URLs absolutas; los
    `<script>` solo con `src` relativo y `type="module"` (o el `leaflet.js` copiado)."""
    paginas = sorted(PUBLIC.glob("*.html"))
    # Historia #567 añade las dos páginas de los indicios, #747 la de cruces y #760 la del
    # municipio, #774 las dos de las franjas; el resto no cambia.
    assert {p.name for p in paginas} == {
        "index.html",
        "ficha.html",
        "indicios.html",
        "ficha-indicio.html",
        "cruces.html",
        "municipio.html",
        "franjas.html",
        "ficha-franja.html",
    }
    for pagina in paginas:
        html = pagina.read_text(encoding="utf-8")
        assert '<html lang="es">' in html, pagina.name
        assert '<meta name="robots" content="noindex">' in html, pagina.name
        assert "<title>" in html and "Paso Común — revisión</title>" in html, pagina.name
        # #760 (CA13): el aviso de principio está, literal, en todas las páginas.
        assert AVISO_BACKOFFICE in html, pagina.name
        for prohibido in ("style=", "<style", "http://", "https://", "//", "javascript:"):
            assert prohibido not in html, (pagina.name, prohibido)
        assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE), pagina.name
        scripts = SCRIPT_RE.findall(html)
        assert scripts, pagina.name
        for atributos, cuerpo in scripts:
            assert cuerpo.strip() == "", pagina.name
            src = re.search(r'\bsrc="([^"]+)"', atributos)
            assert src, pagina.name
            ruta = src.group(1)
            assert not ruta.startswith("/") and ":" not in ruta, ruta
            assert (PUBLIC / ruta).is_file(), ruta
            if ruta not in SCRIPTS_CLASICOS:
                assert 'type="module"' in atributos, ruta
    assert (PUBLIC / "robots.txt").read_text(encoding="utf-8") == "User-agent: *\nDisallow: /\n"


# --- CA6: runbook -----------------------------------------------------------------------------


def test_runbook_tiene_las_secciones_del_diseno() -> None:
    secciones = runbook_sections()
    # §11: despliegue con datos (#436); §12: posible bloqueo de IPs en partidos (#533, ADR 0109)
    assert sorted(secciones) == list(range(1, 13))
    titulos = {n: s.splitlines()[0].lower() for n, s in secciones.items()}
    esperados = {
        1: "quién",
        2: "una vez",
        3: "primer despliegue",
        4: "aplicación de access",
        5: "secretos",
        6: "alta",
        7: "baja",
        8: "revocar",
        9: "prohibiciones",
        10: "registro de pruebas",
    }
    for n, palabra in esperados.items():
        assert palabra in titulos[n], (n, titulos[n])


def test_runbook_recoge_las_acciones_de_la_fase_1() -> None:
    texto = RUNBOOK.read_text(encoding="utf-8")
    bajo = texto.lower()
    assert "zero trust free" in bajo
    assert re.search(r"otp|código de un solo uso", bajo)
    assert "r2 bucket create paso-comun-revision --jurisdiction eu" in texto
    for secreto in ("ACCESS_EQUIPO", "ACCESS_AUD", "REVISORAS"):
        assert re.search(rf"secret put {secreto}\b", texto), secreto
    assert "correos concretos" in bajo
    assert re.search(r"revoca[a-z]* (?:sus |todas las )?sesiones", bajo)
    s = runbook_sections()
    assert "curl -sI" in s[3]
    for ruta in ("/index.html", "/robots.txt"):
        assert ruta in s[3]
    assert "403" in s[3]


def test_runbook_ningun_workflow_despliega_ni_agente_tiene_acceso() -> None:
    quien = runbook_sections()[1].lower()
    assert re.search(
        r"ningún workflow (?:de github actions |del repo público )?(?:lo )?despliega", quien
    )
    assert re.search(
        r"ningún agente (?:figura|está|aparece|tiene acceso)[^.]*(?:access|revisoras)", quien
    )


def test_runbook_sin_correos_aud_ni_claves_reales() -> None:
    texto = RUNBOOK.read_text(encoding="utf-8")
    assert not CORREO_RE.search(texto), CORREO_RE.findall(texto)
    assert not HEX_LARGO_RE.search(texto)
    assert "BEGIN" not in texto


def test_misma_version_de_wrangler_en_readme_y_runbook() -> None:
    for fichero in (README, RUNBOOK):
        texto = fichero.read_text(encoding="utf-8")
        assert "wrangler@latest" not in texto, fichero.name
        assert not re.search(r"npx wrangler\s", texto), fichero.name
    versiones_readme = set(WRANGLER_VERSION_RE.findall(README.read_text(encoding="utf-8")))
    versiones_runbook = set(WRANGLER_VERSION_RE.findall(RUNBOOK.read_text(encoding="utf-8")))
    assert len(versiones_readme) == 1
    assert versiones_readme == versiones_runbook
    avisos = (ROOT / "infra" / "avisos-worker" / "README.md").read_text(encoding="utf-8")
    assert versiones_readme == set(WRANGLER_VERSION_RE.findall(avisos))


# --- CA7: nada del backoffice en site/ --------------------------------------------------------


def test_nada_del_backoffice_en_site() -> None:
    for fichero in sorted(p for p in SITE.rglob("*") if p.is_file()):
        try:
            texto = fichero.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for marca in ("paso-comun-revision", "revision-worker", "cloudflareaccess"):
            assert marca not in texto, (str(fichero.relative_to(ROOT)), marca)


def test_rutas_reservadas_en_el_codigo() -> None:
    rutas = (SRC / "rutas.js").read_text(encoding="utf-8")
    assert 'RESERVADAS = Object.freeze(["/avisos", "/dossier", "/traslados"])' in rutas
