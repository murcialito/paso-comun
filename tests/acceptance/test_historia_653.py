"""Historia #653 — plantilla del workflow del repo privado que despliega el backoffice, reglas y
runbook (hija C de #649, ADR 0122).

Todo son comprobaciones estáticas sobre `docs/plantillas/paso-comun-datos/`, los documentos y
`.github/` del repo público; la lógica de la comprobación de cierre se prueba con `bash` y casos
fijos. Sin red y sin credenciales.
"""

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra import test_revision_worker as estatico

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PLANTILLAS = ROOT / "docs" / "plantillas" / "paso-comun-datos"
WORKFLOW = PLANTILLAS / "desplegar-backoffice.yml"
CIERRE = PLANTILLAS / "comprobar-cierre.sh"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
WRANGLER = "npx --yes wrangler@4.169.1"
SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
FASES = (
    "pruebas",
    "sincronizacion",
    "generacion",
    "armado",
    "estado",
    "comprobacion_previa",
    "despliegue",
    "cierre",
    "cierre_sin_vuelta_atras",
)


def _texto() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _doc() -> dict[Any, Any]:
    doc = yaml.safe_load(_texto())
    assert isinstance(doc, dict)
    return doc


def _jobs() -> dict[str, dict[str, Any]]:
    jobs = _doc()["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _disparos() -> dict[str, Any]:
    # PyYAML (YAML 1.1) lee la clave `on` como True.
    doc = _doc()
    disparos = doc["on"] if "on" in doc else doc[True]
    assert isinstance(disparos, dict)
    return disparos


def _pasos(job: str) -> list[dict[str, Any]]:
    return list(_jobs()[job]["steps"])


def _texto_job(job: str) -> str:
    """Todo el texto de un job (claves y valores), para buscar términos."""
    return yaml.safe_dump(_jobs()[job])


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_disparos_concurrencia_permisos_y_jobs() -> None:
    """CA1. Dada la plantilla `docs/plantillas/paso-comun-datos/desplegar-backoffice.yml`, cuando
    se carga como YAML, entonces tiene: los disparos `schedule` (`17 * * * *`), `push` a `main`
    con `paths: [catalogo/backoffice_paquetes.json]` y `workflow_dispatch` con `forzar`;
    `concurrency` con `cancel-in-progress: false` y `permissions: {}` arriba; los jobs
    `preparar`, `desplegar`, `registrar` y `avisar` con los permisos del diseño (`contents: read`,
    `contents: read`, `contents: write` e `issues: write`); acciones de terceros fijadas por SHA
    de 40 hex; el checkout del público con `persist-credentials: false`; sin `pull_request` ni
    `pull_request_target`."""
    disparos = _disparos()
    assert disparos["schedule"] == [{"cron": "17 * * * *"}]
    assert disparos["push"]["branches"] == ["main"]
    assert disparos["push"]["paths"] == [
        "catalogo/backoffice_paquetes.json",
        "catalogo/backoffice_cruces.json",  # #748
        "catalogo/backoffice_franjas.json",  # #776
        "catalogo/backoffice_paquetes_revision.json",  # #989
    ]
    assert disparos["workflow_dispatch"]["inputs"]["forzar"]["type"] == "boolean"
    assert set(disparos) == {"schedule", "push", "workflow_dispatch"}
    assert not re.search(r"pull_request", _texto())

    doc = _doc()
    assert doc["concurrency"]["cancel-in-progress"] is False
    assert doc["concurrency"]["group"] == "desplegar-backoffice"
    assert doc["permissions"] == {}

    jobs = _jobs()
    assert set(jobs) == {"preparar", "desplegar", "registrar", "avisar"}
    assert jobs["preparar"]["permissions"] == {"contents": "read"}
    assert jobs["desplegar"]["permissions"] == {"contents": "read"}
    assert jobs["registrar"]["permissions"] == {"contents": "write"}
    assert jobs["avisar"]["permissions"] == {"issues": "write"}

    usos = [paso["uses"] for job in jobs for paso in _pasos(job) if "uses" in paso]
    assert usos
    for uso in usos:
        assert SHA_RE.fullmatch(uso), uso

    checkouts = [p for p in _pasos("preparar") if p.get("uses", "").startswith("actions/checkout@")]
    assert {p["with"].get("repository", "<privado>") for p in checkouts} == {
        "murcialito/paso-comun",
        "<privado>",
    }
    for paso in checkouts:
        assert paso["with"]["persist-credentials"] is False


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_el_token_solo_en_desplegar_y_sin_codigo_del_publico() -> None:
    """CA2 (añadido por el arquitecto). En la plantilla, `secrets.CLOUDFLARE_API_TOKEN` y
    `secrets.CLOUDFLARE_ACCOUNT_ID` solo aparecen en el job `desplegar`. Ese job no hace checkout
    ni ejecuta `uv`, `python` ni `parcel_intel`. Sus órdenes de Wrangler usan exactamente
    `npx --yes wrangler@4.169.1` (la misma versión que README y runbook, comparadas por test) y
    llevan `WRANGLER_SEND_METRICS: "false"`. Antes de desplegar rechaza un `wrangler.toml` armado
    con `[build]` o `command`, y la salida de `wrangler deploy` va a un fichero de `$RUNNER_TEMP`
    que no se imprime ni se sube. Ningún paso lleva `set -x`."""
    for secreto in ("secrets.CLOUDFLARE_API_TOKEN", "secrets.CLOUDFLARE_ACCOUNT_ID"):
        assert secreto in _texto_job("desplegar")
        for otro in ("preparar", "registrar", "avisar"):
            assert secreto not in _texto_job(otro), (secreto, otro)
        assert _texto().count(secreto) == 1
    assert "CLOUDFLARE" not in _texto_job("preparar") + _texto_job("registrar")
    assert "CLOUDFLARE" not in _texto_job("avisar")

    desplegar = _texto_job("desplegar")
    assert not any("uses" in p and "checkout" in p["uses"] for p in _pasos("desplegar"))
    for prohibido in ("checkout", "uv ", "uv\n", "python", "parcel_intel", "pytest"):
        assert prohibido not in desplegar, prohibido

    env = _jobs()["desplegar"]["env"]
    assert env["WRANGLER_SEND_METRICS"] == "false"

    # Todas las órdenes de Wrangler: versión fijada, la de README y runbook.
    versiones = set(estatico.WRANGLER_VERSION_RE.findall(_texto()))
    assert versiones == set(
        estatico.WRANGLER_VERSION_RE.findall(estatico.README.read_text(encoding="utf-8"))
    )
    assert versiones == set(
        estatico.WRANGLER_VERSION_RE.findall(RUNBOOK.read_text(encoding="utf-8"))
    )
    # Las órdenes que ejecuta el job llevan `npx --yes wrangler@<versión> `; las de los textos de
    # aviso (entre comillas inversas, para una persona) llevan la versión sin `--yes`.
    ordenes = re.findall(r"(?<!`)npx [^\n]*", _texto())
    assert len(ordenes) == 3  # estado, deploy y rollback
    for orden in ordenes:
        assert orden.startswith("npx --yes wrangler@4.169.1 "), orden
    assert "wrangler@latest" not in _texto()

    comandos = "\n".join(str(p.get("run", "")) for p in _pasos("desplegar"))
    assert re.search(r"\[build\]", comandos) and "command" in comandos
    assert comandos.index("[build]") < comandos.index(f"{WRANGLER} deploy")
    despliegue = [line for line in comandos.splitlines() if f"{WRANGLER} deploy " in line]
    assert len(despliegue) == 1
    assert '> "$RUNNER_TEMP/' in despliegue[0] and "2>&1" in despliegue[0]
    assert 'cat "$RUNNER_TEMP/despliegue.log"' not in comandos
    for job in _jobs():
        for paso in _pasos(job):
            assert "set -x" not in str(paso.get("run", "")), (job, paso.get("name"))
            if paso.get("uses", "").startswith("actions/upload-artifact@"):
                assert ".log" not in str(paso["with"]["path"]), (job, paso.get("name"))


# --- CA3 ------------------------------------------------------------------------------------


def _cierre(codigo: str, redireccion: str) -> int:
    return subprocess.run(
        ["bash", str(CIERRE), codigo, redireccion], capture_output=True, check=False, timeout=30
    ).returncode


ACCESS = "https://equipo.cloudflareaccess.com/cdn-cgi/access/login/x?kid=1&redirect_url=%2F"


@pytest.mark.parametrize(
    ("codigo", "redireccion", "esperado"),
    [
        ("302", ACCESS, 0),
        ("303", ACCESS, 0),
        ("302", "https://Equipo.CloudflareAccess.com/", 0),
        ("401", "", 0),
        ("403", "", 0),
        ("200", "", 1),
        ("200", ACCESS, 1),
        ("404", "", 1),
        ("500", "", 1),
        ("000", "", 1),
        ("", "", 1),
        ("302", "", 1),
        ("302", "https://otro.example.com/", 1),
        ("302", "http://equipo.cloudflareaccess.com/login", 1),
        ("302", "https://cloudflareaccess.com.otro.example.com/", 1),
        ("302", "https://otrocloudflareaccess.com/", 1),
        ("302", "https://cloudflareaccess.com/", 1),
        ("302", "https://equipo.cloudflareaccess.com@otro.example.com/", 1),
        ("302", "https://otro.example.com/?x=https://equipo.cloudflareaccess.com/", 1),
        ("302", "https://equipo.cloudflareaccess.com:8443/", 1),
    ],
)
def test_ca3_comprobar_cierre(codigo: str, redireccion: str, esperado: int) -> None:
    """CA3. `docs/plantillas/paso-comun-datos/comprobar-cierre.sh <codigo> <redireccion>` sale
    con 0 solo para 302/303 con host `*.cloudflareaccess.com` (no un host que solo lo contenga,
    ni `http://`) y para 401/403. Con 200, 404, 500, `000` o una redirección a otro host sale
    con 1."""
    assert _cierre(codigo, redireccion) == esperado


def test_ca3_desplegar_llama_tres_veces_y_vuelve_atras() -> None:
    """CA3 (resto). El job `desplegar` lo llama hasta 3 veces y, si no pasa, ejecuta
    `npx --yes wrangler@4.169.1 rollback <versión anterior> --message …` y falla. Si no pudo leer
    la versión anterior, falla **antes** de desplegar."""
    pasos = {p.get("id"): str(p.get("run", "")) for p in _pasos("desplegar")}
    cierre = pasos["cierre"]
    assert "for intento in 1 2 3" in cierre
    assert "comprobar-cierre.sh" in cierre and "sleep 10" in cierre
    assert "--max-time 15" in cierre
    assert re.search(rf'{re.escape(WRANGLER)} rollback "\$ANTERIOR" --message "[^"]+"', cierre)
    assert cierre.rstrip().endswith("exit 1")
    assert "cierre_sin_vuelta_atras" in cierre
    previa = pasos["previa"]
    assert "deployments status --json" in previa
    # Sin `BACKOFFICE_URL` se para antes de desplegar (pasada real del 2026-12-08).
    assert previa.index("BACKOFFICE_URL") < previa.index("deployments status --json")
    assert "https://?*) ;;" in previa
    # El JSON va solo con stdout: el aviso de `npx` por stderr no se mezcla (pasada real).
    assert (
        'deployments status --json > "$RUNNER_TEMP/activa.json" 2> "$RUNNER_TEMP/activa.err"'
        in previa
    )
    assert "exit 1" in previa.split('anterior="$(')[1]
    nombres = [p.get("id") for p in _pasos("desplegar")]
    assert nombres.index("previa") < nombres.index("desplegar") < nombres.index("cierre")


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_el_repo_publico_no_conoce_el_despliegue() -> None:
    """CA4. Dado `.github/` del repo público, entonces ningún workflow ni script contiene
    `wrangler`, `cloudflare`, `paso-comun-datos`, `CLOUDFLARE_`, `preparar-despliegue-backoffice`
    ni `subir-paquetes`, y ningún workflow referencia un secreto distinto de los que ya usa hoy
    (lista fijada en el test). Se amplía el test existente
    `test_ningun_workflow_lanza_wrangler_ni_usa_credenciales_de_cloudflare`."""
    estatico.test_ningun_workflow_lanza_wrangler_ni_usa_credenciales_de_cloudflare()
    estatico.test_ningun_workflow_referencia_un_secreto_distinto_de_los_de_hoy()
    fuente = Path(estatico.__file__).read_text(encoding="utf-8")
    for termino in ("paso-comun-datos", "preparar-despliegue-backoffice", "subir-paquetes"):
        assert f'"{termino}"' in fuente, termino
    assert "CLAUDE_CODE_OAUTH_TOKEN" in fuente and "PROJECT_TOKEN" in fuente


# --- CA5 ------------------------------------------------------------------------------------


def _run(job: str, id_: str) -> str:
    return next(str(p["run"]) for p in _pasos(job) if p.get("id") == id_)


def _textos_de_aviso() -> dict[str, str]:
    script = next(str(p["run"]) for p in _pasos("avisar") if "Abrir o cerrar" in str(p.get("name")))
    return dict(re.findall(r"^\s+([a-z_]+)\) texto='([^']*)' ;;$", script, re.MULTILINE))


def test_ca5_clave_estado_y_avisos() -> None:
    """CA5 (añadido por el arquitecto). La plantilla sale sin trabajo en un `schedule` cuya
    clave (`<commit público> <blob del catálogo>`) coincide con `estado/ultimo-intento.txt`; un
    `push` o `forzar` siempre preparan. `registrar` escribe esa clave tras cualquier resultado y
    `estado/backoffice.json` (`estado_backoffice@1`) solo tras un despliegue correcto. `avisar`
    abre una issue del privado con etiqueta `despliegue-backoffice` y un texto fijo por fase, sin
    interpolar salidas de comandos (solo la fase de una lista cerrada y la URL del run), no
    duplica si ya hay una abierta y la cierra tras un despliegue correcto."""
    clave = _run("preparar", "clave")
    assert 'clave="$commit $blob"' in clave
    assert "git ls-remote https://github.com/murcialito/paso-comun refs/heads/main" in clave
    # Sin catálogo, una sola línea: `--verify --quiet` y el blob validado antes de `GITHUB_OUTPUT`.
    assert "rev-parse --verify --quiet HEAD:catalogo/backoffice_paquetes.json" in clave
    assert 'blob="${blob:-sin-catalogo}"' in clave
    assert "^([0-9a-f]{40}|sin-catalogo)$" in clave
    assert "privado/estado/ultimo-intento.txt" in clave
    assert '[ "$EVENTO" = schedule ] && [ "$clave" = "$previa" ]' in clave
    assert "trabajo=no" in clave
    # Con forzar, la preparación no lee el estado: siempre hay cambios.
    armar = _run("preparar", "armar")
    assert 'if [ "$FORZAR" = true ]' in armar and "estado=()" in armar
    for paso in _pasos("preparar"):
        if paso.get("id") in {"pruebas", "sincronizar", "armar"}:
            assert paso["if"] == "steps.clave.outputs.trabajo == 'si'"

    registrar = _jobs()["registrar"]
    assert registrar["if"] == "always() && needs.preparar.outputs.trabajo == 'si'"
    escribir = next(str(p["run"]) for p in registrar["steps"] if "run" in p)
    assert 'if [ "$DESPLIEGUE" = success ]; then' in escribir
    assert escribir.index("estado/backoffice.json") < escribir.index("ultimo-intento.txt")
    assert escribir.count("estado/backoffice.json") == 1
    assert '"estado_backoffice@1"' in escribir
    # El último intento se escribe fuera del `if` del despliegue correcto.
    assert escribir.split("fi\n")[-1].count("ultimo-intento.txt") >= 1
    assert "checkout" not in _texto_job("registrar") and "uv " not in _texto_job("registrar")

    avisar = _jobs()["avisar"]
    assert avisar["if"] == "always() && needs.preparar.outputs.trabajo == 'si'"
    script = next(str(p["run"]) for p in avisar["steps"] if "run" in p)
    assert "--label despliegue-backoffice" in script
    assert "gh issue list" in script and "--state open" in script
    assert 'echo "Ya hay un aviso abierto."' in script
    assert "gh issue create" in script and "gh issue close" in script
    assert '[ "$DESPLEGAR" = success ]' in script

    textos = _textos_de_aviso()
    assert tuple(f for f in textos if f != "*") == FASES
    for fase, texto in textos.items():
        assert "anterior" in texto, fase
        assert re.search(r"`[^`]+`", texto), fase  # nombra el comando local del detalle
        assert "$" not in texto and "${{" not in texto, fase
    assert "NO está activo" in textos["cierre_sin_vuelta_atras"]
    # El texto del aviso solo interpola la fase (de la lista cerrada) y la URL del run.
    assert 'case "$FASE" in' in script
    cuerpo = script.split("{\n", 1)[1].split("} > ", 1)[0]
    interpolados = set(re.findall(r"\$\{?([A-Za-z_]+)", cuerpo)) - {"texto"}
    assert interpolados == {"FASE", "RUN_URL"}
    assert "${{" not in script
    env = next(p["env"] for p in avisar["steps"] if "env" in p)
    assert set(env) == {"PREPARAR", "DESPLEGAR", "FASE", "RUN_URL"}


# --- CA6 ------------------------------------------------------------------------------------


def test_ca6_reglas_en_claude_proceso_runbook_y_adr() -> None:
    """CA6. `CLAUDE.md` (viñeta del backoffice), `docs/proceso.md` y el §1 y §11 de
    `docs/runbook-backoffice.md` dicen lo mismo: ninguna credencial de Cloudflare en los
    secretos de GitHub del repo público, y ningún workflow del repo público despliega el
    backoffice; lo despliega el workflow `desplegar-backoffice` del repo privado o el fundador
    desde su equipo en emergencia; ningún agente figura en la política de Access. El ADR 0078
    conserva su texto y añade en §6 y §8 una nota «Enmienda de #649» que remite al ADR de #649, y
    el ADR 0055 la añade en §4 y §5. El comentario de cabecera de
    `infra/revision-worker/wrangler.toml` se actualiza."""
    from tests.acceptance import test_historia_391 as t391

    textos = {
        "CLAUDE.md": t391._vineta_claude(),
        "proceso.md": t391._seccion_proceso(),
        "runbook §1": estatico.runbook_sections()[1],
        "runbook §11": estatico.runbook_sections()[11],
    }
    for nombre, texto in textos.items():
        plano = " ".join(texto.split()).casefold()
        assert "desplegar-backoffice" in plano, nombre
        assert "repo privado" in plano, nombre
        assert re.search(r"ningún workflow del repo público despliega", plano), nombre
        assert "desde su equipo" in plano and "emergencia" in plano, nombre
    for nombre in ("CLAUDE.md", "proceso.md", "runbook §1"):
        plano = " ".join(textos[nombre].split()).casefold()
        assert re.search(r"ninguna credencial de cloudflare en los secretos de github", plano) or (
            "secretos de github del repo público" in plano
        ), nombre
    plano_agentes = " ".join(textos["CLAUDE.md"].split() + textos["proceso.md"].split()).casefold()
    assert "ningún agente en la política de access" in plano_agentes or (
        "ningún agente figura en la política de access" in plano_agentes
    )

    adr78 = t391._adr()
    for titulo in ("6. De dónde lee el backoffice", "8. Reglas de acceso"):
        seccion = " ".join(t391._seccion(titulo, adr78).split())
        assert "Enmienda de #649" in seccion and "ADR 0122" in seccion, titulo
    assert "Ningún workflow lo despliega" in adr78  # el texto original se conserva
    adr55 = next((ROOT / "docs" / "adr").glob("0055-*.md")).read_text(encoding="utf-8")
    for titulo in ("4. Qué se copia", "5. Acceso y autenticación"):
        seccion = " ".join(t391._seccion(titulo, adr55).split())
        assert "Enmienda de #649" in seccion and "ADR 0122" in seccion, titulo
    cabecera = (
        (ROOT / "infra" / "revision-worker" / "wrangler.toml")
        .read_text(encoding="utf-8")
        .split("\n\n")[0]
    )
    assert "desplegar-backoffice" in cabecera and "SOLO el fundador" not in cabecera
    assert "Lo despliega SOLO" not in cabecera


# --- CA7 ------------------------------------------------------------------------------------


def test_ca7_runbook_11_sin_pasos_manuales_salvo_los_de_una_vez() -> None:
    """CA7. El §11 de `docs/runbook-backoffice.md` (se busca por título, no por número; lección
    de #533) deja de pedir pasos manuales. Queda: **una vez** (copiar las dos plantillas al
    privado; crear el token «Edit Cloudflare Workers» limitado a la cuenta y con caducidad de un
    año; poner los secretos `CLOUDFLARE_API_TOKEN` y `CLOUDFLARE_ACCOUNT_ID` y la variable
    `BACKOFFICE_URL`; crear la etiqueta `despliegue-backoffice`; dejar el presupuesto de Actions
    a 0 USD); **rotación** del token; **qué hace el fundador en local**; **emergencia y vuelta
    atrás**. Siguen apareciendo `paquete-evidencia` antes de `armar-backoffice` y
    `npx wrangler@4.169.1 deploy`, que fija el CA7 de #436."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    titulo = re.search(r"^## (\d+)\. Despliegue con datos", runbook, re.MULTILINE)
    assert titulo
    seccion = estatico.runbook_sections()[int(titulo.group(1))]
    plano = " ".join(seccion.split())
    for apartado in (
        "### Una vez",
        "### Rotación del token",
        "### Qué hace el fundador en local",
        "### Emergencia y vuelta atrás",
    ):
        assert apartado in seccion, apartado
    for pieza in (
        "desplegar-backoffice.yml",
        "comprobar-cierre.sh",
        "Edit Cloudflare Workers",
        "caducidad de un año",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "BACKOFFICE_URL",
        "despliegue-backoffice",
        "0 USD",
        "datos-privados subir-paquetes",
        "paquete-evidencia",
        "npx wrangler@4.169.1 rollback",
        "100 últimas versiones, hasta 30 días",
        "preparar-despliegue-backoffice",
        "npx wrangler@4.169.1 deploy",
    ):
        assert pieza in plano, pieza
    assert runbook.index("paquete-evidencia") < runbook.index(
        "armar-backoffice", runbook.index("paquete-evidencia")
    )
    assert "npx wrangler@4.169.1 deploy" in runbook
    # «Solo el fundador, en su portátil» ya no describe el despliegue.
    assert "Solo el fundador, en su portátil" not in seccion
    assert "armar-backoffice" not in "\n".join(
        p.read_text(encoding="utf-8") for p in (ROOT / ".github" / "workflows").glob("*.yml")
    )


# --- CA8 ------------------------------------------------------------------------------------


def test_ca8_sin_correos_ids_ni_tokens_en_el_runbook_ni_en_la_plantilla() -> None:
    """CA8. El runbook no contiene correos, AUD, ids de cuenta ni tokens (test existente) y la
    plantilla tampoco (mismo test sobre `docs/plantillas/paso-comun-datos/`)."""
    estatico.test_runbook_sin_correos_aud_ni_claves_reales()
    for fichero in sorted(PLANTILLAS.iterdir()):
        texto = fichero.read_text(encoding="utf-8")
        # Las acciones de terceros van fijadas por SHA de 40 hex: es lo único que se permite.
        sin_acciones = re.sub(r"uses: [^\s@]+@[0-9a-f]{40}", "uses: <accion>", texto)
        assert not estatico.CORREO_RE.search(sin_acciones), fichero.name
        assert not estatico.HEX_LARGO_RE.search(sin_acciones), fichero.name
        assert "BEGIN" not in texto, fichero.name


# --- CA9 ------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("PASO_COMUN_DESPLIEGUE_REAL") != "1",
    reason="solo a mano, por el fundador (pendiente-local): PASO_COMUN_DESPLIEGUE_REAL=1",
)
def test_ca9_pasada_real_anotada_en_el_registro_de_pruebas() -> None:
    """CA9. [integración, `pendiente-local`] El fundador copia las plantillas al privado, pone los
    secretos y lanza `workflow_dispatch` con `forzar`. Anota en el §10 del runbook (registro de
    pruebas) la fecha, la versión de Wrangler y el resultado (solo recuentos: municipios y
    ficheros desplegados; fase; comprobación de cierre). Si la forma de `deployments status
    --json` o del id de versión no es la prevista, se corrige la plantilla en una PR.

        PASO_COMUN_DESPLIEGUE_REAL=1 uv run pytest -m "acceptance and integration" \\
        tests/acceptance/test_historia_653.py
    """
    registro = estatico.runbook_sections()[10]
    filas = [f for f in registro.splitlines() if "desplegar-backoffice" in f]
    assert filas, "falta la fila de la pasada real de desplegar-backoffice en el §10"
    assert re.search(r"\d{4}-\d{2}-\d{2}", filas[-1]) and "4.169.1" in filas[-1]
    assert not estatico.CORREO_RE.search(filas[-1])
