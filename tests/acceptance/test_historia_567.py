"""Historia #567: cola y ficha de los indicios en el backoffice (ADR de #513, §3, §5 y §8).

La interfaz es JavaScript en `infra/revision-worker/public/`. Sus casos de Node (`H567 CA<n>: …`,
en `infra/revision-worker/test/indicios-ficha.test.mjs`) se lanzan por nombre con `node --test`,
sin red, y se exige que pase cada nombre escrito (lección de #208). Los paquetes que leen son los
que produce el código real de `paquete-indicios` (#563) sobre la fixture sintética de lo publicado.
Aquí van además los cruces con el dominio de Python (aviso, claves del paquete, textos y marca).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.indicio_package import (
    INDICIO_INDEX_KEYS,
    INDICIO_PACKAGE_KEYS,
    indicio_package_problems,
)
from parcel_intel.domain.indicio_review_texts import (
    INDICIO_REVIEW_TEXTS,
    compute_indicio_review_text_hash,
    indicio_review_text_problems,
)
from parcel_intel.domain.public_card import WARNING
from tests.fixtures.backoffice_indicios import generar
from tests.fixtures.backoffice_indicios.generar import INE, approved_mark
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

HISTORIA = 567
PUBLIC = WORKER / "public"
JS = PUBLIC / "js"
PAQUETES = generar.PACKAGES_DIRECTORY
CAPTURAS = ROOT / "docs" / "diseno" / "capturas" / "ficha-indicio-backoffice"
DISENO = ROOT / "docs" / "diseno" / "ficha-indicio-backoffice.md"

# Casos de Node escritos hoy por criterio.
CASOS = {1: 7, 2: 7, 3: 2, 4: 5, 5: 1, 6: 1}

NUEVOS_JS = (
    "paquete-indicio.js",
    "cola-indicios.js",
    "vista-ficha-indicio.js",
    "vista-cola-indicios.js",
    "pagina-ficha-indicio.js",
    "pagina-cola-indicios.js",
    "ficha-indicio.js",
    "inicio-indicios.js",
)
NUEVAS_PAGINAS = ("indicios.html", "ficha-indicio.html")


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _json(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_ca1_cola_de_indicios_en_el_orden_del_indice_con_su_estado() -> None:
    """CA1. Dado el índice de indicios desplegado de cada municipio del `ambito.json` (los 7
    del ámbito), cuando se abre `/indicios`, entonces se listan sus tramos en el orden del índice
    (nunca se reordena) con rótulo o motivo sin eje, tipo, confianza, longitud, `muy_corto` y el
    estado **para quien mira** (`pendiente`, `aprobado`, `rechazado`, `caducada`, `completo`,
    `en_disputa` solo a quien desempata), y un resumen; un municipio sin índice desplegado sale «sin
    paquetes desplegados» sin romper los demás. `/` enlaza a `/indicios` y viceversa; la cola de
    candidatos no cambia."""
    _casos(1)
    from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES

    municipios = node_eval_json(
        "import { MUNICIPIOS_INDICIOS } from './test/ambito-piloto.mjs';\n"
        "process.stdout.write(JSON.stringify(MUNICIPIOS_INDICIOS));"
    )
    assert municipios == [m.ine_code for m in CADASTRE_MUNICIPALITIES]
    assert len(municipios) == 7
    # El orden de la cola es el del índice de #563, que es el del fichero publicado.
    entradas = [e["tramo_id"] for e in _json(PAQUETES / INE / "indice.json")["indicios"]]
    salida = node_eval_json(
        "import { readFileSync } from 'node:fs';\n"
        "import { modeloColaIndicios } from './public/js/cola-indicios.js';\n"
        "import { validarIndiceIndicios } from './public/js/paquete-indicio.js';\n"
        f"const ruta = '{PAQUETES.as_posix()}/{INE}/indice.json';\n"
        "const bruto = JSON.parse(readFileSync(ruta, 'utf-8'));\n"
        f"const indice = validarIndiceIndicios(bruto, '{INE}').indice;\n"
        "const modelo = modeloColaIndicios(indice, null);\n"
        "process.stdout.write(JSON.stringify(modelo.filas.map((f) => f.tramo)));"
    )
    assert salida == entradas
    # #760: las dos colas viven ahora en las pestañas de la página de cada municipio; `/` es la
    # portada y `/indicios` (enlaces guardados) lleva a ella.
    indicios = (PUBLIC / "indicios.html").read_text(encoding="utf-8")
    assert 'href="/"' in indicios and 'src="js/inicio-indicios.js"' in indicios
    assert 'src="js/inicio.js"' in (PUBLIC / "index.html").read_text(encoding="utf-8")


def test_ca2_ficha_del_indicio_valida_y_pinta() -> None:
    """CA2. Dado un paquete válido, cuando se abre
    `/ficha-indicio?municipio=<ine>&tramo=<tramo_id>`, entonces se valida (parámetros antes de
    pedir nada; esquema, ids, lista blanca y huella contra el índice al cargar; un fallo da un
    mensaje fijo sin repetir valores) y se pinta: arriba el
    `aviso` del paquete, que es literalmente `WARNING` de `domain/public_card.py` (un test lo
    compara), la ficha publicada (etiqueta, texto, confianza, evidencia), el bloque `tramo` con su
    rótulo y aviso de km, la convergencia, el estado jurídico, «antes y ahora» (solo hosts de la
    CSP) y un mapa con el tramo y el `entorno` (`sin_datos` como «Sin datos: <motivo>»)."""
    _casos(2)
    for fichero in sorted((PAQUETES / INE).glob("*.json")):
        documento = _json(fichero)
        if fichero.name == "indice.json":
            assert indicio_package_problems(documento, "indice") == ()
            continue
        assert indicio_package_problems(documento, "paquete") == (), fichero.name
        assert documento["aviso"] == WARNING, fichero.name
        assert documento["propiedades"]["aviso"] == WARNING, fichero.name
    # Las claves que valida y pinta la interfaz son exactamente las del dominio.
    claves = node_eval_json(
        "import { CLAVES_PAQUETE_INDICIO, CAPAS_ENTORNO } from './public/js/paquete-indicio.js';\n"
        "process.stdout.write(\n"
        "  JSON.stringify({ claves: CLAVES_PAQUETE_INDICIO, capas: CAPAS_ENTORNO }));"
    )
    assert isinstance(claves, dict)
    assert sorted(claves["claves"]) == sorted(INDICIO_PACKAGE_KEYS)
    entorno = INDICIO_PACKAGE_KEYS["entorno"]
    assert isinstance(entorno, dict)
    assert sorted(claves["capas"]) == sorted(entorno)
    entradas_indice = INDICIO_INDEX_KEYS["indicios"]
    assert isinstance(entradas_indice, list) and entradas_indice[0]["tramo_id"] == "s"


def test_ca2_fixtures_producidas_por_el_codigo_real() -> None:
    """CA2 (fixture): lo versionado en `tests/fixtures/backoffice_indicios/paquetes/` es lo que
    genera hoy el código de #563 (regenerar con
    `uv run python -m tests.fixtures.backoffice_indicios.generar`)."""
    esperado = generar.package_files()
    versionado = {
        p.relative_to(PAQUETES): p.read_bytes() for p in sorted(PAQUETES.rglob("*")) if p.is_file()
    }
    assert versionado == esperado


def test_ca3_la_ficha_es_ciega() -> None:
    """CA3. Dada la ficha, cuando se carga, entonces es ciega: solo pide
    `GET /api/indicios/mis-decisiones` y no muestra decisiones de otras personas salvo las de la
    disputa a quien desempata, como la de candidatos."""
    _casos(3)


def test_ca4_tu_decision_con_dos_botones() -> None:
    """CA4. Dada «Tu decisión» en la ficha del indicio, cuando la revisora pulsa Aprobar o
    Rechazar, entonces envía `POST /api/indicios/decisiones` con la huella del paquete abierto;
    solo hay dos botones (sin «Dudoso»); la nota es obligatoria al rechazar y al desempatar, con el
    tope de 500; los errores de la API salen con los textos fijos existentes."""
    _casos(4)
    fuente = (JS / "pagina-ficha-indicio.js").read_text(encoding="utf-8")
    assert '"/api/indicios/decisiones"' in (JS / "pagina-decision.js").read_text(encoding="utf-8")
    assert "DECISIONES_INDICIOS" in fuente and "tramo_sha256" in fuente


def test_ca5_textos_nuevos_con_marca_y_copia_fiel() -> None:
    """CA5. Dados los textos nuevos que ve la revisora (títulos de las páginas y secciones propias
    del indicio, «sin paquetes desplegados», estados que no tenga ya `TEXTOS`), cuando se revisan,
    entonces están en `domain/indicio_review_texts.py` con la marca `INDICIO_REVIEW_TEXT_VALIDATION`
    (patrón `TextValidation`: fecha, URL del comentario del fundador y huella) y copiados en
    `TEXTOS_INDICIOS` de `config.js` con un test que los compara; pasan `banned_words_in`; y
    `armar-backoffice --municipio-indicios` sale con 1 sin escribir si la marca no es vigente.
    Los textos exactos los presenta el diseñador al fundador en un comentario de esta issue antes
    de poner la marca; sin su visto bueno no se fusiona."""
    _casos(5)
    copia = node_eval_json(
        "import { TEXTOS_INDICIOS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_INDICIOS));"
    )
    assert copia == INDICIO_REVIEW_TEXTS
    assert indicio_review_text_problems() == ()
    # Todo texto de la interfaz que no sea de TEXTOS está en la copia: las vistas solo usan claves
    # que existen en `TEXTOS_INDICIOS`.
    for nombre in NUEVOS_JS:
        fuente = (JS / nombre).read_text(encoding="utf-8")
        for clave in re.findall(r"(?:nuevos|TEXTOS_INDICIOS)\.([a-z_]+)", fuente):
            assert clave in INDICIO_REVIEW_TEXTS, (nombre, clave)
    # Las páginas estáticas repiten textos de la copia: han de coincidir. #760: `index.html` es la
    # portada y `indicios.html` solo redirige a ella, así que ya no repiten los enlaces entre las
    # dos colas ni el «cargando» de la cola (las colas viven en la página de cada municipio).
    assert INDICIO_REVIEW_TEXTS["ficha_cargando"] in (PUBLIC / "ficha-indicio.html").read_text(
        encoding="utf-8"
    )
    assert compute_indicio_review_text_hash() == approved_mark().text_hash


def test_ca5_armar_indicios_exige_la_marca_vigente(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5 (puerta): sin la marca vigente, `armar-backoffice --municipio-indicios` sale con 1 sin
    escribir nada y sin repetir ningún texto; con la huella vigente arma; con otra huella, no."""
    paquetes = tmp_path / "paquetes"
    for name, data in generar.package_files().items():
        (paquetes / name).parent.mkdir(parents=True, exist_ok=True)
        (paquetes / name).write_bytes(data)
    argv = (
        "armar-backoffice",
        "--paquetes-indicios",
        str(paquetes),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / "despliegue"),
        "--municipio-indicios",
        INE,
    )
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", None)
    code, out, err = _run(capsys, *argv)
    assert code == 1 and "sin marca de validación" in err and out == ""
    assert not (tmp_path / "despliegue").exists()
    assert not any(text in err for text in INDICIO_REVIEW_TEXTS.values())
    mark = approved_mark()
    monkeypatch.setattr(
        review_texts,
        "INDICIO_REVIEW_TEXT_VALIDATION",
        type(mark)(mark.validated_by_founder, mark.validation_url, "0" * 64),
    )
    code, _, err = _run(capsys, *argv)
    assert code == 1 and "visto bueno nuevo" in err
    assert not (tmp_path / "despliegue").exists()
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", mark)
    code, out, err = _run(capsys, *argv)
    assert code == 0, err
    assert (
        tmp_path / "despliegue" / "public" / "paquetes-indicios" / INE / "indice.json"
    ).is_file()


