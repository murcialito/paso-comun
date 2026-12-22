"""Historia #711 — plantilla del workflow `exportar-decisiones` del repo privado y runbook (hija C
de #707, ADR 0127).

Todo son comprobaciones estáticas sobre `docs/plantillas/paso-comun-datos/` y `.github/workflows/`
del repo público; la barrera de rutas y el guion de `abrir-pr` se prueban con `bash` y un `gh`
falso.
Sin red y sin credenciales.
"""

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PLANTILLAS = ROOT / "docs" / "plantillas" / "paso-comun-datos"
WORKFLOW = PLANTILLAS / "exportar-decisiones.yml"
RUTAS = PLANTILLAS / "comprobar-rutas-decisiones.sh"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
WORKFLOWS_PUBLICOS = ROOT / ".github" / "workflows"
SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
COMMIT = "a" * 40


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


def _pasos(job: str) -> list[dict[str, Any]]:
    return list(_jobs()[job]["steps"])


def _texto_job(job: str) -> str:
    return yaml.safe_dump(_jobs()[job])


def _paso(job: str, id_: str) -> dict[str, Any]:
    return next(p for p in _pasos(job) if p.get("id") == id_)


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_reparto_de_poderes_por_job() -> None:
    """CA1. Solo el job `exportar` menciona `BACKOFFICE_EXPORTAR_CLIENT_*` y no tiene
    `actions/checkout` del público ni `uv`/`python`. Solo `abrir-pr` menciona `DECISIONES_APP_*` y
    no tiene `uv`/`python` ni checkout del público. `importar` no menciona ningún secreto salvo
    `github.token`. Ningún job menciona `CLOUDFLARE_API_TOKEN`, `R2` ni `AWS_`."""
    doc = _doc()
    disparos = doc["on"] if "on" in doc else doc[True]
    assert disparos["schedule"] == [{"cron": "41 */6 * * *"}]
    assert disparos["workflow_dispatch"]["inputs"]["forzar"]["type"] == "boolean"
    assert doc["concurrency"] == {"group": "exportar-decisiones", "cancel-in-progress": False}
    assert doc["permissions"] == {}
    assert not re.search(r"^\s*pull_request", _texto(), re.MULTILINE)

    jobs = _jobs()
    assert set(jobs) == {"exportar", "importar", "abrir-pr", "registrar", "avisar"}
    usos = [p["uses"] for job in jobs for p in _pasos(job) if "uses" in p]
    for uso in usos:
        assert SHA_RE.fullmatch(uso), uso

    for job, secretos in (
        ("exportar", "BACKOFFICE_EXPORTAR_CLIENT_"),
        ("abrir-pr", "DECISIONES_APP_"),
    ):
        for otro in jobs:
            assert (secretos in _texto_job(otro)) == (otro == job), (secretos, otro)

    def checkouts_del_publico(job: str) -> list[dict[str, Any]]:
        return [
            p
            for p in _pasos(job)
            if p.get("uses", "").startswith("actions/checkout@")
            and p["with"].get("repository") == "murcialito/paso-comun"
        ]

    for job in ("exportar", "abrir-pr"):
        assert not checkouts_del_publico(job), job
        assert not re.search(r"\buv\b|python|setup-uv", _texto_job(job)), job
    publico = checkouts_del_publico("importar")
    assert len(publico) == 1
    assert publico[0]["with"]["persist-credentials"] is False

    importar = _texto_job("importar")
    assert "secrets." not in importar
    assert "github.token" in importar
    assert jobs["exportar"]["permissions"] == {"contents": "read"}
    assert jobs["importar"]["permissions"] == {"contents": "read"}
    assert jobs["abrir-pr"]["permissions"] == {"contents": "read"}
    assert jobs["registrar"]["permissions"] == {"contents": "write"}
    assert jobs["avisar"]["permissions"] == {"issues": "write"}

    assert not re.search(r"CLOUDFLARE_API_TOKEN|\bR2\b|R2_|AWS_", _texto())

    # El token de la App se limita al repo público y a los dos permisos del diseño.
    token = _paso("abrir-pr", "token")["with"]
    assert token["repositories"] == "paso-comun"
    assert token["owner"] == "murcialito"
    assert token["permission-contents"] == "write"
    assert token["permission-pull-requests"] == "write"


