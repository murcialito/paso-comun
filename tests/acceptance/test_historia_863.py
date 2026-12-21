"""Historia #863 — sondeo `schedule` de la plantilla `republicar-decisiones` (ADR 0146)."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / "docs/plantillas/paso-comun-datos/republicar-decisiones.yml"
RUNBOOK = ROOT / "docs/runbook-backoffice.md"
ADR = next((ROOT / "docs/adr").glob("0146-*.md"))


def _doc() -> dict[Any, Any]:
    doc: dict[Any, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc


def _on() -> dict[Any, Any]:
    d = _doc()
    return dict(d.get("on") or d[True])


def _paso_clave() -> str:
    pasos = _doc()["jobs"]["clave"]["steps"]
    return str(next(p["run"] for p in pasos if p.get("id") == "clave"))


def test_ca1_on_con_schedule_de_cuatro_cron() -> None:
    """Conserva sus disparos y añade un schedule de 4 cron diarios sin minuto :00."""
    on = _on()
    assert {"workflow_run", "push", "workflow_dispatch", "schedule"} <= set(on)
    crons = [c["cron"] for c in on["schedule"]]
    assert crons == ["41 3,9,15,21 * * *"]
    assert len(crons[0].split()[2 - 1].split(",")) == 4
    assert not crons[0].startswith("0 ")


def test_ca2_sondeo_compara_solo_entradas() -> None:
    """En un schedule solo comparan los hashes de entradas (campos 2-4 y 8-9)."""
    run = _paso_clave()
    assert 'EVENTO" = schedule' in run
    assert "cut -d' ' -f2-4,8-9" in run
    assert '[ "$clave" = "$previa" ]' in run  # los demás eventos, clave completa


@pytest.mark.skipif(shutil.which("bash") is None, reason="requiere bash")
@pytest.mark.parametrize(
    ("nueva", "previa", "esperado"),
    [
        ("c2 a b c x y z d e", "c1 a b c x y z d e", "no"),  # solo commit
        ("c1 a b c x y2 z d e", "c1 a b c x y z d e", "no"),  # solo site/datos
        ("c1 a b2 c x y z d e", "c1 a b c x y z d e", "si"),  # indicios cambia
        ("c1 a b c x y z d e2", "c1 a b c x y z d e", "si"),  # catálogo cambia
        ("c1 a b c x y z d e", "", "si"),  # sin intento previo
    ],
)
def test_ca3_trabajo_segun_hashes(nueva: str, previa: str, esperado: str) -> None:
    """Sin último intento o con otro hash de entrada, trabajo=si; si no, trabajo=no."""
    run = _paso_clave()
    m = re.search(r'elif \[ "\$EVENTO" = schedule \].*?trabajo=no\n', run, re.S)
    assert m
    bloque = m.group(0)
    script = f'clave="{nueva}"; previa="{previa}"; EVENTO=schedule; trabajo=si\n' + (
        "if false; then :\n" + bloque + "fi\necho $trabajo"
    )
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
    assert out.stdout.strip().splitlines()[-1] == esperado


def test_ca4_sondeo_sin_trabajo_solo_ejecuta_clave() -> None:
    """Los demás jobs dependen de trabajo == 'si'; clave no usa uv ni credenciales."""
    d = _doc()
    for nombre in ("republicar", "abrir-pr", "registrar", "avisar"):
        assert "needs" in d["jobs"][nombre]
    assert "trabajo == 'si'" in d["jobs"]["republicar"]["if"]
    assert "uv" not in _paso_clave().split()
    assert d["jobs"]["clave"]["permissions"] == {"contents": "read"}


def test_ca5_concurrency_sin_cancelar() -> None:
    """concurrency republicar-decisiones con cancel-in-progress false."""
    c = _doc()["concurrency"]
    assert c == {"group": "republicar-decisiones", "cancel-in-progress": False}


def test_ca6_runbook_y_adr_recogen_el_sondeo() -> None:
    """Runbook y ADR 0146 recogen sondeo, clave reducida, cadencia y minutos."""
    for f in (RUNBOOK, ADR):
        t = f.read_text(encoding="utf-8")
        assert "#863" in t
        assert "41 3,9,15,21 * * *" in t
        assert "120 min/mes" in t
        assert "1 min" in t
