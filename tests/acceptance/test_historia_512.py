"""Aceptación de la historia #512: runbook del piloto (candidatos, imágenes, paquetes, armado)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES
from parcel_intel.domain.evidence_package import package_document_problems
from tests.docs import test_runbook_piloto as rb

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]


def test_ca1_runbook_con_orden_y_tabla_de_los_7_municipios() -> None:
    """Dado el runbook, cuando se lee, entonces existe `docs/runbook-piloto-candidatos.md` con el
    orden exacto de la pasada por municipio, una tabla de los 7 municipios con su INE, el nombre
    del límite del IGN y el código de Catastro leídos de la tabla de #511, el estado de
    verificación de cada uno y la orden `catastro-caminos` completa de cada uno."""
    assert rb.RUNBOOK.is_file()
    rb.test_orden_de_la_pasada()
    rb.test_tabla_coincide_con_la_tabla_de_codigos()
    assert len(rb.runbook_rows()) == len(CADASTRE_MUNICIPALITIES) == 7


def test_ca2_pendiente_local_sin_publicar_y_con_tesela_de_comprobacion() -> None:
    """Dado un municipio `pendiente_local`, cuando el runbook describe su pasada, entonces dice
    que los comandos internos se ejecutan con el aviso de #511 y que nada de ese municipio se
    publica hasta que el fundador lo pase a `verificado`; y que se empieza por la tesela de
    comprobación de #511 CA6."""
    rb.test_pendiente_local_y_tesela_de_comprobacion()
    assert "aviso de #511" in rb.runbook_text()


def test_ca3_plantilla_de_registry_sin_formas_prohibidas() -> None:
    """Dado un municipio con la pasada hecha, cuando el fundador la anota, entonces el runbook
    indica un bloque en `REGISTRY.md` («Pasada local del piloto (#512)») por municipio con los
    recuentos y los fallos, sin referencias catastrales, números de parcela, `trail_id`,
    `candidate_id` ni nombres de personas."""
    rb.test_plantilla_sin_formas_prohibidas()
    rb.test_registry_tiene_la_seccion_de_la_pasada()


def test_ca4_verificacion_por_paso_sin_red() -> None:
    """Dado el resultado de cada paso, cuando se comprueba, entonces el runbook da una
    verificación por paso que no necesita red y dice qué hacer ante un municipio sin
    candidatos."""
    rb.test_verificacion_por_paso_y_sin_candidatos()


def test_ca5_despliegue_remite_al_runbook_del_backoffice() -> None:
    """Dado un municipio con candidatos, cuando se arma el backoffice, entonces el runbook remite
    al §11 de `docs/runbook-backoffice.md` y repite las prohibiciones; no manda ejecutar
    `wrangler` a un agente."""
    rb.test_despliegue_remite_al_runbook_del_backoffice_y_no_manda_wrangler()


def test_ca6_ordenes_de_catastro_caminos_validas_para_el_parser() -> None:
    """Dado el repo, cuando corre la suite, entonces la orden de `catastro-caminos` de cada
    municipio de la tabla se valida con el analizador de argumentos del CLI, sin red."""
    rb.test_ordenes_de_catastro_caminos_las_acepta_el_parser()


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_local_ficheros_del_piloto_validos() -> None:
    """[local] Dado el fundador en su portátil, cuando ejecuta el runbook en los 7 municipios con
    Catastro real, entonces se generan los ficheros internos y el despliegue armado; este test
    comprueba que existen y pasan `package_document_problems`.

    Comando: `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_512.py`
    """
    base = Path("data/derived/backoffice/despliegue/public/paquetes")
    if not base.is_dir():
        pytest.skip("sin despliegue armado: se pasa en local (pendiente-local)")
    for entry in CADASTRE_MUNICIPALITIES:
        folder = base / entry.ine_code
        if not folder.is_dir():
            continue  # un municipio sin candidatos no es fallo
        for path in sorted(folder.glob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            found = package_document_problems(
                document, "indice" if path.name == "indice.json" else "paquete"
            )
            assert found == ()
