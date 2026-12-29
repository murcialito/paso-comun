"""Historia #760 — usabilidad del backoffice: portada por municipio con buscador, pestañas y vista
de mapa, `centro` en los índices, «Tu motivo», imágenes de revisión de los indicios sin ventana,
aviso en línea, glosario, orden de la ficha y el calificativo «estrechamiento: requiere deslinde»
de punta a punta (ADR 0134).

La interfaz y el Worker son JavaScript: sus casos de Node (`H760 CA<n>: …`, en
`infra/revision-worker/test/municipio.test.mjs` y `nota-calificativo.test.mjs`) se lanzan por
nombre con `node --test`, sin red, y se exige que pase cada nombre escrito (lección de #208). Aquí
van además los cruces con Python: paquetes e índices del código real, importación y listado del
calificativo y publicación sin él. Todo con fixtures SINTÉTICAS en `tmp_path`.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import hashlib
import json
import re
import tempfile
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner
from parcel_intel.adapters.kit_campo.reader import PublishedLayerFileReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_public_review_texts as public_review_texts
from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_package import (
    indicio_lines,
    indicio_package_problems,
    indicio_polygons,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    IndicioQualifier,
    IndicioReviewSet,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.review_imagery import MAX_REVIEW_WINDOWS, review_windows
from tests.acceptance.test_historia_735 import PAIRS as PAIRS_735
from tests.acceptance.test_historia_735 import REPO as REPO_735
from tests.application.test_publish_discrepancies import _approve, _Reviews, _Setup
from tests.fixtures.backoffice_indicios import generar
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    fingerprint_of,
    review_entry,
    write_reviews,
)
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)
from tests.network_guard import no_network

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

HISTORIA = 760
INE = "28043"
PUBLIC = WORKER / "public"
QUALIFIER: IndicioQualifier = "estrechamiento_requiere_deslinde"
AVISO = (
    "Indicio a verificar, no es un dictamen. Uso interno del backoffice de revisión: no se publica."
)
CAPTURAS = ROOT / "docs" / "diseno" / "capturas" / "backoffice-760"
WITHOUT_WINDOWS = generar.WITHOUT_WINDOWS_DIRECTORY / INE / f"{generar.ID_C}.json"

# Casos de Node escritos por criterio (al menos).
CASOS = {
    1: 4,
    2: 4,
    3: 2,
    4: 3,
    5: 3,
    6: 1,
    7: 2,
    8: 4,
    9: 4,
    10: 3,
    11: 2,
    13: 1,
    14: 3,
    15: 1,
    18: 4,
    19: 1,
    20: 8,
}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    assert_node_tests_pass(rf"^H{HISTORIA} CA{criterio}:", len(escritos))


@pytest.fixture
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Los importadores se niegan con CI o GITHUB_ACTIONS (lección de #295)."""
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _packages(published: dict[str, object], imagery: bool) -> dict[str, bytes]:
    """`paquete-indicios` con el código real sobre `published`, con o sin planificador."""
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        generar.write_published(root / "pub", published)
        case = BuildIndicioPackagesUseCase(
            source=PublishedIndicioFileReader(root / "pub"),
            layers=PublishedLayerFileReader(root / "pub"),
            sink=JsonIndicioPackageSink(root / "out"),
            imagery=WmsReviewImageryPlanner() if imagery else None,
        )
        assert case.execute([INE])[0].outcome == "escrito"
        return {p.name: p.read_bytes() for p in sorted((root / "out" / INE).glob("*.json"))}


# --- CA1-CA3 --------------------------------------------------------------------------------------


def test_ca1_ficha_centrada_y_vuelta_al_mapa_del_municipio() -> None:
    """CA1. Dada la ficha de un indicio o de un tramo a verificar, cuando se abre, entonces el mapa sale centrado y encuadrado en el tramo (ya lo hace; se conserva) y, al venir desde la vista de mapa del municipio, el caso elegido sale resaltado y en el encuadre que tenía el mapa (volver mantiene municipio, pestaña y zona)."""
    _casos(1)


