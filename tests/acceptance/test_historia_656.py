"""Historia #656: registro privado de comprobaciones de campo en la API del backoffice.

ADR 0123 §4.

La API es JavaScript (`infra/revision-worker/src/campo.js` y `api.js`). Cada criterio lanza sus
casos de Node (`H656 CA<n>: …`) con `node --test`, sin red, y exige que pase cada nombre escrito
(lección de #208). CA3 compara además las constantes copiadas con las de Python; CA6 pasa la suite
entera de Node, que incluye los tests de las rutas existentes sin tocar; CA8 lee el runbook.
"""

from __future__ import annotations

import re

import pytest

from parcel_intel.domain.archive_citation import _COMPANY_RE, _EMAIL_RE
from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.field_check import (
    FIELD_NOTE_MARKERS,
    MAX_FIELD_NOTE,
    MAX_FIELD_PHOTOS,
    PHOTO_NAME_RE,
)
from tests.infra.nodo_revision import (
    ROOT,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 656
CASOS = {1: 3, 2: 2, 3: 3, 4: 2, 5: 2, 6: 2, 7: 2}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_un_registro_valido_se_guarda_con_su_clave_y_metadatos() -> None:
    """CA1. Dado `POST /api/campo/registros` con cuerpo cerrado `{municipio, coleccion, id,
    huella, resultado, comprobado_en, nota?, fotos?}` válido de una persona con rol `revisora` o
    `desempate`, cuando la huella es la del índice desplegado de su colección, entonces escribe un
    objeto `registro_campo@1` en
    `campo/<ine>/<coleccion>/<id>/<alias>/<AAAAMMDDTHHMMSSZ>-<registro_id>.json`
    (put condicionado a que no exista) con `customMetadata` `resultado`, `sha`, `mes` y `fotos`
    (recuento) y responde `201` con `{registro_id, registrado_en}`, sin repetir la nota."""
    _casos(1)


def test_ca2_cuerpo_cerrado_y_fecha_con_sus_codigos() -> None:
    """CA2. Dado un cuerpo con clave de más, `coleccion` fuera de `candidatos`/`indicios`, `id` sin
    la forma de su colección, `resultado` fuera de `comprobado_en_campo`/`no_comprobable` o
    `comprobado_en` sin la forma `AAAA-MM-DDTHH:MM:SS` con `Z` o `±HH:MM` (o anterior a
    2026-01-01, o más de 24 h por delante del reloj del Worker), cuando se envía, entonces `400
    peticion_no_valida` (`422 fecha_no_valida` para la fecha) y no escribe nada."""
    _casos(2)


def test_ca3_nota_y_fotos_pasan_la_barrera_y_el_cuerpo_sigue_acotado() -> None:
    """CA3. Dada una `nota` vacía, de más de 1000 caracteres, con forma de referencia catastral o
    localizador, palabra vetada, forma de DNI/NIE/NIF, correo, sociedad o una marca de
    `FIELD_NOTE_MARKERS` (palabra entera, sin mayúsculas ni tildes), cuando se envía, entonces
    `422 nota_no_valida` con texto fijo; dadas `fotos` que no son una lista de 1 a 10 nombres con
    `PHOTO_NAME_RE` (sin rutas) o que pasan la misma barrera, `422 fotos_no_validas`. El cuerpo
    sigue limitado a `MAX_CUERPO` (4096 bytes): ningún binario llega al Worker."""
    _casos(3)


def test_ca3_constantes_copiadas_de_python_y_comparadas() -> None:
    """CA3 (constantes). `MAX_NOTA_CAMPO`, `MARCAS_PERSONA_CAMPO`, `DNI_RE`, `CORREO_RE`,
    `SOCIEDAD_RE` y `FOTO_RE` repiten, carácter a carácter, las de Python."""
    js = node_eval_json(
        """
import * as c from "./src/campo.js";
import { MAX_CUERPO } from "./src/decisiones.js";
console.log(JSON.stringify({
  maxNota: c.MAX_NOTA_CAMPO, maxFotos: c.MAX_FOTOS, maxCuerpo: MAX_CUERPO,
  marcas: c.MARCAS_PERSONA_CAMPO,
  dni: c.DNI_RE.source, correo: c.CORREO_RE.source, sociedad: c.SOCIEDAD_RE.source,
  foto: [c.FOTO_RE.source, c.FOTO_RE.flags],
}));
"""
    )
    assert isinstance(js, dict)
    assert js["maxNota"] == MAX_FIELD_NOTE == 1000
    assert js["maxFotos"] == MAX_FIELD_PHOTOS == 10
    assert js["maxCuerpo"] == 4096
    assert tuple(js["marcas"]) == FIELD_NOTE_MARKERS
    assert js["dni"] == TAX_ID_RE.pattern
    assert js["correo"] == _EMAIL_RE.pattern
    assert js["sociedad"] == _COMPANY_RE.pattern
    assert js["foto"][0] == PHOTO_NAME_RE.pattern
    assert "i" in js["foto"][1] and PHOTO_NAME_RE.flags & re.IGNORECASE


def test_ca4_mis_registros_solo_lo_propio_sin_nota_ni_fotos_ni_fecha() -> None:
    """CA4. Dado `GET /api/campo/mis-registros?municipio=<ine>`, entonces devuelve
    `mis_registros_campo@1` con solo los registros de quien llama, el último por (colección, id),
    con `coleccion`, `id`, `resultado`, `mes`, `registrado_en` y `vigente`; nunca nota, fotos,
    `comprobado_en` ni nada de otra persona."""
    _casos(4)


def test_ca5_exportacion_solo_publicable() -> None:
    """CA5. Dado `GET /api/campo/exportar?municipio=<ine>` de alguien con rol `exportar`, entonces
    devuelve `exportacion_campo@1` (ADR §4): el último registro por (revisora, colección, id) con
    huella vigente, `indicio` tomado del índice de indicios, y `resumen` con `registros_leidos`,
    `registros_exportados`, `no_exportados` (`huella_caducada`, `fuera_del_indice`) y `con_fotos`;
    nunca `nota`, `fotos`, nombres de foto ni `comprobado_en`."""
    _casos(5)


def test_ca6_las_rutas_existentes_no_cambian_y_los_prefijos_no_se_solapan() -> None:
    """CA6. Dadas decisiones de candidatos e indicios en el mismo bucket, cuando se usan las rutas
    existentes, entonces responden byte a byte como antes (sus tests pasan sin tocar una
    aserción) y ningún listado de `decisiones/` o `decisiones-indicios/` ve `campo/`, ni al
    revés."""
    _casos(6)
    # La suite entera (los casos H463, H564, H417…) pasa con el módulo nuevo presente.
    resultado = assert_node_tests_pass(r".*", 200)
    assert not resultado.failed


def test_ca7_tope_de_operaciones_sin_get_y_503_al_agotarlo() -> None:
    """CA7. Gasta como mucho el tope de 20 operaciones por petición (lista con `include:
    ["customMetadata"]`, sin `get` por objeto al exportar); errores con código fijo y `503
    no_disponible` si se agota."""
    _casos(7)


def test_ca8_el_runbook_explica_las_rutas_y_lo_que_queda_en_r2() -> None:
    """CA8. `docs/runbook-backoffice.md` explica las rutas nuevas, qué queda en R2 (notas, fotos,
    fecha exacta) y que solo el fundador lo ve; el despliegue sigue siendo solo manual del
    fundador; sin credenciales ni variables nuevas."""
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    inicio = runbook.index("### Comprobaciones de campo")
    seccion = runbook[inicio : runbook.index("\n## ", inicio)]
    for ruta in ("/api/campo/registros", "/api/campo/mis-registros", "/api/campo/exportar"):
        assert ruta in seccion, ruta
    for texto in (
        "nota",
        "**nombres** de foto",
        "instante exacto",
        "solo lo ve el fundador",
        "manual",
    ):
        assert texto in seccion, texto
    assert "Sin credenciales ni variables nuevas" in seccion