def test_ca1_exportar_valida_y_clave_del_intento() -> None:
    """CA1 (diseño del job `exportar`). Los códigos deben casar con `^[0-9]{5}$`, la URL debe
    empezar por `https://`, el cuerpo nunca se imprime y la clave normaliza con `jq -S` sin
    `exportado_en`."""
    estado = _paso("exportar", "estado")["run"]
    assert "^[0-9]{5}$" in estado
    exportacion = _paso("exportar", "exportacion")["run"]
    assert "https://?*" in exportacion
    assert "-o " in exportacion and "%{http_code}" in exportacion
    assert "--max-time 30" in exportacion
    assert 'cat "$fichero"' not in exportacion
    for esquema in ("exportacion@1", "exportacion_indicios@1", "exportacion_campo@1"):
        assert esquema in exportacion
    clave = _paso("exportar", "clave")["run"]
    assert "jq -S 'del(.exportado_en)'" in clave
    assert "git ls-remote" in clave
    assert "[0-9a-f]{40}" in clave
    assert "schedule" in clave


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_importadores_con_caducadas_informar_y_resumen() -> None:
    """CA2. Los tres importadores (desde #857, cuatro: el de franjas va el último) se llaman con
    `--caducadas informar` y `--resumen`, con `--paquetes-candidatos` en los de candidatos y
    campo."""
    run = _paso("importar", "importacion")["run"]
    assert '--caducadas informar --resumen "$resumenes/' in run
    llamadas = re.findall(r"importar (importar-[a-z-]+) ", run)
    assert llamadas == [
        "importar-decisiones",
        "importar-decisiones-indicios",
        "importar-campo",
        "importar-decisiones-franja",
    ]
    bloques = re.split(r"for ine in", run)[1:]
    assert len(bloques) == 4
    con_paquetes = [
        ("--paquetes-candidatos data/derived/backoffice/paquetes" in b) for b in bloques
    ]
    assert con_paquetes == [True, False, True, False]
    assert "revision-indicios" in _paso("importar", "comprobacion")["run"]
    assert "cuerpo-pr-decisiones" in _paso("importar", "cuerpo")["run"]
    assert (
        "datos-privados sincronizar --fuente backoffice_paquetes"
        in (_paso("importar", "sincronizacion")["run"])
    )


# --- CA3 ------------------------------------------------------------------------------------


def _barrera(entradas: list[str], *args: str) -> int:
    datos = b"".join(e.encode() + b"\0" for e in entradas)
    return subprocess.run(
        ["bash", str(RUTAS), *args], input=datos, capture_output=True, check=False, timeout=30
    ).returncode


@pytest.mark.parametrize(
    "ruta",
    [
        "curated/candidatos/28043/revisiones/ana-1.json",
        "curated/indicios/28043/revisiones/ana-1.json",
        "curated/campo/28043/ana-1.json",
    ],
)
@pytest.mark.parametrize("marca", [" M ", "?? "])
def test_ca3_acepta_las_tres_formas_validas(ruta: str, marca: str) -> None:
    """CA3. La barrera de rutas acepta las tres formas válidas."""
    assert _barrera([marca + ruta]) == 0
    assert _barrera([ruta], "--rutas") == 0


def test_ca3_acepta_varias_entradas_y_ninguna() -> None:
    """CA3. Acepta varias entradas válidas a la vez; sin entradas no hay nada que rechazar."""
    assert _barrera([" M curated/campo/28043/a.json", "?? curated/campo/28043/b.json"]) == 0
    assert _barrera([]) == 0


@pytest.mark.parametrize(
    "entrada",
    [
        " M curated/candidatos/28043/revision.json",
        " M curated/revisoras.json",
        " M curated/candidatos/revisoras.json",
        " M site/x",
        " M ../curated/campo/28043/a.json",
        " M curated/campo/28043/../../../x.json",
        " M curated/campo/2804/a.json",
        " M curated/campo/28043/a.json.bak",
        " M curated/campo/28043/a b.json",
        " M curated/campo/28043/a.json\nx",
        " D curated/campo/28043/a.json",
        "D  curated/campo/28043/a.json",
        "A  curated/campo/28043/a.json",
        "R  curated/campo/28043/b.json",
        "curated/campo/28043/a.json",
    ],
)
def test_ca3_rechaza_lo_demas(entrada: str) -> None:
    """CA3. Rechaza `curated/candidatos/28043/revision.json`, `curated/revisoras.json`, `site/x`,
    `../`, borrados y renombrados."""
    assert _barrera([entrada]) == 1


