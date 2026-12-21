"""Historia #832 — plantilla del workflow `republicar-decisiones` del repo privado (hija C de #823,
ADR 0146).

Comprobaciones estáticas sobre `docs/plantillas/paso-comun-datos/` y `.github/workflows/` del repo
público; los guiones de los pasos y la barrera de rutas se ejecutan con `bash`, un `gh` falso y un
`git` falso (sin `mapfile`, `sed -z`, `sort -z` ni `cp --parents`). Sin red y sin credenciales.
"""

import hashlib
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
WORKFLOW = PLANTILLAS / "republicar-decisiones.yml"
RUTAS = PLANTILLAS / "comprobar-rutas-republicacion.sh"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
WORKFLOWS_PUBLICOS = ROOT / ".github" / "workflows"
SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
COMMIT = "a" * 40
CON_JQ = pytest.mark.skipif(shutil.which("jq") is None, reason="requiere jq")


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


def _bin_con(tmp_path: Path, **guiones: str) -> Path:
    bin_ = tmp_path / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    for nombre, contenido in guiones.items():
        ruta = bin_ / nombre
        ruta.write_text(contenido, encoding="utf-8")
        ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
    return bin_


def _correr(
    guion: str, cwd: Path, env: dict[str, str], bin_: Path | None = None
) -> subprocess.CompletedProcess[bytes]:
    fichero = cwd.parent / f"paso-{abs(hash(guion))}.sh"
    fichero.write_text(guion, encoding="utf-8")
    ruta = os.environ["PATH"]
    if bin_ is not None:
        ruta = f"{bin_}{os.pathsep}{ruta}"
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", str(fichero)],
        cwd=cwd,
        env={"PATH": ruta, "HOME": str(cwd.parent), **env},
        capture_output=True,
        check=False,
        timeout=60,
    )


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_disparo_concurrencia_y_jobs() -> None:
    """CA1. `republicar-decisiones.yml`: disparo por `workflow_run` de «Exportar decisiones»
    (`completed`), `push` de `catalogo/publicacion_entradas.json` o
    `catalogo/publicacion_historico.json` y `workflow_dispatch` con `forzar`; `concurrency` sin
    cancelar; `permissions: {}` arriba; jobs `clave`, `republicar`, `abrir-pr`, `registrar`,
    `avisar`."""
    doc = _doc()
    disparos = doc["on"] if "on" in doc else doc[True]
    assert disparos["workflow_run"] == {
        "workflows": ["Exportar decisiones"],
        "types": ["completed"],
    }
    assert disparos["push"]["paths"] == [
        "catalogo/publicacion_entradas.json",
        "catalogo/publicacion_historico.json",
    ]
    assert disparos["workflow_dispatch"]["inputs"]["forzar"]["type"] == "boolean"
    assert "schedule" in disparos  # sondeo añadido en #863
    assert not re.search(r"^\s*pull_request", _texto(), re.MULTILINE)
    assert doc["concurrency"] == {"group": "republicar-decisiones", "cancel-in-progress": False}
    assert doc["permissions"] == {}
    jobs = _jobs()
    assert set(jobs) == {"clave", "republicar", "abrir-pr", "registrar", "avisar"}
    assert jobs["clave"]["permissions"] == {"contents": "read"}
    assert jobs["republicar"]["permissions"] == {"contents": "read"}
    assert jobs["abrir-pr"]["permissions"] == {"contents": "read"}
    assert jobs["registrar"]["permissions"] == {"contents": "write"}
    assert jobs["avisar"]["permissions"] == {"issues": "write"}


def test_ca1_reparto_de_poderes_por_job() -> None:
    """CA1. Solo `abrir-pr` usa `DECISIONES_APP_*`, no hace checkout del público ni ejecuta
    `uv`/`python`; `republicar` no ve ningún secreto (solo `github.token`); las acciones van
    fijadas por SHA."""
    jobs = _jobs()
    for job in jobs:
        for p in _pasos(job):
            if "uses" in p:
                assert SHA_RE.fullmatch(p["uses"]), p["uses"]
        assert ("DECISIONES_APP_" in _texto_job(job)) == (job == "abrir-pr"), job

    def checkouts_del_publico(job: str) -> list[dict[str, Any]]:
        return [
            p
            for p in _pasos(job)
            if p.get("uses", "").startswith("actions/checkout@")
            and p["with"].get("repository") == "murcialito/paso-comun"
        ]

    for job in ("clave", "abrir-pr", "registrar", "avisar"):
        assert not checkouts_del_publico(job), job
        assert not re.search(r"\buv\b|python|setup-uv", _texto_job(job)), job
    publico = checkouts_del_publico("republicar")
    assert len(publico) == 1
    assert publico[0]["with"]["persist-credentials"] is False

    republicar = _texto_job("republicar")
    assert "secrets." not in republicar
    assert "github.token" in republicar
    assert "secrets." not in _texto_job("clave")
    assert not re.search(r"CLOUDFLARE_API_TOKEN|\bR2\b|R2_|AWS_|BACKOFFICE_EXPORTAR", _texto())

    token = _paso("abrir-pr", "token")["with"]
    assert token["repositories"] == "paso-comun"
    assert token["owner"] == "murcialito"
    assert token["permission-contents"] == "write"
    assert token["permission-pull-requests"] == "write"

    sincronizacion = _paso("republicar", "sincronizacion")["run"]
    assert (
        "datos-privados sincronizar --fuente publicacion_entradas --fuente publicacion_historico"
        in sincronizacion
    )
    assert "republicar-decisiones" in _paso("republicar", "republicacion")["run"]
    assert "cuerpo-pr-republicacion" in _paso("republicar", "cuerpo")["run"]


