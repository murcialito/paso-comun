"""Historia #825: capa informativa de trazados de prioridad baja en el visor (ADR 0145).

Python: `publicar-discrepancias` publica `informativo` y el bloque `indicios_informativos` con los
dobles de #735 (`tests/acceptance/test_historia_735.py`). Visor: tests de módulo de
`tests/site/visor.test.mjs` con el prefijo «H825 CAn», sobre ficheros sintéticos.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.cli import main
from parcel_intel.domain import indicio_informative_texts as informative
from parcel_intel.domain.indicio_informative_texts import (
    INFORMATIVE_CARD_TEXTS,
    INFORMATIVE_LAYER_NOTE,
    INFORMATIVE_LAYER_TITLE,
)
from parcel_intel.domain.indicio_package import (
    REVIEW_OUTPUT_KEYS,
    build_indicio_package,
    indicio_fingerprint,
    indicio_package_problems,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_public_marks import IndicioReviewNotes
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    IndicioQualifier,
    IndicioReviewSet,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.acceptance.test_historia_735 import (  # noqa: F401  (fixtures)
    ALIAS_B,
    INE,
    PAIRS,
    REPO,
    ROOT,
    _cli,
    _publish,
    _reject,
    _run_cli,
    base,
    texts_ok,
)
from tests.application.test_publish_discrepancies import _approve, _Reviews, _Setup
from tests.site.nodo import SITE, assert_node_tests_pass, copiar_visor

# ruff: noqa: E501, F811  (docstrings con el criterio literal; fixtures importadas de #735)

pytestmark = pytest.mark.acceptance

DESPLAZADO: IndicioQualifier = "desplazado_transitable"
DIFICIL: IndicioQualifier = "acceso_dificil_sin_ocupacion"
DESDIBUJADO: IndicioQualifier = "desdibujado_sin_ocupacion"
ESTRECHAMIENTO: IndicioQualifier = "estrechamiento_requiere_deslinde"
TEXTOS = (INFORMATIVE_LAYER_TITLE, INFORMATIVE_LAYER_NOTE, *INFORMATIVE_CARD_TEXTS.values())


def _con(item: Any, *qualifiers: IndicioQualifier, **kwargs: Any) -> Any:
    return replace(_approve(item, **kwargs), qualifiers=qualifiers)


def _reviews(*reviews: Any) -> _Reviews:
    return _Reviews(IndicioReviewSet(tuple(reviews)))


def _site_text(directory: Path) -> str:
    return "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(directory.rglob("*")) if p.is_file()
    )


# --- CA1 ---------------------------------------------------------------------------------


def test_ca1_informativo_con_los_textos_en_orden_y_sin_informativos_igual(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA1. Dado un tramo de indicio con marca pública «revisado» (ADR 0129 §3) cuyo estado lleva uno o más calificativos de `INFORMATIVE_QUALIFIERS`, cuando se ejecuta `publicar-discrepancias`, entonces su feature lleva `informativo = {"textos": [...]}` con el texto aprobado de cada calificativo, en el orden de `INDICIO_QUALIFIERS`. Un municipio sin tramos informativos sale byte a byte igual que antes (feature y `.procedencia.json`)."""
    first, second, *_ = base["items"]
    out = _publish(
        tmp_path,
        "con",
        reviews=_reviews(_con(first, DESPLAZADO, DESDIBUJADO), _con(second, DIFICIL)),
    )
    assert out.result.failures == ()
    by_id = out.by_id()
    assert by_id[first.tramo_id]["properties"]["informativo"] == {
        "textos": [INFORMATIVE_CARD_TEXTS[DESPLAZADO], INFORMATIVE_CARD_TEXTS[DESDIBUJADO]]
    }
    assert by_id[second.tramo_id]["properties"]["informativo"] == {
        "textos": [INFORMATIVE_CARD_TEXTS[DIFICIL]]
    }
    assert by_id[first.tramo_id]["properties"]["revision"]["estado"] == "revisado"
    # Sin tramos informativos: ni un byte distinto de lo de antes de #825.
    plain = _publish(tmp_path, "plain", reviews=_reviews(_approve(first)))
    narrowing = _publish(tmp_path, "narrow", reviews=_reviews(_con(first, ESTRECHAMIENTO)))
    assert plain.text == narrowing.text and plain.sidecar_text == narrowing.sidecar_text
    assert '"informativo"' not in plain.text
    assert "indicios_informativos" not in plain.sidecar_text


# --- CA2 ---------------------------------------------------------------------------------


