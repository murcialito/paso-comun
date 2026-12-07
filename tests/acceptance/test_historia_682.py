"""Historia #682: enlaces a mapas externos (imagen más reciente) en las fichas del backoffice.

Sus casos de Node (`H682 CA<n>: …`, en `infra/revision-worker/test/enlaces-externos.test.mjs`) se
lanzan por nombre con `node --test`, sin red, y se exige que pase cada nombre escrito (lección de
#208). Aquí van los cruces con Python: textos, marca y documentación.

Acuerdo del fundador (2026-12-07), distinto de la letra de CA8: la historia se implementa «sin
bloqueo». Mientras la marca sea `None`, el armado del backoffice no falla y las fichas no pintan
los botones; con la marca puesta, su huella debe ser la de los textos y el interruptor de
`config.js` debe estar activo. CA10 es manual (no bloquea la PR) y no tiene test.
"""

from __future__ import annotations

import re

import pytest

from parcel_intel.domain import external_map_link_texts as texts
from parcel_intel.domain.external_map_link_texts import (
    EXTERNAL_MAP_LINK_TEXTS,
    compute_external_map_link_text_hash,
    external_map_link_text_problems,
)
from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 682
JS = WORKER / "public" / "js"
CASOS = {1: 4, 2: 2, 3: 1, 4: 2, 5: 1, 6: 2, 7: 2}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_punto_medio_por_longitud_con_5_decimales() -> None:
    """CA1. Dado un módulo puro `enlaces-externos.js`, cuando se le pasa la geometría GeoJSON
    (lon/lat) de un tramo, entonces devuelve el punto medio por longitud de su línea más larga (en
    `MultiLineString`, la más larga; en `Polygon` o `MultiPolygon` el centro de `limites`), con
    lat/lng redondeados a 5 decimales; sin coordenadas válidas devuelve `null`."""
    _casos(1)
    fuente = (JS / "enlaces-externos.js").read_text(encoding="utf-8")
    assert not re.search(
        r"\b(document|fetch|window)\b", re.sub(r"^\s*//.*$", "", fuente, flags=re.M)
    )


def test_ca2_cuatro_enlaces_con_sus_plantillas() -> None:
    """CA2. Dado un punto, cuando se piden los enlaces, entonces salen exactamente cuatro, en este
    orden y con estas plantillas: Google Maps satélite (`zoom=18`), Street View (`viewpoint`),
    Bing aérea (`lvl=18&style=a`) y Copernicus Browser (`zoom=15`, `S2_L2A_CDAS`,
    `1_TRUE_COLOR`, `date=latest`, `cloudCoverage=30`); los números van con punto decimal y la
    coma de Google codificada como `%2C`."""
    _casos(2)


def test_ca3_el_unico_dato_variable_son_las_coordenadas() -> None:
    """CA3. Dado cualquier enlace generado, cuando se analiza su URL, entonces su único dato
    variable son las dos coordenadas: ni el id del tramo o del candidato, ni el municipio, ni la
    huella, ni nada del paquete aparece en la URL."""
    _casos(3)


def test_ca4_sin_geometria_no_hay_seccion_ni_error() -> None:
    """CA4. Dado un tramo sin geometría utilizable, cuando se pinta la ficha, entonces no hay
    sección de enlaces ni error, y el resto de la ficha se pinta igual."""
    _casos(4)


def test_ca5_ficha_del_candidato_con_los_cuatro_botones() -> None:
    """CA5. Dada la ficha de un candidato con paquete válido, cuando se pinta, entonces la sección
    del mapa trae, bajo los controles del mapa, los cuatro botones (`<a>`) con el texto de
    `TEXTOS_ENLACES_EXTERNOS`, el aviso de privacidad y la nota de Street View; el DOM se
    construye con `createElement`/`textContent`, sin `innerHTML`."""
    _casos(5)
    fuente = (JS / "vista-enlaces-externos.js").read_text(encoding="utf-8")
    assert "innerHTML" not in fuente and "insertAdjacentHTML" not in fuente