def test_ca1_sin_sondeo_ni_ordenes_de_fusion_ni_utilidades_no_portables() -> None:
    """CA1 (diseño §6). Sin sondeo propio ni orden de fusión; lo que corre el test no usa
    `mapfile`, `sed -z`, `sort -z` ni `cp --parents`."""
    for fichero in (WORKFLOW, RUTAS):
        texto = fichero.read_text(encoding="utf-8")
        assert not re.search(r"\bmerge\b|auto-merge|gh pr merge|--auto|/merge", texto, re.I)
        assert not re.search(r"mapfile|readarray|sed -z|sort -z|cp --parents", texto)


# --- CA2: la clave --------------------------------------------------------------------------

GIT_FALSO = """#!/usr/bin/env bash
case "$*" in
  "ls-remote "*) printf '%s\\trefs/heads/main\\n' "${COMMIT_MAIN:-}" ;;
  *"rev-parse"*)
    ruta="${@: -1}"
    ruta="${ruta#*:}"
    var="ARBOL_$(printf '%s' "$ruta" | tr '/.' '__')"
    valor="${!var:-}"
    if [ -n "$valor" ]; then echo "$valor"; else exit 1; fi ;;
  *) : ;;
esac
"""
SHA256_FALSO = """#!/usr/bin/env bash
shasum -a 256 "$@"
"""


def _clave(
    tmp_path: Path,
    catalogo: dict[str, Any] | None,
    previa: str | None = None,
    evento: str = "workflow_run",
    forzar: str = "",
    **arboles: str,
) -> dict[str, str]:
    raiz = tmp_path / "w"
    (raiz / "privado" / "catalogo").mkdir(parents=True, exist_ok=True)
    (raiz / "privado" / "estado").mkdir(parents=True, exist_ok=True)
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    if catalogo is not None:
        (raiz / "privado" / "catalogo" / "publicacion_entradas.json").write_text(
            __import__("json").dumps(catalogo), encoding="utf-8"
        )
    if previa is not None:
        (raiz / "privado" / "estado" / "ultimo-intento-republicacion.txt").write_text(
            previa + "\n", encoding="utf-8"
        )
    salida = tmp_path / "output.txt"
    salida.write_text("", encoding="utf-8")
    bin_ = _bin_con(tmp_path, git=GIT_FALSO, sha256sum=SHA256_FALSO)
    proceso = _correr(
        _paso("clave", "clave")["run"],
        raiz,
        {
            "RUNNER_TEMP": str(temp),
            "GITHUB_OUTPUT": str(salida),
            "EVENTO": evento,
            "FORZAR": forzar,
            "COMMIT_MAIN": COMMIT,
            **arboles,
        },
        bin_,
    )
    resultado = {"codigo": str(proceso.returncode)}
    for linea in salida.read_text(encoding="utf-8").splitlines():
        nombre, _, valor = linea.partition("=")
        resultado[nombre] = valor
    return resultado


def _catalogo(*entradas: tuple[str, str | None]) -> dict[str, Any]:
    return {
        "esquema": "catalogo_privado@1",
        "fuente": "publicacion_entradas",
        "entradas": [
            {"municipio_ine": ine, **({"sustituido_por": sust} if sust else {})}
            for ine, sust in entradas
        ],
    }


@CON_JQ
def test_ca2_primera_pasada_trabaja_y_la_clave_lleva_commit_arboles_y_catalogos(
    tmp_path: Path,
) -> None:
    """CA2. La clave es el commit de `main`, los árboles de `curated/{candidatos,indicios,campo}`
    y `site/datos/{candidatos,discrepancias,indice.json}` (vacío si no existen) y el sha256 de los
    dos catálogos; los municipios son los de las entradas vigentes."""
    catalogo = _catalogo(("28043", None), ("28001", "x"), ("28043", "viejo"), ("28013", None))
    r = _clave(tmp_path, catalogo, ARBOL_curated_campo="c" * 40)
    assert r["codigo"] == "0"
    assert r["trabajo"] == "si"
    assert r["commit"] == COMMIT
    assert r["municipios"] == "28013 28043"
    esperado = hashlib.sha256(
        (tmp_path / "w" / "privado" / "catalogo" / "publicacion_entradas.json").read_bytes()
    ).hexdigest()
    partes = r["clave"].split(" ")
    assert partes[0] == COMMIT
    assert partes[1:3] == ["vacio", "vacio"]
    assert partes[3] == "c" * 40
    assert partes[4:7] == ["vacio", "vacio", "vacio"]
    assert partes[7:] == [esperado, "sin-catalogo"]


