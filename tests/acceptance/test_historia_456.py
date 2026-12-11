"""Historia #456: el fichero publicado del indicio lleva una ventana «antes y ahora» de
imágenes (`publicar-discrepancias`, ADR 0092). Los docstrings copian el criterio.

Entradas SINTÉTICAS, sin red:
- las capas de #94 (`tests/fixtures/discrepancias_publicar/entrada/`), sobre las que el test
  ejecuta `discrepancias` y el productor real del manifiesto, `imagenes-comparacion-indicios`,
  con un `http_get` falso (`tests/indicio_publication_support.py`, como #316);
- informes escritos con `tests/indicio_comparison_support.py` (ids inventados) sobre las capas
  de #315 para los indicios de varias ventanas, de dos partes y demasiado largos; las
  variantes del manifiesto (una franja quitada) se derivan del manifiesto real;
- el oráculo de CA9 (`tests/fixtures/historia_456/esperado/`), generado con el código de
  `main` antes de esta historia (ver `tests/fixtures/historia_456/generar.py`).

La longitud de trazo de cada ventana se comprueba con un oráculo independiente (shapely).
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import MultiLineString, box

import tests.acceptance.test_historia_316 as historia_316
from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.published_layers import candidate_sink, comparison
from parcel_intel.adapters.published_layers.comparison import (
    IMAGE_KEYS,
    OMISSION_KEYS,
    OPTIONAL_IMAGE_KEYS,
    WINDOW_KEYS,
    window_document,
)
from parcel_intel.adapters.published_layers.discrepancy_sink import IMAGES_BLOCK_KEYS
from parcel_intel.domain import indicio_images
from parcel_intel.domain.comparison_image import COMPARISON_SLOTS, FLIGHTS, attribution_for
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_images import (
    IMAGES_WARNING_NOT_APPROVED,
    INDICIO_IMAGE_ALT_TEXT,
    INDICIO_IMAGE_SLOTS,
    INDICIO_IMAGES_TEXT_VALIDATION,
    INDICIO_IMAGES_WARNING,
    SELECTION_TEXT,
    build_indicio_images,
    compute_indicio_images_text_hash,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.published_comparison import (
    NOT_AVAILABLE_TEXT,
    OMISSION_TEXT,
    SERVED_BY_TEXT,
)
from parcel_intel.domain.published_discrepancy import indicio_stretches, published_indicio_ids
from tests.fixtures.historia_456.generar import publish_candidates
from tests.indicio_comparison_support import line, record, report, two_part_line
from tests.indicio_publication_support import indicio_publication_options
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def _sin_union_por_fuente_de_contraste(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las capas de #94 traen `AUSENTE_EN_FUENTE` del mismo tramo frente a Catastro y frente al
    IGN, que con la marca del fundador se unen (historia #759, ADR 0133). Aquí se prueban las
    imágenes, no la unión (la cubre `test_historia_759.py`): se quita la marca solo en el test."""
    from parcel_intel.domain import indicio_union_texts

    monkeypatch.setattr(indicio_union_texts, "UNION_TEXT_VALIDATION", None)


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = historia_316.FIXTURES
CAPAS_315 = historia_316.CAPAS_315
KIT_FIXTURES = historia_316.KIT_FIXTURES
EXPECTED_CANDIDATES = ROOT / "tests" / "fixtures" / "historia_456" / "esperado"
INE = "28043"
X0, Y0 = 460000.0, 4438000.0
LONG_LINE_ID = "00000000000004a1"  # 1000 m: tres ventanas, la segunda la más larga
TIE_ID = "00000000000004a2"  # dos partes de 80 m: empate
TWO_PART_ID = "00000000000004a3"  # dos partes; la larga en la segunda ventana
TOO_LONG_ID = "00000000000004a4"  # 3000 m: tramo_demasiado_largo
PERIODS = ("1956-1957", "2023")
_run = historia_316._run
_load = historia_316._load
_files = historia_316._files
_snapshot = historia_316._snapshot


# --- Utilidades -----------------------------------------------------------------------


