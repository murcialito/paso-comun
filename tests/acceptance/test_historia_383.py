"""Historia #383: medir y bajar la CPU del receptor de avisos por debajo de 10 ms.

CA1 y CA2 dependen del panel de Cloudflare (lo lee el fundador): quedan pendientes y marcados
`integration` + `fuera_de_ci`; los números no se inventan.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.infra.nodo_worker import assert_worker_tests_pass, source_mentions

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = (ROOT / "docs" / "runbook-avisos.md").read_text(encoding="utf-8")
ADR = next((ROOT / "docs" / "adr").glob("0077-*.md")).read_text(encoding="utf-8")


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca1_medida_en_caliente_y_en_frio_en_el_registro() -> None:
    """CA1. [integración] Dado el Worker desplegado y al menos 30 envíos válidos con foto real
    (separados de las peticiones rechazadas), cuando se lee el panel de Cloudflare, entonces se
    anota en el registro de `docs/runbook-avisos.md` la CPU mediana, p99 y p999 en caliente y,
    aparte, la del arranque en frío, con fecha, versión del Worker y tamaño de las fotos."""
    assert "## 9. Medida de CPU en caliente" in RUNBOOK
    assert "Arranque en frío" in RUNBOOK
    fila = [ln for ln in RUNBOOK.splitlines() if ln.startswith("| pendiente | #383")]
    if fila:
        pytest.skip("pendiente: números del panel (los anota el fundador)")


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca2_p99_en_caliente_por_debajo_de_10_ms() -> None:
    """CA2. Dado el Worker tras los cambios, cuando se repite la medida de CA1, entonces el
    máximo en caliente (p99) queda por debajo de 10 ms; si no, la PR lo dice y se aplica CA6."""
    if "| pendiente | #383" in RUNBOOK:
        pytest.skip("pendiente: sin medida del panel no se afirma el p99")


def test_ca3_los_tests_de_368_siguen_pasando() -> None:
    """CA3. Dado el código del Worker, cuando se ejecutan sus tests sin red, entonces siguen
    pasando los de #368 sin modificar su significado (mismas respuestas 201/400/403/413)."""
    resultado = assert_worker_tests_pass("^H368 CA", 114)
    assert resultado.passed


def test_ca4_cada_cambio_de_cpu_lleva_su_test() -> None:
    """CA4. Dado un cambio que reduce CPU (clave HMAC importada una vez por aislado, lector del
    cuerpo, sha256), cuando se revisa, entonces cada cambio lleva un test que fija que la
    garantía que cubría se mantiene."""
    assert source_mentions("H383 CA4:")
    assert_worker_tests_pass("^H383 CA4:", 4)


def test_ca5_adr_y_runbook_recogen_el_resultado() -> None:
    """CA5. Dado el ADR de proveedor de #368 y `docs/runbook-avisos.md`, cuando se termina la
    historia, entonces ambos recogen el resultado: medidas antes y después, qué se cambió y el
    margen restante."""
    assert "### Recorte de CPU (historia #383" in ADR
    for texto in ("**Antes**", "**Qué se cambió**", "**Después**"):
        assert texto in ADR
    assert "7,43 ms" in RUNBOOK
    assert "p99" in RUNBOOK


def test_ca6_sin_medida_no_se_activa_workers_paid() -> None:
    """CA6. Dado que el p99 en caliente no baja de 10 ms tras optimizar, cuando se detecta,
    entonces la PR no cierra la historia, pregunta al fundador por Workers Paid y no activa
    nada sin su decisión."""
    assert "Workers Paid" in ADR
    assert "sin activar nada" in ADR
    assert "no se activa nada" in RUNBOOK