@CON_JQ
def test_ca2_misma_clave_termina_sin_trabajo_salvo_forzar(tmp_path: Path) -> None:
    """CA2. La clave igual a `estado/ultimo-intento-republicacion.txt` termina sin trabajo salvo
    `forzar` (solo con `workflow_dispatch`)."""
    catalogo = _catalogo(("28043", None))
    primera = _clave(tmp_path, catalogo)
    clave = primera["clave"]
    for evento in ("workflow_run", "push", "workflow_dispatch"):
        r = _clave(tmp_path, catalogo, previa=clave, evento=evento, forzar="false")
        assert r["trabajo"] == "no", evento
    forzado = _clave(tmp_path, catalogo, previa=clave, evento="workflow_dispatch", forzar="true")
    assert forzado["trabajo"] == "si"
    # `forzar` no vale con otro evento.
    assert _clave(tmp_path, catalogo, previa=clave, evento="push", forzar="true")["trabajo"] == "no"


@CON_JQ
@pytest.mark.parametrize(
    "cambio",
    [
        {"ARBOL_curated_indicios": "d" * 40},
        {"ARBOL_site_datos_indice_json": "e" * 40},
        {"ARBOL_site_datos_discrepancias": "f" * 40},
    ],
)
def test_ca2_un_arbol_distinto_cambia_la_clave(tmp_path: Path, cambio: dict[str, str]) -> None:
    """CA2. Un cambio en un árbol de `curated/` o de `site/datos` cambia la clave y hay
    trabajo."""
    catalogo = _catalogo(("28043", None))
    clave = _clave(tmp_path, catalogo)["clave"]
    r = _clave(tmp_path, catalogo, previa=clave, **cambio)
    assert r["trabajo"] == "si"
    assert r["clave"] != clave


@CON_JQ
def test_ca2_sin_entradas_vigentes_no_hay_trabajo(tmp_path: Path) -> None:
    """CA2. Sin entradas vigentes en el catálogo no hay nada que republicar."""
    assert _clave(tmp_path, None)["trabajo"] == "no"
    assert _clave(tmp_path / "otro", _catalogo(("28043", "x")))["trabajo"] == "no"


@CON_JQ
def test_ca2_un_codigo_mal_formado_falla(tmp_path: Path) -> None:
    """CA2 (como ADR 0127). Un código de municipio que no son cinco dígitos hace fallar la fase."""
    assert _clave(tmp_path, _catalogo(("2804", None)))["codigo"] == "1"


def _arbol_git(tmp_path: Path) -> Path:
    """Repo real (git de verdad) con `site/datos` para el paso `rutas` de `republicar`."""
    raiz = tmp_path / "w"
    publico = raiz / "publico"
    (publico / "site" / "datos" / "candidatos").mkdir(parents=True)
    (publico / "site" / "datos" / "discrepancias").mkdir(parents=True)
    (publico / "site" / "datos" / "candidatos" / "28043.geojson").write_text("{}\n")
    (publico / "site" / "datos" / "candidatos" / "28043.geojson.procedencia.json").write_text(
        "{}\n"
    )
    (publico / "site" / "datos" / "discrepancias" / "28043.geojson").write_text("{}\n")
    (publico / "site" / "datos" / "indice.json").write_text("{}\n")
    (publico / "curated").mkdir()
    (publico / "curated" / "x.json").write_text("{}\n")
    for orden in (
        ["init", "--quiet"],
        ["add", "-A"],
        ["-c", "user.email=a@b.c", "-c", "user.name=t", "commit", "--quiet", "-m", "x"],
    ):
        subprocess.run(["git", *orden], cwd=publico, check=True, capture_output=True)
    (raiz / "privado" / ".github" / "scripts").mkdir(parents=True)
    shutil.copy(RUTAS, raiz / "privado" / ".github" / "scripts" / RUTAS.name)
    return publico


def _rutas_paso(tmp_path: Path) -> tuple[subprocess.CompletedProcess[bytes], Path, str]:
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    salida = tmp_path / "output.txt"
    salida.write_text("", encoding="utf-8")
    proceso = _correr(
        _paso("republicar", "rutas")["run"],
        tmp_path / "w" / "publico",
        {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(salida)},
    )
    return proceso, temp, salida.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("git") is None, reason="requiere git")
def test_ca2_sin_cambios_en_site_datos_no_hay_pr(tmp_path: Path) -> None:
    """CA2. Sin cambios en `site/datos` no se abre ni toca la PR (CA4 de #823): `cambia=false`."""
    _arbol_git(tmp_path)
    proceso, _, salida = _rutas_paso(tmp_path)
    assert proceso.returncode == 0
    assert "cambia=false" in salida


