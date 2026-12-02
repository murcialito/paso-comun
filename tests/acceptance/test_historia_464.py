"""Historia #464: cola de revisión y botones de decisión en el backoffice (ADR 0086 y 0089).

La interfaz es JavaScript en `infra/revision-worker/public/`. Sus casos de Node (`H464 CA<n>: …`,
en `infra/revision-worker/test/cola.test.mjs`) se lanzan por nombre con `node --test`, sin red, y
se exige que pase cada nombre escrito (lección de #208). Aquí van además el cruce del orden con
`review_queue_key` y las comprobaciones de contrato con el dominio de Python (CA1 y CA5).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.network_priority import review_queue_key
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from tests.fixtures.backoffice_ficha import generar
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 464
PUBLIC = WORKER / "public"
CAPTURAS = ROOT / "docs" / "diseno" / "capturas" / "cola-backoffice"
DISENO = ROOT / "docs" / "diseno" / "cola-backoffice.md"
INE = "28043"

# Casos de Node escritos hoy por criterio.
CASOS = {1: 5, 2: 6, 3: 4, 4: 3, 5: 2}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _indice(conjunto: str = "completa") -> dict[str, Any]:
    documento = json.loads(
        (generar.DIRECTORY / conjunto / INE / "indice.json").read_text(encoding="utf-8")
    )
    assert isinstance(documento, dict)
    return documento


def _textos_planos() -> list[str]:
    """Todas las cadenas de `TEXTOS` (a cualquier profundidad)."""
    valor = node_eval_json(
        "import { TEXTOS } from './public/js/config.js';\n"
        "const planas = [];\n"
        "const recorre = (x) => { if (typeof x === 'string') planas.push(x);"
        " else if (x && typeof x === 'object') Object.values(x).forEach(recorre); };\n"
        "recorre(TEXTOS);\n"
        "process.stdout.write(JSON.stringify(planas));"
    )
    assert isinstance(valor, list)
    return [str(v) for v in valor]


def _problemas_de_texto(texto: str) -> list[str]:
    problemas = []
    if banned_words_in(texto):
        problemas.append(f"palabras vetadas {banned_words_in(texto)}")
    if CADASTRAL_REFERENCE_RE.search(texto):
        problemas.append("forma de referencia catastral")
    if PARCEL_LOCATOR_RE.search(texto):
        problemas.append("localizador de parcela")
    if TAX_ID_RE.search(texto):
        problemas.append("forma de DNI/NIE/NIF")
    return problemas


def test_ca1_la_cola_sale_en_el_orden_de_review_queue_key_con_su_estado() -> None:
    """CA1. Dado `indice.json` y `GET /api/mis-decisiones`, cuando se abre `/`, entonces los
    candidatos salen en el orden del índice (`score` desc, `confidence` desc, `candidate_id` asc;
    los sin prioridad al final con su motivo), cada uno con puntuación o «sin prioridad: <motivo>»,
    confianza, longitud, condiciones y su estado (con texto), con resumen por estado, filtro «solo
    pendientes» y enlace a la ficha. Un test cruza el orden con `review_queue_key`."""
    _casos(1)
    candidatos = _indice()["candidatos"]
    esperado = [
        c["candidate_id"]
        for c in sorted(
            candidatos,
            key=lambda c: review_queue_key(c["puntuacion"], c["confianza"], c["candidate_id"]),
        )
    ]
    salida = node_eval_json(
        "import { readFileSync } from 'node:fs';\n"
        "import { modeloCola } from './public/js/cola.js';\n"
        "import { validarIndice } from './public/js/paquete.js';\n"
        f"const ruta = '{generar.DIRECTORY.as_posix()}/completa/{INE}/indice.json';\n"
        f"const indice = validarIndice(JSON.parse(readFileSync(ruta, 'utf-8')), '{INE}').indice;\n"
        "const modelo = modeloCola(indice, null);\n"
        "process.stdout.write(JSON.stringify(modelo.filas.map((f) => f.candidato)));"
    )
    assert salida == esperado
    # El orden de la cola es el del índice: nada se reordena en la interfaz.
    assert [c["candidate_id"] for c in candidatos] == esperado


def test_ca2_los_botones_envian_la_huella_y_exigen_nota_al_rechazar() -> None:
    """CA2. En la ficha, «Aprobar como tramo a verificar», «Rechazar» y «Dudoso» envían
    `candidate_sha256` del paquete abierto; la nota (≤ 500, contador) es obligatoria para rechazar
    y para desempatar (no se envía sin ella). Tras `201` se ve la decisión propia con su hora."""
    _casos(2)


def test_ca3_cada_error_de_la_api_tiene_su_texto_fijo() -> None:
    """CA3. Un `409 huella_caducada` muestra un texto fijo que dice que la evidencia cambió, que no
    se registró nada y que hay que recargar; `revision_completa`, `nota_no_valida`, `conflicto`,
    `403` y error de red tienen su texto fijo. Ningún mensaje repite la nota."""
    _casos(3)


def test_ca4_nunca_se_piden_ni_se_pintan_decisiones_ajenas() -> None:
    """CA4. La interfaz nunca pide ni pinta decisiones ajenas salvo el bloque `disputas` que la API
    da al desempate."""
    _casos(4)


def test_ca5_textos_en_textos_sin_vocabulario_vetado_ni_titularidad() -> None:
    """CA5. Todos los textos nuevos están en `TEXTOS` de `config.js`, pasan `banned_words_in` y
    hablan de «indicio a verificar» y «tramo a verificar»; ninguna vista lleva titularidad ni
    referencias catastrales."""
    _casos(5)
    for texto in _textos_planos():
        assert not _problemas_de_texto(texto), (texto, _problemas_de_texto(texto))
    # Los textos nuevos de la interfaz de decisión, en particular, no se salen del vocabulario.
    todos = " ".join(_textos_planos())
    assert "tramo a verificar" in todos and "ndicio a verificar" in todos
    # Ningún fichero de texto de `public/` (salvo copias de terceros) trae formas vetadas.
    for fichero in sorted(PUBLIC.rglob("*")):
        relativa = fichero.relative_to(PUBLIC)
        if not fichero.is_file() or fichero.suffix not in (".html", ".js", ".css", ".md", ".txt"):
            continue
        if relativa.parts[0] == "vendor":
            continue
        assert not _problemas_de_texto(fichero.read_text(encoding="utf-8")), str(relativa)


def test_ca6_guion_y_documento_de_las_capturas() -> None:
    """CA6 (parte que no necesita navegador): el documento de diseño lista cuatro capturas, de
    escritorio y móvil, de la cola con todos los estados y de la ficha con una decisión rechazada
    por huella caducada; el guion `capturar-cola.mjs` las saca con la API y los servicios oficiales
    simulados (imagen neutra «imagen de prueba», lección de #185)."""
    diseno = DISENO.read_text(encoding="utf-8")
    nombres = [
        n
        for n in diseno.replace("(", " ").replace(")", " ").split()
        if n.startswith("capturas/cola-backoffice/")
    ]
    assert len(nombres) == len(set(nombres)) == 4
    for escena in ("cola", "huella-caducada"):
        for pantalla in ("escritorio", "movil"):
            assert any(f"-{escena}-{pantalla}-" in n for n in nombres), (escena, pantalla)
    guion = (WORKER / "test" / "capturar-cola.mjs").read_text(encoding="utf-8")
    assert "imagen de prueba" in guion and "ruta.fulfill(" in guion
    for host in ("www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"):
        assert f'"{host}"' in guion, host
    assert "huella_caducada" in guion and "mis_decisiones@1" in guion
    # Las capturas de #464 van en su subdirectorio: #185 limita a 8 las de `capturas/*.png`.
    assert CAPTURAS.parent.name == "capturas" and CAPTURAS.name == "cola-backoffice"


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_capturas_de_escritorio_y_movil() -> None:
    """CA6. Se comprueba con capturas del navegador (escritorio y móvil) de la cola con todos los
    estados y de la ficha con una decisión rechazada por huella caducada.

    `pendiente-local`: en las Actions del agente el navegador pide aprobación; las saca el
    fundador con `PW_DIR=<dir> node infra/revision-worker/test/capturar-cola.mjs` y las versiona
    en la PR. Para pasarlo: `uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_464.py`. Va marcado también `integration` porque el paso
    «Tests unitarios» de CI no excluye `fuera_de_ci` (lección de #394)."""
    diseno = DISENO.read_text(encoding="utf-8")
    nombres = sorted(
        n.rsplit("/", 1)[1]
        for n in diseno.replace("(", " ").replace(")", " ").split()
        if n.startswith("capturas/cola-backoffice/")
    )
    pngs = sorted(CAPTURAS.glob("*.png"))
    assert [p.name for p in pngs] == nombres
    for png in pngs:
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", png.name
        assert png.stat().st_size < 400_000, png.name
    errores = CAPTURAS / "errores.txt"
    assert not errores.exists() or errores.read_text(encoding="utf-8") == ""