def _indicio(base: Path, record_id: str, stretch: MultiLineGeometry) -> Path:
    """Un indicio vía pecuaria → IGN con la multilínea `stretch`, interno y publicable."""
    rep = report(record(record_id, stretch, subject_trail_id="VP-SINT-1"))
    return historia_316._write_pair(base, rep)


def _publish(
    base: Path,
    site: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    capas: Path = CAPAS_315,
    comparacion: Path | None = None,
) -> dict[str, Any]:
    """`publicar-discrepancias` (manifiesto del productor real); devuelve lo publicado."""
    options = indicio_publication_options(base / "publicable", capas)
    if comparacion is not None:
        options[options.index("--comparacion") + 1] = str(comparacion)
    capsys.readouterr()
    code = historia_316._publicar(base, site, options=options)
    out = capsys.readouterr()
    assert code == 0, out.err
    layer, sidecar = _files(site)
    return {"out": out.out, "document": _load(layer), "sidecar": _load(sidecar)}


def _manifest(base: Path) -> dict[str, Any]:
    document: dict[str, Any] = _load(base / "comparacion_indicios" / f"{INE}.json")
    return document


def _tramo(manifest: dict[str, Any], record_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(t for t in manifest["tramos"] if t["id"] == record_id)
    return found


def _block(feature: dict[str, Any]) -> dict[str, Any]:
    block: dict[str, Any] = feature["properties"]["imagenes_comparacion"]
    return block


def _oracle_lengths(stretch: MultiLineGeometry, tramo: dict[str, Any]) -> list[float]:
    """Longitud del trazo recortado a cada ventana, con shapely (oráculo independiente)."""
    lines = MultiLineString([list(part) for part in stretch.lines])
    return [
        round(lines.intersection(box(*window["bbox"])).length, 2) for window in tramo["ventanas"]
    ]


def _drop_slot(tramo: dict[str, Any], window: int, slot: str) -> None:
    """Pasa la imagen de `slot` de la ventana `window` a `omitidas` con `sin_cobertura`."""
    target = tramo["ventanas"][window]
    target["imagenes"] = [i for i in target["imagenes"] if i["franja"] != slot]
    (vintages,) = [s.vintages for s in COMPARISON_SLOTS if s.name == slot]
    target["omitidas"].append(
        {"franja": slot, "motivo": "sin_cobertura", "probados": list(vintages), "tipo_error": None}
    )


def _check_window_like_candidates(
    published: dict[str, Any], manifest_window: dict[str, Any]
) -> None:
    """La ventana publicada tiene la forma de los tramos a verificar (ADR 0049 §1), solo las
    dos épocas, y sus enlaces, atribuciones y trazo son los del manifiesto."""
    assert set(published) == set(WINDOW_KEYS)
    assert published["ancho_px"] == manifest_window["ancho_px"]
    assert published["alto_px"] == manifest_window["alto_px"]
    assert published["trazo_px"] == manifest_window["trazo_px"]
    by_slot = {i["franja"]: i for i in manifest_window["imagenes"]}
    for image in published["imagenes"]:
        assert set(IMAGE_KEYS) <= set(image) <= set(IMAGE_KEYS + OPTIONAL_IMAGE_KEYS)
        source = by_slot[image["franja"]]
        assert image["url"] == source["procedencia"]["url"]
        assert image["periodo"] == source["periodo"]
        assert image["atribucion"] == source["atribucion"] == attribution_for(source["vuelo"])
        assert image["texto_alternativo"] == INDICIO_IMAGE_ALT_TEXT.format(periodo=image["periodo"])
        assert "indicio" in image["texto_alternativo"]
        assert "tramo a verificar" not in image["texto_alternativo"]
    for omitted in published["omitidas"]:
        assert set(omitted) == set(OMISSION_KEYS)
        assert omitted["texto"] == OMISSION_TEXT == "sin cobertura de ese vuelo"
    slots = [i["franja"] for i in published["imagenes"]] + [
        o["franja"] for o in published["omitidas"]
    ]
    assert sorted(slots) == sorted(INDICIO_IMAGE_SLOTS)


@pytest.fixture
def derived(tmp_path: Path) -> Path:
    """`discrepancias` sobre las capas de #94 (28043 y 28045)."""
    out = tmp_path / "discrepancias"
    assert historia_316._discrepancias(out, INE, "28045") == 0
    return out


@pytest.fixture
def published(derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    site = tmp_path / "site"
    result = _publish(derived, site, capsys, capas=FIXTURES)
    layer, sidecar = _files(site)
    result.update(
        site=site,
        text=layer.read_text(encoding="utf-8"),
        sidecar_text=sidecar.read_text(encoding="utf-8"),
    )
    return result


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_una_ventana_y_dos_epocas_como_en_los_candidatos(
    derived: Path, published: dict[str, Any]
) -> None:
    """CA1. Dado un indicio publicable con su tramo en el manifiesto, cuando se ejecuta
    `publicar-discrepancias`, entonces su feature lleva un bloque de imágenes con UNA ventana y
    DOS épocas: 1956-1957 (AMS) y 2023, cada una con enlace WMS, año, atribución literal y trazo
    en píxeles, tal como en los candidatos."""
    assert INDICIO_IMAGE_SLOTS == ("1956-1957", "reciente")
    assert all(slot in [s.name for s in COMPARISON_SLOTS] for slot in INDICIO_IMAGE_SLOTS)
    publicable = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    internal = GeoJsonDiscrepancyReportReader(derived / "interno").get_report(INE)
    ids = published_indicio_ids(publicable)
    stretches = indicio_stretches(publicable, internal)
    manifest = _manifest(derived)
    reader = JsonComparisonManifestReader(derived / "comparacion_indicios").get_manifest(INE)
    assert reader is not None
    features = published["document"]["features"]
    assert len(features) == len(ids) == 4  # oráculo de #94
    for (record_id, public_id), stretch, feature in zip(ids, stretches, features, strict=True):
        assert feature["id"] == public_id
        block = _block(feature)
        assert set(block) == set(IMAGES_BLOCK_KEYS)
        assert block["aviso"] == INDICIO_IMAGES_WARNING
        assert block["no_disponible"] is None
        (window,) = block["ventanas"]
        assert [i["franja"] for i in window["imagenes"]] == list(INDICIO_IMAGE_SLOTS)
        assert [i["periodo"] for i in window["imagenes"]] == list(PERIODS)
        assert window["omitidas"] == []
        assert window["imagenes"][0]["atribucion"] == (
            "Obra derivada de Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es"
        )
        assert window["imagenes"][1]["atribucion"] == "Obra derivada de PNOA 2023 CC-BY 4.0 scne.es"
        for image in window["imagenes"]:
            assert image["url"].startswith("https://www.ign.es/wms/pnoa-historico?")
        # La ventana elegida, tal cual en el manifiesto.
        expected = build_indicio_images(image_axis(stretch.shape), reader.stretch(record_id))
        assert expected.window is not None
        assert window == window_document(expected.window)
        tramo = _tramo(manifest, record_id)
        index = [w["trazo_px"] for w in tramo["ventanas"]].index(window["trazo_px"])
        _check_window_like_candidates(window, tramo["ventanas"][index])
    # La línea de resumen cuenta los indicios con y sin imágenes.
    assert (
        "4 con imágenes, 0 sin imágenes (tramo demasiado largo o sin ventana sobre el tramo)"
        in published["out"]
    )


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_la_ventana_de_mayor_longitud_y_en_empate_la_primera(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un indicio con varias ventanas, cuando se elige la ventana, entonces es la de
    mayor longitud de trazo; en empate, la primera del manifiesto (determinista, independiente
    de la discrepancia)."""
    # Una línea de 1000 m: tres ventanas; la del medio la cruza entera (la más larga).
    stretch = line(X0, Y0, 1000.0)
    base = _indicio(tmp_path / "larga", LONG_LINE_ID, stretch)
    document = _publish(base, tmp_path / "site_larga", capsys)["document"]
    tramo = _tramo(_manifest(base), LONG_LINE_ID)
    lengths = _oracle_lengths(stretch, tramo)
    assert (
        len(lengths) == 3 and lengths.index(max(lengths)) == 1 and lengths.count(max(lengths)) == 1
    )
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][1]["trazo_px"]

    # Empate: dos partes de 80 m, cada una en su ventana (a más de 411 m, el lado máximo de un
    # trozo): gana la primera del manifiesto.
    stretch = MultiLineGeometry(
        lines=(((X0, Y0), (X0 + 80.0, Y0)), ((X0 + 600.0, Y0 + 30.0), (X0 + 680.0, Y0 + 30.0))),
        srid=25830,
    )
    base = _indicio(tmp_path / "empate", TIE_ID, stretch)
    document = _publish(base, tmp_path / "site_empate", capsys)["document"]
    tramo = _tramo(_manifest(base), TIE_ID)
    lengths = _oracle_lengths(stretch, tramo)
    assert lengths == [80.0, 80.0]
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][0]["trazo_px"]
    # Con dos partes más cercanas (`two_part_line`), la primera ventana se lleva un trozo de la
    # segunda parte y ya no hay empate: la longitud es la del trazo recortado a cada ventana.
    near = two_part_line(X0, Y0)
    base = _indicio(tmp_path / "cerca", TIE_ID, near)
    document = _publish(base, tmp_path / "site_cerca", capsys)["document"]
    tramo = _tramo(_manifest(base), TIE_ID)
    lengths = _oracle_lengths(near, tramo)
    assert lengths[0] > lengths[1]
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][0]["trazo_px"]


# --- CA3 ------------------------------------------------------------------------------


def test_ca3_se_prefiere_la_mas_larga_entre_las_que_tienen_las_dos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado que en la ventana más larga falta la imagen de una de las dos épocas y otra
    ventana tiene las dos, cuando se elige, entonces se prefiere la de mayor longitud entre las
    que tienen ambas."""
    stretch = line(X0, Y0, 1000.0)
    base = _indicio(tmp_path / "larga", LONG_LINE_ID, stretch)
    indicio_publication_options(base / "publicable", CAPAS_315)  # manifiesto real

    def change(document: dict[str, Any]) -> None:
        _drop_slot(_tramo(document, LONG_LINE_ID), 1, "1956-1957")

    variant = historia_316._manifest_variant(base, tmp_path / "variante", change)
    document = _publish(base, tmp_path / "site", capsys, comparacion=variant)["document"]
    tramo = _tramo(_load(variant / f"{INE}.json"), LONG_LINE_ID)
    lengths = _oracle_lengths(stretch, tramo)
    # La más larga (1) ya no tiene las dos; de las otras dos, la 0 es más larga que la 2.
    assert lengths[1] > lengths[0] > lengths[2]
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][0]["trazo_px"]
    assert [i["franja"] for i in window["imagenes"]] == list(INDICIO_IMAGE_SLOTS)
    assert window["omitidas"] == []
    _check_window_like_candidates(window, tramo["ventanas"][0])


# --- CA4 ------------------------------------------------------------------------------


def test_ca4_sin_ninguna_con_las_dos_la_mas_larga_con_la_omision_declarada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado que ninguna ventana tiene las dos, cuando se publica, entonces se usa la más
    larga con lo que haya y la omisión queda declarada («sin cobertura de ese vuelo») en el
    bloque; nunca se oculta."""
    stretch = line(X0, Y0, 1000.0)
    base = _indicio(tmp_path / "larga", LONG_LINE_ID, stretch)
    indicio_publication_options(base / "publicable", CAPAS_315)

    def without_recent(document: dict[str, Any]) -> None:
        tramo = _tramo(document, LONG_LINE_ID)
        for index in range(len(tramo["ventanas"])):
            _drop_slot(tramo, index, "reciente")

    variant = historia_316._manifest_variant(base, tmp_path / "sin_reciente", without_recent)
    document = _publish(base, tmp_path / "site", capsys, comparacion=variant)["document"]
    tramo = _tramo(_load(variant / f"{INE}.json"), LONG_LINE_ID)
    (feature,) = document["features"]
    block = _block(feature)
    (window,) = block["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][1]["trazo_px"]  # la más larga
    assert [i["franja"] for i in window["imagenes"]] == ["1956-1957"]
    assert window["omitidas"] == [{"franja": "reciente", "texto": "sin cobertura de ese vuelo"}]
    assert block["aviso"] == INDICIO_IMAGES_WARNING
    _check_window_like_candidates(window, tramo["ventanas"][1])

    # Ninguna de las dos en ninguna ventana: no es fallo, se publica con las dos declaradas.
    def without_both(document: dict[str, Any]) -> None:
        without_recent(document)
        tramo = _tramo(document, LONG_LINE_ID)
        for index in range(len(tramo["ventanas"])):
            _drop_slot(tramo, index, "1956-1957")

    variant = historia_316._manifest_variant(base, tmp_path / "sin_ninguna", without_both)
    document = _publish(base, tmp_path / "site2", capsys, comparacion=variant)["document"]
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["imagenes"] == []
    assert window["omitidas"] == [
        {"franja": slot, "texto": OMISSION_TEXT} for slot in INDICIO_IMAGE_SLOTS
    ]


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_aviso_aprobado_literal_con_validacion_y_huella(published: dict[str, Any]) -> None:
    """CA5. Dado el bloque publicado, entonces lleva el aviso aprobado por el fundador, literal:
    «Imágenes limitadas: este indicio no ha sido revisado por una persona. Cuando se revise, se
    mostrarán todas las ventanas y épocas disponibles. Las imágenes muestran el terreno; no
    prueban nada.» (constante con su validación y huella; cambiarlo exige visto bueno nuevo)."""
    literal = (
        "Imágenes limitadas: este indicio no ha sido revisado por una persona. Cuando se revise, "
        "se mostrarán todas las ventanas y épocas disponibles. Las imágenes muestran el terreno; "
        "no prueban nada."
    )
    assert INDICIO_IMAGES_WARNING == literal
    assert compute_indicio_images_text_hash() == INDICIO_IMAGES_TEXT_VALIDATION.text_hash
    assert INDICIO_IMAGES_TEXT_VALIDATION.validated_by_founder.isoformat() == "2026-12-01"
    assert INDICIO_IMAGES_TEXT_VALIDATION.validation_url == (
        "https://github.com/murcialito/paso-comun/issues/447#issuecomment-7302918105"
    )
    for feature in published["document"]["features"]:
        assert _block(feature)["aviso"] == literal
    assert published["sidecar"]["imagenes_comparacion"]["aviso"] == literal


# --- CA6 ------------------------------------------------------------------------------


def test_ca6_manifiesto_ausente_o_que_no_casa_todo_o_nada(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un manifiesto ausente, que no casa con los indicios publicables (id, trazo,
    URL o atribución fuera de la lista blanca) o con una franja `fallo`, cuando se ejecuta,
    entonces sale con 1 y no escribe nada de ese municipio (todo o nada); los mensajes no
    repiten valores. Un indicio con `tramo_demasiado_largo` sale sin imágenes y con la omisión
    declarada, como ya hace la tabla de convergencia."""
    options = indicio_publication_options(derived / "publicable", FIXTURES)
    publicable = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    (first_id, first_public), *_ = published_indicio_ids(publicable)
    record_ids = historia_316._record_ids(derived)
    marker = "VALOR-SECRETO-456"

    def variant(name: str, change: Any) -> list[str]:
        directory = historia_316._manifest_variant(derived, tmp_path / name, change)
        result = list(options)
        result[result.index("--comparacion") + 1] = str(directory)
        return result

    def first(document: dict[str, Any]) -> dict[str, Any]:
        return _tramo(document, first_id)

    def absent(document: dict[str, Any]) -> None:
        document["tramos"] = [t for t in document["tramos"] if t["id"] != first_id]

    def shifted(document: dict[str, Any]) -> None:
        first(document)["ventanas"][0]["trazo_px"][0][0][0] += 7

    def bad_url(document: dict[str, Any]) -> None:
        image = first(document)["ventanas"][0]["imagenes"][0]
        image["procedencia"]["url"] = f"https://example.invalid/wms?{marker}"

    def bad_attribution(document: dict[str, Any]) -> None:
        image = first(document)["ventanas"][0]["imagenes"][-1]
        image["atribucion"] = f"Obra derivada de {marker}"

    def failure(document: dict[str, Any]) -> None:
        tramo = first(document)
        _drop_slot(tramo, 0, "1991")
        tramo["ventanas"][0]["omitidas"][-1].update(motivo="fallo", tipo_error="ConnectionError")

    empty = tmp_path / "sin_manifiesto"
    empty.mkdir()
    no_manifest = list(options)
    no_manifest[no_manifest.index("--comparacion") + 1] = str(empty)
    cases = {
        "sin manifiesto": no_manifest,
        "ausente": variant("ausente", absent),
        "trazo": variant("trazo", shifted),
        "url": variant("url", bad_url),
        "atribucion": variant("atribucion", bad_attribution),
        "fallo": variant("fallo", failure),
    }
    capsys.readouterr()
    for name, case_options in cases.items():
        site = tmp_path / f"s-{name}"
        assert historia_316._publicar(derived, site, options=case_options) == 1, name
        err = capsys.readouterr().err
        assert err.startswith(f"ERROR {INE}: "), (name, err)
        assert f"No se ha escrito nada en {site}." in err, name
        assert _snapshot(site) == {}, name
        assert marker not in err, name
        for record_id in record_ids:
            assert record_id not in err, (name, record_id)
    # Un indicio demasiado largo: bloque sin ventanas, con «Imagen no disponible».
    base = _indicio(tmp_path / "largo", TOO_LONG_ID, line(X0, Y0, 3000.0))
    result = _publish(base, tmp_path / "site_largo", capsys)
    assert [t["estado"] for t in _manifest(base)["tramos"]] == ["tramo_demasiado_largo"]
    (feature,) = result["document"]["features"]
    assert _block(feature) == {
        "aviso": INDICIO_IMAGES_WARNING,
        "ventanas": [],
        "no_disponible": NOT_AVAILABLE_TEXT,
    }
    assert feature["properties"]["convergencia"]["imagenes"] == NOT_AVAILABLE_TEXT
    assert (
        "0 con imágenes, 1 sin imágenes (tramo demasiado largo o sin ventana sobre el tramo)"
        in result["out"]
    )
    sidecar = result["sidecar"]["imagenes_comparacion"]
    assert sidecar["servidores"] == [] and sidecar["atribucion"] == []


# --- CA7 ------------------------------------------------------------------------------


def test_ca7_procedencia_con_el_bloque_sin_alojar_imagenes_peso_y_reproducible(
    derived: Path, published: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado el resultado, entonces el .procedencia.json lleva un bloque con el criterio de
    selección, las épocas, el aviso y las atribuciones; ninguna imagen se aloja en `site/`; el
    fichero sigue por debajo de 3.000.000 bytes y es reproducible byte a byte."""
    sidecar = published["sidecar"]
    block = sidecar["imagenes_comparacion"]
    images = [
        image
        for feature in published["document"]["features"]
        for window in _block(feature)["ventanas"]
        for image in window["imagenes"]
    ]
    attributions = sorted({image["atribucion"] for image in images})
    assert block == {
        "seleccion": "ventana_antes_ahora v2",  # v2 desde #459
        "criterio": SELECTION_TEXT,
        "franjas": list(INDICIO_IMAGE_SLOTS),
        "periodos": list(PERIODS),
        "politica": "imagenes_comparacion v2",
        "aviso": INDICIO_IMAGES_WARNING,
        "servidores": ["https://www.ign.es/wms/pnoa-historico"],
        "alojadas_en_el_sitio": False,
        "atribucion": attributions,
    }
    assert [FLIGHTS["AMS_1956-1957"].period, FLIGHTS[2023].period] == list(PERIODS)
    assert set(attributions) <= set(sidecar["atribucion"])
    assert set(attributions) <= set(published["document"]["properties"]["atribucion"])
    # Una fuente por vuelo publicado, como los candidatos (ADR 0049 §8).
    image_sources = [f for f in sidecar["fuentes"] if "periodo" in f]
    assert [(f["url"], f["periodo"]) for f in image_sources] == [
        ("https://www.ign.es/wms/pnoa-historico", period) for period in PERIODS
    ]
    assert all(f["licencia"] == "CC BY 4.0" for f in image_sources)
    # Bloque `comparacion` de la colección.
    assert published["document"]["properties"]["comparacion"] == {
        "politica": "imagenes_comparacion v2",
        "seleccion": "ventana_antes_ahora v2",  # v2 desde #459
        "servidas_por": SERVED_BY_TEXT,
        "no_disponible": NOT_AVAILABLE_TEXT,
    }
    # Ninguna imagen en el sitio: solo GeoJSON y JSON.
    site: Path = published["site"]
    for path in site.rglob("*"):
        if path.is_file():
            assert path.name.endswith((".geojson", ".json")), path
    data = (site / "discrepancias" / f"{INE}.geojson").read_bytes()
    assert len(data) < 3_000_000
    assert b"\xff\xd8\xff" not in data and b"base64" not in data
    # Reproducible: una segunda publicación da los mismos bytes.
    again = tmp_path / "site_otra_vez"
    _publish(derived, again, capsys, capas=FIXTURES)
    assert _snapshot(again / "discrepancias") == _snapshot(site / "discrepancias")


# --- CA8 ------------------------------------------------------------------------------


def _strip_block(path: Path) -> None:
    document = _load(path)
    for feature in document["features"]:
        feature["properties"].pop("imagenes_comparacion")
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def test_ca8_el_kit_y_el_gpx_del_visor_lo_admiten_y_no_lo_exportan(
    published: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado un indicio con el bloque nuevo, entonces `publicar-kit-campo` (GPX/KML y
    QField) y el GPX del visor (`site/gpx.js`, #412) lo admiten y **no lo exportan**: sus
    ficheros de un municipio son byte a byte los mismos con y sin el bloque."""
    outputs: dict[str, dict[str, bytes]] = {}
    for case in ("con", "sin"):
        entrada = tmp_path / f"entrada_{case}"
        shutil.copytree(KIT_FIXTURES, entrada)
        for path in _files(published["site"]):
            shutil.copy(path, entrada / "discrepancias" / path.name)
        if case == "sin":
            _strip_block(entrada / "discrepancias" / f"{INE}.geojson")
        salida = tmp_path / f"salida_{case}"
        common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
        capsys.readouterr()
        assert _run(["publicar-kit-campo", *common]) == 0, capsys.readouterr().err
        assert _run(["publicar-kit-campo-qfield", *common]) == 0, capsys.readouterr().err
        outputs[case] = _snapshot(salida / "kit" / INE)
    assert outputs["con"] and outputs["con"] == outputs["sin"]
    assert any(name.endswith(".gpx") for name in outputs["con"])
    assert any(name.endswith(".kml") for name in outputs["con"])
    assert any(name.endswith(".gpkg") for name in outputs["con"])
    for name, content in outputs["con"].items():
        if name.endswith(".zip"):
            continue  # comprimido: su contenido es el .gpkg/.qgs ya comprobados
        for marker in (INDICIO_IMAGES_WARNING, "pnoa-historico", "trazo_px"):
            assert marker.encode("utf-8") not in content, (name, marker)
    # La lista de propiedades admitidas del kit gana `imagenes_comparacion` en los indicios.
    assert "imagenes_comparacion" in ALLOWED_PROPERTIES["discrepancias"]
    # `site/gpx.js` es espejo de la lista del kit, y su GPX no cambia con el bloque.
    allowed = _node_json(
        tmp_path / "nodo",
        'import { PROPIEDADES_PERMITIDAS } from "./gpx.js";'
        "console.log(JSON.stringify(PROPIEDADES_PERMITIDAS));",
    )
    assert isinstance(allowed, dict)
    assert {layer: set(props) for layer, props in allowed.items()} == {
        layer: set(props) for layer, props in ALLOWED_PROPERTIES.items()
    }
    assert_node_tests_pass("H456 CA8:", tmp_path / "nodo_tests")


# --- CA9 ------------------------------------------------------------------------------


def test_ca9_los_tramos_a_verificar_salen_byte_a_byte_iguales(tmp_path: Path) -> None:
    """CA9 (añadido por el arquitecto). Dado el mismo conjunto de tramos a verificar, cuando se
    ejecuta `publicar-candidatos` antes y después de esta historia, entonces
    `site/datos/candidatos/<ine>.geojson` y su `.procedencia.json` son byte a byte iguales (la
    serialización de ventanas se comparte, no se cambia)."""
    salida = tmp_path / "ahora"
    publish_candidates(salida, tmp_path / "trabajo")
    expected = _snapshot(EXPECTED_CANDIDATES)
    assert sorted(expected) == [
        "base/28043.geojson",
        "base/28043.geojson.procedencia.json",
        "idem/28043.geojson",
        "idem/28043.geojson.procedencia.json",
    ]
    assert _snapshot(salida) == expected
    assert b"aviso_fuente" in expected["idem/28043.geojson"]  # el caso de la IDEM, con aviso
    # La serialización es la compartida, no una copia.
    assert candidate_sink.images_document is comparison.images_document


# --- CA10 -----------------------------------------------------------------------------


def test_ca10_aviso_sin_visto_bueno_no_escribe_nada(
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA10 (añadido por el arquitecto). Dado que la huella de `INDICIO_IMAGES_WARNING` no
    coincide con `INDICIO_IMAGES_TEXT_VALIDATION` (aviso cambiado sin visto bueno), cuando se
    ejecuta `publicar-discrepancias` con algún indicio publicable, entonces sale con 1 sin
    escribir nada y el motivo dice que el aviso de las imágenes no tiene el visto bueno del
    fundador (sin repetir el texto)."""
    options = indicio_publication_options(derived / "publicable", FIXTURES)
    publicable = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    (_, first_public), *_ = published_indicio_ids(publicable)
    changed = "Imágenes TEXTO-CAMBIADO-456: sin visto bueno."
    monkeypatch.setattr(indicio_images, "INDICIO_IMAGES_TEXTS", {"INDICIO_IMAGES_WARNING": changed})
    assert compute_indicio_images_text_hash() != INDICIO_IMAGES_TEXT_VALIDATION.text_hash
    site = tmp_path / "site"
    capsys.readouterr()
    assert historia_316._publicar(derived, site, options=options) == 1
    err = capsys.readouterr().err
    expected = (
        f"ERROR {INE}: indicio {first_public}: imágenes de comparación: "
        f"{IMAGES_WARNING_NOT_APPROVED}"
    )
    assert expected in err.splitlines(), err
    assert IMAGES_WARNING_NOT_APPROVED == (
        "el aviso de las imágenes no tiene el visto bueno del fundador"
    )
    assert changed not in err and INDICIO_IMAGES_WARNING not in err
    assert _snapshot(site) == {}


# --- CA11 -----------------------------------------------------------------------------


def test_ca11_dos_partes_con_la_larga_en_la_segunda_ventana(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA11 (añadido por el arquitecto, caso no trivial de la lección de #172). Dado un indicio
    de dos partes separadas cuya parte más larga cae en la SEGUNDA ventana del manifiesto,
    cuando se publica, entonces se elige esa segunda ventana (la longitud es la del trazo
    recortado a cada ventana, no la del trozo que la generó ni la de `trazo_px`), y `trazo_px`
    del bloque es el de esa ventana tal cual en el manifiesto."""
    stretch = MultiLineGeometry(
        lines=(((X0, Y0), (X0 + 80.0, Y0)), ((X0 + 500.0, Y0 + 30.0), (X0 + 700.0, Y0 + 30.0))),
        srid=25830,
    )
    base = _indicio(tmp_path / "dos_partes", TWO_PART_ID, stretch)
    document = _publish(base, tmp_path / "site", capsys)["document"]
    tramo = _tramo(_manifest(base), TWO_PART_ID)
    assert len(tramo["ventanas"]) == 2
    assert _oracle_lengths(stretch, tramo) == [80.0, 200.0]
    # `trazo_px` lleva las dos partes en las dos ventanas: no sirve para medir.
    assert all(len(window["trazo_px"]) == 2 for window in tramo["ventanas"])
    (feature,) = document["features"]
    (window,) = _block(feature)["ventanas"]
    assert window["trazo_px"] == tramo["ventanas"][1]["trazo_px"]
    assert window["ancho_px"] == tramo["ventanas"][1]["ancho_px"]
