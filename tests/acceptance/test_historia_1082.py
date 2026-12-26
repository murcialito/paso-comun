"""Historia #1082 (hija 5 de #1077, ADR 0179 §6): modo de cierre de tanda en la plantilla del
workflow `exportar-decisiones` del repo privado y en la barrera de rutas.

Comprobaciones estáticas sobre `docs/plantillas/paso-comun-datos/` y `bash` para la barrera.
Sin red y sin credenciales. Además, la ruta `STALE_FINAL` de `cerrar-tanda` (revisor de #1087)
la fuerza `tests/application/test_close_tanda.py`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PLANTILLAS = ROOT / "docs" / "plantillas" / "paso-comun-datos"
WORKFLOW = PLANTILLAS / "exportar-decisiones.yml"
RUTAS = PLANTILLAS / "comprobar-rutas-decisiones.sh"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
TRASLADO = "curated/indicios/28043/traslados/2027-01-20-discrepancia_trazados@5.json"

# sha256 (16 primeros hex) del `run` de cada paso del modo normal tal como era antes de #1082.
PASOS_NORMALES = {
    ("exportar", "estado"): "77b6146120cc26d8",
    ("exportar", "exportacion"): "885864f35af16229",
    ("exportar", "clave"): "293275f96c00df98",
    ("importar", "sincronizacion"): "9722cbbe2de9264d",
    ("importar", "revisables"): "f73363e26ce5e10f",
    ("importar", "paquetes_franjas"): "b625c05e0368b5c0",
    ("importar", "importacion"): "4da3ab3b8d8db01a",
    ("importar", "comprobacion"): "3116b00e994bdd1b",
    ("importar", "cuerpo"): "2d41cc91a167d4c1",
    ("abrir-pr", "publicar"): "ce9e170d7b75d8c9",
}


def _doc() -> dict[Any, Any]:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    return doc


def _pasos(job: str) -> list[dict[str, Any]]:
    return list(_doc()["jobs"][job]["steps"])


def _paso(job: str, id_: str) -> dict[str, Any]:
    return next(p for p in _pasos(job) if p.get("id") == id_)


def _barrera(entradas: list[str], *args: str) -> int:
    datos = b"".join(e.encode() + b"\0" for e in entradas)
    return subprocess.run(
        ["bash", str(RUTAS), *args], input=datos, capture_output=True, check=False, timeout=30
    ).returncode


def test_ca1_entrada_cerrar_tanda_y_modo_normal_intacto() -> None:
    """CA1. `workflow_dispatch` con la entrada `cerrar_tanda`. Vacía, el workflow hace exactamente lo de hoy (test de plantilla que compara los pasos del modo normal)."""
    doc = _doc()
    entrada = doc[True]["workflow_dispatch"]["inputs"]["cerrar_tanda"]
    assert entrada["type"] == "string" and entrada["default"] == ""
    assert doc[True]["schedule"] == [{"cron": "41 */6 * * *"}]
    for (job, id_), huella in PASOS_NORMALES.items():
        paso = _paso(job, id_)
        assert hashlib.sha256(paso["run"].encode()).hexdigest()[:16] == huella, (job, id_)
    # Los pasos propios del modo normal solo corren con la entrada vacía.
    for job, id_ in [
        ("exportar", "estado"),
        ("exportar", "exportacion"),
        ("importar", "sincronizacion"),
        ("importar", "revisables"),
        ("importar", "paquetes_franjas"),
        ("importar", "importacion"),
        ("importar", "comprobacion"),
    ]:
        assert "cierre == ''" in _paso(job, id_)["if"], (job, id_)
    assert "cierre == ''" in _paso("importar", "cuerpo")["if"]
    # La entrada se valida con la regex del id de tanda antes de usarla.
    modo = _paso("exportar", "modo")
    assert modo["env"]["CERRAR_TANDA"] == "${{ inputs.cerrar_tanda }}"
    assert "^[a-z0-9][a-z0-9-]{0,63}$" in modo["run"]
    # Sin cierre, la clave del intento se registra como siempre; con cierre, no.
    registrar = _doc()["jobs"]["registrar"]["if"]
    assert "cierre == ''" in registrar


def test_ca2_exporta_solo_las_raices_de_la_tanda() -> None:
    """CA2. Con `cerrar_tanda=<id>`, el job `exportar` toma `municipios_revision` de `estado/backoffice.json`, comprueba que coinciden con los municipios de la tanda (falla con texto fijo si no) y descarga, por INE, `/api/indicios/exportar?raices_tanda=1` y `/api/campo/exportar?raices_tanda=1`. No exporta nada más en esa ejecución."""
    estado = _paso("exportar", "cierre_estado")
    assert estado["if"] == "steps.modo.outputs.cierre != ''"
    assert "municipios_revision" in estado["run"]
    assert "municipios_revision" not in _paso("exportar", "estado")["run"]
    exportacion = _paso("exportar", "cierre_exportacion")
    assert exportacion["if"] == "steps.modo.outputs.cierre != ''"
    run = exportacion["run"]
    assert "raices_tanda=1" in run
    assert "descargar /api/indicios/exportar exportacion_indicios@1 exportacion_indicios" in run
    assert "descargar /api/campo/exportar exportacion_campo@1 exportacion_campo" in run
    assert "/api/exportar" not in run and "franjas" not in run
    assert run.count("descargar /api/") == 2
    # La comprobación contra los municipios de la tanda (tabla del ámbito, en el público) corre en
    # `importar` antes de cerrar y falla con texto fijo.
    tanda = _paso("importar", "tanda_cierre")
    assert "batch_codes" in tanda["run"]
    assert (
        "Los municipios en revisión de estado/backoffice.json no son los de la tanda."
        in tanda["run"]
    )
    pasos = [p.get("id") for p in _pasos("importar")]
    assert pasos.index("tanda_cierre") < pasos.index("cierre")
    # Sin secretos nuevos: solo los dos del service token, y solo en `exportar`.
    texto = WORKFLOW.read_text(encoding="utf-8")
    assert set(re.findall(r"secrets\.([A-Z_]+)", texto)) == {
        "BACKOFFICE_EXPORTAR_CLIENT_ID",
        "BACKOFFICE_EXPORTAR_CLIENT_SECRET",
        "DECISIONES_APP_ID",
        "DECISIONES_APP_PRIVATE_KEY",
    }
    assert set(re.findall(r"vars\.([A-Z_]+)", texto)) == {"BACKOFFICE_URL"}


def test_ca3_importar_sincroniza_y_cierra_la_tanda() -> None:
    """CA3. El job `importar` sincroniza `backoffice_paquetes_revision` (la vigente y `--sustituidas data/derived/backoffice/paquetes_indicios_revision_sustituidas`) y ejecuta `cerrar-tanda --tanda <id> --exportaciones <dir>`. Si sale con 1, no se abre PR y la issue de fallo lleva el texto fijo de la fase."""
    sinc = _paso("importar", "sincronizacion_cierre")["run"]
    assert "--fuente backoffice_paquetes_revision\n" in sinc + "\n"
    # `--sustituidas` es relativa a `--datos` (data): da data/derived/backoffice/…_sustituidas.
    assert "--sustituidas derived/backoffice/paquetes_indicios_revision_sustituidas" in sinc
    cierre = _paso("importar", "cierre")
    assert 'cerrar-tanda --tanda "$TANDA"' in cierre["run"]
    assert '--exportaciones "$RUNNER_TEMP/exportaciones"' in cierre["run"]
    assert 'if [ "$codigo" -ne 0 ]; then\n  exit 1' in cierre["run"]
    # Fallo del paso: el job falla, abrir-pr no corre (`cambia` no se escribe) y avisar usa la fase.
    importar = _doc()["jobs"]["importar"]
    assert "steps.cierre.outputs.fase" in importar["outputs"]["fase"]
    assert _doc()["jobs"]["abrir-pr"]["if"] == "needs.importar.outputs.cambia == 'true'"
    texto = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(
        r"^\s+cierre\) texto='No se ha abierto ninguna PR ni se ha escrito nada\.",
        texto,
        re.MULTILINE,
    )
    assert re.search(r"^\s+cierre_estado\) texto=", texto, re.MULTILINE)
    assert re.search(r"^\s+sincronizacion_cierre\) texto=", texto, re.MULTILINE)


@pytest.mark.parametrize("marca", ["?? "])
def test_ca4_cierre_admite_los_traslados_nuevos_de_los_ine_de_la_tanda(marca: str) -> None:
    """CA4. La barrera de rutas, en modo cierre, admite además ficheros nuevos (`?? `) `^curated/indicios/[0-9]{5}/traslados/[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9_.@-]+\\.json$` de los INE de la tanda, y nada más. En modo normal no cambia. Test de la barrera con casos positivos y negativos."""
    assert _barrera([marca + TRASLADO], "--cierre", "28043") == 0
    assert _barrera([marca + TRASLADO], "--cierre", "28001", "28043") == 0
    assert _barrera([TRASLADO], "--rutas", "--cierre", "28043") == 0
    # Con lo que ya admitía, a la vez.
    assert (
        _barrera(
            [
                marca + TRASLADO,
                " M curated/campo/28043/ana-1.json",
                "?? curated/indicios/28043/revisiones/ana-1.json",
            ],
            "--cierre",
            "28043",
        )
        == 0
    )


@pytest.mark.parametrize(
    "entrada",
    [
        " M " + TRASLADO,  # un traslado existente no se edita
        "?? curated/indicios/28044/traslados/2027-01-20-a.json",  # INE que no es de la tanda
        "?? curated/indicios/2804/traslados/2027-01-20-a.json",
        "?? curated/indicios/28043/traslados/20270120-a.json",
        "?? curated/indicios/28043/traslados/2027-01-20-.json",
        "?? curated/indicios/28043/traslados/2027-01-20-a.json.bak",
        "?? curated/indicios/28043/traslados/2027-01-20-a b.json",
        "?? curated/indicios/28043/traslados/sub/2027-01-20-a.json",
        "?? curated/indicios/28043/traslados/../2027-01-20-a.json",
        "?? curated/campo/28043/traslados/2027-01-20-a.json",
        "?? curated/candidatos/28043/traslados/2027-01-20-a.json",
        "?? curated/indicios/28043/otros/2027-01-20-a.json",
        "D  " + TRASLADO,
        "R  " + TRASLADO,
        "A  " + TRASLADO,
        TRASLADO,
    ],
)
def test_ca4_cierre_rechaza_lo_demas(entrada: str) -> None:
    """CA4 (negativos). Solo ficheros nuevos de los INE de la tanda, con esa forma y nada más."""
    assert _barrera([entrada], "--cierre", "28043") == 1


def test_ca4_en_modo_normal_la_barrera_no_cambia() -> None:
    """CA4. En modo normal no cambia: un traslado se rechaza, también en `--rutas`."""
    assert _barrera(["?? " + TRASLADO]) == 1
    assert _barrera([TRASLADO], "--rutas") == 1
    assert _barrera(["?? curated/campo/28043/a.json"]) == 0
    assert _barrera([]) == 0


@pytest.mark.parametrize(
    "argumentos",
    [("--cierre",), ("--cierre", "2804"), ("--cierre", "28043", "x"), ("--otra",), ("28043",)],
)
def test_ca4_argumentos_invalidos_fallan(argumentos: tuple[str, ...]) -> None:
    """CA4. `--cierre` exige INE de cinco dígitos; un argumento desconocido falla."""
    assert _barrera(["?? curated/campo/28043/a.json"], *argumentos) == 1


def test_ca4_el_workflow_pasa_los_ine_a_las_dos_barreras() -> None:
    """CA4. `importar` (git status) y `abrir-pr` (--rutas) pasan `--cierre <INE de la tanda>`."""
    assert "--cierre $REVISION" in _paso("importar", "rutas")["run"]
    barrera = _paso("abrir-pr", "barrera")
    assert "--cierre $REVISION" in barrera["run"]
    assert 'comprobar-rutas-decisiones.sh --rutas "${cierre[@]}"' in barrera["run"]
    assert barrera["env"]["REVISION"] == "${{ needs.exportar.outputs.revision }}"


def test_ca5_la_pr_la_abre_la_app_con_un_cuerpo_sin_ids() -> None:
    """CA5. La PR la abre la GitHub App (ADR 0127) con el cuerpo de `cuerpo-pr-decisiones` y los recuentos de `cerrar-tanda`, sin ids. La fusiona el fundador."""
    cuerpo = _paso("importar", "cuerpo_cierre")
    assert "cierre != ''" in cuerpo["if"]
    run = cuerpo["run"]
    # Solo las líneas de recuentos por municipio: nunca la del fichero escrito (lleva un `@`).
    assert "grep -E '^[0-9]{5}: '" in run
    assert "escrito curated" not in run and "traslados/" not in run
    # La rama y la PR, las mismas que en modo normal, con la barrera del cuerpo (sin `@`, sin refs).
    publicar = _paso("abrir-pr", "publicar")["run"]
    assert "gh pr create" in publicar and "gh pr merge" not in publicar
    barrera = _paso("abrir-pr", "barrera")["run"]
    assert "El cuerpo de la PR lleva una arroba." in barrera
    assert not re.search(r"gh pr merge|--auto|automerge", WORKFLOW.read_text(encoding="utf-8"))
    ids = [p.get("id") for p in _pasos("importar")]
    assert ids.index("cierre") < ids.index("rutas") < ids.index("cuerpo_cierre")


def test_ca6_sin_secretos_variables_ni_permisos_nuevos_y_runbook() -> None:
    """CA6. Sin secretos, variables ni permisos nuevos. El runbook explica cómo copiar la plantilla (sesión local, solo si el fundador lo pide) y cómo lanzarla."""
    doc = _doc()
    assert doc["permissions"] == {}
    assert set(doc["jobs"]) == {"exportar", "importar", "abrir-pr", "registrar", "avisar"}
    assert doc["jobs"]["exportar"]["permissions"] == {"contents": "read"}
    assert doc["jobs"]["importar"]["permissions"] == {"contents": "read"}
    assert doc["jobs"]["abrir-pr"]["permissions"] == {"contents": "read"}
    # Ni el workflow ni la barrera tocan nada de Cloudflare ni de R2.
    assert not re.search(
        r"CLOUDFLARE_API_TOKEN|\bR2\b|R2_|AWS_", WORKFLOW.read_text(encoding="utf-8")
    )
    runbook = RUNBOOK.read_text(encoding="utf-8")
    seccion = runbook.split("#### Cerrar una tanda en revisión", 1)[1].split("\n### ", 1)[0]
    assert "cerrar_tanda" in seccion
    assert "solo si el fundador" in seccion
    assert "comprobar-rutas-decisiones.sh" in seccion
    assert "Run workflow" in seccion or "workflow_dispatch" in seccion
