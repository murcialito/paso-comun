"""Historia #880: bloque `recorrido` en los indicios y avisos nuevos de sus imágenes (hija 2 de
#861, ADR 0155). Los docstrings copian el criterio.

Datos SINTÉTICOS: el manifiesto v3 se deriva del v2 que escribe el productor real,
`imagenes-comparacion-indicios`, con un `http_get` falso (`tests/series_support.py`); no hay red
ni peticiones al IGN.
"""

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

import tests.acceptance.test_historia_316 as historia_316
from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesWriter,
)
from parcel_intel.adapters.comparison_windows.router import (
    COMPARISON_SERVERS,
    fill_url_template,
    frame_text,
)
from parcel_intel.adapters.published_layers import discrepancy_sink
from parcel_intel.adapters.published_layers.comparison import (
    RECORRIDO_FLIGHT_KEYS,
    RECORRIDO_KEYS,
    RECORRIDO_WINDOW_KEYS,
    recorrido_document,
    recorrido_table_document,
    server_of,
    window_document,
)
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.domain import indicio_images, indicio_public_review_texts
from parcel_intel.domain.comparison_image import FLIGHTS
from parcel_intel.domain.comparison_series import SeriesManifest
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGE_ALT_TEXT,
    INDICIO_IMAGES_TEXT_VALIDATION,
    INDICIO_IMAGES_TEXTS,
    INDICIO_IMAGES_WARNING,
    build_indicio_images,
    compute_indicio_images_text_hash,
    indicio_window_choice,
)
from parcel_intel.domain.indicio_public_review_texts import (
    INDICIO_IMAGES_WARNING_REVIEWED,
    INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION,
    compute_indicio_public_review_text_hash,
    indicio_public_review_texts_approved,
)
from parcel_intel.domain.indicio_review import IndicioReviewSet
from parcel_intel.domain.published_comparison import ComparisonNotPublishableError
from parcel_intel.domain.published_series import (
    SERIES_INCOHERENT,
    SERIES_NOT_IN_MANIFEST,
    build_recorrido,
    check_series_manifest,
    select_recorrido,
)
from parcel_intel.domain.republication import (
    PUBLICATION_INPUT_MEMBERS,
    required_input_members,
)
from tests.acceptance import test_historia_456 as historia_456
from tests.acceptance import test_historia_879 as historia_879
from tests.acceptance.test_historia_735 import (  # noqa: F401  (fixtures y dobles)
    _publish as publish_735,
)
from tests.acceptance.test_historia_735 import (  # noqa: F401
    _reject,
    indicio_sha_of,
)
from tests.acceptance.test_historia_735 import (
    base as _base_735,
)
from tests.acceptance.test_historia_735 import (
    texts_ok as _texts_ok_735,
)
from tests.application.test_publish_discrepancies import _approve, _Reviews
from tests.indicio_comparison_support import line
from tests.indicio_publication_support import indicio_publication_options
from tests.series_support import derive_series

texts_ok = _texts_ok_735
base = _base_735  # la fixture de #735 con el nombre que usa su test
pytestmark = [pytest.mark.acceptance, pytest.mark.serie_real]

ROOT = Path(__file__).resolve().parents[2]
INE = historia_456.INE
X0, Y0 = historia_456.X0, historia_456.Y0
LONG_LINE_ID = historia_456.LONG_LINE_ID
TOO_LONG_ID = historia_456.TOO_LONG_ID
CAPAS = historia_456.CAPAS_315
BANNED_KEYS = {"estado", "nota", "usuario", "fecha", "huella"}
OLD_TEXTS = (
    "Imágenes limitadas",
    "Cuando se revise",
    "solo se muestran dos épocas",
)
APPROVED_UNREVIEWED = (
    "Este indicio no ha sido revisado por una persona. Las imágenes muestran el terreno en "
    "cada vuelo disponible; no prueban por sí solas un corte del camino."
)
APPROVED_REVIEWED = (
    "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas un "
    "corte del camino."
)