@pytest.mark.skipif(shutil.which("git") is None, reason="requiere git")
def test_ca2_cambios_buenos_y_borrado_de_candidatos_se_preparan(tmp_path: Path) -> None:
    """CA2/CA4. Un cambio, un fichero nuevo y el borrado de la capa de candidatos pasan la
    barrera: los ficheros van al directorio de salida y los borrados a `borrados.txt`."""
    publico = _arbol_git(tmp_path)
    datos = publico / "site" / "datos"
    (datos / "discrepancias" / "28043.geojson").write_text('{"a": 1}\n')
    (datos / "discrepancias" / "28043.geojson.procedencia.json").write_text("{}\n")
    (datos / "candidatos" / "28043.geojson").unlink()
    (datos / "candidatos" / "28043.geojson.procedencia.json").unlink()
    proceso, temp, salida = _rutas_paso(tmp_path)
    assert proceso.returncode == 0, proceso.stdout
    assert "cambia=true" in salida
    ficheros = temp / "salida" / "ficheros" / "site" / "datos" / "discrepancias"
    assert (ficheros / "28043.geojson").read_text() == '{"a": 1}\n'
    assert (ficheros / "28043.geojson.procedencia.json").exists()
    borrados = (temp / "salida" / "borrados.txt").read_text().splitlines()
    assert borrados == [
        "site/datos/candidatos/28043.geojson",
        "site/datos/candidatos/28043.geojson.procedencia.json",
    ]


@pytest.mark.skipif(shutil.which("git") is None, reason="requiere git")
@pytest.mark.parametrize("que", ["curated", "borrar_discrepancias"])
def test_ca2_un_cambio_fuera_de_lo_permitido_falla(tmp_path: Path, que: str) -> None:
    """CA2/CA3. Un cambio bajo `curated/` o el borrado de otra capa que no sea la de candidatos
    falla la fase."""
    publico = _arbol_git(tmp_path)
    if que == "curated":
        (publico / "curated" / "x.json").write_text('{"a": 1}\n')
    else:
        (publico / "site" / "datos" / "discrepancias" / "28043.geojson").unlink()
    proceso, _, _ = _rutas_paso(tmp_path)
    assert proceso.returncode == 1


# --- CA3: barrera de rutas ------------------------------------------------------------------


def _barrera(entradas: list[str], *args: str) -> int:
    datos = b"".join(e.encode() + b"\0" for e in entradas)
    return subprocess.run(
        ["bash", str(RUTAS), *args], input=datos, capture_output=True, check=False, timeout=30
    ).returncode


VALIDAS = [
    "site/datos/candidatos/28043.geojson",
    "site/datos/candidatos/28043.geojson.procedencia.json",
    "site/datos/discrepancias/28043.geojson",
    "site/datos/discrepancias/28043.geojson.procedencia.json",
    "site/datos/indice.json",
    "site/datos/indice.json.procedencia.json",
]


@pytest.mark.parametrize("ruta", VALIDAS)
@pytest.mark.parametrize("marca", [" M ", "?? "])
def test_ca3_acepta_las_rutas_validas(ruta: str, marca: str) -> None:
    """CA3. Acepta solo `site/datos/(candidatos|discrepancias)/<5 dígitos>.geojson[.procedencia
    .json]` y `site/datos/indice.json[.procedencia.json]`."""
    assert _barrera([marca + ruta]) == 0
    assert _barrera([ruta], "--rutas") == 0


@pytest.mark.parametrize(
    "ruta",
    [
        "site/datos/candidatos/28043.geojson",
        "site/datos/candidatos/28043.geojson.procedencia.json",
    ],
)
def test_ca3_acepta_borrados_solo_de_candidatos(ruta: str) -> None:
    """CA3. Acepta borrados solo de `candidatos/`."""
    assert _barrera([" D " + ruta]) == 0
    assert _barrera([ruta], "--borrados") == 0


@pytest.mark.parametrize(
    "ruta",
    [
        "site/datos/discrepancias/28043.geojson",
        "site/datos/discrepancias/28043.geojson.procedencia.json",
        "site/datos/indice.json",
        "curated/candidatos/28043/revisiones/a.json",
        "site/datos/candidatos/28043.geojson.bak",
    ],
)
def test_ca3_rechaza_borrados_de_lo_demas(ruta: str) -> None:
    """CA3. Rechaza los borrados que no son de `candidatos/`."""
    assert _barrera([" D " + ruta]) == 1
    assert _barrera([ruta], "--borrados") == 1


@pytest.mark.parametrize(
    "entrada",
    [
        " M curated/campo/28043/a.json",
        " M .github/workflows/x.yml",
        " M site/x",
        " M site/datos/otra/28043.geojson",
        " M site/datos/candidatos/2804.geojson",
        " M site/datos/candidatos/280430.geojson",
        " M site/datos/candidatos/28043.geojson.bak",
        " M site/datos/candidatos/28043.geojsonx",
        " M site/datos/candidatos/../../../etc/passwd",
        " M ../site/datos/indice.json",
        " M site/datos/indice.json.bak",
        " M site/datos/sub/indice.json",
        " M site/datos/candidatos/28043.geojson\nx",
        "R  site/datos/candidatos/28044.geojson",
        "A  site/datos/candidatos/28043.geojson",
        "D  site/datos/candidatos/28043.geojson",
        "site/datos/candidatos/28043.geojson",
    ],
)
def test_ca3_rechaza_lo_demas(entrada: str) -> None:
    """CA3. Rechaza todo lo demás, incluidos `curated/`, `.github/`, renombrados y rutas con
    `..`."""
    assert _barrera([entrada]) == 1


def test_ca3_rechaza_un_renombrado_con_su_ruta_de_origen() -> None:
    """CA3. Un renombrado en `-z` trae dos entradas: la segunda, sin marca, también falla."""
    assert (
        _barrera(["R  site/datos/candidatos/28044.geojson", "site/datos/candidatos/28043.geojson"])
        == 1
    )