def test_ca2_solo_decisiones_vigentes_y_ningun_identificador_publicado(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA2. Solo decisiones vigentes: un tramo con la aprobación caducada, en disputa, sin revisión resuelta o rechazado no lleva `informativo`. Un tramo con solo `estrechamiento_requiere_deslinde` no lo lleva; con `estrechamiento_requiere_deslinde` y `desplazado_transitable` lleva solo el texto del segundo. El identificador de ningún calificativo aparece en `site/datos/`."""
    first, second, *_ = base["items"]
    cases = {
        "caducada": _reviews(_con(first, DESPLAZADO, sha="9" * 64)),
        "disputa": _reviews(
            _con(first, DESPLAZADO), _reject(first, indicio_fingerprint(first), ALIAS_B)
        ),
        "rechazado": _reviews(_reject(first, indicio_fingerprint(first))),
        # Sin revisión del tramo (estado `proposed`); otro tramo sí la tiene.
        "sin_resolver": _reviews(_con(second, DESPLAZADO)),
        "estrechamiento": _reviews(_con(first, ESTRECHAMIENTO)),
    }
    for name, reviews in cases.items():
        out = _publish(tmp_path, name, reviews=reviews)
        assert out.result.failures == (), name
        feature = out.by_id().get(first.tramo_id)
        if name == "rechazado":  # #871 (ADR 0153): el rechazado ya no se publica
            assert feature is None, name
        else:
            assert feature is not None and "informativo" not in feature["properties"], name
        if name != "sin_resolver":
            assert "indicios_informativos" not in out.sidecar, name
    both = _publish(tmp_path, "ambos", reviews=_reviews(_con(first, ESTRECHAMIENTO, DESPLAZADO)))
    assert both.by_id()[first.tramo_id]["properties"]["informativo"] == {
        "textos": [INFORMATIVE_CARD_TEXTS[DESPLAZADO]]
    }
    for name in (*cases, "ambos"):
        published = _site_text(tmp_path / name)
        assert not any(q in published for q in INDICIO_QUALIFIERS), name


# --- CA3 y CA4: visor --------------------------------------------------------------------


def test_ca3_capa_desmarcada_reparte_los_tramos_y_falla_hacia_lo_visible(tmp_path: Path) -> None:
    """CA3. Dado el visor, cuando carga un municipio, entonces existe la capa «Trazados informativos (prioridad baja)» con su nota, desmarcada; los tramos con `informativo` válido se pintan solo en ella (estilo propio) y no en «Indicios a verificar». Los recuentos del panel de cada capa cuentan solo sus tramos. Un `informativo` de forma desconocida o con un texto que no es copia aprobada deja el tramo en la capa de indicios, sin marca, con un `console.error` por feature."""
    assert_node_tests_pass(r"^H825 CA3:", tmp_path, minimum=4)
    html = (SITE / "index.html").read_text(encoding="utf-8")
    fila = re.search(r'<label for="capa-discrepancias_informativas".*?</label>', html, re.S)
    assert fila is not None, "fila del panel"
    assert INFORMATIVE_LAYER_TITLE in fila.group(0) and INFORMATIVE_LAYER_NOTE in fila.group(0)
    casilla = re.search(r'<input[^>]*id="capa-discrepancias_informativas"[^>]*>', fila.group(0))
    assert casilla is not None and "checked" not in casilla.group(0), "desmarcada"
    assert 'id="recuento-discrepancias_informativas"' in html
    assert 'id="estado-discrepancias_informativas"' in html


def test_ca4_ficha_hermanos_y_enlaces_encienden_la_capa(tmp_path: Path) -> None:
    """CA4. Dada la ficha de un tramo informativo, cuando se abre, entonces muestra el título de la capa, los textos aprobados de `informativo`, la marca «Revisado a mano.» y el aviso de siempre (`aviso` de la feature). La lista de tramos hermanos del indicio incluye los de ambas capas; elegir uno de la otra capa, o abrir un enlace `?tramo=` a un tramo informativo (también por `ids_anteriores`), enciende su capa si estaba apagada."""
    assert_node_tests_pass(r"^H825 CA4:", tmp_path, minimum=3)


# --- CA5 ---------------------------------------------------------------------------------


def test_ca5_huella_paquete_kit_y_gpx(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA5. Dado un municipio con tramos informativos, cuando se calcula `huella_indicio@1`, se generan los paquetes de `paquete-indicios`, el kit de campo y el GPX, entonces la huella no cambia, `informativo` no llega al paquete (y la barrera lo veta como `revision` y `campo`), y el kit y `gpx.js` lo admiten y no lo exportan. La capa informativa no ofrece GPX ni avisos en esta historia."""
    first, *_ = base["items"]
    out = _publish(tmp_path, "site", reviews=_reviews(_con(first, DESPLAZADO)))
    file = PublishedIndicioFileReader(out.directory).read(INE)
    assert file is not None
    items = {i.tramo_id: i for i in reviewable_indicios(file)}
    assert "informativo" in items[first.tramo_id].feature.properties
    # La huella no cambia: la aprobación sigue vigente al republicar.
    assert indicio_fingerprint(items[first.tramo_id]) == indicio_fingerprint(first)
    # Paquete: fuera y vetado.
    assert "informativo" in REVIEW_OUTPUT_KEYS
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(
        file, items[first.tramo_id], {"vias_pecuarias": block, "camino_actual": block}
    )
    properties: Any = package["propiedades"]
    assert "informativo" not in properties
    assert indicio_package_problems(package, "paquete") == ()
    package["propiedades"] = {**properties, "informativo": {"textos": ["x"]}}
    assert "propiedades.informativo: resultado de la revisión fuera del paquete" in (
        indicio_package_problems(package, "paquete")
    )
    # Kit de campo y QField: lo admiten y no lo exportan (ni un byte distinto).
    assert "informativo" in ALLOWED_PROPERTIES["discrepancias"]
    fixtures = ROOT / "tests" / "fixtures" / "kit_campo" / "datos"

    def kit(name: str, with_block: bool) -> dict[str, bytes]:
        entrada = tmp_path / name / "entrada"
        shutil.copytree(fixtures, entrada)
        path = entrada / "discrepancias" / f"{INE}.geojson"
        document = json.loads(path.read_text(encoding="utf-8"))
        if with_block:
            for feature in document["features"]:
                feature["properties"]["informativo"] = {
                    "textos": [INFORMATIVE_CARD_TEXTS[DESPLAZADO]]
                }
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        salida = tmp_path / name / "salida"
        common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
        with contextlib.redirect_stdout(io.StringIO()):
            assert _cli("publicar-kit-campo", *common) == 0
            assert _cli("publicar-kit-campo-qfield", *common) == 0
        return {
            str(p.relative_to(salida)): p.read_bytes()
            for p in sorted(salida.rglob("*"))
            if p.is_file()
        }

    with_block, without = kit("k1", True), kit("k2", False)
    assert with_block == without and with_block
    # gpx.js y la capa sin GPX ni avisos: test de Node.
    assert_node_tests_pass(r"^H825 CA5:", tmp_path / "node")


# --- CA6 ---------------------------------------------------------------------------------


def _config_js(workdir: Path) -> dict[str, Any]:
    import subprocess

    copia = copiar_visor(workdir)
    guion = (
        'import { CONFIG, INFORMATIVOS_VALIDACION } from "./config.js";'
        'const capa = CONFIG.capas.find((c) => c.id === "discrepancias_informativas");'
        "console.log(JSON.stringify({ titulo: capa.titulo, nota: capa.nota,"
        " textos: CONFIG.textos.informativos, marca: INFORMATIVOS_VALIDACION }));"
    )
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida: dict[str, Any] = json.loads(proceso.stdout)
    return salida


def test_ca6_sin_la_marca_falla_y_las_copias_del_visor_son_las_de_python(
    base: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, texts_ok: TextValidation
) -> None:
    """CA6. Dados los textos, cuando hay un tramo informativo que publicar y la marca `INDICIO_INFORMATIVE_TEXT_VALIDATION` no es la vigente, entonces el municipio falla con un mensaje fijo (patrón ADR 0129 §6) y no se escribe nada; sin tramos informativos no se exige. Las copias de `config.js` (título, nota y los tres textos de ficha) son iguales a las constantes de Python (test) y `INFORMATIVOS_VALIDACION` de `config.js` lleva la misma huella."""
    first, *_ = base["items"]
    monkeypatch.setattr(informative, "INDICIO_INFORMATIVE_TEXT_VALIDATION", None)
    failed = _publish(tmp_path, "sin_marca", reviews=_reviews(_con(first, DESPLAZADO)))
    assert [f.reason for f in failed.result.failures] == [
        informative.INDICIO_INFORMATIVE_TEXTS_NOT_APPROVED
    ]
    assert failed.text == "" and not (tmp_path / "sin_marca").exists()
    ok = _publish(tmp_path, "sin_informativos", reviews=_reviews(_con(first, ESTRECHAMIENTO)))
    assert ok.result.failures == ()
    monkeypatch.undo()
    # Copias del visor.
    config = _config_js(tmp_path / "node")
    assert config["titulo"] == INFORMATIVE_LAYER_TITLE
    assert config["nota"] == INFORMATIVE_LAYER_NOTE
    assert config["textos"] == dict(INFORMATIVE_CARD_TEXTS)
    mark = informative.INDICIO_INFORMATIVE_TEXT_VALIDATION
    assert mark is not None and informative.indicio_informative_texts_approved()
    assert config["marca"]["sha256"] == mark.text_hash
    assert config["marca"]["fecha"] == mark.validated_by_founder.isoformat()
    assert_node_tests_pass(r"^H825 CA6:", tmp_path / "node2")


# --- CA7 ---------------------------------------------------------------------------------


def test_ca7_textos_sin_nombres_ids_referencias_ni_veredictos(tmp_path: Path) -> None:
    """CA7. Test estático de que los cinco textos no contienen nombres de vías, ids de tramo, referencias catastrales ni «corte», «desuso», «ilegal» o datos de titularidad; y de que `informativo` solo admite textos de la lista aprobada."""
    assert len(TEXTOS) == 5
    via_names = ("cañada", "cordel", "vereda", "colada", "descansadero", "abrevadero", "camino de")
    ownership = ("propietario", "titular", "finca de", "s.l", "s.a.", "dni", "nif")
    for text in TEXTOS:
        lowered = text.lower()
        # La nota aprobada (#820) solo nombra «corte» para negarlo: «no son cortes».
        checked = lowered.replace("no son cortes", "")
        for word in ("corte", "desuso", "ilegal", *via_names, *ownership):
            assert word not in checked, (word, text)
        for word in BANNED_WORDS:
            assert word.lower() not in checked, (word, text)
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert re.search(r"\b[0-9a-f]{16}\b", text) is None, "id de tramo"
    assert INFORMATIVE_LAYER_NOTE.count("no impiden el paso") == 1
    # `informativo` solo admite la lista aprobada: barrera del sink y del visor.
    assert_node_tests_pass(r"^H825 CA(3|7):", tmp_path, minimum=5)


# --- CA8 ---------------------------------------------------------------------------------


def test_ca8_bloque_indicios_informativos_y_recuento_en_la_cli(
    base: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    texts_ok: TextValidation,
) -> None:
    """CA8. Dado un municipio con tramos informativos, cuando se publica, entonces el `.procedencia.json` gana el bloque `indicios_informativos = {metodo: "capa_informativa_indicio@1", textos: {validado_por_fundador, url, huella}, recuento}` (sin ids), validado por el lector del sidecar; la CLI imprime el recuento por municipio."""
    from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink

    first, second, *_ = base["items"]
    reviews = _reviews(_con(first, DESPLAZADO), _con(second, DIFICIL, DESDIBUJADO))
    setup = _Setup(
        PAIRS, reviews=reviews, sink=GeoJsonPublishedDiscrepancySink(tmp_path / "site", REPO)
    )
    code, out, _ = _run_cli(monkeypatch, capsys, setup, tmp_path / "site")
    assert code == 0
    assert f"{INE}: 2 tramos informativos" in out
    sidecar_path = tmp_path / "site" / "discrepancias" / f"{INE}.geojson.procedencia.json"
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    mark = informative.INDICIO_INFORMATIVE_TEXT_VALIDATION
    assert mark is not None
    block = sidecar["indicios_informativos"]
    assert block == {
        "metodo": "capa_informativa_indicio@1",
        "textos": {
            "validado_por_fundador": mark.validated_by_founder.isoformat(),
            "url": mark.validation_url,
            "huella": mark.text_hash,
        },
        "recuento": 2,
    }
    serialized = json.dumps(block)
    assert first.tramo_id not in serialized and second.tramo_id not in serialized
    # Sin tramos informativos la CLI no imprime la línea.
    notes = IndicioReviewNotes(1, 0, 0, 0, None)
    assert not any("informativos" in line for line in main._review_summary(INE, notes))


# --- CA9 ---------------------------------------------------------------------------------


def test_ca9_documentacion_adr_y_notas() -> None:
    """CA9. `docs/comandos.md` (`publicar-discrepancias`) documenta la clave y el bloque; ADR nuevo creado y notas en los ADR 0129 y 0134 §7."""
    comandos = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "`informativo = {textos" in comandos and "`indicios_informativos`" in comandos
    adrs = ROOT / "docs" / "adr"
    (adr,) = sorted(adrs.glob("0145-*.md"))
    text = adr.read_text(encoding="utf-8")
    assert "#825" in text and "capa_informativa_indicio@1" in text
    for prefix in ("0129-", "0134-"):
        (other,) = sorted(adrs.glob(f"{prefix}*.md"))
        assert "#825" in other.read_text(encoding="utf-8"), prefix