def test_ca3_rechaza_un_renombrado_con_su_ruta_de_origen() -> None:
    """CA3. Un renombrado en `-z` trae dos entradas: la segunda, sin marca, también falla."""
    assert _barrera(["R  curated/campo/28043/b.json", "curated/campo/28043/a.json"]) == 1


def test_ca3_una_mala_entre_buenas_rechaza_todo() -> None:
    """CA3. Una sola ruta mala entre varias buenas rechaza el conjunto."""
    assert _barrera([" M curated/campo/28043/a.json", " M site/x"]) == 1
    assert _barrera(["curated/campo/28043/a.json", "site/x"], "--rutas") == 1


def test_ca3_el_workflow_la_usa_en_importar_y_en_abrir_pr() -> None:
    """CA3. El workflow usa el guion en `importar` (git status) y en `abrir-pr` (--rutas)."""
    assert "comprobar-rutas-decisiones.sh" in _paso("importar", "rutas")["run"]
    assert "--porcelain=v1 -z --untracked-files=all" in _paso("importar", "rutas")["run"]
    barrera = _paso("abrir-pr", "barrera")["run"]
    assert "comprobar-rutas-decisiones.sh --rutas" in barrera
    assert "jq -e ." in barrera and "2000000" in barrera


def test_ca3_la_barrera_del_cuerpo_usa_la_misma_regex_de_referencia_catastral() -> None:
    """CA3 (cuerpo). El `grep -E` de la plantilla es la misma regex que `CADASTRAL_REFERENCE_RE`
    del dominio, y el cuerpo no puede llevar `@`."""
    barrera = _paso("abrir-pr", "barrera")["run"]
    patron = re.search(r"grep -Eq '([^']+)' \"\$raiz/cuerpo.md\"", barrera)
    assert patron is not None
    del_dominio = CADASTRAL_REFERENCE_RE.pattern.replace(r"\d", "[0-9]").replace("(?:", "(")
    assert patron.group(1) == del_dominio
    assert "grep -q '@'" in barrera


# --- CA4 y CA5: guion de abrir-pr con un gh falso -------------------------------------------

GH_FALSO = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
todo="$*"
case "$todo" in
  "api repos/"*"/git/ref/heads/"*)
    if [ -n "${REF_SHA:-}" ]; then echo "$REF_SHA"; else echo "Not Found" >&2; exit 1; fi ;;
  "api repos/"*"/git/blobs"*) cat > /dev/null; echo blobsha ;;
  "api repos/"*"/git/trees"*) cat > /dev/null; echo "${ARBOL_NUEVO:-arbolnuevo}" ;;
  "api repos/"*"/git/commits/"*)
    case "$todo" in
      *"/git/commits/${REF_SHA:-sin-rama} "*) echo "${ARBOL_CABEZA:-arbolviejo}" ;;
      *) echo basetree ;;
    esac ;;
  "api repos/"*"/git/commits "*) cat > /dev/null; echo commitnuevo ;;
  "api -X "*) : ;;
  "api repos/"*"/commits/"*) echo "${AUTOR:-}" ;;
  "pr list"*) echo "${PR_ABIERTA:-}" ;;
  "pr edit"*|"pr create"*) : ;;
  *) echo "gh falso: orden inesperada: $todo" >&2; exit 99 ;;