def test_ca3_una_mala_entre_buenas_rechaza_todo_y_sin_entradas_pasa() -> None:
    """CA3. Una sola ruta mala entre varias buenas rechaza el conjunto; sin entradas no hay nada
    que rechazar."""
    assert _barrera([" M site/datos/indice.json", " M curated/x.json"]) == 1
    assert _barrera(["site/datos/indice.json", "curated/x.json"], "--rutas") == 1
    assert _barrera([]) == 0


def test_ca3_no_imprime_la_ruta_rechazada() -> None:
    """CA3. El texto de rechazo es fijo: no repite la ruta."""
    proceso = subprocess.run(
        ["bash", str(RUTAS), "--rutas"],
        input=b"curated/secreto-28043.json\0",
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert proceso.returncode == 1
    assert b"secreto" not in proceso.stdout + proceso.stderr


# --- CA4: abrir-pr --------------------------------------------------------------------------

GH_FALSO = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
todo="$*"
case "$todo" in
  "api repos/"*"/git/ref/heads/"*)
    if [ -n "${REF_SHA:-}" ]; then echo "$REF_SHA"; else echo "Not Found" >&2; exit 1; fi ;;
  "api repos/"*"/git/blobs"*) cat > /dev/null; echo blobsha ;;
  "api repos/"*"/git/trees"*) cat > "$GH_ARBOL_ENTRADA"; echo "${ARBOL_NUEVO:-arbolnuevo}" ;;
  "api repos/"*"/git/commits/"*)
    case "$todo" in
      *"/git/commits/${REF_SHA:-sin-rama} "*) echo "${ARBOL_CABEZA:-arbolviejo}" ;;
      *) echo basetree ;;
    esac ;;
  "api repos/"*"/git/commits "*) cat > "$GH_COMMIT_ENTRADA"; echo commitnuevo ;;
  "api -X "*) : ;;
  "api repos/"*"/commits/"*) echo "${AUTOR:-}" ;;
  "pr list"*) echo "${PR_ABIERTA:-}" ;;
  "pr edit"*|"pr create"*) : ;;
  *) echo "gh falso: orden inesperada: $todo" >&2; exit 99 ;;