def test_ca6_nada_de_lo_existente_se_rompe_y_los_ficheros_nuevos_cumplen_la_csp() -> None:
    """CA6. Dada la ficha y la cola de candidatos, cuando corren sus tests (#394, #464), entonces
    pasan sin tocar sus aserciones; las copias fieles de `site/` siguen atadas por bytes; ningún
    fichero nuevo de `public/` tiene script en línea, `innerHTML`, estilos en línea, `console.` ni
    URL absolutas fuera de la lista de hosts."""
    _casos(6)
    prohibidos = (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        'setAttribute("style"',
        "eval(",
        "new Function",
        "bindPopup",
        "setContent(",
        "console.",
    )
    for nombre in NUEVOS_JS:
        texto = (JS / nombre).read_text(encoding="utf-8")
        sin_comentarios = re.sub(r"^\s*//.*$", "", texto, flags=re.MULTILINE)
        for prohibido in prohibidos:
            assert prohibido not in sin_comentarios, (nombre, prohibido)
        urls = re.findall(r"https?://[^\s\"'`)]+", sin_comentarios)
        assert urls == [], (nombre, urls)
        llama = re.search(r"(?<![.\w])fetch\s*\(", sin_comentarios) is not None
        # #760 movió la cola a la página de cada municipio; #969 devolvió `/indicios` con la cola
        # única del ámbito, así que `inicio-indicios.js` vuelve a pedir a la red.
        assert llama == (nombre in ("ficha-indicio.js", "inicio-indicios.js")), nombre
    for nombre in NUEVAS_PAGINAS:
        html = (PUBLIC / nombre).read_text(encoding="utf-8")
        for prohibido in ("style=", "<style", "http://", "https://", "javascript:"):
            assert prohibido not in html, (nombre, prohibido)
        assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE), nombre
        assert '<meta name="robots" content="noindex">' in html, nombre
    # Ningún dato en `public/`: el armado es quien coloca `paquetes-indicios/`.
    assert not (PUBLIC / "paquetes-indicios").exists()
    assert not list(PUBLIC.rglob("*.json"))