def test_ca2_mapa_del_municipio_resumen_minimo_y_estado_en_texto() -> None:
    """CA2. Dada la vista de mapa de un municipio, cuando se pincha un tramo, entonces se ve su resumen mínimo (rótulo, estado, confianza) y un enlace a su ficha; los tramos ya decididos por quien mira salen con su estado en texto, no solo en color."""
    _casos(2)


def test_ca3_franja_de_fuentes_plegada_y_atribuciones_visibles() -> None:
    """CA3. Dada la ficha con mapa, cuando se abre, entonces la franja de fuentes (procedencias, atribuciones y leyenda larga) está **plegada** tras un botón con icono y nombre accesible; al activarlo se despliega y se puede volver a plegar. Las atribuciones obligatorias de los fondos siguen visibles en el mapa (licencia) aunque la franja esté plegada."""
    _casos(3)
    css = (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8")
    assert ".pc-plegable__icono" in css and '.pc-plegable__boton[aria-expanded="true"]' in css


# --- CA4-CA7: portada, municipio, mapa ------------------------------------------------------------


def test_ca4_portada_con_buscador_y_nombres_de_la_tabla() -> None:
    """CA4. Dada la portada, cuando carga, entonces hay un buscador por comunidad, provincia o municipio (coincidencia sin tildes ni mayúsculas, por nombre y por código INE) y la lista de municipios con su nombre; sin coincidencias dice «sin resultados», no una lista vacía muda."""
    _casos(4)
    tabla = node_eval_json(
        "import { MUNICIPIOS_AMBITO } from './test/ambito-piloto.mjs';\n"
        "process.stdout.write(JSON.stringify(MUNICIPIOS_AMBITO));"
    )
    assert isinstance(tabla, list)
    # La tabla INE → nombre es la del dominio, en su orden, y casa con el índice de indicios.
    assert [(m["ine"], m["nombre"]) for m in tabla] == [
        (m.ine_code, m.name) for m in CADASTRE_MUNICIPALITIES
    ]
    assert {m["provincia"] for m in tabla} == {"Madrid"}
    assert {m["comunidad"] for m in tabla} == {"Comunidad de Madrid"}
    indice = _json(generar.PACKAGES_DIRECTORY / INE / "indice.json")
    assert next(m["nombre"] for m in tabla if m["ine"] == INE) == indice["nombre_municipio"]


def test_ca5_municipio_con_dos_pestanas_y_estado_en_la_url() -> None:
    """CA5. Dado un municipio elegido, entonces se ve su nombre (no solo el código) y dos pestañas: **Indicios** y **Tramos a verificar** (los candidatos), cada una con su recuento, su lista actual y sus filtros actuales, y una vista de mapa conmutable con la lista. La pestaña elegida se conserva en la URL."""
    _casos(5)
    html = (PUBLIC / "municipio.html").read_text(encoding="utf-8")
    assert 'src="js/inicio-municipio.js"' in html and 'src="vendor/leaflet/leaflet.js"' in html


def test_ca6_municipio_sin_paquetes() -> None:
    """CA6. Dado un municipio sin paquetes desplegados, cuando se elige, entonces dice «sin paquetes desplegados» sin romper los demás."""
    _casos(6)


def test_ca7_centro_en_los_indices_sin_tocar_huellas() -> None:
    """CA7. La vista de mapa necesita una posición por caso: el índice de paquetes (candidatos e indicios) lleva el centro de cada tramo en WGS84 con 5 decimales, **sin entrar en la huella** ni cambiar ningún id. Los índices antiguos sin ese campo siguen leyéndose (la vista de mapa lo dice y se queda en la lista)."""
    _casos(7)
    indicios = _json(generar.PACKAGES_DIRECTORY / INE / "indice.json")
    candidatos = _json(ROOT / "tests/fixtures/backoffice_ficha/completa" / INE / "indice.json")
    for entrada in [*indicios["indicios"], *candidatos["candidatos"]]:
        lon, lat = entrada["centro"]
        assert -180 <= lon <= 180 and -90 <= lat <= 90
        for valor in (lon, lat):
            assert len(repr(valor).split(".")[-1]) <= 5, valor
    # Un índice sin `centro` sigue valiendo en el dominio.
    antiguo = json.loads(json.dumps(indicios))
    for entrada in antiguo["indicios"]:
        del entrada["centro"]
    paquete = _json(generar.PACKAGES_DIRECTORY / INE / f"{generar.ID_A}.json")
    assert indicio_package_problems(paquete, "paquete") == ()


# --- CA8-CA9: tu motivo ---------------------------------------------------------------------------


def test_ca8_tu_decision_y_tu_motivo() -> None:
    """CA8. Dada una decisión propia con nota, cuando se abre la ficha, entonces se ve «Tu decisión: rechazado · hora» y debajo **tu motivo**, tal como lo escribiste. Sin nota (aprobaciones), no sale nada."""
    _casos(8)


def test_ca9_lectura_de_la_nota_propia() -> None:
    """CA9. Dada la lectura de la nota propia, entonces solo devuelve la última decisión de quien pregunta, requiere permiso de decidir, no repite el cuerpo en errores y no revela notas de otras personas; con huella caducada se muestra marcada «de una versión anterior»."""
    _casos(9)


# --- CA10-CA12, CA19: imágenes de revisión --------------------------------------------------------


def test_ca10_indicio_sin_ventana_con_serie_de_revision() -> None:
    """CA10. Dado un indicio sin ventana en el paquete, cuando se abre su ficha, entonces la sección de imágenes muestra la serie de épocas generada con el servicio oficial para el cuadro del tramo, con atribución y el aviso fijo; si una imagen falla, «Imagen no disponible» solo en ese hueco."""
    _casos(10)
    paquete = _json(WITHOUT_WINDOWS)
    assert paquete["propiedades"]["imagenes_comparacion"]["ventanas"] == []
    assert indicio_package_problems(paquete, "paquete") == ()
    bloque = paquete["imagenes_revision"]
    assert bloque["metodo"] == "imagenes_revision@1" and bloque["recortado"] is False
    hosts = {
        re.match(r"https://([^/]+)/", i["url"]).group(1)  # type: ignore[union-attr]
        for v in bloque["ventanas"]
        for i in v["imagenes"]
    }
    assert hosts == {"www.ign.es", "idem.comunidad.madrid"}
    assert all(i["atribucion"] for v in bloque["ventanas"] for i in v["imagenes"])
    # Las URL no llevan la capa catastral ni nada que no sea bbox, capa y tamaño.
    assert "catastro" not in json.dumps(bloque).lower()


def test_ca11_indicio_con_ventanas_se_ve_como_hoy() -> None:
    """CA11. Dado un indicio que ya trae ventanas, entonces se ve exactamente lo de hoy."""
    _casos(11)
    con = _packages(generar.published_with_real_warning(), imagery=True)
    sin = _packages(generar.published_with_real_warning(), imagery=False)
    assert con == sin
    assert all(
        "imagenes_revision" not in json.loads(b) for n, b in con.items() if n != "indice.json"
    )


@pytest.mark.integration
@pytest.mark.red
def test_ca12_las_urls_generadas_responden_con_imagen() -> None:
    """CA12. [integración] Las URL generadas responden 200 con imagen en `www.ign.es` y `idem.comunidad.madrid` para un tramo de cada municipio con datos."""
    datos = ROOT / "site" / "datos"
    reader = PublishedIndicioFileReader(datos)
    planner = WmsReviewImageryPlanner()
    probados = 0
    for municipio in CADASTRE_MUNICIPALITIES:
        file = reader.read(municipio.ine_code)
        if file is None:
            continue
        for item in reviewable_indicios(file):
            imagery = planner.plan(indicio_lines(item), indicio_polygons(item))
            if imagery is None:
                continue
            por_host: dict[str, str] = {}
            for window in imagery.windows:
                for image in window.images:
                    host = image.url.split("/")[2]
                    por_host.setdefault(host, image.url)
            for url in por_host.values():
                request = urllib.request.Request(url, headers={"User-Agent": "paso-comun-test"})
                with urllib.request.urlopen(request, timeout=60) as respuesta:  # noqa: S310
                    assert respuesta.status == 200, url
                    assert respuesta.headers.get_content_type().startswith("image/"), url
            probados += 1
            break
    assert probados > 0


def test_ca19_tramo_largo_cuatro_ventanas_y_recortado() -> None:
    """CA19. Dado un indicio sin ventana cuyo tramo pide más de 4 ventanas, entonces el paquete lleva las 4 primeras con `recortado: true` y la ficha lo avisa."""
    _casos(19)
    largo = MultiLineGeometry((((450000.0, 4430000.0), (470000.0, 4430000.0)),), 25830)
    windows, truncated = review_windows(largo)
    assert truncated and len(windows) == MAX_REVIEW_WINDOWS == 4


# --- CA13-CA16: aviso, glosario, orden, restricciones ---------------------------------------------


def test_ca13_aviso_en_linea_en_todas_las_paginas() -> None:
    """CA13. Dada cualquier ficha o cola, entonces el aviso «Indicio a verificar, no es un dictamen. Uso interno del backoffice de revisión: no se publica.» sale como una línea pequeña con icono (no un bloque destacado), siempre presente, con el texto íntegro disponible al pulsar o enfocar, y no desaparece en móvil. Es un principio del proyecto: un test comprueba que está en todas las páginas."""
    _casos(13)
    for pagina in sorted(PUBLIC.glob("*.html")):
        assert f'<p class="pc-ficha-aviso">{AVISO}</p>' in pagina.read_text("utf-8"), pagina.name
    css = (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8")
    regla = re.search(r"\n\.pc-ficha-aviso \{(.*?)\}", css, re.S)
    assert regla is not None
    assert "font-size: var(--text-sm)" in regla.group(1) and "background" not in regla.group(1)
    assert re.search(r"\.pc-ficha-aviso::before \{[^}]*content: \"i\" / \"\"", css)
    # Ninguna regla lo esconde en móvil.
    assert not re.search(r"\.pc-ficha-aviso[^{]*\{[^}]*display:\s*none", css)


def test_ca14_glosario_con_marca_e_interruptor() -> None:
    """CA14. Dado un término interno (`metodo`: `candidato_corte@2`, «apoya existencia_previa», «conjunto validacion-v1» y los que el arquitecto localice en las fichas), cuando se ve, entonces lleva al lado un «?» con explicación en lenguaje llano (qué mide y qué no dice), o se sustituye por la frase llana con el término técnico como detalle. Los textos van en `config.js`, sin nombres ni acusaciones, con marca del fundador si el ADR 0107 lo exige para esos rótulos."""
    _casos(14)
    guia = node_eval_json(
        "import { GLOSARIO, TEXTOS_GUIA, TEXTOS_NAVEGACION, GUIA_VALIDACION, GUIA_VALIDADA, textoCanonicoGuia } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify({ GLOSARIO, TEXTOS_GUIA, TEXTOS_NAVEGACION, GUIA_VALIDACION, GUIA_VALIDADA, canonico: textoCanonicoGuia() }));"
    )
    assert isinstance(guia, dict)
    textos = [
        *(v["texto"] for v in guia["GLOSARIO"].values()),
        *guia["TEXTOS_GUIA"].values(),
        *(v for v in guia["TEXTOS_NAVEGACION"].values() if isinstance(v, str)),
    ]
    for texto in textos:
        assert not banned_words_in(texto), (texto, banned_words_in(texto))
        assert not CADASTRAL_REFERENCE_RE.search(texto), texto
    # Interruptor y marca a la par; la huella, la de los textos (aquí, sin marca: apagado).
    assert guia["GUIA_VALIDADA"] is (guia["GUIA_VALIDACION"] is not None)
    if guia["GUIA_VALIDACION"] is not None:
        assert guia["GUIA_VALIDACION"] == hashlib.sha256(guia["canonico"].encode()).hexdigest()


def test_ca15_resumen_antes_que_la_decision() -> None:
    """CA15. Dada la ficha de un indicio o de un tramo a verificar, entonces el resumen en lenguaje llano es lo primero tras el título y la caja de decisión va después; con el teclado y en móvil el orden de lectura coincide con el visual."""
    _casos(15)
    css = (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8")
    # El orden visual es el del DOM: ninguna regla reordena las secciones de la ficha.
    assert not re.search(r"\.pc-(ficha-seccion|decision)[^{]*\{[^}]*\border:", css)


def test_ca16_sin_dependencias_ni_csp_nuevas_ni_nada_en_site_y_con_capturas() -> None:
    """CA16. Sin dependencias nuevas de terceros, sin cambios en la CSP más allá de lo que haga falta (ninguno previsto), sin cambios en ids ni huellas, sin nada nuevo en `site/`. Accesible por teclado, con contraste y sin depender del color. Capturas del navegador (escritorio y móvil) de portada, municipio con mapa, ficha y decisión con motivo en el informe de la PR."""
    vendor = sorted(
        p.relative_to(PUBLIC / "vendor").as_posix()
        for p in (PUBLIC / "vendor").rglob("*")
        if p.is_file()
    )
    assert vendor == ["leaflet/LICENSE", "leaflet/leaflet.css", "leaflet/leaflet.js"]
    csp = (WORKER / "src" / "respuestas.js").read_text(encoding="utf-8")
    assert (
        "img-src 'self' https://www.ign.es https://idem.comunidad.madrid https://ovc.catastro.meh.es; "
        in csp
    )
    assert "connect-src 'self'" in csp and "script-src 'self'" in csp
    paquete = json.loads((WORKER / "package.json").read_text(encoding="utf-8"))
    assert not paquete.get("dependencies")
    # Nada del backoffice en `site/`.
    for fichero in (ROOT / "site").rglob("*"):
        if fichero.is_file() and fichero.suffix in {".html", ".js", ".css"}:
            texto = fichero.read_text(encoding="utf-8")
            for marca in ("municipio.html", "TEXTOS_NAVEGACION", "mi-nota", QUALIFIER):
                assert marca not in texto, (fichero, marca)
    capturas = sorted(p.name for p in CAPTURAS.glob("*.png"))
    for escena in ("portada", "municipio-mapa", "ficha-indicio", "decision"):
        assert any(escena in c for c in capturas), escena
    assert any("escritorio" in c for c in capturas) and any("movil" in c for c in capturas)
    assert len(capturas) <= 8 and all((CAPTURAS / c).stat().st_size < 400_000 for c in capturas)


# --- CA17: ids y huellas --------------------------------------------------------------------------


def test_ca17_ids_y_huellas_iguales_y_paquetes_con_ventanas_byte_a_byte() -> None:
    """CA17. Dados `paquete-evidencia` y `paquete-indicios` sobre las mismas entradas antes y después del cambio, entonces los ids, `candidate_sha256` y `tramo_sha256` son iguales, y los paquetes de indicios que ya traían ventanas publicadas salen byte a byte iguales. Solo los índices ganan `centro`."""
    sin_ventana = generar.published_without_windows()
    antes = _packages(sin_ventana, imagery=False)
    despues = _packages(sin_ventana, imagery=True)
    assert antes.keys() == despues.keys()
    for nombre in antes:
        a, d = json.loads(antes[nombre]), json.loads(despues[nombre])
        if nombre == "indice.json":
            assert a == d
            continue
        assert (a["tramo_id"], a["tramo_sha256"], a["indicio"]) == (
            d["tramo_id"],
            d["tramo_sha256"],
            d["indicio"],
        )
        if a["propiedades"]["imagenes_comparacion"]["ventanas"]:
            assert antes[nombre] == despues[nombre], nombre
        else:
            d.pop("imagenes_revision")
            assert a == d, nombre
    # El índice de candidatos solo gana `centro` (el oráculo de #746 lo compara sin él).
    candidatos = _json(ROOT / "tests/fixtures/backoffice_ficha/completa" / INE / "indice.json")
    assert all("centro" in c for c in candidatos["candidatos"])


# --- CA18, CA20-CA22: nota propia y calificativo -------------------------------------------------


def test_ca18_cada_persona_su_nota() -> None:
    """CA18. Dadas dos personas con decisión y nota sobre el mismo tramo, cuando cada una pide `…/mi-nota`, entonces recibe solo la suya. Sin decisión propia, la respuesta trae `decision: null`. Sin permiso de decidir, o con la identidad de servicio, responde 403. Ningún error lleva nota ni alias."""
    _casos(18)


def test_ca20_calificativo_en_la_ficha_y_en_el_worker() -> None:
    """CA20. Dada la ficha de un indicio, cuando se aprueba, entonces se puede marcar «Estrechamiento: requiere deslinde» y el Worker lo guarda con la decisión. En una pestaña Indicios se cuenta y se filtra, y «Tu decisión» lo muestra. El Worker responde 400 y no guarda nada si el calificativo va con `rechazado`, trae un valor fuera de la lista cerrada o repetido, o llega a la ruta de candidatos."""
    _casos(20)
    listas = node_eval_json(
        "import { CALIFICATIVOS_INDICIOS as front } from './public/js/config.js';\n"
        "import { CALIFICATIVOS_INDICIOS as worker } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify({ front, worker }));"
    )
    assert listas == {"front": list(INDICIO_QUALIFIERS), "worker": list(INDICIO_QUALIFIERS)}


def _export(decisions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "esquema": "exportacion_indicios@1",
        "municipio": INE,
        "exportado_en": "2027-01-20T08:00:00Z",
        "regimen": "transicion",
        "decisiones": decisions,
        "resumen": {
            "tramos_con_decisiones": len(decisions),
            "tramos_exportados": len(decisions),
            "decisiones_exportadas": len(decisions),
            "no_exportados": {
                "una_sola_decision": 0,
                "disputa_sin_desempate": 0,
                "huella_caducada": 0,
                "fuera_del_indice": 0,
                "inconsistente": 0,
            },
        },
    }


def _decision(
    calificativos: list[str] | None = None, decidido_en: str = "2027-01-15T08:00:02Z"
) -> dict[str, Any]:
    decision: dict[str, Any] = {
        "tramo_id": ID_A,
        "tramo_sha256": fingerprint_of(ID_A),
        "decision": "aprobado",
        "revisora": "revisora-a",
        "decidido_en": decidido_en,
        "decision_id": hashlib.sha256(decidido_en.encode()).hexdigest()[:16],
        "modalidad": "simple",
    }
    if calificativos is not None:
        decision["calificativos"] = calificativos
    return decision


def _import(tmp_path: Path, document: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> str:
    entrada = tmp_path / "e.json"
    entrada.write_text(json.dumps(document), encoding="utf-8")
    argv = [
        "importar-decisiones-indicios",
        "--municipio",
        INE,
        "--entrada",
        str(entrada),
        "--curated",
        str(tmp_path / "curated"),
        "--publicado",
        str(tmp_path / "pub"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    capsys.readouterr()
    assert int(args.func(args)) == 0, capsys.readouterr().err
    return capsys.readouterr().out


def _roster(tmp_path: Path) -> None:
    generar.write_published(tmp_path / "pub")
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": ["revisora-a"], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )


@pytest.mark.usefixtures("_sin_guarda")
def test_ca21_importar_lleva_el_calificativo_a_curated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA21. Dada una aprobación con calificativo, cuando se exporta e importa con `importar-decisiones-indicios`, entonces llega a `curated/indicios/<ine>/revisiones/<alias>.json` como `calificativos: ["estrechamiento_requiere_deslinde"]`, sin texto libre ni dato de titularidad. Un fichero de `curated/` sin la clave se lee igual. Volver a importar sin cambios da `sin_cambios`, y añadir el calificativo a una aprobación ya importada cuenta como cambio."""
    _roster(tmp_path)
    fichero = tmp_path / "curated" / INE / "revisiones" / "revisora-a.json"
    # Primero sin calificativo: el fichero no lleva la clave y se lee como siempre.
    _import(tmp_path, _export([_decision()]), capsys)
    (entrada,) = _json(fichero)["revisiones"]
    assert "calificativos" not in entrada
    # Añadirlo a la aprobación ya importada (en el backoffice es una decisión nueva, con su
    # hora) cuenta como cambio.
    despues = "2027-01-16T09:30:00Z"
    out = _import(tmp_path, _export([_decision([QUALIFIER], despues)]), capsys)
    assert "actualizadas=1" in out and f"1 con calificativo {QUALIFIER}" in out
    (entrada,) = _json(fichero)["revisiones"]
    assert entrada["calificativos"] == [QUALIFIER]
    texto = fichero.read_text(encoding="utf-8")
    assert not CADASTRAL_REFERENCE_RE.search(texto) and "titular" not in texto.lower()
    # Volver a importar lo mismo: sin cambios.
    out = _import(tmp_path, _export([_decision([QUALIFIER], despues)]), capsys)
    assert "nuevas=0 actualizadas=0 sin_cambios=1" in out


def _listing(tmp_path: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> str:
    args = cli._build_parser().parse_args(
        [
            "revision-indicios",
            "--municipio",
            INE,
            "--publicado",
            str(tmp_path / "pub"),
            "--curated",
            str(tmp_path / "curated"),
            "--revisoras",
            str(tmp_path / "revisoras.json"),
            *extra,
        ]
    )
    capsys.readouterr()
    args.func(args)  # sale con 1 si hay revisiones caducadas: es lo que se prueba
    return capsys.readouterr().out


def test_ca22_revision_indicios_cuenta_y_lista_y_no_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA22. Dado un municipio con aprobaciones con calificativo, cuando se ejecuta `revision-indicios`, entonces cuenta los tramos aprobados con calificativo vigente, y con `--calificativo estrechamiento_requiere_deslinde` los lista. Una aprobación caducada no cuenta. `publicar-discrepancias` deja `site/` byte a byte igual con y sin calificativos: no se publica y ningún texto afirma una ilegalidad."""
    _roster(tmp_path)
    con = {**review_entry(ID_A, INDICIO_AB, "revisora-a"), "calificativos": [QUALIFIER]}
    caducada = {
        **review_entry(ID_B, INDICIO_AB, "revisora-a", sha="0" * 64),
        "calificativos": [QUALIFIER],
    }
    sin = review_entry(ID_D, INDICIO_D, "revisora-a")
    write_reviews(tmp_path / "curated", "revisora-a", [con, caducada, sin])
    listado = _listing(tmp_path, capsys)
    assert "  estrechamiento de la franja: 1" in listado
    solo = _listing(tmp_path, capsys, "--calificativo", QUALIFIER)
    lineas = solo.splitlines()
    assert lineas[0] == f"{INE}: estrechamiento de la franja: 1"
    assert len(lineas) == 2 and lineas[1].startswith(f"  {ID_A} ")
    assert ID_B not in solo and ID_D not in solo
    # La publicación ignora el calificativo: mismos bytes con y sin él.
    monkeypatch.setattr(
        public_review_texts,
        "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION",
        TextValidation(
            date(2026, 12, 9),
            "https://example.invalid/sintetico",
            public_review_texts.compute_indicio_public_review_text_hash(),
        ),
    )
    salidas = []
    casos: tuple[tuple[str, tuple[IndicioQualifier, ...]], ...] = (
        ("sin", ()),
        ("con", (QUALIFIER,)),
    )
    for nombre, calificativos in casos:
        directorio = tmp_path / nombre
        base = _Setup(PAIRS_735, sink=GeoJsonPublishedDiscrepancySink(directorio / "x", REPO_735))
        base.use_case.execute([INE])
        file = PublishedIndicioFileReader(directorio / "x").read(INE)
        assert file is not None
        item = reviewable_indicios(file)[0]
        review = replace(_approve(item), qualifiers=calificativos)
        sink = GeoJsonPublishedDiscrepancySink(directorio / "site", REPO_735)
        setup = _Setup(PAIRS_735, reviews=_Reviews(IndicioReviewSet((review,))), sink=sink)
        assert setup.use_case.execute([INE]).failures == ()
        salidas.append(
            {
                p.relative_to(directorio / "site").as_posix(): p.read_bytes()
                for p in sorted((directorio / "site").rglob("*"))
                if p.is_file()
            }
        )
    assert salidas[0] == salidas[1] and salidas[0]
    for contenido in salidas[1].values():
        texto = contenido.decode("utf-8", errors="ignore")
        assert QUALIFIER not in texto and "requiere deslinde" not in texto
