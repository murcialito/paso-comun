"""Historia #417: esqueleto del backoffice (Worker con activos estáticos detrás de Cloudflare
Access y verificación del JWT).

El backoffice es JavaScript (`infra/revision-worker/`). Cada criterio lanza sus casos de Node
(`H417 CA<n>: …`) con `node --test` desde pytest, sin red, y exige tantos casos como los escritos
en los `.test.mjs` (y al menos los que fija `CASOS`), comprobando que cada nombre escrito ha
pasado (lección de #208). Lo que se comprueba sin Node (`wrangler.toml`, el código, el runbook,
`site/`) usa las comprobaciones de `tests/infra/test_revision_worker.py`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.infra import test_revision_worker as estatico
from tests.infra.nodo_revision import assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ADR = (
    ROOT
    / "docs"
    / "adr"
    / "0078-backoffice-de-revision-worker-con-access-decisiones-en-r2-e-importacion-a-curated.md"
)

# Mínimo de casos por criterio: el número real escrito hoy en los `.test.mjs`.
CASOS = {1: 20, 2: 12, 3: 6, 4: 1, 5: 2, 6: 2, 7: 3, 8: 17}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio)
    assert len(escritos) >= CASOS[criterio], (
        f"solo hay {len(escritos)} casos H417 CA{criterio}: escritos (mínimo {CASOS[criterio]})"
    )
    resultado = assert_node_tests_pass(f"^H417 CA{criterio}:", len(escritos))
    pasados = set(resultado.passed)
    faltan = [n for n in escritos if n not in pasados]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_sin_jwt_valido_403_vacio() -> None:
    """CA1. Dado una petición a cualquier ruta (incluidos los activos estáticos y `/api/*`),
    cuando no lleva la cabecera `Cf-Access-Jwt-Assertion`, o lleva un JWT con firma RS256,
    `iss`, `aud` o `exp` no válidos (claves de prueba sintéticas), entonces responde 403 sin
    cuerpo."""
    _casos(1)


def test_ca2_solo_correos_de_revisoras() -> None:
    """CA2. Dado un JWT válido de un correo cuyo sha256 (minúsculas) no está en el secreto
    `REVISORAS`, o sin `REVISORAS` configurado, cuando se pide cualquier ruta, entonces responde
    403 sin cuerpo; con uno válido de un correo presente, sirve la página vacía de `public/`."""
    _casos(2)


def test_ca3_cabeceras_comunes_sin_fugas() -> None:
    """CA3. Dado cualquier respuesta (200, 403, 404), cuando se inspecciona, entonces lleva
    `Cache-Control: private, no-store`, `X-Robots-Tag: noindex` y la CSP del ADR (solo scripts
    propios e imágenes de los WMS oficiales de `REGISTRY.md`), y no incluye ningún correo ni el
    JWT."""
    _casos(3)
    registro = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    for host in (
        "https://www.ign.es",
        "https://idem.comunidad.madrid",
        "https://ovc.catastro.meh.es",
    ):
        assert host in registro, host
    respuestas = (estatico.SRC / "respuestas.js").read_text(encoding="utf-8")
    assert "unsafe-inline" not in respuestas


def test_ca4_wrangler_toml() -> None:
    """CA4. Dado `infra/revision-worker/wrangler.toml`, cuando lo lee un test, entonces
    `preview_urls = false`, observabilidad y logs de invocación apagados, sin `logpush` ni
    `tail_consumers`, el bucket `paso-comun-revision` con `jurisdiction = "eu"`,
    `run_worker_first` activo para todas las rutas y ningún secreto en `[vars]` (`REVISORAS`, el
    AUD y el equipo de Access van como secretos)."""
    _casos(4)
    estatico.test_wrangler_nombre_y_urls()
    estatico.test_wrangler_activos_con_run_worker_first_booleano()
    estatico.test_wrangler_observabilidad_apagada_sin_logpush_ni_tail()
    estatico.test_wrangler_bucket_en_la_ue()
    estatico.test_wrangler_ningun_secreto_en_vars()


def test_ca5_sin_dependencias_consola_llm_ni_despliegue() -> None:
    """CA5. Dado el código de `infra/revision-worker/`, cuando se analiza, entonces no tiene
    `package.json` con dependencias, ni `console.`, ni llamadas a un LLM; y ningún workflow de
    `.github/workflows/` lanza `wrangler` ni referencia credenciales de Cloudflare."""
    _casos(5)
    estatico.test_package_json_sin_dependencias()
    estatico.test_sin_node_modules_ni_lockfile()
    estatico.test_ningun_console_en_src_ni_public()
    estatico.test_fetch_solo_en_worker()
    estatico.test_ninguna_llamada_a_un_llm()
    estatico.test_ningun_workflow_lanza_wrangler_ni_usa_credenciales_de_cloudflare()


def test_ca6_runbook() -> None:
    """CA6. Dado `docs/runbook-backoffice.md`, cuando se lee, entonces recoge las acciones del
    fundador de la fase 1 (activar Zero Trust Free, aplicación de Access con OTP y lista de
    correos, bucket `paso-comun-revision` en la UE, secretos, despliegue con Wrangler fijado,
    alta, baja, revocar sesiones) y dice que ningún workflow despliega ni ningún agente tiene
    acceso; no contiene correos, AUD ni claves reales."""
    _casos(6)
    estatico.test_runbook_tiene_las_secciones_del_diseno()
    estatico.test_runbook_recoge_las_acciones_de_la_fase_1()
    estatico.test_runbook_ningun_workflow_despliega_ni_agente_tiene_acceso()
    estatico.test_runbook_sin_correos_aud_ni_claves_reales()
    estatico.test_misma_version_de_wrangler_en_readme_y_runbook()


def test_ca7_rutas_reservadas_y_nada_en_site() -> None:
    """CA7. Dado una petición con JWT válido a `/avisos/` o `/dossier/` (y subrutas), cuando
    llega al Worker, entonces responde 404; y ningún fichero del backoffice está en `site/`."""
    _casos(7)
    estatico.test_nada_del_backoffice_en_site()


def test_ca8_almacen_de_claves() -> None:
    """CA8 (añadido por el arquitecto). Dado el almacén de claves de Access, cuando llegan varias
    peticiones seguidas, entonces las claves de
    `https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs` se piden una sola vez por hora y
    por isolate; un `kid` desconocido provoca como mucho una petición nueva por minuto (y si sigue
    sin estar, 403); si la petición de claves falla, tarda más de 3 s o devuelve algo que no es un
    JWKS válido, la respuesta es 403 salvo que haya claves en caché aún vigentes; y un
    `ACCESS_EQUIPO` que no casa con `^[a-z0-9-]{1,63}$` da 403 sin pedir nada a la red."""
    _casos(8)


def test_ca9_suite_por_pytest_con_recuento_y_nombres(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA9 (añadido por el arquitecto). Dado `uv run pytest tests/infra/test_revision_worker.py`,
    cuando se ejecuta sin `node`, entonces falla (no se salta) con un mensaje claro; con `node`,
    pasa la suite de `infra/revision-worker/test/` sin red, y el test de aceptación exige por cada
    CA1–CA8 un mínimo de casos `H417 CA<n>:` igual al número real escrito en los `.test.mjs`,
    comprobando además que cada nombre esperado está en esos ficheros (lección de #208)."""
    import shutil

    from tests.infra import nodo_revision

    # Con node: la suite entera pasa y casa con los nombres escritos.
    escritos = [n for c in CASOS for n in written_case_names(c)]
    assert len(escritos) == sum(CASOS.values()) == len(set(escritos))
    for criterio, minimo in CASOS.items():
        assert len(written_case_names(criterio)) == minimo, criterio
    resultado = assert_node_tests_pass("^H417 CA", len(escritos))
    assert sorted(resultado.passed) == sorted(escritos)

    # Sin node: falla con un mensaje claro (AssertionError), no se salta.
    monkeypatch.setattr(shutil, "which", lambda _nombre: None)
    with pytest.raises(AssertionError, match=r"No se encuentra `node`"):
        nodo_revision.run_node_tests("^H417 CA1:")

    # La nota de run_worker_first está en el ADR 0078.
    adr = ADR.read_text(encoding="utf-8")
    assert "## Notas de implementación de #417 (esqueleto)" in adr
    assert re.search(r"comprobado en el código por #417", adr)
