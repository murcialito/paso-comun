"""Historia #730: la ficha de la vía pecuaria dice qué comprobar donde se retiraron trozos de
indicio (CA1 a CA5; CA6 son las capturas de la PR). Fixtures sintéticas: el escenario de #416
(trozos retirados en suelo urbano, edificado y parcelación catalogada) y fixtures en línea.
Los textos son propuesta del fundador-pendiente: aquí se les pone una marca de prueba con su
huella actual (nunca la marca real, que da él)."""

import contextlib
import io
import json
import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import (
    PublishedIndicioFileReader,
    parse_published_indicio_document,
)
from parcel_intel.domain import withdrawn_context as wc
from parcel_intel.domain.indicio_package import build_indicio_package, reviewable_indicios
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from tests.acceptance.test_historia_416 import (
    SIN_EJE,
    SOLAPE,
    UN_TROZO,
    _entry,
    _publish,
    _signals,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _run,
    pipeline,
    published,
)
from tests.site.nodo import run_node_tests

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
FAKE_URL = "https://example.invalid/prueba-730"


def _approve(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    mark = TextValidation(date(2026, 12, 10), FAKE_URL, wc.compute_withdrawn_context_text_hash())
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", mark)
    return mark


def _collection(site: Path) -> dict[str, Any]:
    document: dict[str, Any] = _load(site / "discrepancias" / f"{INE}.geojson")
    return document


def _sidecar(site: Path) -> dict[str, Any]:
    sidecar: dict[str, Any] = _load(site / "discrepancias" / f"{INE}.geojson.procedencia.json")
    return sidecar


def _published_cut(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    changes: list[tuple[str, int, str]],
) -> tuple[Path, str, str]:
    signals = _signals(pipeline, tmp_path / "senales", changes)
    code, out, err = _publish(pipeline, tmp_path / "site", signals)
    assert code == 0, err
    return tmp_path / "site", out, err


CUT = [(SOLAPE, 1, "suelo_urbano"), (SIN_EJE, 0, "si"), (UN_TROZO, 0, "parcelacion_catalogada")]


def test_ca1_miembro_contexto_retirado_por_via_sin_cifras(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA1. Dado un municipio con trozos retirados de indicios sobre la vía `vp-X`, cuando se ejecuta `publicar-discrepancias` con la marca del fundador vigente, entonces la colección de `site/datos/discrepancias/<ine>.geojson` lleva el miembro `contexto_retirado` = `{"formato": "contexto_retirado@2", "encabezado": …, "vias": [{"via": "vp-X", "textos": [texto por motivo, en el orden fijo de motivos de #416]}]}`. Las vías van ordenadas por id. Sin trozos retirados en vías pecuarias no hay miembro. Nunca lleva km, metros, recuentos, ids de indicio ni de tramo."""
    mark = _approve(monkeypatch)
    site, _, _ = _published_cut(pipeline, tmp_path, CUT)
    block = _collection(site)["properties"]["contexto_retirado"]
    assert set(block) == {"formato", "encabezado", "vias"}
    assert block["formato"] == "contexto_retirado@2"
    assert block["encabezado"] == wc.WITHDRAWN_CONTEXT_HEADER
    vias = block["vias"]
    assert [v["via"] for v in vias] == sorted(v["via"] for v in vias) and vias
    assert all(set(v) == {"via", "textos"} for v in vias)
    expected: dict[str, set[str]] = {}
    for prefix, _, signal in CUT:
        route = _entry(pipeline, prefix).route_id
        if route is None:  # sin eje: no hay vía a la que dar texto
            continue
        text = {
            "suelo_urbano": wc.WITHDRAWN_CONTEXT_URBAN,
            "parcelacion_catalogada": wc.WITHDRAWN_CONTEXT_CATALOGUED,
            "si": wc.WITHDRAWN_CONTEXT_BUILT,
        }[signal]
        expected.setdefault(route, set()).add(text)
    assert all(
        set(t) == {"motivo", "texto"} for v in vias for t in v["textos"]
    )  # #751: texto con clave de motivo
    assert {v["via"]: {t["texto"] for t in v["textos"]} for v in vias} == expected
    order = [
        wc.WITHDRAWN_CONTEXT_CATALOGUED,
        wc.WITHDRAWN_CONTEXT_BUILT,
        wc.WITHDRAWN_CONTEXT_URBAN,
    ]
    for item in vias:  # orden fijo de motivos, un texto por motivo
        texts = [t["texto"] for t in item["textos"]]
        assert texts == [t for t in order if t in texts]
    # Nunca km, metros, recuentos ni ids de indicio o de tramo.
    text = json.dumps(block, ensure_ascii=False)
    bare = re.sub(r"vp-\d+", "", text.replace("contexto_retirado@2", ""))
    assert not any(ch.isdigit() for ch in bare)
    for feature in _collection(site)["features"]:
        assert feature["properties"]["indicio"] not in text
        assert feature["id"] not in text
    # El `.procedencia.json` cuenta las vías y cita la marca, sin ids.
    side = _sidecar(site)["contexto_retirado"]
    assert side == {
        "formato": "contexto_retirado@2",
        "textos": {
            "validado_por_fundador": "2026-12-10",
            "url": FAKE_URL,
            "huella": mark.text_hash,
        },
        "vias": len(vias),
    }
    # Sin trozos retirados en vías pecuarias no hay miembro ni bloque.
    site2, _, _ = _published_cut(pipeline, tmp_path / "limpio", [])
    assert "contexto_retirado" not in _collection(site2)["properties"]
    assert "contexto_retirado" not in _sidecar(site2)
    # Un indicio sin vía pecuaria (sin `route_id`) no tiene ficha de vía: solo se cuenta.
    if _entry(pipeline, SIN_EJE).route_id is None:
        site3, _, _ = _published_cut(pipeline, tmp_path / "sinvia", [(SIN_EJE, 0, "si")])
        assert "contexto_retirado" not in _collection(site3)["properties"]


@pytest.mark.parametrize("mark", ["sin_marca", "otra_huella"])
def test_ca2_sin_marca_no_sale_el_miembro_y_el_resumen_da_la_huella(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mark: str,
) -> None:
    """CA2. Dado el mismo caso sin la marca o con otra huella, entonces no sale el miembro, el comando no falla y el resumen da la huella calculada (como ADR 0124 §4)."""
    value = None if mark == "sin_marca" else TextValidation(date(2026, 12, 10), FAKE_URL, "0" * 64)
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", value)
    site, out, _ = _published_cut(pipeline, tmp_path, CUT)
    assert "contexto_retirado" not in _collection(site)["properties"]
    huella = wc.compute_withdrawn_context_text_hash()
    assert f"textos sin la marca del fundador (huella {huella}); no se publica" in out
    side = _sidecar(site)["contexto_retirado"]
    assert side["textos"] is None and side["vias"] >= 1
    # Con la marca, el resto de la colección es el mismo: solo se añade el miembro.
    without = _collection(site)
    _approve(monkeypatch)
    site2, _, _ = _published_cut(pipeline, tmp_path / "con", CUT)
    with_member = _collection(site2)
    del with_member["properties"]["contexto_retirado"]
    assert with_member == without


def test_ca3_el_visor_pinta_la_seccion_en_la_ficha_de_la_via(tmp_path: Path) -> None:
    """CA3. Dado el visor con el municipio cargado, cuando se abre la ficha de `vp-X`, entonces muestra la sección con el encabezado y una línea por texto, tal cual vienen en el dato (el visor no guarda copia). En una vía sin entrada no hay sección. Con varios municipios cargados que nombran la vía, los textos se unen sin repetir, en el orden fijo."""
    result = run_node_tests("H730 CA3", tmp_path / "node")
    assert result.returncode == 0 and result.passed >= 4, result.output


def test_ca4_kit_qfield_gpx_paquete_y_lector_admiten_el_miembro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. El kit de campo (GPX, KML, QField), `site/gpx.js`, `paquete-indicios` y el lector de lo publicado admiten el miembro sin exportarlo."""
    _approve(monkeypatch)
    member = {
        "formato": "contexto_retirado@2",
        "encabezado": wc.WITHDRAWN_CONTEXT_HEADER,
        "vias": [
            {
                "via": "vp-0000001",
                "textos": [{"motivo": "zona_edificada", "texto": wc.WITHDRAWN_CONTEXT_BUILT}],
            }
        ],
    }
    fixtures = ROOT / "tests" / "fixtures" / "kit_campo" / "datos"
    ine = "28043"

    def kit(name: str, with_member: bool) -> dict[str, bytes]:
        entrada = tmp_path / name / "entrada"
        shutil.copytree(fixtures, entrada)
        path = entrada / "discrepancias" / f"{ine}.geojson"
        document = json.loads(path.read_text(encoding="utf-8"))
        if with_member:
            document["properties"]["contexto_retirado"] = member
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        salida = tmp_path / name / "salida"
        common = ["--municipio", ine, "--entrada", str(entrada), "--salida", str(salida)]
        with contextlib.redirect_stdout(io.StringIO()):
            assert _run(["publicar-kit-campo", *common]) == 0
            assert _run(["publicar-kit-campo-qfield", *common]) == 0
        return {
            str(p.relative_to(salida)): p.read_bytes()
            for p in sorted(salida.rglob("*"))
            if p.is_file()
        }

    with_member, without = kit("k1", True), kit("k2", False)
    assert with_member == without and with_member
    # Lector de lo publicado y paquete del backoffice: lo leen sin llevarlo.
    file = PublishedIndicioFileReader(tmp_path / "k1" / "entrada").read(ine)
    assert file is not None and file.features
    # El paquete se arma sobre lo realmente publicado (ids públicos de tramo), con el miembro.
    real = json.loads((ROOT / "site" / "datos" / "discrepancias" / f"{ine}.geojson").read_text())
    real["properties"]["contexto_retirado"] = member
    file = parse_published_indicio_document(real, ine)
    item = reviewable_indicios(file)[0]
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(file, item, {"vias_pecuarias": block, "camino_actual": block})
    assert "contexto_retirado" not in json.dumps(package, ensure_ascii=False)
    # site/gpx.js: test de Node «H730 CA4».
    result = run_node_tests("H730 CA4", tmp_path / "node")
    assert result.returncode == 0 and result.passed == 1, result.output


def test_ca5_textos_sin_palabras_vetadas_y_marca_por_huella() -> None:
    """CA5. Los textos pasan `banned_words_in` y son constantes validadas con marca por huella (como `WATERCOURSE_EASEMENT_CARD` y `PLANNING_CONTEXT_TEXT_VALIDATION`)."""
    assert wc.withdrawn_context_text_problems() == ()
    for text in wc.WITHDRAWN_CONTEXT_TEXTS.values():
        assert banned_words_in(text) == ()
    assert set(wc.WITHDRAWN_CONTEXT_TEXTS) == {
        "ENCABEZADO",
        "PARCELACION_CATALOGADA",
        "ZONA_EDIFICADA",
        "SUELO_URBANO_O_URBANIZABLE",
        "INFRAESTRUCTURA",  # #751
    }
    # La huella es la del texto canónico «CLAVE|texto» ordenado por clave.
    lines = wc.withdrawn_context_text_fingerprint().split("\n")
    assert lines == sorted(lines) and len(lines) == 5
    # La marca vigente, si existe, casa con la huella de hoy; sin marca (propuesta aún sin visto
    # bueno del fundador) no se publica nada.
    mark = wc.WITHDRAWN_CONTEXT_TEXT_VALIDATION
    assert mark is None or mark.text_hash == wc.compute_withdrawn_context_text_hash()
    assert not wc.withdrawn_context_texts_approved(None)
    assert not wc.withdrawn_context_texts_approved(
        TextValidation(date(2026, 12, 10), "u", "0" * 64)
    )