@pytest.fixture(autouse=True)
def _sin_union_por_fuente_de_contraste(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aquí se prueba el recorrido, no la unión por fuente de contraste (historia #759)."""
    from parcel_intel.domain import indicio_union_texts

    monkeypatch.setattr(indicio_union_texts, "UNION_TEXT_VALIDATION", None)


def _v2(directory: Path) -> Any:
    manifest = JsonComparisonManifestReader(directory / "comparacion_indicios").get_manifest(INE)
    assert manifest is not None
    return manifest


def _publish(
    base: Path,
    site: Path,
    capsys: pytest.CaptureFixture[str],
    series: SeriesManifest | None = None,
    *,
    series_dir: Path | None = None,
    expect: int = 0,
) -> dict[str, Any]:
    """`publicar-discrepancias` con el manifiesto v3 de `series` (por defecto, el derivado del
    v2 con 2012 y 2024 sintéticos en las ventanas pares). Devuelve lo publicado."""
    options = indicio_publication_options(base / "publicable", CAPAS)
    directory = series_dir if series_dir is not None else base / "serie_indicios"
    if series_dir is None:
        written = series if series is not None else derive_series(_v2(base), extra=(2012, 2024))
        JsonComparisonSeriesWriter(directory).write(written)
    capsys.readouterr()
    code = historia_316._publicar(base, site, options=[*options, "--serie", str(directory)])
    out = capsys.readouterr()
    assert code == expect, out.err
    if expect != 0:
        return {"err": out.err, "series": directory}
    layer, sidecar = historia_456._files(site)
    return {
        "document": historia_456._load(layer),
        "sidecar": historia_456._load(sidecar),
        "text": layer.read_text(encoding="utf-8"),
        "sidecar_text": sidecar.read_text(encoding="utf-8"),
        "series": directory,
    }


@pytest.fixture
def long_line(tmp_path: Path) -> Path:
    """Indicio de 1000 m: tres ventanas, la del medio (índice 1) la más larga."""
    base_dir = historia_456._indicio(tmp_path / "larga", LONG_LINE_ID, line(X0, Y0, 1000.0))
    indicio_publication_options(base_dir / "publicable", CAPAS)  # escribe el manifiesto v2
    return base_dir


@pytest.fixture
def published(
    long_line: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> dict[str, Any]:
    result = _publish(long_line, tmp_path / "site", capsys)
    result["base"] = long_line
    return result


def _all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for item in value.values() for k in _all_keys(item)}
    if isinstance(value, list):
        return {k for item in value for k in _all_keys(item)}
    return set()


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_la_coleccion_y_cada_feature_llevan_su_recorrido(published: dict[str, Any]) -> None:
    """CA1. Dado un municipio con manifiestos v2 y v3 de indicios coherentes, cuando se
    ejecuta `publicar-discrepancias`, entonces la colección lleva `properties.recorrido` con
    la forma de #879 CA1 (`texto_alternativo` «Ortofoto de {periodo} con el indicio
    marcado»); cada feature publicado lleva `properties.recorrido` con 0 o 1 ventana,
    alineada con `imagenes_comparacion.ventanas`. Sin ventana, `[]`; todo esto vale tanto si
    el indicio está revisado como si no."""
    series: SeriesManifest = derive_series(
        _v2(published["base"]),
        extra=(2012, 2024),
    )
    table = published["document"]["properties"]["recorrido"]
    assert table["politica"] == "imagenes_comparacion v3"
    assert [f["periodo"] for f in table["vuelos"]] == [
        FLIGHTS[v].period for v in series.series.flights
    ]
    for flight in table["vuelos"]:
        assert (
            flight["texto_alternativo"] == f"Ortofoto de {flight['periodo']} con el indicio marcado"
        )
    for feature in published["document"]["features"]:
        windows = feature["properties"]["imagenes_comparacion"]["ventanas"]
        recorrido = feature["properties"]["recorrido"]
        assert len(windows) in (0, 1) and len(recorrido) == len(windows)
        for aligned, window in zip(windows, recorrido, strict=True):
            assert set(window) == {"encuadre", "vuelos"}
            assert window["vuelos"] == sorted(set(window["vuelos"]))
            for index in window["vuelos"]:
                url = fill_url_template(
                    table["vuelos"][index]["plantilla_url"],
                    window["encuadre"],
                    aligned["ancho_px"],
                    aligned["alto_px"],
                )
                assert server_of(url) in COMPARISON_SERVERS


def test_ca1_sin_ventana_el_recorrido_es_la_lista_vacia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1 (sin ventana). Un indicio `tramo_demasiado_largo` sale sin ventana de «antes y
    ahora» y con `recorrido: []`."""
    base = historia_456._indicio(tmp_path / "larguisimo", TOO_LONG_ID, line(X0, Y0, 3000.0))
    result = _publish(base, tmp_path / "site", capsys)
    (feature,) = result["document"]["features"]
    assert feature["properties"]["imagenes_comparacion"]["ventanas"] == []
    assert feature["properties"]["recorrido"] == []


def test_ca1_revisado_o_no_el_recorrido_es_el_mismo(
    base: dict[str, Any], tmp_path: Path, texts_ok: Any
) -> None:
    """CA1 (revisado). Todo esto vale tanto si el indicio está revisado como si no: la marca
    de revisión (#736) cambia el aviso y deja el recorrido tal cual."""
    a, b, c, d = base["items"]
    reviews = IndicioReviewSet((_approve(a), _reject(b, indicio_sha_of(b))))
    out = publish_735(tmp_path, "m", reviews=_Reviews(reviews))
    plain = base["out"].by_id()
    marked = out.by_id()
    table = json.loads(out.text)["properties"]["recorrido"]
    assert table == json.loads(base["out"].text)["properties"]["recorrido"]
    assert b.tramo_id not in marked  # #871: el rechazado no se publica
    for item in (a, c, d):
        before = plain[item.tramo_id]["properties"]
        after = marked[item.tramo_id]["properties"]
        assert after["recorrido"] == before["recorrido"]
        assert len(after["recorrido"]) == len(after["imagenes_comparacion"]["ventanas"])
    for item in (a,):
        notice = marked[item.tramo_id]["properties"]["imagenes_comparacion"]["aviso"]
        assert notice == INDICIO_IMAGES_WARNING_REVIEWED


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_misma_ventana_que_antes_y_ahora_aunque_no_sea_la_primera_ni_la_de_mas_vuelos(
    published: dict[str, Any],
) -> None:
    """CA2. Dado un indicio con varios tramos (#459), alguno retirado en parte (#416), cuando
    se publica, entonces el recorrido de cada feature usa la misma ventana que su «antes y
    ahora». La comparación es por igualdad de `OrthophotoWindow` en el v3, con
    `indicio_window_choice` extraída de `build_indicio_images`, sin cambiar su resultado. El
    caso no trivial: la ventana elegida no es la primera del manifiesto ni la de más vuelos."""
    v2 = _v2(published["base"])
    series = derive_series(v2, extra=(2012, 2024))
    stretch = v2.stretch(LONG_LINE_ID)
    (feature,) = published["document"]["features"]
    (aligned,) = feature["properties"]["imagenes_comparacion"]["ventanas"]
    (window,) = feature["properties"]["recorrido"]
    chosen = 1
    antes_y_ahora = build_indicio_images(line(X0, Y0, 1000.0), stretch)
    assert antes_y_ahora.window is not None
    assert aligned["trazo_px"] == window_document(antes_y_ahora.window)["trazo_px"]
    assert window["encuadre"] == frame_text(stretch.windows[chosen].window)
    # No es la primera ni la de más vuelos: las ventanas pares llevan 2012 y 2024 de más.
    stretch_series = series.stretch(LONG_LINE_ID)
    assert stretch_series is not None
    flights_per_window = [
        sum(1 for entry in w.flights if entry.image is not None) for w in stretch_series.windows
    ]
    assert flights_per_window[chosen] < flights_per_window[0]
    assert flights_per_window[chosen] < flights_per_window[2]


def test_ca2_indicio_window_choice_es_la_eleccion_de_build_indicio_images(long_line: Path) -> None:
    """CA2. `indicio_window_choice` es pura y su índice es la ventana que publica
    `build_indicio_images` (sin cambiar su resultado)."""
    v2 = _v2(long_line)
    comparison = v2.stretch(LONG_LINE_ID)
    axis = line(X0, Y0, 1000.0)
    index = indicio_window_choice(axis, comparison)
    assert index == 1
    images = build_indicio_images(axis, comparison)
    assert images.window is not None
    assert images.window.stretch_px == comparison.windows[index].stretch_px
    # Un tramo demasiado largo no tiene ventana.
    assert images.warning == INDICIO_IMAGES_WARNING


def test_ca2_la_ventana_se_busca_por_igualdad_en_el_v3(long_line: Path) -> None:
    """CA2. `select_recorrido` deja la ventana `index` del v3, que es igual a la del v2."""
    v2 = _v2(long_line)
    series = derive_series(v2)
    comparison = v2.stretch(LONG_LINE_ID)
    notes = check_series_manifest(series, INE, INDICIO_IMAGE_ALT_TEXT)
    full = build_recorrido(comparison, series.stretch(LONG_LINE_ID), notes)
    (only,) = select_recorrido(full, 1).windows
    assert only.window == comparison.windows[1].window
    assert select_recorrido(full, None).windows == ()


# --- CA3 ------------------------------------------------------------------------------


def test_ca3_antes_y_ahora_es_el_de_antes_salvo_el_aviso(published: dict[str, Any]) -> None:
    """CA3. Dado un indicio, cuando se publica, entonces `imagenes_comparacion`
    (`ventana_antes_ahora v2`) es el de antes byte a byte, salvo `aviso`."""
    v2 = _v2(published["base"])
    axis = line(X0, Y0, 1000.0)
    expected = discrepancy_sink.indicio_images_document(
        build_indicio_images(axis, v2.stretch(LONG_LINE_ID))
    )
    (feature,) = published["document"]["features"]
    block = feature["properties"]["imagenes_comparacion"]
    assert dump_compact({**block, "aviso": ""}) == dump_compact(
        {**json.loads(dump_compact(expected)), "aviso": ""}
    )
    sidecar_block = published["sidecar"]["imagenes_comparacion"]
    assert sidecar_block["seleccion"] == "ventana_antes_ahora v2"
    assert sidecar_block["politica"] == "imagenes_comparacion v2"


# --- CA4 ------------------------------------------------------------------------------


def test_ca4_aviso_de_los_no_revisados_literal_con_marca(
    published: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA4. Dado un indicio sin revisar, cuando se publica, entonces su
    `imagenes_comparacion.aviso` es literalmente el texto aprobado para los no revisados, con
    `INDICIO_IMAGES_TEXT_VALIDATION` (2026-12-21, URL `issuecomment-7912241745`, huella de
    `INDICIO_IMAGES_TEXTS`). Con otra huella no se publica nada. «Imágenes limitadas» y
    «Cuando se revise…» no salen en ningún fichero publicado."""
    assert INDICIO_IMAGES_WARNING == APPROVED_UNREVIEWED
    assert INDICIO_IMAGES_TEXT_VALIDATION.validated_by_founder.isoformat() == "2026-12-21"
    assert INDICIO_IMAGES_TEXT_VALIDATION.validation_url.endswith("issuecomment-7912241745")
    assert INDICIO_IMAGES_TEXT_VALIDATION.text_hash == compute_indicio_images_text_hash()
    assert set(INDICIO_IMAGES_TEXTS) == {"INDICIO_IMAGES_WARNING"}
    for feature in published["document"]["features"]:
        assert feature["properties"]["imagenes_comparacion"]["aviso"] == APPROVED_UNREVIEWED
    assert published["sidecar"]["imagenes_comparacion"]["aviso"] == APPROVED_UNREVIEWED
    for text in (published["text"], published["sidecar_text"]):
        for old in OLD_TEXTS:
            assert old not in text
    # Con otra huella no se publica nada.
    wrong = type(INDICIO_IMAGES_TEXT_VALIDATION)(
        validated_by_founder=INDICIO_IMAGES_TEXT_VALIDATION.validated_by_founder,
        validation_url=INDICIO_IMAGES_TEXT_VALIDATION.validation_url,
        text_hash="0" * 64,
    )
    monkeypatch.setattr(indicio_images, "INDICIO_IMAGES_TEXT_VALIDATION", wrong)
    site = tmp_path / "sin_huella"
    result = _publish(published["base"], site, capsys, series_dir=published["series"], expect=1)
    assert "visto bueno" in result["err"]
    assert not list(site.rglob("*.geojson"))


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_aviso_de_los_revisados_literal_con_marca() -> None:
    """CA5. Dado un indicio revisado, cuando se publica, entonces su aviso es literalmente el
    texto aprobado para los revisados, con `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` nueva
    (2026-12-21, URL `issuecomment-7915886867`, huella del conjunto de #735 con el texto
    nuevo). Con otra huella falla con motivo fijo. «solo se muestran dos épocas» no sale."""
    assert INDICIO_IMAGES_WARNING_REVIEWED == APPROVED_REVIEWED
    mark = INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION
    assert mark is not None
    assert mark.validated_by_founder.isoformat() == "2026-12-21"
    assert mark.validation_url.endswith("issuecomment-7915886867")
    assert mark.text_hash == compute_indicio_public_review_text_hash()
    assert indicio_public_review_texts_approved()
    assert "solo se muestran dos" not in INDICIO_IMAGES_WARNING_REVIEWED


def test_ca5_con_otra_huella_el_aviso_de_revisados_falla_con_motivo_fijo(
    long_line: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5 (huella). Con otra huella, un bloque con el aviso de los revisados no pasa."""
    from dataclasses import replace

    images = build_indicio_images(line(X0, Y0, 1000.0), _v2(long_line).stretch(LONG_LINE_ID))
    reviewed = replace(images, warning=INDICIO_IMAGES_WARNING_REVIEWED)
    indicio_images.check_indicio_images(reviewed)
    monkeypatch.setattr(indicio_public_review_texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", None)
    with pytest.raises(ComparisonNotPublishableError) as error:
        indicio_images.check_indicio_images(reviewed)
    assert error.value.reason == indicio_images.IMAGES_WARNING_NOT_APPROVED


# --- CA6 ------------------------------------------------------------------------------


def _config_text(name: str) -> str:
    source = (ROOT / "site" / "config.js").read_text(encoding="utf-8")
    match = re.search(rf'{name}:\s*"([^"]+)"', source)
    assert match is not None, name
    return match.group(1)


def test_ca6_config_js_lleva_los_textos_nuevos(tmp_path: Path) -> None:
    """CA6. Dado `site/config.js`, cuando se fusiona, entonces `textos.avisoImagenesLimitadas`
    y `textos.revisionIndicios.avisoImagenes` son los textos nuevos. Un test los ata a
    `INDICIO_IMAGES_WARNING` y a `INDICIO_IMAGES_WARNING_REVIEWED`. La ficha sigue pintando
    «antes y ahora» de indicios revisados y sin revisar (`tests/site/visor.test.mjs`)."""
    assert _config_text("avisoImagenesLimitadas") == INDICIO_IMAGES_WARNING
    assert _config_text("avisoImagenes") == INDICIO_IMAGES_WARNING_REVIEWED
    source = (ROOT / "site" / "config.js").read_text(encoding="utf-8")
    for old in OLD_TEXTS:
        assert old not in source
    from tests.site.nodo import assert_node_tests_pass

    assert_node_tests_pass("H457 CA", tmp_path / "nodo_457", minimum=3)
    assert_node_tests_pass("H736 CA7", tmp_path / "nodo_736")


# --- CA7 ------------------------------------------------------------------------------


def test_ca7_republicacion_acepta_el_cambio_de_aviso_y_pide_el_v3() -> None:
    """CA7. Dados `_APPROVED_WARNINGS` de la republicación y un indicio que pasa de sin
    revisar a revisado, cuando se ensaya `republicar-decisiones`, entonces el cambio de aviso
    entre los dos textos nuevos cae en la lista blanca y `recorrido` no cambia.
    `comparacion_serie_indicios/<ine>.json` entra en `required_input_members` y la
    republicación lo pasa a `publicar-discrepancias`."""
    from parcel_intel.domain.republication import _normalize_images_warning

    recorrido: list[dict[str, object]] = [{"encuadre": "1%2C2%2C3%2C4", "vuelos": [0, 2]}]
    unreviewed: dict[str, Any] = {
        "imagenes_comparacion": {"aviso": INDICIO_IMAGES_WARNING},
        "recorrido": recorrido,
    }
    reviewed: dict[str, Any] = {
        "imagenes_comparacion": {"aviso": INDICIO_IMAGES_WARNING_REVIEWED},
        "recorrido": recorrido,
    }
    assert _normalize_images_warning(unreviewed) == _normalize_images_warning(reviewed)
    other = copy.deepcopy(reviewed)
    other["recorrido"][0]["vuelos"] = [0, 3]
    assert _normalize_images_warning(unreviewed) != _normalize_images_warning(other)
    assert f"comparacion_serie_indicios/{INE}.json" in required_input_members(INE)
    assert f"comparacion_serie_indicios/{INE}.json" in PUBLICATION_INPUT_MEMBERS(INE)
    source = (ROOT / "src" / "parcel_intel" / "cli" / "republicacion.py").read_text(
        encoding="utf-8"
    )
    assert 'series_dir=mirror / "comparacion_serie_indicios"' in source


# --- CA8 ------------------------------------------------------------------------------


def _expect_failure(
    base: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], series_dir: Path
) -> None:
    site = tmp_path / "site_falla"
    result = _publish(base, site, capsys, series_dir=series_dir, expect=1)
    assert "imagenes-serie-indicios" in result["err"]
    assert not list(site.rglob("*.geojson")) and not list(site.rglob("*.json"))


def test_ca8_sin_v3_o_incoherente_falla_entero_sin_escribir(
    long_line: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado un municipio sin v3 de indicios, o con uno incoherente con el v2, cuando se
    publica, entonces falla entero, sin escribir, con un motivo fijo que nombra
    `imagenes-serie-indicios`."""
    _expect_failure(long_line, tmp_path / "a", capsys, tmp_path / "no_existe")
    # Incoherente: un tramo publicado ausente del v3.
    series = derive_series(_v2(long_line))
    empty = SeriesManifest(series.municipality_code, series.policy, series.series, series.gaps, ())
    directory = tmp_path / "v3_sin_tramos"
    JsonComparisonSeriesWriter(directory).write(empty)
    _expect_failure(long_line, tmp_path / "b", capsys, directory)
    # Incoherente: menos ventanas que el v2.
    import dataclasses

    (stretch,) = series.stretches
    short = dataclasses.replace(
        series, stretches=(dataclasses.replace(stretch, windows=stretch.windows[:-1]),)
    )
    directory = tmp_path / "v3_menos_ventanas"
    JsonComparisonSeriesWriter(directory).write(short)
    _expect_failure(long_line, tmp_path / "c", capsys, directory)


def test_ca8_los_motivos_del_dominio_se_reescriben_a_indicios() -> None:
    """CA8. Los motivos de #879 que mandan a `imagenes-serie` se reescriben a
    `imagenes-serie-indicios`."""
    from parcel_intel.application.publish_discrepancies import _for_indicios

    for reason in (SERIES_NOT_IN_MANIFEST, SERIES_INCOHERENT):
        assert _for_indicios(reason).endswith("imagenes-serie-indicios")


# --- CA9 ------------------------------------------------------------------------------


def test_ca9_claves_cerradas_y_sin_estado_por_vuelo(published: dict[str, Any]) -> None:
    """CA9. Las mismas barreras que en #879 CA2 y CA3: URL canónica, lista blanca de
    servidores, claves cerradas, sin estado por vuelo."""
    table = published["document"]["properties"]["recorrido"]
    assert set(table) == set(RECORRIDO_KEYS)
    for flight in table["vuelos"]:
        assert set(flight) - {"aviso_fuente"} == set(RECORRIDO_FLIGHT_KEYS)
    for feature in published["document"]["features"]:
        for window in feature["properties"]["recorrido"]:
            assert set(window) == set(RECORRIDO_WINDOW_KEYS)
    assert not _all_keys(table) & BANNED_KEYS
    assert (
        not _all_keys([f["properties"]["recorrido"] for f in published["document"]["features"]])
        & BANNED_KEYS
    )


def test_ca9_ultima_barrera_del_sink(
    long_line: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA9 (barrera). Una clave de más en una ventana del recorrido no se escribe."""
    real = recorrido_document

    def with_state(recorrido: Any) -> Any:
        return [{**window, "estado": "visible"} for window in real(recorrido)]

    monkeypatch.setattr(discrepancy_sink, "recorrido_document", with_state)
    site = tmp_path / "site"
    result = _publish(long_line, site, capsys, expect=1)
    assert "clave no permitida" in result["err"]
    assert not list(site.rglob("*.geojson"))


def test_ca9_procedencia_con_el_bloque_recorrido_y_antes_y_ahora_en_v2(
    published: dict[str, Any],
) -> None:
    """CA9. `.procedencia.json` con el bloque `recorrido` (`excluidos` incluidos) y
    `imagenes_comparacion` en v2."""
    sidecar = published["sidecar"]
    block = sidecar["recorrido"]
    assert set(block) == {
        "politica",
        "servidores",
        "alojadas_en_el_sitio",
        "vuelos",
        "excluidos",
        "atribucion",
    }
    assert block["politica"] == "imagenes_comparacion v3"
    assert block["alojadas_en_el_sitio"] is False
    assert set(block["servidores"]) <= set(COMPARISON_SERVERS)
    assert sidecar["imagenes_comparacion"]["politica"] == "imagenes_comparacion v2"
    periods = {s["periodo"] for s in sidecar["fuentes"] if "periodo" in s}
    # La tabla es la del municipio; `fuentes` solo cuenta los vuelos con imagen publicada.
    assert {"2012", "2024"} <= set(block["vuelos"]) and periods <= set(block["vuelos"])


def test_ca9_dos_ejecuciones_dan_los_mismos_bytes(
    long_line: Path, published: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dos ejecuciones dan los mismos bytes, sin red."""
    again = tmp_path / "otra_vez"
    _publish(long_line, again, capsys, series_dir=published["series"])
    layer, sidecar = historia_456._files(again)
    assert layer.read_text(encoding="utf-8") == published["text"]
    assert sidecar.read_text(encoding="utf-8") == published["sidecar_text"]


def test_ca9_peso_con_46_ventanas_y_17_vuelos() -> None:
    """CA9. [peso] El mismo presupuesto de 20.000 B con 46 ventanas y 17 vuelos."""
    pairs, manifest = historia_879._heavy_municipality()
    assert sum(len(c.windows) for c, _ in pairs) == 46 and len(manifest.series.flights) == 17
    notes = check_series_manifest(manifest, INE, INDICIO_IMAGE_ALT_TEXT)
    added = len(dump_compact({"recorrido": recorrido_table_document(notes)}))
    for comparison, series in pairs:
        full = build_recorrido(comparison, series, notes)
        for index in range(len(full.windows)):
            only = select_recorrido(full, index)
            added += len(dump_compact({"recorrido": recorrido_document(only)}))
    assert added <= 20_000, added


# --- CA10 -----------------------------------------------------------------------------

FIVE = ("28013", "28019", "28043", "28045", "28052")


@pytest.mark.integration
def test_ca10_lote_real_publicado_con_recorrido_y_peso() -> None:
    """CA10. [integración] Tras el lote real, que lanza el fundador o la sesión local con su
    permiso, `publicar-candidatos` y `publicar-discrepancias` publican los 5 municipios con
    `recorrido`; `recorrido` añade como mucho 150 kB en disco entre candidatos e indicios, y
    ningún fichero pasa de 3 MB. Se salta mientras el lote real no se haya lanzado."""
    site = ROOT / "site" / "datos" / "discrepancias"
    published = [site / f"{code}.geojson" for code in FIVE if (site / f"{code}.geojson").exists()]
    if not published or any(
        "recorrido" not in json.loads(path.read_text(encoding="utf-8"))["properties"]
        for path in published
    ):
        pytest.skip("el lote real (imagenes-serie-indicios) aún no se ha lanzado")
    added = 0
    for path in published:
        text = path.read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < 3_000_000
        document = json.loads(text)
        added += len(dump_compact({"recorrido": document["properties"]["recorrido"]}))
        added += sum(
            len(dump_compact({"recorrido": f["properties"]["recorrido"]}))
            for f in document["features"]
        )
    assert added <= 150_000, added
