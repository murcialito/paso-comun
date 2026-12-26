"""Aceptación de la historia #1045 (hija C de #1037, ADR 0175): el Worker aplica el mapa
`traslados_tanda@1` a las decisiones de R2.

Los criterios los cubren los tests de Node de
`infra/revision-worker/test/traslados-tanda.test.mjs` (`H1045 CA<k>: …`), con dobles de ASSETS y
de R2; ninguno toca la red. CA5: las fixtures de #1024 y #1027 aún no están fusionadas, así que
se prueba el par por tramo con un `grupos.json` sintético (anotado en la PR)."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

from pathlib import Path

import pytest
import yaml

from tests.infra.nodo_revision import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_cola_ficha_cierre_y_desempate_ven_la_decision_sobre_el_id_nuevo() -> None:
    """CA1. Dadas decisiones en R2 (doble) sobre ids de origen y un mapa válido, la cola (`mis-decisiones`: propias, `cerrados`, `disputas`), la ficha (`mi-nota`, con la nota de la raíz), el cierre (`decidir` → `revision_completa`) y el desempate las ven sobre el id nuevo, con decisión, calificativos, persona e instante intactos. La raíz no sale como propia sobre el id viejo."""
    assert_node_tests_pass(r"^H1045 CA1:", 4)


def test_ca2_que_viaja_y_que_no() -> None:
    """CA2. Una aprobación con huella distinta de la del origen del par no viaja; un rechazo sí, sea cual sea su huella; `dudoso` no viaja; una aprobación caducada más reciente de la misma persona impide que viaje su rechazo anterior."""
    assert_node_tests_pass(r"^H1045 CA2:", 4)


def test_ca3_copia_y_directa_de_la_misma_persona() -> None:
    """CA3. Dadas una copia y una decisión directa de la misma persona sobre el id nuevo, gana la más reciente y, en empate, la regla de `efectiva` (ADR 0164 §5). Con origen = destino (mismo id, otra huella), la copia gana a la directa caducada de la que sale."""
    assert_node_tests_pass(r"^H1045 CA3:", 2)


def test_ca4_el_mapa_se_aplica_al_leer() -> None:
    """CA4. Una decisión tomada sobre el id de origen **después** de calcular el mapa (antes del despliegue) viaja igual: el mapa se aplica al leer."""
    assert_node_tests_pass(r"^H1045 CA4:", 1)


def test_ca5_grupos_por_tramo() -> None:
    """CA5. Grupos (#1018): con las fixtures de #1024–#1027 si están fusionadas, la decisión de grupo previa aparece completa sobre el grupo nuevo si los dos tramos tienen pareja, e `incompleto` con una sola. Si no lo están, se prueba el par por tramo y se anota en la PR."""
    assert_node_tests_pass(r"^H1045 CA5:", 1)


def test_ca6_un_mapa_que_no_vale_se_ignora_entero() -> None:
    """CA6. Un mapa mal formado, con claves de más, de otro municipio, con un destino que no está en el índice o con otra huella, con un origen repetido, con una cadena más larga que `MAX_CADENA_TANDA` o por encima del tope se ignora entero: las respuestas son las de sin mapa."""
    assert_node_tests_pass(r"^H1045 CA6:", 3)


def test_ca7_con_traslados_backoffice_el_mapa_no_se_lee() -> None:
    """CA7. Con un `traslados_backoffice@1` válido del mismo municipio, el mapa de tanda no se lee (un `fetch` menos, doble que lo comprueba)."""
    assert_node_tests_pass(r"^H1045 CA7:", 1)


def test_ca8_la_exportacion_no_emite_copias() -> None:
    """CA8. Exportación: el Worker no emite copias de tanda; un elemento con todas sus efectivas copiadas no suma a `no_exportados`. `exportar-decisiones` (Python) no cambia y sigue sin leer `municipios_revision`. Nada va a `curated/` ni a `site/`."""
    assert_node_tests_pass(r"^H1045 CA8:", 2)
    workflow = ROOT / "docs" / "plantillas" / "paso-comun-datos" / "exportar-decisiones.yml"
    if workflow.exists():
        # Desde #1082 solo el modo `cerrar_tanda` lee `municipios_revision`; el modo normal, no.
        doc = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        normales = [
            p["run"]
            for nombre, job in doc["jobs"].items()
            if nombre != "avisar"  # los textos fijos de la issue de fallo
            for p in job["steps"]
            if "run" in p and "cierre" not in p.get("id", "") and p.get("id") != "tanda_cierre"
        ]
        assert normales and not any("municipios_revision" in run for run in normales)
    assert not any(
        "traslados/tanda" in p.read_text(encoding="utf-8", errors="ignore")
        for p in (ROOT / "site").rglob("*.js")
    )


def test_ca9_comprobaciones_de_campo_de_indicios() -> None:
    """CA9. Comprobaciones de campo de indicios: una comprobación con la huella del origen viaja; con otra huella, no; `campo/exportar` no emite la copia."""
    assert_node_tests_pass(r"^H1045 CA9:", 2)


def test_ca10_gasto_de_operaciones_dentro_del_tope() -> None:
    """CA10. El gasto de operaciones de `decidir` y `mi-nota` con mapa no pasa de `OPERACIONES_MAX` (test con el peor caso de la hija)."""
    assert_node_tests_pass(r"^H1045 CA10:", 2)