esac
"""


def _preparar_descarga(
    tmp_path: Path, ficheros: dict[str, str], borrados: list[str], cuerpo: str
) -> Path:
    temp = tmp_path / "temp"
    raiz = temp / "republicacion"
    (raiz / "ficheros").mkdir(parents=True, exist_ok=True)
    (raiz / "cuerpo.md").write_text(cuerpo, encoding="utf-8")
    (raiz / "borrados.txt").write_text("".join(b + "\n" for b in borrados), encoding="utf-8")
    for ruta, contenido in ficheros.items():
        destino = raiz / "ficheros" / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")
    scripts = tmp_path / "w" / "privado" / ".github" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy(RUTAS, scripts / RUTAS.name)
    return temp


def _ejecutar_abrir_pr(
    tmp_path: Path,
    ficheros: dict[str, str],
    borrados: list[str] | None = None,
    **entorno: str,
) -> tuple[int, str, str, Path]:
    """Ejecuta el guion del paso `publicar` con un `gh` falso. Devuelve código, llamadas a `gh`,
    `GITHUB_OUTPUT` y la entrada que recibió la creación del árbol."""
    temp = _preparar_descarga(tmp_path, ficheros, borrados or [], "Republicación.\n")
    bin_ = _bin_con(tmp_path, gh=GH_FALSO)
    registro = tmp_path / "gh.log"
    registro.write_text("", encoding="utf-8")
    salida = tmp_path / "output.txt"
    salida.write_text("", encoding="utf-8")
    arbol = tmp_path / "arbol-entrada.json"
    arbol.write_text("", encoding="utf-8")
    proceso = _correr(
        _paso("abrir-pr", "publicar")["run"],
        tmp_path / "w",
        {
            "RUNNER_TEMP": str(temp),
            "GITHUB_OUTPUT": str(salida),
            "GH_LOG": str(registro),
            "GH_ARBOL_ENTRADA": str(arbol),
            "GH_COMMIT_ENTRADA": str(tmp_path / "commit-entrada.json"),
            "GH_TOKEN": "falso",
            "APP_SLUG": "decisiones-app",
            "COMMIT": COMMIT,
            "REPO": "murcialito/paso-comun",
            "RAMA": "republicacion-decisiones",
            **entorno,
        },
        bin_,
    )
    return (
        proceso.returncode,
        registro.read_text(encoding="utf-8"),
        salida.read_text(encoding="utf-8"),
        arbol,
    )


UN_FICHERO = {"site/datos/discrepancias/28043.geojson": '{"a": 1}\n'}


@CON_JQ
def test_ca4_con_cabeza_ajena_no_toca_nada(tmp_path: Path) -> None:
    """CA4. La rama `republicacion-decisiones` solo se mueve si su cabeza es del bot de la App;
    con una cabeza ajena, fase `rama_ajena` sin tocar nada."""
    codigo, registro, salida, _ = _ejecutar_abrir_pr(
        tmp_path, UN_FICHERO, REF_SHA="b" * 40, AUTOR="alguien"
    )
    assert codigo == 1
    assert "fase=rama_ajena" in salida
    assert "git/blobs" not in registro
    assert "-X" not in registro
    assert "pr " not in registro


@CON_JQ
def test_ca4_un_commit_sobre_el_commit_usado_con_borrados_sha_null(tmp_path: Path) -> None:
    """CA4. Un commit por pasada sobre el commit usado (`base_tree` = su árbol), los borrados con
    `sha: null`; con la cabeza de la App mueve la referencia con `PATCH … force=true`."""
    codigo, registro, _, arbol = _ejecutar_abrir_pr(
        tmp_path,
        UN_FICHERO,
        borrados=["site/datos/candidatos/28043.geojson"],
        REF_SHA="b" * 40,
        AUTOR="decisiones-app[bot]",
    )
    assert codigo == 0, registro
    assert f"api repos/murcialito/paso-comun/git/commits/{COMMIT} " in registro
    entrada = __import__("json").loads(arbol.read_text(encoding="utf-8"))
    assert entrada["base_tree"] == "basetree"
    por_ruta = {e["path"]: e for e in entrada["tree"]}
    assert por_ruta["site/datos/candidatos/28043.geojson"]["sha"] is None
    assert por_ruta["site/datos/discrepancias/28043.geojson"]["sha"] == "blobsha"
    commit = __import__("json").loads((tmp_path / "commit-entrada.json").read_text())
    assert commit["parents"] == [COMMIT]
    assert commit["message"] == "Republicación tras decisiones (automático)"
    assert (
        "-X PATCH repos/murcialito/paso-comun/git/refs/heads/republicacion-decisiones" in registro
    )
    assert "force=true" in registro
    assert "-X POST" not in registro


@CON_JQ
def test_ca4_solo_borrados_tambien_publica(tmp_path: Path) -> None:
    """CA4. Con solo borrados (sin ficheros) también se crea el commit."""
    codigo, registro, _, _ = _ejecutar_abrir_pr(
        tmp_path, {}, borrados=["site/datos/candidatos/28043.geojson"]
    )
    assert codigo == 0, registro
    assert "-X POST repos/murcialito/paso-comun/git/refs" in registro


@CON_JQ
def test_ca4_sin_rama_la_crea_y_con_el_mismo_arbol_no_la_mueve(tmp_path: Path) -> None:
    """CA4. Sin la rama, crea la referencia; con el mismo árbol en la cabeza no la mueve."""
    codigo, registro, _, _ = _ejecutar_abrir_pr(tmp_path, UN_FICHERO)
    assert codigo == 0, registro
    assert "-X POST repos/murcialito/paso-comun/git/refs" in registro
    assert "-X PATCH" not in registro
    codigo, registro, _, _ = _ejecutar_abrir_pr(
        tmp_path / "otra",
        UN_FICHERO,
        REF_SHA="b" * 40,
        AUTOR="decisiones-app[bot]",
        ARBOL_NUEVO="igual",
        ARBOL_CABEZA="igual",
    )
    assert codigo == 0, registro
    assert "-X" not in registro


@CON_JQ
def test_ca4_una_sola_pr_se_edita_o_se_crea_sin_fusionar(tmp_path: Path) -> None:
    """CA4. Una sola PR «Republicación tras decisiones»: con una abierta se edita; sin ella se
    crea contra `main`. Nunca se fusiona."""
    codigo, registro, _, _ = _ejecutar_abrir_pr(tmp_path, UN_FICHERO, PR_ABIERTA="7")
    assert codigo == 0, registro
    assert "pr edit 7 " in registro and "pr create" not in registro
    codigo, registro, _, _ = _ejecutar_abrir_pr(tmp_path / "otra", UN_FICHERO)
    assert codigo == 0, registro
    assert "--base main --head republicacion-decisiones" in registro
    assert "--title Republicación tras decisiones " in registro
    assert "pr edit" not in registro and "merge" not in registro


@CON_JQ
def test_ca4_sin_nada_no_llama_a_gh(tmp_path: Path) -> None:
    """CA4. Sin ficheros ni borrados no se toca nada (ni siquiera se llama a `gh`)."""
    codigo, registro, _, _ = _ejecutar_abrir_pr(tmp_path, {})
    assert codigo == 0
    assert registro == ""


def _barrera_descargada(
    tmp_path: Path, ficheros: dict[str, str], borrados: list[str], cuerpo: str
) -> int:
    temp = _preparar_descarga(tmp_path, ficheros, borrados, cuerpo)
    salida = tmp_path / "output.txt"
    salida.write_text("", encoding="utf-8")
    return _correr(
        _paso("abrir-pr", "barrera")["run"],
        tmp_path / "w",
        {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(salida)},
    ).returncode


@CON_JQ
def test_ca4_la_barrera_sobre_lo_descargado(tmp_path: Path) -> None:
    """CA4. Barrera sobre lo descargado: rutas, JSON válido, ≤ 3.000.000 bytes y cuerpo sin `@` ni
    forma de referencia catastral."""
    bueno = "Republicación.\n"
    assert _barrera_descargada(tmp_path / "a", UN_FICHERO, [], bueno) == 0
    assert _barrera_descargada(tmp_path / "b", {"curated/campo/28043/a.json": "{}"}, [], bueno) == 1
    assert _barrera_descargada(tmp_path / "c", UN_FICHERO, ["site/datos/indice.json"], bueno) == 1
    malo = {"site/datos/discrepancias/28043.geojson": "no es json"}
    assert _barrera_descargada(tmp_path / "d", malo, [], bueno) == 1
    grande = {"site/datos/discrepancias/28043.geojson": '"' + "x" * 3_000_001 + '"'}
    assert _barrera_descargada(tmp_path / "e", grande, [], bueno) == 1
    justo = {"site/datos/discrepancias/28043.geojson": '"' + "x" * 2_999_990 + '"'}
    assert _barrera_descargada(tmp_path / "f", justo, [], bueno) == 0
    assert _barrera_descargada(tmp_path / "g", UN_FICHERO, [], "hola @alguien\n") == 1
    assert _barrera_descargada(tmp_path / "h", UN_FICHERO, [], "ref 1234567VK1234N0001AA\n") == 1


def test_ca4_la_barrera_del_cuerpo_usa_la_misma_regex_de_referencia_catastral() -> None:
    """CA4 (cuerpo). El `grep -E` de la plantilla es la misma regex que
    `CADASTRAL_REFERENCE_RE` del dominio, y el cuerpo no puede llevar `@`."""
    barrera = _paso("abrir-pr", "barrera")["run"]
    patron = re.search(r"grep -Eq '([^']+)' \"\$raiz/cuerpo.md\"", barrera)
    assert patron is not None
    del_dominio = CADASTRAL_REFERENCE_RE.pattern.replace(r"\d", "[0-9]").replace("(?:", "(")
    assert patron.group(1) == del_dominio
    assert "grep -q '@'" in barrera
    assert "3000000" in barrera and "jq -e ." in barrera
    assert "comprobar-rutas-republicacion.sh --rutas" in barrera
    assert "comprobar-rutas-republicacion.sh --borrados" in barrera


# --- CA5: avisar ----------------------------------------------------------------------------

GH_AVISOS = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
case "$*" in
  "issue list"*) echo "${ABIERTAS:-}" ;;
  "issue create"*) cp "${@: -1}" "$GH_CUERPO" ;;
  "issue close"*) : ;;
  *) echo "gh falso: orden inesperada: $*" >&2; exit 99 ;;
esac
"""


