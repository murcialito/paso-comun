"""Tests del receptor de avisos (historia #368, ADR 0077): la suite completa de Node y las
comprobaciones estáticas sobre el código y la configuración del Worker. Sin red."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from tests.infra.nodo_worker import WORKER, assert_worker_tests_pass, worker_test_files

SRC = WORKER / "src"
PROPIOS = sorted(SRC.glob("*.js"))
WRANGLER = WORKER / "wrangler.toml"

# Casos de la suite de Node (lección de #208: número exacto, no un mínimo).
CASOS_TOTALES = 165
CASOS_UNIDAD = 16


def _sin_comentarios(texto: str) -> str:
    return re.sub(r"^\s*//.*$", "", texto, flags=re.MULTILINE)


def _wrangler() -> dict[str, Any]:
    return tomllib.loads(WRANGLER.read_text(encoding="utf-8"))


def _entornos() -> list[dict[str, Any]]:
    """La configuración de nivel superior y la de cada `[env.*]`."""
    config = _wrangler()
    return [config, *config.get("env", {}).values()]


def test_suite_node_del_worker_completa_en_verde() -> None:
    assert_worker_tests_pass(".*", CASOS_TOTALES)


def test_tests_unitarios_del_worker_en_verde() -> None:
    assert_worker_tests_pass("^unidad:", CASOS_UNIDAD)


def test_hay_modulos_propios() -> None:
    nombres = {p.name for p in PROPIOS}
    assert {
        "worker.js",
        "manejador.js",
        "contrato.js",
        "jpeg.js",
        "multipart.js",
        "turnstile.js",
        "limite.js",
        "almacen.js",
        "respuestas.js",
        "plazos.js",
    } <= nombres


def test_modulos_del_aviso_de_uso() -> None:
    # Historia #498 (ADR 0098): el aviso de uso vive en sus propios módulos.
    assert {"contrato_uso.js", "almacen_uso.js"} <= {p.name for p in PROPIOS}


def test_ningun_modulo_escribe_en_la_consola() -> None:
    for fichero in PROPIOS:
        assert "console." not in fichero.read_text(encoding="utf-8"), fichero.name


def test_fetch_solo_en_worker_y_turnstile() -> None:
    patron = re.compile(r"(?<![.\w])fetch\s*\(")
    for fichero in PROPIOS:
        if fichero.name in {"worker.js", "turnstile.js"}:
            continue
        assert not patron.search(_sin_comentarios(fichero.read_text(encoding="utf-8"))), (
            fichero.name
        )
    assert patron.search((SRC / "worker.js").read_text(encoding="utf-8"))


def test_la_cabecera_de_la_ip_solo_en_limite() -> None:
    for fichero in [*PROPIOS, *worker_test_files()]:
        texto = fichero.read_text(encoding="utf-8").lower()
        if fichero.name == "limite.js":
            assert "cf-connecting-ip" in texto
        elif fichero.parent == SRC:
            assert "cf-connecting-ip" not in texto, fichero.name


def test_ninguna_aparicion_de_remoteip() -> None:
    for fichero in [*PROPIOS, WRANGLER]:
        assert "remoteip" not in fichero.read_text(encoding="utf-8").lower(), fichero.name


def test_ningun_test_de_node_usa_el_fetch_global() -> None:
    # `worker.fetch(...)` es el método del Worker, no el `fetch` global.
    patron = re.compile(r"(?<![.\w])fetch\s*\(")
    for fichero in worker_test_files():
        assert not patron.search(_sin_comentarios(fichero.read_text(encoding="utf-8"))), (
            fichero.name
        )


def test_package_json_sin_dependencias() -> None:
    paquete = json.loads((WORKER / "package.json").read_text(encoding="utf-8"))
    assert paquete == {"private": True, "type": "module"}


def test_sin_node_modules_ni_lockfile() -> None:
    for nombre in ("node_modules", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"):
        assert not (WORKER / nombre).exists(), nombre


def test_wrangler_buckets_en_la_ue() -> None:
    for entorno in _entornos():
        buckets = entorno.get("r2_buckets", [])
        assert buckets, entorno.get("name")
        for bucket in buckets:
            assert bucket["jurisdiction"] == "eu", bucket
            assert bucket["binding"] == "PENDIENTES"


def test_wrangler_observabilidad_apagada_y_sin_logpush_ni_tail() -> None:
    for entorno in _entornos():
        observabilidad = entorno["observability"]
        assert observabilidad["enabled"] is False
        assert observabilidad["logs"]["enabled"] is False
        assert observabilidad["logs"]["invocation_logs"] is False
        assert "logpush" not in entorno
        assert "tail_consumers" not in entorno
    texto = WRANGLER.read_text(encoding="utf-8")
    assert "logpush" not in _sin_comentarios_toml(texto)
    assert "tail_consumers" not in _sin_comentarios_toml(texto)


def _sin_comentarios_toml(texto: str) -> str:
    return re.sub(r"#.*$", "", texto, flags=re.MULTILINE)


def test_wrangler_sin_secretos_en_vars() -> None:
    for entorno in _entornos():
        variables = entorno["vars"]
        assert not [k for k in variables if "SECRETO" in k.upper()], entorno.get("name")
        assert set(variables) == {
            "ORIGEN_PERMITIDO",
            "HOSTNAME_TURNSTILE",
            "ACCION_TURNSTILE",
            "LIMITE_DIARIO_IP",
            "LIMITE_DIARIO_TOTAL",
        }


def test_wrangler_produccion() -> None:
    config = _wrangler()
    assert config["name"] == "paso-comun-avisos"
    assert config["main"] == "src/worker.js"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", config["compatibility_date"])
    assert config["workers_dev"] is True
    assert config["preview_urls"] is False
    assert config["r2_buckets"][0]["bucket_name"] == "paso-comun-avisos-pendientes"
    assert config["vars"] == {
        "ORIGEN_PERMITIDO": "https://pasocomun.org",
        "HOSTNAME_TURNSTILE": "pasocomun.org",
        "ACCION_TURNSTILE": "aviso",
        "LIMITE_DIARIO_IP": "10",
        "LIMITE_DIARIO_TOTAL": "30",
    }
    pruebas = config["env"]["pruebas"]
    assert pruebas["r2_buckets"][0]["bucket_name"] == "paso-comun-avisos-pruebas"
    assert pruebas["vars"]["ORIGEN_PERMITIDO"] == "http://localhost:8000"
    assert "routes" not in config and "route" not in config


def test_entorno_de_pruebas_exige_host_y_accion_de_un_widget_real() -> None:
    # Con las claves de prueba de Turnstile, siteverify devuelve hostname example.com y sin
    # action (revisión de #368): la prueba manual usa un widget real con host localhost y la
    # página local pruebas/token.html, con la misma acción que el Worker exige.
    pruebas = _wrangler()["env"]["pruebas"]["vars"]
    assert pruebas["HOSTNAME_TURNSTILE"] == "localhost"
    assert pruebas["ACCION_TURNSTILE"] == _wrangler()["vars"]["ACCION_TURNSTILE"] == "aviso"
    pagina = (WORKER / "pruebas" / "token.html").read_text(encoding="utf-8")
    assert f'var ACCION = "{pruebas["ACCION_TURNSTILE"]}";' in pagina
    assert "action: ACCION" in pagina
    assert "innerHTML" not in pagina
    runbook = (Path(__file__).resolve().parents[2] / "docs" / "runbook-avisos.md").read_text(
        encoding="utf-8"
    )
    assert "DUMMY" not in runbook
    assert "token.html" in runbook


def test_ningun_workflow_despliega_el_worker() -> None:
    workflows = Path(__file__).resolve().parents[2] / ".github" / "workflows"
    for fichero in workflows.glob("*.yml"):
        texto = fichero.read_text(encoding="utf-8").lower()
        assert "wrangler" not in texto, fichero.name
        assert "cloudflare_api_token" not in texto, fichero.name
