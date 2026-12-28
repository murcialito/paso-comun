"""Historia #990 — los indicios del lote 1 llegan al backoffice para revisarlos (hija 4 de #970).

Solo la parte de código (CA1, CA3 estático, esqueleto de CA4). CA2 (integración con datos reales,
subida al privado y despliegue) la hace la sesión local del fundador.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import re
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain import scope
from parcel_intel.domain.scope import ScopeStage

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
LOTE_INES = ("28040", "28147", "28091")


def test_ca1_lote_1_en_revision_con_fecha_y_donde_consta() -> None:
    """CA1. Dado el lote, cuando se revisa el ámbito, entonces `SCOPE_BATCHES` tiene `lote-1` en `revision`, con la fecha y «dónde consta» de la decisión, en una PR que fusiona el fundador."""
    batch = scope.scope_batch("lote-1")
    assert batch.stage is ScopeStage.REVIEW
    assert batch.decided_on == date(2026, 12, 25)
    assert batch.decision == "decisión del fundador en sesión local, historia #990"
    assert scope.review_batch_ids() == ("lote-1",)
    assert scope.review_batch_codes("lote-1") == LOTE_INES
    assert not set(LOTE_INES) & set(scope.published_codes())


# Desde el cierre de tanda (ADR 0179, #1081) las decisiones del lote llegan a `curated/` antes de
# publicarse: solo en `curated/indicios/<ine>/{revisiones,traslados}/` y `curated/campo/<ine>/`.
CLOSURE_PATH = re.compile(
    r"^curated/(indicios/[0-9]{5}(/(revisiones|traslados)(/.*)?)?|campo/[0-9]{5}(/.*)?)$"
)


def test_ca3_ningun_fichero_publicado_lleva_un_ine_del_lote() -> None:
    """CA3. Dado el lote en el despliegue, cuando se comprueban el repo y las salidas, entonces ningún fichero de `site/` ni de `curated/` lleva en la ruta un INE del lote, y `site/datos/indice.json` sigue con los 7 municipios."""
    for folder in ("site", "curated"):
        for path in (ROOT / folder).rglob("*"):
            relative = path.relative_to(ROOT).as_posix()
            if folder == "curated" and CLOSURE_PATH.match(relative):
                continue
            assert not any(ine in relative for ine in LOTE_INES), relative
    index = json.loads((ROOT / "site" / "datos" / "indice.json").read_text("utf-8"))
    municipios = index["municipios"] if isinstance(index, dict) else index
    codes = {m.get("ine") or m.get("ine_code") or m.get("codigo") for m in municipios}
    assert codes == set(scope.published_codes())
    assert len(codes) == 7


def test_ca4_los_registros_tienen_el_hueco_del_despliegue() -> None:
    """CA4. Dada la documentación, cuando se termina, entonces el registro de despliegues de `docs/runbook-backoffice.md` y `docs/informes/lote-1.md` recogen la fecha y los recuentos (sin ids de indicio ni referencias)."""
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text("utf-8")
    report = (ROOT / "docs" / "informes" / "lote-1.md").read_text("utf-8")
    assert "historia #990" in runbook
    assert "## 7. Despliegue en el backoffice (historia #990)" in report