def _avisar(tmp_path: Path, **entorno: str) -> tuple[int, str, str]:
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    bin_ = _bin_con(tmp_path, gh=GH_AVISOS)
    registro = tmp_path / "gh.log"
    registro.write_text("", encoding="utf-8")
    cuerpo = tmp_path / "cuerpo-aviso.md"
    cuerpo.write_text("", encoding="utf-8")
    base = {
        "CLAVE": "success",
        "REPUBLICAR": "success",
        "ABRIR": "success",
        "FALLOS": "",
        "FALLIDOS": "",
        "FASE": "",
        "RUN_URL": "https://example.test/run/1",
        "RUNNER_TEMP": str(temp),
        "GITHUB_REPOSITORY": "x/privado",
        "GH_LOG": str(registro),
        "GH_CUERPO": str(cuerpo),
        "GH_TOKEN": "falso",
    }
    proceso = _correr(
        _pasos("avisar")[0]["run"],
        tmp_path,
        {**base, **entorno},
        bin_,
    )
    return (
        proceso.returncode,
        registro.read_text(encoding="utf-8"),
        cuerpo.read_text(encoding="utf-8"),
    )


@pytest.mark.parametrize(
    ("fase", "fragmento"),
    [
        ("clave", "No se ha republicado nada"),
        ("sincronizacion", "datos-privados sincronizar"),
        ("republicacion", "no ha escrito su resumen"),
        ("rutas", "fuera de las rutas permitidas"),
        ("rama_ajena", "republicacion-decisiones"),
        ("pr", "GitHub App sigue instalada"),
    ],
)
def test_ca5_texto_fijo_por_fase(tmp_path: Path, fase: str, fragmento: str) -> None:
    """CA5. `avisar` abre una issue con la etiqueta `republicar-decisiones` y texto fijo por fase
    (`clave`, `sincronizacion`, `republicacion`, `rutas`, `rama_ajena`, `pr`)."""
    codigo, registro, cuerpo = _avisar(tmp_path, REPUBLICAR="failure", FASE=fase)
    assert codigo == 0
    assert "--label republicar-decisiones" in registro
    assert f"fase «{fase}»" in cuerpo
    assert fragmento in cuerpo
    assert "https://example.test/run/1" in cuerpo


def test_ca5_fallo_en_la_clave_avisa(tmp_path: Path) -> None:
    """CA5. Un fallo del job `clave` también abre aviso."""
    codigo, registro, cuerpo = _avisar(tmp_path, CLAVE="failure", FASE="clave")
    assert codigo == 0
    assert "issue create" in registro
    assert "fase «clave»" in cuerpo