esac
"""


def _ejecutar_abrir_pr(
    tmp_path: Path, ficheros: dict[str, str], **entorno: str
) -> tuple[int, str, str]:
    """Ejecuta el guion del paso `publicar` de `abrir-pr` con un `gh` falso. Devuelve el código,
    las llamadas registradas a `gh` y el `GITHUB_OUTPUT`."""
    guion = tmp_path / "publicar.sh"
    guion.write_text(_paso("abrir-pr", "publicar")["run"], encoding="utf-8")
    temp = tmp_path / "temp"
    raiz = temp / "decisiones"
    (raiz / "ficheros").mkdir(parents=True)
    (raiz / "cuerpo.md").write_text("Decisiones importadas.\n", encoding="utf-8")
    for ruta, contenido in ficheros.items():
        destino = raiz / "ficheros" / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text(GH_FALSO, encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    registro = tmp_path / "gh.log"
    registro.write_text("", encoding="utf-8")
    salida = tmp_path / "output.txt"
    salida.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "RUNNER_TEMP": str(temp),
        "GITHUB_OUTPUT": str(salida),
        "GH_LOG": str(registro),
        "GH_TOKEN": "falso",
        "APP_SLUG": "decisiones-app",
        "COMMIT": COMMIT,
        "REPO": "murcialito/paso-comun",
        "RAMA": "decisiones-backoffice",
        **entorno,
    }
    proceso = subprocess.run(
        ["bash", "-e", "-o", "pipefail", str(guion)],
        env=env,
        capture_output=True,
        check=False,
        timeout=60,
    )
    return (
        proceso.returncode,
        registro.read_text(encoding="utf-8"),
        salida.read_text(encoding="utf-8"),
    )


pytestmark_bash = pytest.mark.skipif(shutil.which("jq") is None, reason="requiere jq")

UN_FICHERO = {"curated/campo/28043/ana-1.json": '{"a": 1}\n'}


@pytestmark_bash
def test_ca4_con_cabeza_ajena_no_toca_nada(tmp_path: Path) -> None:
    """CA4. La rama se mueve solo si su cabeza es de la App; con una cabeza ajena, fase
    `rama_ajena` sin tocar nada."""
    codigo, registro, salida = _ejecutar_abrir_pr(
        tmp_path, UN_FICHERO, REF_SHA="b" * 40, AUTOR="alguien"
    )
    assert codigo == 1
    assert "fase=rama_ajena" in salida
    assert "git/blobs" not in registro
    assert "-X" not in registro
    assert "pr " not in registro


@pytestmark_bash
def test_ca4_con_cabeza_de_la_app_la_mueve_con_force(tmp_path: Path) -> None:
    """CA4. Con la cabeza de la App, crea un commit sobre el commit de `main` usado y mueve la
    referencia con `PATCH … force=true`."""
    codigo, registro, _ = _ejecutar_abrir_pr(
        tmp_path, UN_FICHERO, REF_SHA="b" * 40, AUTOR="decisiones-app[bot]"
    )
    assert codigo == 0, registro
    assert "-X PATCH repos/murcialito/paso-comun/git/refs/heads/decisiones-backoffice" in registro
    assert "force=true" in registro
    assert "-X POST" not in registro


@pytestmark_bash
def test_ca4_sin_rama_la_crea(tmp_path: Path) -> None:
    """CA4. Sin la rama, crea la referencia."""
    codigo, registro, _ = _ejecutar_abrir_pr(tmp_path, UN_FICHERO)
    assert codigo == 0, registro
    assert "-X POST repos/murcialito/paso-comun/git/refs" in registro
    assert "-X PATCH" not in registro


@pytestmark_bash
def test_ca4_con_el_mismo_arbol_no_mueve_la_rama(tmp_path: Path) -> None:
    """CA4. Si la rama ya apunta a un commit con el mismo árbol, no la mueve."""
    codigo, registro, _ = _ejecutar_abrir_pr(
        tmp_path,
        UN_FICHERO,
        REF_SHA="b" * 40,
        AUTOR="decisiones-app[bot]",
        ARBOL_NUEVO="igual",
        ARBOL_CABEZA="igual",
    )
    assert codigo == 0, registro
    assert "-X" not in registro


@pytestmark_bash
def test_ca5_con_pr_abierta_la_edita_y_no_crea_otra(tmp_path: Path) -> None:
    """CA5. Con una PR abierta, se edita y no se crea otra."""
    codigo, registro, _ = _ejecutar_abrir_pr(tmp_path, UN_FICHERO, PR_ABIERTA="7")
    assert codigo == 0, registro
    assert "pr edit 7 " in registro
    assert "--body-file" in registro
    assert "pr create" not in registro


@pytestmark_bash
def test_ca5_sin_pr_abierta_la_crea_sin_fusionarla(tmp_path: Path) -> None:
    """CA5. Sin PR abierta, la crea contra `main` desde la rama de decisiones."""
    codigo, registro, _ = _ejecutar_abrir_pr(tmp_path, UN_FICHERO)
    assert codigo == 0, registro
    assert "pr create" in registro
    assert "--base main --head decisiones-backoffice" in registro
    assert "pr edit" not in registro
    assert "merge" not in registro


@pytestmark_bash
def test_ca5_sin_cambios_bajo_curated_no_toca_nada(tmp_path: Path) -> None:
    """CA5. Sin cambios bajo `curated/`, no se toca nada (ni siquiera se llama a `gh`)."""
    codigo, registro, _ = _ejecutar_abrir_pr(tmp_path, {})
    assert codigo == 0
    assert registro == ""


# --- CA6 ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "prohibido",
    ["CF-Access-Client", "BACKOFFICE_URL", "exportar-decisiones", "DECISIONES_APP", "R2_"],
)
def test_ca6_ningun_workflow_del_repo_publico_lo_menciona(prohibido: str) -> None:
    """CA6. Ningún fichero de `.github/workflows/` del repo público contiene `CF-Access-Client`,
    `BACKOFFICE_URL`, `exportar-decisiones`, `DECISIONES_APP` ni `R2_`."""
    ficheros = [p for p in WORKFLOWS_PUBLICOS.rglob("*") if p.is_file()]
    assert ficheros
    for fichero in ficheros:
        assert prohibido not in fichero.read_text(encoding="utf-8"), fichero.name


# --- CA7 ------------------------------------------------------------------------------------


def test_ca7_no_hay_ninguna_orden_de_fusion() -> None:
    """CA7. No hay ninguna orden de fusión (`gh pr merge`, `merge`, `auto-merge`) en la
    plantilla."""
    for fichero in (WORKFLOW, RUTAS):
        texto = fichero.read_text(encoding="utf-8")
        assert not re.search(r"\bmerge\b|auto-merge|gh pr merge|--auto|/merge", texto, re.I), (
            fichero.name
        )


# --- CA8 ------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("EXPORTAR_DECISIONES_PASADA_REAL") != "si",
    reason="pendiente-local: pasada real en el repo privado (runbook §10)",
)
def test_ca8_pasada_real_produce_una_pr_del_bot() -> None:
    """CA8. [integración, `pendiente-local`] Una pasada real con una decisión de prueba produce
    una PR del bot. Se anota en el runbook §10. Lo comprueba el fundador a mano: aquí solo se
    verifica que el runbook tiene la fila de la pasada."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    seccion = runbook.split("## 10. Registro de pruebas", 1)[1].split("## 11.", 1)[0]
    assert "exportar-decisiones" in seccion
    assert "pendiente" not in seccion.split("exportar-decisiones", 1)[1].splitlines()[0]


def test_runbook_documenta_la_automatizacion() -> None:
    """El runbook §11 documenta una vez, qué hace cada pasada, cómo forzar, la rama ajena y la
    rotación de la clave de la App; el §10 trae la fila pendiente de la pasada real."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    assert "### Decisiones a `curated/` automáticas" in runbook
    apartado = runbook.split("### Decisiones a `curated/` automáticas", 1)[1]
    apartado = re.split(r"\n### ", apartado, maxsplit=1)[0]
    for termino in (
        "exportar-decisiones.yml",
        "comprobar-rutas-decisiones.sh",
        "DECISIONES_APP_ID",
        "DECISIONES_APP_PRIVATE_KEY",
        "BACKOFFICE_EXPORTAR_CLIENT_ID",
        "forzar",
        "decisiones-backoffice",
        "rama_ajena",
        "Rotación",
    ):
        assert termino in apartado, termino
    seccion10 = runbook.split("## 10. Registro de pruebas", 1)[1].split("## 11.", 1)[0]
    assert "exportar-decisiones" in seccion10