def test_ca7_guion_y_documento_de_las_capturas() -> None:
    """CA7 (parte que no necesita navegador): el documento de diseño lista cuatro capturas, de
    escritorio y móvil, de la cola con todos los estados y de la ficha con una decisión rechazada
    por huella caducada; el guion `capturar-indicio.mjs` las saca con datos sintéticos, la API y
    los servicios oficiales (también los WMS) simulados (imagen neutra «imagen de prueba»)."""
    diseno = DISENO.read_text(encoding="utf-8")
    nombres = [
        n
        for n in diseno.replace("(", " ").replace(")", " ").split()
        if n.startswith("capturas/ficha-indicio-backoffice/")
    ]
    assert len(nombres) == len(set(nombres)) == 4
    for escena in ("cola", "huella-caducada"):
        for pantalla in ("escritorio", "movil"):
            assert any(f"-{escena}-{pantalla}-" in n for n in nombres), (escena, pantalla)
    guion = (WORKER / "test" / "capturar-indicio.mjs").read_text(encoding="utf-8")
    assert "imagen de prueba" in guion and "ruta.fulfill(" in guion
    for host in ("www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"):
        assert f'"{host}"' in guion, host
    assert "huella_caducada" in guion and "mis_decisiones_indicios@1" in guion
    assert CAPTURAS.parent.name == "capturas" and CAPTURAS.name == "ficha-indicio-backoffice"


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_capturas_de_escritorio_y_movil() -> None:
    """CA7 [local]. Capturas de la cola y de la ficha del indicio con datos sintéticos y los WMS
    desviados a una imagen neutra en `docs/diseno/capturas/ficha-indicio-backoffice/` (guion
    `infra/revision-worker/test/capturar-indicio.mjs`).

    `pendiente-local`: en las Actions del agente el navegador pide aprobación; las saca el
    fundador con `PW_DIR=<dir> node infra/revision-worker/test/capturar-indicio.mjs` y las
    versiona en la PR. Para pasarlo: `uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_567.py`. Va marcado también `integration` porque el paso «Tests
    unitarios» de CI no excluye `fuera_de_ci` (lección de #394)."""
    diseno = DISENO.read_text(encoding="utf-8")
    nombres = sorted(
        n.rsplit("/", 1)[1]
        for n in diseno.replace("(", " ").replace(")", " ").split()
        if n.startswith("capturas/ficha-indicio-backoffice/")
    )
    pngs = sorted(CAPTURAS.glob("*.png"))
    assert [p.name for p in pngs] == nombres
    for png in pngs:
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", png.name
        assert png.stat().st_size < 400_000, png.name
    errores = CAPTURAS / "errores.txt"
    assert not errores.exists() or errores.read_text(encoding="utf-8") == ""


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_colmenar_real_pendiente_local() -> None:
    """CA8 [local] (nota del fundador, viene de #566 / PR #616: la prueba de extremo a extremo de
    CA10 de #566 pasa a esta historia). Con la ficha de indicios desplegada, el fundador pasa en
    local: `paquete-indicios` y `armar-backoffice --municipio-indicios 28043` y el despliegue;
    decide indicios reales de Colmenar con las dos revisoras; baja
    `GET /api/indicios/exportar?municipio=28043` a
    `data/raw/backoffice/exportacion_indicios_28043.json`; pasa
    `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_566.py` (su
    `test_ca10_colmenar_real_pendiente_local`) y lanza `importar-decisiones-indicios` y
    `revision-indicios`. Este test comprueba que la exportación existe y es de indicios."""
    exportacion = ROOT / "data" / "raw" / "backoffice" / "exportacion_indicios_28043.json"
    if not exportacion.is_file():
        pytest.skip("sin la exportación real de indicios (la baja el fundador en local)")
    documento = _json(exportacion)
    assert documento["esquema"] == "exportacion_indicios@1"
    assert documento["municipio"] == INE