def test_ca5_parcial_lista_los_ine_validados_y_da_la_pista(tmp_path: Path) -> None:
    """CA5. `republicacion_parcial` lleva los INE fallidos validados a cinco dígitos y la pista de
    subir la entrada o fusionar la PR de publicación."""
    codigo, _, cuerpo = _avisar(
        tmp_path, FALLOS="si", FALLIDOS="28043 abc 2804 28001 x;rm -rf /", FASE="republicacion"
    )
    assert codigo == 0
    assert "fase «republicacion_parcial»" in cuerpo
    assert "28043, 28001" in cuerpo
    assert "abc" not in cuerpo and "2804," not in cuerpo and "rm -rf" not in cuerpo
    assert "datos-privados subir-entrada-publicacion" in cuerpo
    assert "fusiona la PR de publicación pendiente" in cuerpo


def test_ca5_un_aviso_abierto_no_se_duplica_y_se_cierra_al_recuperar(tmp_path: Path) -> None:
    """CA5. Con un aviso abierto no se abre otro; en la siguiente pasada correcta se cierra
    sola."""
    codigo, registro, _ = _avisar(tmp_path, REPUBLICAR="failure", FASE="rutas", ABIERTAS="3")
    assert codigo == 0 and "issue create" not in registro
    codigo, registro, _ = _avisar(tmp_path / "ok", ABIERTAS="3")
    assert codigo == 0
    assert "issue close 3 " in registro
    assert "issue create" not in registro


def test_ca5_nunca_vuelca_la_salida_de_un_comando() -> None:
    """CA5. `avisar` no usa entradas de salida de comandos: solo resultados de jobs, la fase, los
    INE validados y la URL de la ejecución."""
    run = _pasos("avisar")[0]["run"]
    assert "needs." not in run
    entorno = _pasos("avisar")[0]["env"]
    assert set(entorno) == {
        "CLAVE",
        "REPUBLICAR",
        "ABRIR",
        "FALLOS",
        "FALLIDOS",
        "FASE",
        "RUN_URL",
    }
    assert "^[0-9]{5}$" in run


# --- CA6 ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "prohibido", ["republicar-decisiones", "paso-comun-datos", "DECISIONES_APP"]
)
def test_ca6_ningun_fichero_de_github_del_publico_lo_nombra(prohibido: str) -> None:
    """CA6. Ningún fichero de `.github/` del público nombra `republicar-decisiones`,
    `paso-comun-datos` ni `DECISIONES_APP`."""
    ficheros = [p for p in (ROOT / ".github").rglob("*") if p.is_file()]
    assert ficheros
    assert WORKFLOWS_PUBLICOS.is_dir()
    for fichero in ficheros:
        assert prohibido not in fichero.read_text(encoding="utf-8", errors="replace"), fichero


# --- CA7 ------------------------------------------------------------------------------------


def test_ca7_runbook_documenta_la_republicacion() -> None:
    """CA7. `docs/runbook-backoffice.md` tiene la sección «Republicación tras decisiones»:
    copiar plantilla y script, etiqueta y qué hacer con cada aviso."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    assert "### Republicación tras decisiones" in runbook
    apartado = runbook.split("### Republicación tras decisiones", 1)[1]
    apartado = re.split(r"\n#{2,3} ", apartado, maxsplit=1)[0]
    for termino in (
        "republicar-decisiones.yml",
        "comprobar-rutas-republicacion.sh",
        "republicar-decisiones",
        "republicacion-decisiones",
        "DECISIONES_APP_ID",
        "subir-entrada-publicacion",
        "forzar",
        "clave",
        "sincronizacion",
        "republicacion_parcial",
        "rutas",
        "rama_ajena",
        "pr",
    ):
        assert termino in apartado, termino


def test_ca7_comandos_claude_y_adrs_lo_recogen() -> None:
    """CA7. `docs/comandos.md`, `CLAUDE.md` y las notas de enmienda de ADR 0122 §2 y ADR 0127 §6
    nombran el workflow `republicar-decisiones`."""
    assert "republicar-decisiones.yml" in (ROOT / "docs" / "comandos.md").read_text(
        encoding="utf-8"
    )
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "workflow `republicar-decisiones` del privado" in claude
    for patron in ("0122-*.md", "0127-*.md"):
        adr = next((ROOT / "docs" / "adr").glob(patron)).read_text(encoding="utf-8")
        assert "Enmienda de #832" in adr and "republicar-decisiones" in adr, patron


# --- CA8 ------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("REPUBLICAR_DECISIONES_PASADA_REAL") != "si",
    reason="pendiente-local: primera pasada real en el repo privado (runbook §10)",
)
def test_ca8_primera_pasada_real_sin_cambios_en_todos_los_municipios() -> None:
    """CA8 [pasada real, `pendiente-local`]. Primera ejecución en el privado con las entradas
    subidas y `main` al día: `sin cambios` en todos los municipios (Linux y macOS escriben los
    mismos bytes). Aquí solo se verifica que el runbook trae la fila anotada."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    seccion = runbook.split("## 10. Registro de pruebas", 1)[1].split("## 11.", 1)[0]
    assert "republicar-decisiones" in seccion
    assert "pendiente" not in seccion.split("republicar-decisiones", 1)[1].splitlines()[0]