def test_ca6_ficha_del_indicio_con_el_mismo_helper() -> None:
    """CA6. Dada la ficha de un tramo de indicio, cuando se pinta, entonces trae los mismos cuatro
    botones y avisos, calculados de la geometría de su paquete, con el mismo helper de vista (sin
    duplicar el código entre las dos vistas)."""
    _casos(6)
    for vista in ("vista-ficha.js", "vista-ficha-indicio.js"):
        fuente = (JS / vista).read_text(encoding="utf-8")
        assert "pintarEnlacesExternos(" in fuente, vista


def test_ca7_atributos_de_seguridad_y_prefijos_fijos() -> None:
    """CA7. Dado cada `<a>` de enlace externo, cuando se inspecciona, entonces lleva
    `target="_blank"`, `rel="noopener noreferrer"` y `referrerpolicy="no-referrer"`; y ninguno se
    pinta si su URL no empieza por uno de los cuatro prefijos fijos."""
    _casos(7)


def _config_textos() -> dict[str, str]:
    salida = node_eval_json(
        "import { TEXTOS_ENLACES_EXTERNOS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_ENLACES_EXTERNOS));"
    )
    assert isinstance(salida, dict)
    return {str(k): str(v) for k, v in salida.items()}


def _config_validados() -> bool:
    salida = node_eval_json(
        "import { ENLACES_EXTERNOS_VALIDADOS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(ENLACES_EXTERNOS_VALIDADOS));"
    )
    assert isinstance(salida, bool)
    return salida


def test_ca8_textos_con_huella_y_copia_exacta_en_config() -> None:
    """CA8. Dados los textos nuevos, cuando se revisan, entonces están en
    `domain/external_map_link_texts.py` (`EXTERNAL_MAP_LINK_TEXTS`, huella con el patrón de
    `indicio_review_texts.py`, `banned_words_in` sin resultados) con
    `EXTERNAL_MAP_LINK_TEXT_VALIDATION: TextValidation | None = None`; `TEXTOS_ENLACES_EXTERNOS`
    de `config.js` es copia exacta. (Sin bloqueo, acuerdo del 2026-12-07: con la marca en `None` el
    armado no falla y las fichas no pintan los botones.)"""
    assert external_map_link_text_problems() == ()
    for texto in EXTERNAL_MAP_LINK_TEXTS.values():
        assert banned_words_in(texto) == ()
    assert _config_textos() == EXTERNAL_MAP_LINK_TEXTS
    assert len(compute_external_map_link_text_hash()) == 64
    marca = texts.EXTERNAL_MAP_LINK_TEXT_VALIDATION
    # El interruptor de la vista va a la par de la marca, y con marca su huella es la vigente.
    assert _config_validados() == (marca is not None)
    if marca is not None:
        assert marca.text_hash == compute_external_map_link_text_hash()


def test_ca8_el_armado_no_depende_de_la_marca() -> None:
    """CA8 (sin bloqueo): el armado del backoffice no consulta esta marca."""
    fuente = (
        ROOT / "src" / "parcel_intel" / "application" / "assemble_backoffice_deployment.py"
    ).read_text(encoding="utf-8")
    assert "external_map_link" not in fuente


def test_ca9_runbook_y_registro_documentan_los_enlaces() -> None:
    """CA9. Dado el runbook del backoffice y `REGISTRY.md`, cuando se leen, entonces el runbook
    explica qué se abre, que el servicio externo ve las coordenadas, que no se envía id ni dato de
    titularidad y que las imágenes son de terceros y no se redistribuyen; `REGISTRY.md` anota que
    son enlaces de consulta, no fuentes, con las cuatro plantillas y su estado de verificación."""
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    bloque = runbook.split("### Enlaces a mapas externos en las fichas", 1)[1].split("\n## ", 1)[0]
    for esperado in (
        "Qué se abre",
        "coordenadas",
        "No se envía el id",
        "titularidad",
        "de terceros",
        "no se redistribuyen",
    ):
        assert esperado in bloque, esperado
    registro = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    seccion = registro.split("## Enlaces de consulta externos, no son fuente", 1)[1].split(
        "\n## ", 1
    )[0]
    assert "enlaces de consulta, no fuentes de datos" in seccion
    for plantilla in (
        "basemap=satellite",
        "map_action=pano",
        "lvl=18&style=a",
        "S2_L2A_CDAS",
    ):
        assert plantilla in seccion, plantilla
    assert "Verificación" in seccion
