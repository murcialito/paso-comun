"""Historia #1004: capas de planeamiento y Catastro (teselas WMS oficiales) en la ficha.

Los casos de módulo son «H1004 CA<n>» de `infra/revision-worker/test/capas-teselas.test.mjs`;
aquí van las comprobaciones estáticas y la de integración (que anota la sesión que la ejecute).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_revision import assert_node_tests_pass, node_eval_json

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
WORKER = RAIZ / "infra" / "revision-worker"
JS = WORKER / "public" / "js"
REGISTRY = RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
RUNBOOK = RAIZ / "docs" / "runbook-backoffice.md"
_CAPAS = "JSON.stringify(config.CAPAS_TESELAS)"


def _capas() -> list[dict[str, object]]:
    codigo = f"import * as config from './public/js/config.js';\nprocess.stdout.write({_CAPAS});"
    resultado = node_eval_json(codigo)
    assert isinstance(resultado, list)
    return resultado


def test_ca1_casillas_apagadas_y_sin_teselas_hasta_marcar() -> None:
    """CA1. Dado la ficha de un indicio o de un candidato, cuando se abre, entonces hay dos
    casillas nuevas, «Planeamiento» y «Catastro», apagadas por defecto; sin marcarlas, el
    navegador no pide ninguna tesela por estas capas."""
    assert_node_tests_pass("^H1004 CA1:", 2)


def test_ca2_url_de_cada_capa_y_marcar_desmarcar() -> None:
    """CA2. Dado que se marca «Planeamiento» o «Catastro», cuando el mapa pide teselas, la URL va
    a la capa indicada (WMS 1.1.1, transparente, sin TIME); al desmarcar desaparece."""
    assert_node_tests_pass("^H1004 CA2", 3)
    capas = {c["id"]: c for c in _capas()}
    assert capas["planeamiento"]["capas"] == "VPLA_V_CLASIFICACION_REF_25"
    assert capas["planeamiento"]["url"] == "https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wms"
    assert capas["catastro"]["capas"] == "PARCELA,TXTPARCELA"
    assert (
        capas["catastro"]["url"] == "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx"
    )
    assert {c["version"] for c in capas.values()} == {"1.1.1"}


def test_ca3_atribucion_y_aviso_fijo_sin_palabras_vetadas() -> None:
    """CA3. Dado que una capa está activa, entonces el control de atribución muestra «CC BY 4.0
    Comunidad de Madrid» y «Cartografía catastral, Dirección General del Catastro», y cerca de
    la casilla un aviso fijo; el texto pasa el veto de palabras y se escapa con `escaparTexto`."""
    assert_node_tests_pass("^H1004 CA2\\+CA3", 2)
    capas = {c["id"]: c for c in _capas()}
    assert capas["planeamiento"]["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
    assert (
        capas["catastro"]["atribucion"] == "Cartografía catastral, Dirección General del Catastro"
    )
    aviso = node_eval_json(
        "import * as config from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(config.TEXTOS.avisoCapasTeselas));"
    )
    assert isinstance(aviso, str) and aviso.startswith(
        "Cartografía informativa de un servicio oficial"
    )
    for texto in (aviso, *(str(c["atribucion"]) for c in capas.values())):
        assert not banned_words_in(texto), texto
    mapa = (JS / "mapa-ficha.js").read_text(encoding="utf-8")
    assert ".map(escaparTexto)" in mapa


def test_ca4_sin_titularidad_ni_referencias_ni_nada_en_site() -> None:
    """CA4. Ninguna capa lleva datos de titularidad, ninguna referencia ni rótulo se copia a la
    configuración ni al DOM como texto; ninguna URL de capa ni texto nuevo llega a `site/`,
    a `curated/` ni a una decisión."""
    config = (JS / "config.js").read_text(encoding="utf-8")
    bloque = config[
        config.index("export const CAPAS_TESELAS") : config.index("export const TEXTOS")
    ]
    assert not re.search(r"\b\d{7}[A-Z0-9]{7}\d{4}[A-Z]{2}\b", bloque)
    assert not banned_words_in(bloque)
    for nombre in ("mapa-ficha.js", "vista-ficha.js", "vista-ficha-indicio.js"):
        texto = (JS / nombre).read_text(encoding="utf-8")
        assert "GetFeatureInfo" not in texto and "fetch(" not in texto, nombre
    for carpeta in ("site", "curated"):
        for ruta in (RAIZ / carpeta).rglob("*"):
            if ruta.suffix in {".js", ".json", ".html", ".css"} and ruta.is_file():
                texto = ruta.read_text(encoding="utf-8", errors="ignore")
                assert "VPLA_V_CLASIFICACION_REF_25" not in texto, ruta
                assert "avisoCapasTeselas" not in texto, ruta


def test_ca5_hosts_ya_en_la_csp_sin_cambiar_respuestas() -> None:
    """CA5. El host de cada capa ya está en `HOSTS_IMAGEN`: no cambian `src/respuestas.js` ni
    `HOSTS_IMAGEN`; cada URL de capa usa `https:` y un host de esa lista."""
    assert_node_tests_pass("^H1004 CA5:", 1)
    respuestas = (WORKER / "src" / "respuestas.js").read_text(encoding="utf-8")
    assert "https://idem.comunidad.madrid" in respuestas
    assert "https://ovc.catastro.meh.es" in respuestas


def test_ca6_igual_en_lote_1_y_piloto() -> None:
    """CA6. Las dos capas funcionan igual en el lote 1 y en el piloto: no dependen del paquete
    ni de la tanda."""
    assert_node_tests_pass("^H1004 CA6:", 1)


@pytest.mark.integration
def test_ca7_integracion_anotada_en_runbook_y_registry() -> None:
    """CA7. [integración] Con el backoffice servido en local (`wrangler dev`, tanda `lote-1`), una
    ficha de Ciempozuelos muestra tesela de planeamiento y de parcelario al activar cada casilla
    y la consola no da errores de CSP; queda anotado en `docs/runbook-backoffice.md` y en
    REGISTRY.md (zoom mínimo útil, rótulos que salen)."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    registry = REGISTRY.read_text(encoding="utf-8")
    assert "Capas de planeamiento y Catastro en la ficha (historia #1004)" in runbook
    assert "Capas WMS de la ficha del backoffice (historia #1004)" in registry


def test_ca8_tesela_que_falla_reutiliza_el_aviso() -> None:
    """CA8. Dado que falla una tesela, el mapa no se rompe y se reutiliza el aviso existente de
    `alFallarTesela`."""
    assert_node_tests_pass("^H1004 CA8:", 2)
